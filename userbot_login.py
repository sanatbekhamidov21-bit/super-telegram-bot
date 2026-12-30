"""Shaxsiy Telegram akkountga bir martalik kirish (session yaratish) skripti."""

import asyncio
from telethon import TelegramClient

from config import load_config


async def login() -> None:
    config = load_config()
    if not config.tg_api_id or not config.tg_api_hash:
        print("❌ Xatolik: .env faylda TG_API_ID va TG_API_HASH ni to'ldiring!")
        print("Ularni https://my.telegram.org saytidan olishingiz mumkin.")
        return

    client = TelegramClient(
        config.tg_session_name,
        config.tg_api_id,
        config.tg_api_hash,
    )
    await client.start()
    me = await client.get_me()
    print(f"✅ Muvaffaqiyatli ulandi: {me.first_name} (@{me.username})")
    print(f"📁 Sessiya fayli saqlandi: {config.tg_session_name}.session")
    print("Endi .env da ENABLE_USERBOT=true qilib, `py bot.py` ni ishga tushirishingiz mumkin.")
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(login())
