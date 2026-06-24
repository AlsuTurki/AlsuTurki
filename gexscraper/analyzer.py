"""Extract structured GEX trading signals from message text + transcripts using Claude.

Uses Anthropic's tool-use to force a strict JSON shape, so downstream code can
rely on the schema instead of parsing free text.
"""
from __future__ import annotations

import json
from typing import Any

from .config import Config
from .db import open_db

_TOOL = {
    "name": "record_gex_analysis",
    "description": "Record structured Gamma Exposure (GEX) trading signals extracted "
                   "from a market-commentary message.",
    "input_schema": {
        "type": "object",
        "properties": {
            "tickers": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Tickers/indices mentioned, uppercase (e.g. SPX, SPY, QQQ, NDX, AAPL).",
            },
            "sentiment": {
                "type": "string",
                "enum": ["bullish", "bearish", "neutral", "mixed"],
                "description": "Overall directional bias of the message.",
            },
            "gex_levels": {
                "type": "object",
                "description": "Key GEX/gamma price levels if stated.",
                "properties": {
                    "call_wall": {"type": ["number", "string", "null"]},
                    "put_wall": {"type": ["number", "string", "null"]},
                    "gamma_flip": {"type": ["number", "string", "null"],
                                   "description": "Zero-gamma / gamma flip level."},
                    "key_support": {"type": ["number", "string", "null"]},
                    "key_resistance": {"type": ["number", "string", "null"]},
                    "regime": {"type": ["string", "null"],
                               "description": "positive_gamma | negative_gamma | unknown"},
                },
            },
            "signals": {
                "type": "array",
                "description": "Discrete actionable trade ideas / observations.",
                "items": {
                    "type": "object",
                    "properties": {
                        "ticker": {"type": ["string", "null"]},
                        "direction": {"type": ["string", "null"],
                                      "description": "long | short | neutral"},
                        "instrument": {"type": ["string", "null"],
                                       "description": "e.g. calls, puts, shares, spread, 0DTE"},
                        "entry": {"type": ["number", "string", "null"]},
                        "target": {"type": ["number", "string", "null"]},
                        "stop": {"type": ["number", "string", "null"]},
                        "note": {"type": ["string", "null"]},
                    },
                },
            },
            "summary": {
                "type": "string",
                "description": "One or two sentence plain-English summary of the message.",
            },
        },
        "required": ["tickers", "sentiment", "summary"],
    },
}

_SYSTEM = (
    "You are a financial analyst specializing in options Gamma Exposure (GEX) and "
    "0DTE/dealer-positioning strategies. You read a single message (which may be "
    "translated from Arabic and may come from a voice-note transcript, so it can be "
    "informal or noisy) from a trading channel and extract the structured GEX signal "
    "it contains. Only record values actually stated or strongly implied; use null "
    "when something is not mentioned. Do not invent price levels."
)


class GexAnalyzer:
    def __init__(self, cfg: Config):
        if not cfg.anthropic_api_key:
            raise SystemExit("ANTHROPIC_API_KEY is not set (needed for analysis).")
        import anthropic
        self.cfg = cfg
        self.client = anthropic.Anthropic(api_key=cfg.anthropic_api_key)

    def analyze(self, text: str) -> dict[str, Any]:
        resp = self.client.messages.create(
            model=self.cfg.anthropic_model,
            max_tokens=1024,
            system=_SYSTEM,
            tools=[_TOOL],
            tool_choice={"type": "tool", "name": "record_gex_analysis"},
            messages=[{"role": "user", "content": f"Message:\n\"\"\"\n{text}\n\"\"\""}],
        )
        for block in resp.content:
            if block.type == "tool_use" and block.name == "record_gex_analysis":
                return block.input
        # Fallback: model returned text instead of a tool call.
        raise RuntimeError("Claude did not return structured analysis")


def run_analyze_pending(cfg: Config, limit: int | None = None) -> None:
    analyzer = GexAnalyzer(cfg)
    with open_db(cfg.db_path) as db:
        rows = db.messages_without_analysis()
        if limit:
            rows = rows[:limit]
        print(f"{len(rows)} message(s) to analyze.")
        for i, row in enumerate(rows, 1):
            text = "\n".join(p for p in [row["text"], row["transcript"]] if p).strip()
            if not text:
                continue
            try:
                result = analyzer.analyze(text)
                db.save_analysis(row["id"], result, cfg.anthropic_model)
                print(f"  [{i}/{len(rows)}] msg {row['id']}: "
                      f"{result.get('tickers')} {result.get('sentiment')}")
            except Exception as exc:
                print(f"  [{i}/{len(rows)}] msg {row['id']} FAILED: {exc}")
