"""Classify Telegram messages and download their media."""
from __future__ import annotations

from pathlib import Path

from telethon.tl.types import (
    DocumentAttributeAudio,
    Message,
    MessageMediaDocument,
    MessageMediaPhoto,
)

from .config import Config


def classify(msg: Message) -> str:
    """Return a coarse content kind for a message."""
    if isinstance(msg.media, MessageMediaPhoto) or (msg.photo is not None):
        return "photo"
    if getattr(msg, "voice", None):
        return "voice"
    if getattr(msg, "audio", None):
        return "audio"
    if getattr(msg, "video", None):
        return "video"
    if isinstance(msg.media, MessageMediaDocument):
        # voice notes are documents with a voice audio attribute
        doc = msg.media.document
        for attr in getattr(doc, "attributes", []):
            if isinstance(attr, DocumentAttributeAudio) and getattr(attr, "voice", False):
                return "voice"
            if isinstance(attr, DocumentAttributeAudio):
                return "audio"
        return "document"
    if (msg.message or "").strip():
        return "text"
    return "other"


def media_mime(msg: Message) -> str | None:
    doc = getattr(getattr(msg, "media", None), "document", None)
    return getattr(doc, "mime_type", None) if doc else None


async def download(msg: Message, kind: str, cfg: Config) -> str | None:
    """Download media to data/media/<YYYY-MM>/, return path relative to data_dir."""
    if kind in ("text", "other") or msg.media is None:
        return None

    subdir = msg.date.strftime("%Y-%m") if msg.date else "unknown"
    dest_dir = cfg.media_dir / subdir
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Telethon picks a sensible extension; we prefix with message id for uniqueness.
    saved = await msg.download_media(file=str(dest_dir / f"{msg.id}_"))
    if not saved:
        return None
    return str(Path(saved).relative_to(cfg.data_dir))
