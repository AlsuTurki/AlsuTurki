"""Live-monitor the channel for new messages and ingest them as they arrive.

Optionally transcribes voice notes and runs GEX analysis on the fly so the
database stays enriched in near real time.
"""
from __future__ import annotations

from telethon import events

from .client import build_client, ensure_authorized, resolve_channel
from .config import Config
from .db import open_db
from .ingest import ingest_message


async def run_monitor(cfg: Config, transcribe: bool = True, analyze: bool = True) -> None:
    # Lazy imports so monitoring works even without OpenAI/Anthropic configured.
    transcriber = None
    analyzer = None
    if transcribe and cfg.openai_api_key:
        from .transcribe import Transcriber
        transcriber = Transcriber(cfg)
    if analyze and cfg.anthropic_api_key:
        from .analyzer import GexAnalyzer
        analyzer = GexAnalyzer(cfg)

    client = build_client(cfg)
    await ensure_authorized(client, cfg)
    channel = await resolve_channel(client, cfg)
    title = getattr(channel, "title", cfg.channel)

    db_cm = open_db(cfg.db_path)
    db = db_cm.__enter__()

    @client.on(events.NewMessage(chats=channel))
    async def _on_new(event):
        msg = event.message
        kind = await ingest_message(msg, cfg.channel, db, cfg)
        ts = msg.date.strftime("%Y-%m-%d %H:%M") if msg.date else "?"
        print(f"[{ts}] new {kind} message {msg.id}")

        text_for_analysis = msg.message or ""
        if kind in ("voice", "audio") and transcriber:
            row = db.conn.execute("SELECT media_path FROM messages WHERE id=?",
                                  (msg.id,)).fetchone()
            if row and row["media_path"]:
                try:
                    t = transcriber.transcribe(cfg.data_dir / row["media_path"])
                    db.save_transcript(msg.id, t.text, t.language, t.model)
                    text_for_analysis = (text_for_analysis + "\n" + t.text).strip()
                    print(f"    transcribed ({len(t.text)} chars)")
                except Exception as exc:
                    print(f"    ! transcription failed: {exc}")

        if analyzer and text_for_analysis.strip():
            try:
                result = analyzer.analyze(text_for_analysis)
                db.save_analysis(msg.id, result, cfg.anthropic_model)
                print(f"    analyzed: {result.get('tickers')} {result.get('sentiment')}")
            except Exception as exc:
                print(f"    ! analysis failed: {exc}")

    print(f"Monitoring {title} for new messages. Ctrl-C to stop.")
    try:
        await client.run_until_disconnected()
    finally:
        db_cm.__exit__(None, None, None)
        await client.disconnect()
