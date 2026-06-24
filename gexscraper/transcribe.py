"""Transcribe downloaded voice notes / audio with the OpenAI Whisper API."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .db import open_db


@dataclass
class Transcription:
    text: str
    language: str | None
    model: str


class Transcriber:
    def __init__(self, cfg: Config):
        if not cfg.openai_api_key:
            raise SystemExit("OPENAI_API_KEY is not set (needed for transcription).")
        from openai import OpenAI
        self.cfg = cfg
        self.client = OpenAI(api_key=cfg.openai_api_key)

    def transcribe(self, audio_path: Path) -> Transcription:
        audio_path = Path(audio_path)
        if not audio_path.exists():
            raise FileNotFoundError(audio_path)
        kwargs = {"model": self.cfg.whisper_model}
        if self.cfg.transcribe_language:
            kwargs["language"] = self.cfg.transcribe_language
        with open(audio_path, "rb") as fh:
            resp = self.client.audio.transcriptions.create(file=fh, **kwargs)
        text = getattr(resp, "text", "") or ""
        language = getattr(resp, "language", None) or self.cfg.transcribe_language
        return Transcription(text=text.strip(), language=language,
                             model=self.cfg.whisper_model)


def run_transcribe_pending(cfg: Config, limit: int | None = None) -> None:
    """Transcribe every stored voice/audio message that lacks a transcript."""
    transcriber = Transcriber(cfg)
    with open_db(cfg.db_path) as db:
        rows = db.messages_without_transcript()
        if limit:
            rows = rows[:limit]
        print(f"{len(rows)} voice/audio message(s) to transcribe.")
        for i, row in enumerate(rows, 1):
            path = cfg.data_dir / row["media_path"]
            try:
                t = transcriber.transcribe(path)
                db.save_transcript(row["id"], t.text, t.language, t.model)
                print(f"  [{i}/{len(rows)}] msg {row['id']}: {len(t.text)} chars")
            except Exception as exc:
                print(f"  [{i}/{len(rows)}] msg {row['id']} FAILED: {exc}")
