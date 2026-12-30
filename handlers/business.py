"""Telegram Business ulanishi va shaxsiy akkountga kelgan xabarlar handleri."""

from html import escape
import logging
import aiohttp
from aiogram import Bot, Router
from aiogram.types import BusinessConnection, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import Config
from database.db import Database

logger = logging.getLogger(__name__)
router = Router()


async def _generate_business_ai_reply(
    sender_name: str, incoming_text: str, db: Database, config: Config
) -> str | None:
    """Business chat uchun AI yordamida qisqa va muloyim javob tuzadi."""
    api_key = (await db.get_setting("ai_api_key", config.ai_api_key or "")).strip()
    if not api_key:
        return None
    provider = (await db.get_setting("ai_provider", "gemini")).strip().lower()
    model = (await db.get_setting("ai_model", "gemini-2.5-flash")).strip()

    prompt = (
        f"Sen ingliz tili o'qituvchisi San'atbekning shaxsiy yordamchisisan. "
        f"Shaxsiy Telegram akkountga '{sender_name}' ismli foydalanuvchi quyidagi xabarni yozdi:\n"
        f"\"{incoming_text}\"\n\n"
        "O'qituvchi nomidan o'zbek tilida juda samimiy, qisqa (1-3 gap) va foydali javob yoz."
    )

    try:
        async with aiohttp.ClientSession() as session:
            if provider in {"openai", "dashscope"}:
                base_url = (
                    "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
                    if provider == "dashscope"
                    else "https://api.openai.com/v1"
                )
                default_m = "qwen-plus" if provider == "dashscope" else "gpt-4o-mini"
                use_model = model if not model.startswith("gemini") else default_m
                async with session.post(
                    f"{base_url}/chat/completions",
                    json={"model": use_model, "messages": [{"role": "user", "content": prompt}]},
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    timeout=25,
                ) as r:
                    if r.status == 200:
                        data = await r.json()
                        return data["choices"][0]["message"]["content"].strip()
            else:
                use_model = model if model.startswith("gemini") else "gemini-2.5-flash"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{use_model}:generateContent?key={api_key}"
                async with session.post(
                    url,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                    timeout=25,
                ) as r:
                    if r.status == 200:
                        data = await r.json()
                        parts = data["candidates"][0]["content"]["parts"]
                        return "\n".join(p["text"] for p in parts if "text" in p).strip()
    except Exception as exc:
        logger.warning("Business AI javob yaratishda xatolik: %s", exc)
    return None


@router.business_connection()
async def on_business_connection(
    connection: BusinessConnection, bot: Bot, db: Database
) -> None:
    """Telegram Business -> Chatbots ulanganda yoki uzilganda chaqiriladi."""
    can_reply = bool(
        connection.can_reply
        if connection.can_reply is not None
        else getattr(connection.rights, "can_reply", True)
    )
    await db.upsert_business_connection(
        connection_id=connection.id,
        owner_user_id=connection.user.id,
        can_reply=can_reply,
        is_enabled=bool(connection.is_enabled),
    )

    if connection.is_enabled:
        status_msg = (
            "🟢 <b>Shaxsiy akkountingiz Telegram Business orqali botga ulandi!</b>\n\n"
            f"• Javob yozish huquqi: <b>{'Bor ✅' if can_reply else 'Yoq ❌ (Sozlamalardan ruxsat bering)'}</b>\n\n"
            "Endi botdan turib <b>«👤 Akountimni boshqarish»</b> yoki <b>«🧠 AI Yordamchi»</b> orqali "
            "sizga yozgan odamlarga o'z nomingizdan xabar yuborishingiz va avto-javobni boshqarishingiz mumkin!"
        )
    else:
        status_msg = "🔴 <b>Shaxsiy akkountingiz Telegram Business ulanishi o'chirildi.</b>"

    try:
        await bot.send_message(connection.user_chat_id, status_msg, parse_mode="HTML")
    except Exception as exc:
        logger.warning("Business ulanish xabari yuborilmadi: %s", exc)


@router.business_message()
async def on_business_message(
    message: Message, bot: Bot, db: Database, config: Config
) -> None:
    """Shaxsiy Business akkountga kelgan yoki undan ketgan xabarlarni qayta ishlaydi."""
    conn_id = message.business_connection_id
    if not conn_id:
        return

    conn = await db.get_active_business_connection()
    owner_id = conn["owner_user_id"] if conn else (config.admin_ids[0] if config.admin_ids else 0)
    if not conn and owner_id:
        await db.upsert_business_connection(
            connection_id=conn_id,
            owner_user_id=owner_id,
            can_reply=True,
            is_enabled=True,
        )

    peer = message.chat
    sender = message.from_user
    if not sender or getattr(sender, "is_bot", False):
        return

    text_preview = message.text or message.caption or "[Media xabar]"
    is_incoming = sender.id == peer.id

    await db.upsert_business_chat(
        chat_id=peer.id,
        connection_id=conn_id,
        username=peer.username,
        full_name=peer.full_name or peer.title or str(peer.id),
        last_message=text_preview,
        last_direction="incoming" if is_incoming else "outgoing",
    )

    if not is_incoming:
        return

    # Adminga yangi xabar haqida bildirishnoma va 1-bosishda javob tugmasi
    notify_target = owner_id or (config.admin_ids[0] if config.admin_ids else None)
    if notify_target and notify_target != peer.id:
        uname_str = f" (@{peer.username})" if peer.username else ""
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✍️ Mening o'rnimga javob yozish",
                        callback_data=f"biz_reply:{peer.id}",
                    )
                ]
            ]
        )
        try:
            await bot.send_message(
                notify_target,
                f"💬 <b>Shaxsiy akkountga yangi xabar!</b>\n"
                f"👤 Kimdan: <b>{escape(peer.full_name or str(peer.id))}</b>{escape(uname_str)}\n"
                f"🆔 ID: <code>{peer.id}</code>\n\n"
                f"📝 <i>{escape(text_preview[:500])}</i>",
                parse_mode="HTML",
                reply_markup=kb,
            )
        except Exception as exc:
            logger.warning("Adminga business bildirishnoma ketmadi: %s", exc)

    # Avto-javob tekshiruvi
    auto_enabled = await db.get_setting("auto_reply_enabled", "1") == "1"
    if not auto_enabled:
        return

    if not await db.can_auto_reply(peer.id, config.auto_reply_cooldown_minutes):
        return

    reply_text: str | None = None
    ai_mode = await db.get_setting("business_ai_reply", "0") == "1"
    if ai_mode and (message.text or message.caption):
        reply_text = await _generate_business_ai_reply(
            peer.full_name or "Do'stim",
            message.text or message.caption or "",
            db,
            config,
        )

    if not reply_text:
        reply_text = await db.get_setting(
            "auto_reply_text",
            "Assalomu alaykum! Xabaringiz uchun rahmat, tez orada javob beraman.",
        )

    try:
        await bot.send_message(
            chat_id=peer.id,
            text=reply_text,
            business_connection_id=conn_id,
        )
        await db.record_auto_reply(peer.id)
    except Exception as exc:
        logger.warning("Business avto-javob yuborilmadi (chat_id=%s): %s", peer.id, exc)
