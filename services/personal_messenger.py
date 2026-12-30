"""Shaxsiy akkount (Telegram Business yoki Telethon Userbot) nomidan xabar yuborish servisi."""

import logging
from aiogram import Bot

from config import Config
from database.db import Database
from services.userbot_service import UserbotService

logger = logging.getLogger(__name__)


async def send_personal_message(
    target: str,
    text: str,
    bot: Bot,
    db: Database,
    config: Config,
    userbot: UserbotService,
) -> tuple[bool, str]:
    """
    Admin nomidan shaxsiy chatga xabar yuboradi.
    Avval Telegram Business ulanishini tekshiradi, aks holda Telethon Userbotga tayanadi.
    """
    cleaned = target.strip()
    conn = await db.get_active_business_connection()

    if conn:
        conn_id = conn["connection_id"]
        chat = await db.find_business_chat(cleaned)
        target_chat_id: int | None = chat["chat_id"] if chat else (
            int(cleaned) if cleaned.lstrip("-").isdigit() else None
        )

        if target_chat_id is not None:
            try:
                await bot.send_message(
                    chat_id=target_chat_id,
                    text=text,
                    business_connection_id=conn_id,
                )
                label = (
                    f"{chat['full_name']} (@{chat['username']})"
                    if chat and chat.get("username")
                    else (chat["full_name"] if chat else str(target_chat_id))
                )
                await db.upsert_business_chat(
                    chat_id=target_chat_id,
                    connection_id=conn_id,
                    username=chat.get("username") if chat else None,
                    full_name=chat.get("full_name", str(target_chat_id)) if chat else str(target_chat_id),
                    last_message=text,
                    last_direction="outgoing",
                )
                return True, f"Xabar shaxsiy akkountingizdan «{label}» ga yuborildi!"
            except Exception as exc:
                logger.warning("Business send_message xatosi (chat_id=%s): %s", target_chat_id, exc)
                if not userbot.is_running:
                    return False, f"Telegram Business orqali yuborilmadi: {exc}"

    if userbot.is_running:
        return await userbot.send_dm(cleaned, text)

    if conn:
        return (
            False,
            f"«{cleaned}» bilan Telegram Business chat tarixi topilmadi. "
            "Telegram Business qoidasiga ko'ra bot faqat sizga avval yozgan (yoki siz bot ulangandan keyin yozishgan) "
            "odamlarga yoza oladi.",
        )

    return (
        False,
        "Shaxsiy akkount ulanishi hali botga qayd etilmagan. "
        "Telegram Sozlamalari -> Telegram Business -> Chatbots bo'limida botni bir marta o'chirib qayta yoqing.",
    )
