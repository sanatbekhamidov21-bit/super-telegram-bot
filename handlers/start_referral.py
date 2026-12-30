"""Foydalanuvchi paneli: /start, majburiy obuna, talaffuz kursi, vada qilingan qo'llanma va konkurs."""

from html import escape
import logging
from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import Config
from database.db import Database
from handlers.common import (
    build_welcome_intro,
    ensure_subscribed_or_prompt,
    get_user_menu,
    process_valid_subscription,
)
from services.subscription import check_all_subscriptions, deliver_rewards, send_lesson_item

logger = logging.getLogger(__name__)
router = Router()


def _parse_referrer_id(start_args: str | None) -> int | None:
    if not start_args:
        return None
    cleaned = start_args.strip()
    if cleaned.startswith("ref_"):
        cleaned = cleaned[4:]
    return int(cleaned) if cleaned.isdigit() else None


@router.message(CommandStart())
async def cmd_start(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    await state.clear()
    user = message.from_user
    parts = (message.text or "").split(maxsplit=1)
    ref_id = _parse_referrer_id(parts[1] if len(parts) > 1 else None)

    await db.register_user(
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        referrer_id=ref_id,
    )

    if not await ensure_subscribed_or_prompt(bot, db, config, message, is_start=True):
        return

    is_admin = user.id in config.admin_ids
    await message.answer(
        f"{build_welcome_intro(user.full_name)}\n\n"
        f"✅ Obunangiz tasdiqlangan! Quyidagi tugmalardan foydalanishingiz mumkin:",
        parse_mode="HTML",
        reply_markup=get_user_menu(is_admin=is_admin),
    )


@router.callback_query(F.data == "check_sub")
async def cb_check_sub(callback: CallbackQuery, bot: Bot, db: Database, config: Config) -> None:
    user = callback.from_user
    all_ok, missing = await check_all_subscriptions(bot, db, user.id)
    if not all_ok:
        await callback.answer(
            f"❌ Siz hali kanalga obuna bo'lmagansiz! ({len(missing)} ta kanal qoldi)",
            show_alert=True,
        )
        return

    await process_valid_subscription(bot, db, config, user.id)
    await callback.answer("✅ Obuna tasdiqlandi!", show_alert=False)

    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(
            f"🎉 Ajoyib, <b>{escape(user.full_name)}</b>! Kanalga obunangiz tasdiqlandi.\n"
            "Endi pastdagi barcha tugmalardan bemalol foydalanishingiz mumkin 👇",
            parse_mode="HTML",
            reply_markup=get_user_menu(is_admin=user.id in config.admin_ids),
        )


async def _send_video_lesson_item(bot: Bot, user_id: int, lesson: dict) -> None:
    title = escape(lesson["title"])
    desc = escape(lesson.get("description") or "")
    caption = f"🎬 <b>{title}</b>\n\n{desc}".strip() if desc else f"🎬 <b>{title}</b>"
    ctype = lesson.get("content_type", "video")
    fid = lesson.get("file_id", "")

    if ctype == "video" and fid:
        await bot.send_video(user_id, video=fid, caption=caption, parse_mode="HTML")
    elif ctype == "document" and fid:
        await bot.send_document(user_id, document=fid, caption=caption, parse_mode="HTML")
    else:
        await bot.send_message(user_id, f"{caption}\n\n{escape(fid)}", parse_mode="HTML")


async def _build_user_video_groups_kb(db: Database) -> tuple[str, InlineKeyboardMarkup | None]:
    groups = await db.get_video_groups_with_counts()
    non_empty = [g for g in groups if int(g["video_count"]) > 0]
    if not non_empty:
        return (
            "🎬 <b>Videodarslar</b>\n\n"
            "Tez orada bu bo'limga turli guruhlarga ajratilgan videodarslar yuklanadi!",
            None,
        )
    buttons = [
        [
            InlineKeyboardButton(
                text=f"📁 {g['name']} ({g['video_count']} ta video)",
                callback_data=f"vgrp:{g['id']}",
                style="primary",
            )
        ]
        for g in non_empty
    ]
    return (
        "🎬 <b>Videodarslar bo'limi</b>\n\n"
        "Kerakli guruh (bo'lim)ni tanlang 👇",
        InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.message(F.text == "🎬 Videodarslar")
async def btn_video_lessons(
    message: Message, bot: Bot, db: Database, config: Config
) -> None:
    if not await ensure_subscribed_or_prompt(bot, db, config, message):
        return

    await db.track_user_interest(message.from_user.id, "video")
    text, kb = await _build_user_video_groups_kb(db)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "vgrp_back")
async def cb_video_groups_back(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    if callback.from_user.id not in config.admin_ids:
        all_ok, _ = await check_all_subscriptions(bot, db, callback.from_user.id)
        if not all_ok:
            await callback.answer("❌ Siz hali kanalga obuna bo'lmagansiz!", show_alert=True)
            return
    text, kb = await _build_user_video_groups_kb(db)
    await callback.answer()
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("vgrp:"))
async def cb_open_video_group(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    if callback.from_user.id not in config.admin_ids:
        all_ok, _ = await check_all_subscriptions(bot, db, callback.from_user.id)
        if not all_ok:
            await callback.answer("❌ Siz hali kanalga obuna bo'lmagansiz!", show_alert=True)
            return

    group_id = int(callback.data.split(":")[1])
    group = await db.get_video_group(group_id)
    lessons = await db.get_video_lessons(group_id=group_id)
    if not group or not lessons:
        await callback.answer("Bu guruhda hozircha videolar yo'q.", show_alert=True)
        return

    lines = [f"📁 <b>{escape(group['name'])}</b> — Videodarslar ({len(lessons)} ta):\n"]
    buttons: list[list[InlineKeyboardButton]] = []
    for idx, lsn in enumerate(lessons, start=1):
        lines.append(f"{idx}. <b>{escape(lsn['title'])}</b>")
        buttons.append(
            [
                InlineKeyboardButton(
                    text=f"▶️ {idx}. {lsn['title'][:34]}",
                    callback_data=f"vplay:{lsn['id']}",
                    style="primary",
                )
            ]
        )
    buttons.append(
        [
            InlineKeyboardButton(
                text="📥 Barcha videolarni olish",
                callback_data=f"vplay_all:{group_id}",
                style="success",
            )
        ]
    )
    buttons.append([InlineKeyboardButton(text="⬅️ Guruhlarga qaytish", callback_data="vgrp_back")])

    await callback.answer()
    await callback.message.edit_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.callback_query(F.data.startswith("vplay:"))
async def cb_play_single_video(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    if callback.from_user.id not in config.admin_ids:
        all_ok, _ = await check_all_subscriptions(bot, db, callback.from_user.id)
        if not all_ok:
            await callback.answer("❌ Siz hali kanalga obuna bo'lmagansiz!", show_alert=True)
            return

    lesson_id = int(callback.data.split(":")[1])
    lesson = await db.get_video_lesson(lesson_id)
    if not lesson:
        await callback.answer("Videodars topilmadi.", show_alert=True)
        return

    await callback.answer("🎬 Video yuborilmoqda...")
    await _send_video_lesson_item(bot, callback.from_user.id, lesson)


@router.callback_query(F.data.startswith("vplay_all:"))
async def cb_play_all_group_videos(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    if callback.from_user.id not in config.admin_ids:
        all_ok, _ = await check_all_subscriptions(bot, db, callback.from_user.id)
        if not all_ok:
            await callback.answer("❌ Siz hali kanalga obuna bo'lmagansiz!", show_alert=True)
            return

    group_id = int(callback.data.split(":")[1])
    lessons = await db.get_video_lessons(group_id=group_id)
    if not lessons:
        await callback.answer("Videodarslar topilmadi.", show_alert=True)
        return

    await callback.answer(f"📥 {len(lessons)} ta video yuborilmoqda...")
    for lsn in lessons:
        await _send_video_lesson_item(bot, callback.from_user.id, lsn)


@router.message(F.text == "📘 Vada qilingan qo'llanmani olish")
async def btn_promised_guide(
    message: Message, bot: Bot, db: Database, config: Config
) -> None:
    """Majburiy kanalga obunani tekshiradi va vada qilingan qo'llanma fayli / kanal linkini beradi."""
    if not await ensure_subscribed_or_prompt(bot, db, config, message):
        return

    await db.track_user_interest(message.from_user.id, "guide")
    guides = await db.get_lessons(category="guide")
    guide_link = (await db.get_setting("guide_channel_link", "")).strip()

    if not guides and not guide_link:
        await message.answer(
            "📘 <b>Vada qilingan qo'llanma</b>\n\n"
            "Hozircha qo'llanma fayli yoki kanal linki yuklanmagan. Admin yuklagach shu yerdan darhol olasiz!",
            parse_mode="HTML",
        )
        return

    if guide_link:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="📘 Qo'llanma kanaliga o'tish",
                        url=guide_link,
                        style="primary",
                    )
                ]
            ]
        )
        await message.answer(
            f"📘 <b>Vada qilingan qo'llanma havolasi:</b>\n{guide_link}",
            parse_mode="HTML",
            reply_markup=kb,
        )

    if guides:
        await message.answer("📘 <b>Mana siz uchun vada qilingan qo'llanma fayl(lar)i:</b>", parse_mode="HTML")
        for guide in guides:
            await send_lesson_item(bot, message.from_user.id, guide)


