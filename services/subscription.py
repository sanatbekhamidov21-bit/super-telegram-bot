"""Majburiy obunani tekshirish, sovg'a va kurs materiallarini tarqatish servisi."""

import logging
import re
from typing import Any
from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from config import Config
from database.db import Database

logger = logging.getLogger(__name__)

SUBSCRIBED_STATUSES = {
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.CREATOR,
}

_TME_USERNAME_RE = re.compile(r"^(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]{4,})(?:/.*)?$")


def normalize_chat_id(raw: str | int) -> int | str:
    """Kanal ID, @username yoki https://t.me/username ni Telegram API formatiga keltiradi."""
    if isinstance(raw, int):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    m = _TME_USERNAME_RE.match(s)
    if m and not m.group(1).startswith("+"):
        return f"@{m.group(1)}"
    if s.startswith("@"):
        return s
    if re.fullmatch(r"[A-Za-z0-9_]{4,}", s):
        return f"@{s}"
    return s


def _normalize_chat_id(raw: str | int) -> int | str:
    return normalize_chat_id(raw)


async def check_subscription(bot: Bot, user_id: int, channel_id: int | str) -> bool:
    """Foydalanuvchi bitta kanalga a'zo ekanligini tekshiradi."""
    if not channel_id:
        return True
    try:
        member = await bot.get_chat_member(chat_id=_normalize_chat_id(channel_id), user_id=user_id)
        return member.status in SUBSCRIBED_STATUSES
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        logger.warning("Obuna tekshirishda xatolik (user=%s, channel=%s): %s", user_id, channel_id, exc)
        return False


async def check_all_subscriptions(
    bot: Bot, db: Database, user_id: int
) -> tuple[bool, list[dict[str, Any]]]:
    """Barcha majburiy kanallarni tekshiradi va a'zo bo'lmagan kanallar ro'yxatini qaytaradi."""
    channels = await db.get_required_channels()
    if not channels:
        return True, []

    missing: list[dict[str, Any]] = []
    for ch in channels:
        ok = await check_subscription(bot, user_id, ch["chat_id"])
        if not ok:
            missing.append(ch)
    return len(missing) == 0, missing


async def create_single_use_invite(
    bot: Bot, private_channel_id: int | str, user_id: int
) -> str | None:
    """Yopiq kanalga faqat 1 kishi kira oladigan unikal havola yaratadi."""
    if not private_channel_id:
        return None
    try:
        invite = await bot.create_chat_invite_link(
            chat_id=_normalize_chat_id(private_channel_id),
            member_limit=1,
            name=f"Sovga_{user_id}",
        )
        return invite.invite_link
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        logger.error("Yopiq kanal havolasini yaratishda xatolik: %s", exc)
        return None


async def send_lesson_item(bot: Bot, user_id: int, lesson: dict[str, Any]) -> None:
    """Bitta dars/qo'llanma materialini foydalanuvchiga yuboradi."""
    title = lesson["title"]
    caption = lesson["caption"] or ""
    full_caption = f"🎓 <b>{title}</b>\n\n{caption}".strip()
    ctype = lesson["content_type"]
    file_id = lesson["file_id"]

    try:
        if ctype == "video" and file_id:
            await bot.send_video(user_id, video=file_id, caption=full_caption, parse_mode="HTML")
        elif ctype == "document" and file_id:
            await bot.send_document(
                user_id, document=file_id, caption=full_caption, parse_mode="HTML"
            )
        elif ctype == "photo" and file_id:
            await bot.send_photo(user_id, photo=file_id, caption=full_caption, parse_mode="HTML")
        elif ctype == "audio" and file_id:
            await bot.send_audio(user_id, audio=file_id, caption=full_caption, parse_mode="HTML")
        elif ctype == "voice" and file_id:
            await bot.send_voice(user_id, voice=file_id, caption=full_caption, parse_mode="HTML")
        else:
            await bot.send_message(user_id, full_caption, parse_mode="HTML")
    except Exception as exc:
        logger.error("Material yuborishda xatolik (lesson_id=%s): %s", lesson["id"], exc)


async def deliver_rewards(bot: Bot, db: Database, config: Config, user_id: int) -> bool:
    """
    Referal shartini bajargan foydalanuvchiga sovg'a kanal havolasi
    va bazadagi sovg'a darslarini yuboradi.
    """
    user = await db.get_user(user_id)
    if not user:
        return False

    fixed_gift_link = (await db.get_setting("gift_channel_link", "")).strip()
    gift_channel_id = (await db.get_setting("gift_channel_id", "")).strip() or config.private_channel_id

    invite_link = fixed_gift_link or user.get("private_invite_link")
    if not invite_link and gift_channel_id:
        invite_link = await create_single_use_invite(bot, gift_channel_id, user_id)
        if invite_link:
            await db.save_reward_link(user_id, invite_link)

    lessons = await db.get_lessons(category="reward")
    if not invite_link and not lessons:
        await bot.send_message(
            user_id,
            "🎉 Tabriklaymiz! Siz barcha shartlarni bajardingiz, ammo sovg'a kanali yoki darslar "
            "hali admin tomonidan sozlanmagan. Tez orada admin bilan bog'laning.",
        )
        return False

    await db.mark_reward_claimed(user_id)

    text_lines = ["🎉 <b>Tabriklaymiz! Siz sovg'aga ega bo'ldingiz!</b>\n"]
    if invite_link:
        text_lines.append(
            f"🔐 <b>Sovg'a (yopiq) kanalga kirish havolangiz:</b>\n{invite_link}"
        )
        if not fixed_gift_link:
            text_lines.append(
                "<i>Eslatma: bu havola faqat 1 martalik, boshqalarga bermang.</i>"
            )
    if lessons:
        text_lines.append("\n📚 Quyida siz uchun tayyorlangan sovg'a darslari yuborilmoqda:")

    await bot.send_message(user_id, "\n".join(text_lines), parse_mode="HTML")

    for lesson in lessons:
        await send_lesson_item(bot, user_id, lesson)

    return True
