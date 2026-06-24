#!/usr/bin/env python3
"""Telegram GEX channel scraper & analyzer — command-line entry point.

Usage:
    python main.py auth                 # one-time interactive Telegram login
    python main.py backfill             # download full channel history + media
    python main.py monitor              # live-watch for new messages (transcribe+analyze)
    python main.py transcribe           # transcribe stored voice notes (OpenAI Whisper)
    python main.py analyze              # extract GEX signals from text/transcripts (Claude)
    python main.py stats                # show database counts
    python main.py export [out.json]    # dump enriched messages to JSON
"""
from __future__ import annotations

import argparse
import asyncio
import json

from gexscraper.config import load_config


def main() -> None:
    cfg = load_config()
    p = argparse.ArgumentParser(prog="gex-scraper", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("auth", help="Interactive Telegram login (creates session file)")

    bf = sub.add_parser("backfill", help="Download full channel history")
    bf.add_argument("--limit", type=int, default=None, help="max messages this run")
    bf.add_argument("--no-media", action="store_true", help="skip downloading media files")

    sub.add_parser("monitor", help="Live-monitor the channel for new messages")

    tr = sub.add_parser("transcribe", help="Transcribe pending voice notes")
    tr.add_argument("--limit", type=int, default=None)

    an = sub.add_parser("analyze", help="Run GEX analysis on pending messages")
    an.add_argument("--limit", type=int, default=None)

    sub.add_parser("stats", help="Show database counts")

    ex = sub.add_parser("export", help="Export enriched messages to JSON")
    ex.add_argument("out", nargs="?", default="export.json")

    args = p.parse_args()

    if args.cmd == "auth":
        from gexscraper.client import build_client, ensure_authorized
        async def _auth():
            client = build_client(cfg)
            await ensure_authorized(client, cfg)
            await client.disconnect()
        asyncio.run(_auth())

    elif args.cmd == "backfill":
        from gexscraper.backfill import run_backfill
        asyncio.run(run_backfill(cfg, limit=args.limit, download_media=not args.no_media))

    elif args.cmd == "monitor":
        from gexscraper.monitor import run_monitor
        asyncio.run(run_monitor(cfg))

    elif args.cmd == "transcribe":
        from gexscraper.transcribe import run_transcribe_pending
        run_transcribe_pending(cfg, limit=args.limit)

    elif args.cmd == "analyze":
        from gexscraper.analyzer import run_analyze_pending
        run_analyze_pending(cfg, limit=args.limit)

    elif args.cmd == "stats":
        from gexscraper.db import open_db
        with open_db(cfg.db_path) as db:
            for k, v in db.counts().items():
                print(f"{k:>12}: {v}")

    elif args.cmd == "export":
        from gexscraper.db import open_db
        with open_db(cfg.db_path) as db:
            rows = db.conn.execute(
                "SELECT m.*, t.text AS transcript, a.tickers, a.signals, "
                "a.gex_levels, a.sentiment, a.summary FROM messages m "
                "LEFT JOIN transcripts t ON t.message_id=m.id "
                "LEFT JOIN analysis a ON a.message_id=m.id ORDER BY m.date"
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                for jf in ("tickers", "signals", "gex_levels"):
                    if d.get(jf):
                        try:
                            d[jf] = json.loads(d[jf])
                        except (json.JSONDecodeError, TypeError):
                            pass
                out.append(d)
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=2, default=str)
            print(f"Wrote {len(out)} messages to {args.out}")


if __name__ == "__main__":
    main()