@router.message(F.text == "🎁 Konkurs va Sovg'a")
async def btn_referral_link(
    message: Message, bot: Bot, db: Database, config: Config
) -> None:
    if not await ensure_subscribed_or_prompt(bot, db, config, message):
        return

    await db.track_user_interest(message.from_user.id, "contest")
    me = await bot.get_me()
    goal = int(await db.get_setting("referral_goal", str(config.referral_goal)))
    user_data = await db.get_user(message.from_user.id)
    count = int(user_data["referrals_count"]) if user_data else 0
    ref_link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📤 Do'stlarga ulashish",
                    switch_inline_query=f"\n🎁 Bepul ingliz tili darslari va sovg'a kanalga qo'shiling!\n{ref_link}",
                    style="primary",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🎓 Sovg'ani olish (Yopiq kanal)",
                    callback_data="claim_gift_btn",
                    style="success",
                )
            ],
        ]
    )

    await message.answer(
        f"🎁 <b>Konkurs va Sovg'a bo'limi</b>\n\n"
        f"🔗 <b>Sizning shaxsiy referal havolangiz:</b>\n"
        f"<code>{ref_link}</code>\n\n"
        f"📌 <b>Shart:</b> Kamida <b>{goal} ta do'stingizni</b> taklif qiling. "
        f"Do'stingiz majburiy kanallarga obuna bo'lishi bilan hisobingizga +1 ball qo'shiladi.\n\n"
        f"📊 <b>Hozirgi natijangiz:</b> {count} / {goal}",
        parse_mode="HTML",
        reply_markup=kb,
    )


