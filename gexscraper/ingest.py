"""Shared logic to turn a Telethon message into a stored DB row (+ media)."""
from __future__ import annotations

from telethon.tl.types import Message

from .config import Config
from .db import Database
from .media import classify, download, media_mime


async def ingest_message(msg: Message, channel: str, db: Database, cfg: Config,
                         download_media: bool = True) -> str:
    """Persist one message and its media. Returns the classified kind."""
    kind = classify(msg)
    media_path = None
    if download_media:
        try:
            media_path = await download(msg, kind, cfg)
        except Exception as exc:  # keep scraping even if one file fails
            print(f"  ! media download failed for msg {msg.id}: {exc}")

    db.upsert_message({
        "id": msg.id,
        "channel": channel,
        "date": msg.date.strftime("%Y-%m-%dT%H:%M:%SZ") if msg.date else None,
        "sender_id": getattr(msg, "sender_id", None),
        "kind": kind,
        "text": msg.message or None,
        "media_path": media_path,
        "media_mime": media_mime(msg),
        "grouped_id": getattr(msg, "grouped_id", None),
        "raw": {
            "views": getattr(msg, "views", None),
            "forwards": getattr(msg, "forwards", None),
            "reply_to_msg_id": getattr(getattr(msg, "reply_to", None), "reply_to_msg_id", None),
        },
    })
    return kind
