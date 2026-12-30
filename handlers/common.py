"""Umumiy klaviatura, chiroyli kirish matni va majburiy obuna tekshirish yordamchilari."""

from html import escape
import logging
from typing import Any
from aiogram import Bot
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from config import Config
from database.db import Database
from services.subscription import check_all_subscriptions, deliver_rewards

logger = logging.getLogger(__name__)


def get_user_menu(is_admin: bool = False) -> ReplyKeyboardMarkup:
    """Foydalanuvchilarga ko'rinadigan rangli asosiy menyu (Admin tugmasi faqat adminlarga chiqadi)."""
    rows = [
        [
            KeyboardButton(text="📝 Ingliz tili darajani tekshirish", style="primary"),
            KeyboardButton(text="📚 Grammatika bo'yicha test", style="primary"),
        ],
        [
            KeyboardButton(text="🎬 Videodarslar", style="success"),
            KeyboardButton(text="📘 Vada qilingan qo'llanmani olish", style="success"),
        ],
        [
            KeyboardButton(text="🎁 Konkurs va Sovg'a", style="danger"),
            KeyboardButton(text="📊 Natijam va Qoidalar"),
        ],
    ]
    if is_admin:
        rows.append([KeyboardButton(text="🛠 Admin Panel")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def get_subscribe_keyboard(missing_channels: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton(
                text=f"📢 {ch['title']}ga obuna bo'lish",
                url=ch["invite_url"],
                style="primary",
            )
        ]
        for ch in missing_channels
    ]
    buttons.append(
        [
            InlineKeyboardButton(
                text="✅ Obunani tekshirish",
                callback_data="check_sub",
                style="success",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def build_welcome_intro(full_name: str) -> str:
    """Yangi yoki /start bosgan foydalanuvchi uchun chiroyli kirish matni."""
    return (
        f"Assalomu alaykum, <b>{escape(full_name)}</b>! 🌟\n"
        f"<b>San'atbek Teacher</b> botiga xush kelibsiz!\n\n"
        f"✨ <b>Botning imkoniyatlari:</b>\n"
        f"• 📝 <b>Darajani tekshirish</b> — ingliz tili darajangizni aniqlovchi materiallar\n"
        f"• 📚 <b>Grammatika testi</b> — A1 dan C1 gacha har darajadan 90+ bazadan har safar yangi 30 talik testlar\n"
        f"• 🎬 <b>Videodarslar</b> — mavzular va guruhlarga ajratilgan bepul videodarslar\n"
        f"• 📘 <b>Vada qilingan qo'llanma</b> — maxsus qo'llanma va foydali fayllar\n"
        f"• 🎁 <b>Konkurs va Sovg'a</b> — do'st taklif qilib yopiq C1 kanalga kirish imkoniyati"
    )


async def process_valid_subscription(
    bot: Bot, db: Database, config: Config, user_id: int
) -> None:
    """Obuna tasdiqlanganda referalni hisoblash va g'olibga sovg'ani ochish."""
    referrer_id = await db.set_subscription_status(user_id, True)
    if not referrer_id:
        return

    goal = int(await db.get_setting("referral_goal", str(config.referral_goal)))
    referrer = await db.get_user(referrer_id)
    if not referrer:
        return

    count = int(referrer["referrals_count"])
    try:
        await bot.send_message(
            referrer_id,
            f"🎉 <b>Yangi referal qo'shildi!</b>\n"
            f"Sizning joriy natijangiz: <b>{count} / {goal}</b>",
            parse_mode="HTML",
        )
    except Exception as exc:
        logger.warning("Referrerga (%s) xabar yuborilmadi: %s", referrer_id, exc)

    if count >= goal and int(referrer["reward_claimed"]) == 0:
        await deliver_rewards(bot, db, config, referrer_id)


async def ensure_subscribed_or_prompt(
    bot: Bot, db: Database, config: Config, message: Message, is_start: bool = False
) -> bool:
    """
    Foydalanuvchi majburiy kanallarga obuna bo'lganligini tekshiradi.
    Obuna bo'lmasa: /start da chiroyli kirish + obuna talabi,
    boshqa tugmalarda esa 'Siz hali kanalga obuna bo'lmagansiz' xabari va kanal linkini chiqaradi.
    """
    user = message.from_user
    if user.id in config.admin_ids:
        return True

    all_ok, missing = await check_all_subscriptions(bot, db, user.id)
    if all_ok:
        await process_valid_subscription(bot, db, config, user.id)
        return True

    await db.set_subscription_status(user.id, False)
    ch_links = "\n".join(
        f"👉 <b>{escape(ch['title'])}:</b> {escape(ch['invite_url'])}" for ch in missing
    )

    if is_start:
        await message.answer(
            f"{build_welcome_intro(user.full_name)}\n\n"
            f"🔒 <b>Botdan to'liq foydalanish va barcha tugmalarni ochish uchun quyidagi kanal(lar)ga obuna bo'ling:</b>\n"
            f"{ch_links}\n\n"
            f"Obuna bo'lgach, <b>«✅ Obunani tekshirish»</b> tugmasini bosing 👇",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        await message.answer(
            "📢 <b>Kanalga o'tish va obunani tekshirish:</b>",
            parse_mode="HTML",
            reply_markup=get_subscribe_keyboard(missing),
        )
    else:
        await message.answer(
            "❌ <b>Siz hali kanalga obuna bo'lmagansiz!</b>\n\n"
            "Botdagi tugmalardan foydalanish uchun avval quyidagi majburiy kanal(lar)ga obuna bo'ling:\n"
            f"{ch_links}\n\n"
            "Obuna bo'lgandan so'ng <b>«✅ Obunani tekshirish»</b> tugmasini bosing 👇",
            parse_mode="HTML",
            reply_markup=get_subscribe_keyboard(missing),
        )
    return False