@router.callback_query(F.data == "claim_gift_btn")
async def cb_claim_gift(callback: CallbackQuery, bot: Bot, db: Database, config: Config) -> None:
    user_id = callback.from_user.id
    all_ok, _ = await check_all_subscriptions(bot, db, user_id)
    if not all_ok and user_id not in config.admin_ids:
        await callback.answer("❌ Siz obuna bo'lmagansiz! Avval majburiy kanallarga qo'shiling.", show_alert=True)
        return

    goal = int(await db.get_setting("referral_goal", str(config.referral_goal)))
    user_data = await db.get_user(user_id)
    count = int(user_data["referrals_count"]) if user_data else 0

    if count < goal and user_id not in config.admin_ids:
        await callback.answer(
            f"🔒 Hali {goal - count} ta do'st taklif qilishingiz kerak! (Hozir: {count}/{goal})",
            show_alert=True,
        )
        return

    await callback.answer("🎁 Sovg'a yuborilmoqda...")
    await deliver_rewards(bot, db, config, user_id)


@router.message(F.text == "📊 Natijam va Qoidalar")
async def btn_my_stats(
    message: Message, bot: Bot, db: Database, config: Config
) -> None:
    if not await ensure_subscribed_or_prompt(bot, db, config, message):
        return

    goal = int(await db.get_setting("referral_goal", str(config.referral_goal)))
    user_data = await db.get_user(message.from_user.id)
    count = int(user_data["referrals_count"]) if user_data else 0
    remaining = max(0, goal - count)
    test_level = user_data.get("last_test_level") or "Hali topshirilmagan"
    test_score = user_data.get("last_test_score") or "-"

    top_users = await db.get_top_referrers(limit=5)
    top_lines = []
    for idx, item in enumerate(top_users, start=1):
        name = escape(item["full_name"] or item["username"] or str(item["user_id"]))
        top_lines.append(f"{idx}. {name} — <b>{item['referrals_count']}</b> ta")

    top_text = "\n".join(top_lines) if top_lines else "Hozircha reyting bo'sh."

    status_text = (
        "✅ Sovg'a olish huquqi ochilgan!"
        if count >= goal
        else f"⏳ Sovg'agacha yana <b>{remaining}</b> ta do'st qoldi."
    )

    await message.answer(
        f"📊 <b>Sizning shaxsiy natijangiz:</b>\n"
        f"• Oxirgi grammatika testi: <b>{escape(test_level)}</b> ({escape(test_score)})\n"
        f"• Taklif qilgan do'stlaringiz: <b>{count} / {goal}</b>\n"
        f"• Konkurs holati: {status_text}\n\n"
        f"🏆 <b>Top-5 ishtirokchilar:</b>\n{top_text}\n\n"
        f"📜 <b>Qoida:</b> «🎁 Konkurs va Sovg'a» bo'limidan shaxsiy havolangizni olib do'stlarga yuboring. "
        f"{goal} ta do'st qo'shilgach sovg'a kanal ochiladi!",
        parse_mode="HTML",
    )
