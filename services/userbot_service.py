"""Shaxsiy Telegram akkount (Telethon Userbot) bilan ishlash moduli."""

import logging
from pathlib import Path
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError, PeerFloodError

from config import Config
from database.db import Database

logger = logging.getLogger(__name__)


class UserbotService:
    """Shaxsiy akkountga avto-javob berish va akkount nomidan xabar yuborish servisi."""

    def __init__(self, config: Config, db: Database) -> None:
        self.config = config
        self.db = db
        self.client: TelegramClient | None = None
        self.is_running = False

    async def start(self) -> bool:
        """Session fayl mavjud bo'lsa userbotni ishga tushiradi."""
        if not self.config.enable_userbot:
            logger.info("Userbot o'chirilgan (ENABLE_USERBOT=false).")
            return False

        if not self.config.tg_api_id or not self.config.tg_api_hash:
            logger.warning("TG_API_ID yoki TG_API_HASH kiritilmagan. Userbot ishga tushmadi.")
            return False

        session_path = Path(self.config.tg_session_name)
        self.client = TelegramClient(
            str(session_path),
            self.config.tg_api_id,
            self.config.tg_api_hash,
        )
        await self.client.connect()

        if not await self.client.is_user_authorized():
            logger.warning(
                "Userbot sessiyasi avtorizatsiya qilinmagan! "
                "Avval `py userbot_login.py` buyrug'ini ishga tushiring."
            )
            await self.client.disconnect()
            self.client = None
            return False

        @self.client.on(events.NewMessage(incoming=True))
        async def on_private_message(event: events.NewMessage.Event) -> None:
            if not event.is_private:
                return
            sender = await event.get_sender()
            if not sender or getattr(sender, "bot", False) or getattr(sender, "is_self", False):
                return

            enabled = await self.db.get_setting("auto_reply_enabled", "1")
            if enabled != "1":
                return

            peer_id = int(event.sender_id)
            can_reply = await self.db.can_auto_reply(
                peer_id, self.config.auto_reply_cooldown_minutes
            )
            if not can_reply:
                return

            reply_text = await self.db.get_setting(
                "auto_reply_text",
                "Assalomu alaykum! Xabaringiz uchun rahmat, tez orada javob beraman.",
            )
            await event.respond(reply_text)
            await self.db.record_auto_reply(peer_id)
            logger.info("Userbot avto-javob yubordi: peer_id=%s", peer_id)

        self.is_running = True
        me = await self.client.get_me()
        logger.info("Userbot muvaffaqiyatli ulandi: %s (@%s)", me.first_name, me.username)
        return True

    async def stop(self) -> None:
        if self.client and self.client.is_connected():
            await self.client.disconnect()
        self.is_running = False

    async def send_dm(self, target: str, text: str) -> tuple[bool, str]:
        """Shaxsiy akkount nomidan boshqa foydalanuvchiga xabar yuboradi."""
        if not self.client or not self.is_running:
            return False, "Userbot ulanmagan. .env va userbot_login.py ni tekshiring."

        cleaned = target.strip()
        entity: str | int = int(cleaned) if cleaned.lstrip("-").isdigit() else cleaned

        try:
            await self.client.send_message(entity, text)
            return True, f"Xabar shaxsiy akkountdan `{cleaned}` ga yuborildi."
        except FloodWaitError as exc:
            return False, f"Telegram cheklovi (FloodWait): {exc.seconds} soniya kuting."
        except PeerFloodError:
            return False, "Akkountda vaqtinchalik spam cheklovi bor. Hozir xabar yubormang."
        except Exception as exc:
            return False, f"Xatolik yuz berdi: {exc}"
