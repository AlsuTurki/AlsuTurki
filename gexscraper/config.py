"""Central configuration, loaded from environment / .env file."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent


def _env(key: str, default: str | None = None) -> str | None:
    val = os.getenv(key, default)
    return val.strip() if isinstance(val, str) else val


@dataclass(frozen=True)
class Config:
    # Telegram
    api_id: int | None
    api_hash: str | None
    phone: str | None
    channel: str
    session_name: str

    # OpenAI / transcription
    openai_api_key: str | None
    whisper_model: str
    transcribe_language: str | None

    # Anthropic / analysis
    anthropic_api_key: str | None
    anthropic_model: str

    # Storage
    data_dir: Path

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "gex.db"

    @property
    def session_path(self) -> Path:
        return self.data_dir / self.session_name

    def ensure_dirs(self) -> None:
        self.media_dir.mkdir(parents=True, exist_ok=True)


def load_config() -> Config:
    api_id_raw = _env("TG_API_ID")
    data_dir = Path(_env("DATA_DIR", "data") or "data")
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir

    return Config(
        api_id=int(api_id_raw) if api_id_raw else None,
        api_hash=_env("TG_API_HASH"),
        phone=_env("TG_PHONE"),
        channel=_env("TG_CHANNEL", "https://t.me/FAHAD_GAMMA1"),
        session_name=_env("TG_SESSION", "gex") or "gex",
        openai_api_key=_env("OPENAI_API_KEY"),
        whisper_model=_env("OPENAI_WHISPER_MODEL", "whisper-1") or "whisper-1",
        transcribe_language=_env("TRANSCRIBE_LANGUAGE") or None,
        anthropic_api_key=_env("ANTHROPIC_API_KEY"),
        anthropic_model=_env("ANTHROPIC_MODEL", "claude-sonnet-4-6") or "claude-sonnet-4-6",
        data_dir=data_dir,
    )


def require_telegram(cfg: Config) -> None:
    missing = [k for k, v in {
        "TG_API_ID": cfg.api_id,
        "TG_API_HASH": cfg.api_hash,
    }.items() if not v]
    if missing:
        raise SystemExit(
            f"Missing Telegram config: {', '.join(missing)}. "
            "Copy .env.example to .env and fill it in (api_id/api_hash from "
            "https://my.telegram.org)."
        )
