"""Download the full history of the channel (oldest → newest, resumable)."""
from __future__ import annotations

import asyncio

from telethon.errors import FloodWaitError

from .client import build_client, ensure_authorized, resolve_channel
from .config import Config
from .db import open_db
from .ingest import ingest_message

_LAST_KEY = "backfill_max_id"  # highest message id already ingested


async def run_backfill(cfg: Config, limit: int | None = None,
                       download_media: bool = True) -> None:
    client = build_client(cfg)
    await ensure_authorized(client, cfg)
    try:
        channel = await resolve_channel(client, cfg)
        title = getattr(channel, "title", cfg.channel)
        print(f"Backfilling: {title}")

        with open_db(cfg.db_path) as db:
            resume_from = int(db.get_state(_LAST_KEY) or 0)
            if resume_from:
                print(f"Resuming after message id {resume_from}")

            count = 0
            # reverse=True iterates oldest→newest; min_id skips what we have.
            async for msg in _iter_with_floodwait(
                client, channel, reverse=True, min_id=resume_from, limit=limit
            ):
                kind = await ingest_message(msg, cfg.channel, db, cfg, download_media)
                db.set_state(_LAST_KEY, msg.id)
                count += 1
                if count % 25 == 0:
                    print(f"  …{count} messages (last id {msg.id}, kind={kind})")

            stats = db.counts()
            print(f"Done. +{count} this run. Totals: {stats}")
    finally:
        await client.disconnect()


async def _iter_with_floodwait(client, channel, **kwargs):
    """Wrap iter_messages to honor Telegram FLOOD_WAIT rate limits."""
    last_id = kwargs.get("min_id", 0)
    while True:
        try:
            async for msg in client.iter_messages(channel, **kwargs):
                last_id = msg.id
                yield msg
            return
        except FloodWaitError as e:
            print(f"  rate limited, sleeping {e.seconds}s")
            await asyncio.sleep(e.seconds + 1)
            # resume just past the last message we yielded
            kwargs["min_id"] = max(kwargs.get("min_id", 0), last_id)
