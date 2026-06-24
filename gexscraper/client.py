"""Telethon client construction and interactive authentication."""
from __future__ import annotations

import getpass

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

from .config import Config, require_telegram


def build_client(cfg: Config) -> TelegramClient:
    require_telegram(cfg)
    cfg.ensure_dirs()
    return TelegramClient(str(cfg.session_path), cfg.api_id, cfg.api_hash)


async def ensure_authorized(client: TelegramClient, cfg: Config) -> None:
    """Log in interactively if there is no valid session yet."""
    await client.connect()
    if await client.is_user_authorized():
        return

    phone = cfg.phone or input("Telegram phone (international, e.g. +9665...): ").strip()
    await client.send_code_request(phone)
    code = input("Enter the login code Telegram sent you: ").strip()
    try:
        await client.sign_in(phone=phone, code=code)
    except SessionPasswordNeededError:
        pw = getpass.getpass("Two-step verification password: ")
        await client.sign_in(password=pw)

    me = await client.get_me()
    print(f"Authorized as {me.first_name} (@{me.username}). "
          f"Session saved to {cfg.session_path}.session")


async def resolve_channel(client: TelegramClient, cfg: Config):
    """Resolve the configured channel reference to an entity."""
    return await client.get_entity(cfg.channel)
