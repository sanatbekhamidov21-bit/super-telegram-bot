"""Admin panel: qo'llanma, daraja testi fayllari, grammatika testi, talaffuz kursi, kanallar va konkurs."""

import asyncio
from html import escape
import logging
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from config import Config
from database.db import Database
from handlers.common import get_user_menu
from services.subscription import create_single_use_invite, normalize_chat_id

logger = logging.getLogger(__name__)
router = Router()


class IsAdmin(BaseFilter):
    async def __call__(self, event: Message | CallbackQuery, config: Config) -> bool:
        return event.from_user is not None and event.from_user.id in config.admin_ids


router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


class AdminStates(StatesGroup):
    # Broadcast
    waiting_broadcast_msg = State()
    # Vada qilingan qo'llanma linki
    waiting_guide_link = State()
    # Majburiy kanallar
    waiting_req_ch_id = State()
    waiting_req_ch_title = State()
    waiting_req_ch_url = State()
    # Sovg'a kanali
    waiting_gift_link = State()
    waiting_gift_channel_id = State()
    # Grammatika test savoli qo'shish
    waiting_test_level = State()
    waiting_test_question = State()
    waiting_test_opt_a = State()
    waiting_test_opt_b = State()
    waiting_test_opt_c = State()
    waiting_test_opt_d = State()
    waiting_test_correct = State()
    # Materiallar yuklash (qo'llanma, daraja testi, sovg'a)
    waiting_lesson_title = State()
    waiting_lesson_content = State()
    # Videodarslik yuklash (guruh -> nom -> video -> izoh)
    waiting_vg_name = State()
    waiting_vl_new_group = State()
    waiting_vl_title = State()
    waiting_vl_video = State()
    waiting_vl_desc = State()
    # Konkurs
    waiting_referral_goal = State()


def get_admin_reply_keyboard() -> ReplyKeyboardMarkup:
    """Faqat adminlarga ko'rinadigan pastki ReplyKeyboard menyusi."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="📘 Vada qilingan qo'llanma"),
                KeyboardButton(text="📝 Darajani aniqlash testini yuklash"),
            ],
            [
                KeyboardButton(text="📚 Grammatika testi boshqaruvi"),
                KeyboardButton(text="🎬 Videodarslik yuklash"),
            ],
            [
                KeyboardButton(text="📢 Majburiy kanallar"),
                KeyboardButton(text="🎁 Sovg'a kanal linki"),
            ],
            [
                KeyboardButton(text="📨 Obunachilarga xabar yuborish"),
                KeyboardButton(text="📊 Statistika va Konkurs"),
            ],
            [KeyboardButton(text="👁 Foydalanuvchi paneliga o'tish")],
        ],
        resize_keyboard=True,
    )


def get_admin_keyboard() -> ReplyKeyboardMarkup:
    return get_admin_reply_keyboard()


def get_cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Bekor qilish", callback_data="adm_cancel")]]
    )


@router.message(Command("admin"))
@router.message(F.text == "🛠 Admin Panel")
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "🛠 <b>Admin Panel yoqildi!</b>\n\n"
        "Pastdagi admin tugmalari orqali botni boshqarishingiz mumkin:",
        parse_mode="HTML",
        reply_markup=get_admin_reply_keyboard(),
    )


@router.message(F.text == "👁 Foydalanuvchi paneliga o'tish")
async def msg_switch_to_user_panel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "👁 <b>Foydalanuvchi paneli (boshqalarga ko'rinadigan menyu):</b>",
        parse_mode="HTML",
        reply_markup=get_user_menu(is_admin=True),
    )


@router.message(F.text == "📘 Vada qilingan qo'llanma")
async def msg_guide_menu(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, kb = await _build_guide_view(db)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(F.text == "📝 Darajani aniqlash testini yuklash")
async def msg_level_test_menu(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, kb = await _build_level_test_view(db)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(F.text == "📚 Grammatika testi boshqaruvi")
async def msg_grammar_tests_menu(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, kb = await _build_tests_view(db)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(F.text == "🎬 Videodarslik yuklash")
async def msg_video_upload_menu(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, kb = await _build_video_admin_view(db)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(F.text == "📢 Majburiy kanallar")
async def msg_channels_menu(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, kb = await _build_channels_view(db)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(F.text == "🎁 Sovg'a kanal linki")
async def msg_gift_menu(
    message: Message, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    text, kb = await _build_gift_view(db, config)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(F.text == "📨 Obunachilarga xabar yuborish")
async def msg_broadcast(message: Message, state: FSMContext, db: Database) -> None:
    users = await db.get_all_user_ids()
    await state.set_state(AdminStates.waiting_broadcast_msg)
    await message.answer(
        f"📨 <b>Bot foydalanuvchilariga ommaviy xabar yuborish</b>\n"
        f"Hozir bazada <b>{len(users)}</b> ta foydalanuvchi bor.\n\n"
        "Yubormoqchi bo'lgan xabaringizni (matn/rasm/video) shu yerga tashlang:",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(F.text == "📊 Statistika va Konkurs")
async def msg_stats_menu(
    message: Message, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    text, kb = await _build_stats_view(db, config)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "adm_cancel")
async def cb_admin_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("Admin menyuga qaytildi.")
    if callback.message:
        await callback.message.answer(
            "🛠 <b>Admin Panel</b> — pastdagi tugmalardan foydalaning.",
            parse_mode="HTML",
            reply_markup=get_admin_reply_keyboard(),
        )


# === 1. VADA QILINGAN QO'LLANMA (FAYL YUKLASH YOKI KANAL LINKI) ===
async def _build_guide_view(db: Database) -> tuple[str, InlineKeyboardMarkup]:
    guides = await db.get_lessons(category="guide")
    guide_link = (await db.get_setting("guide_channel_link", "")).strip()

    lines = ["📘 <b>Vada qilingan qo'llanma boshqaruvi</b>\n"]
    lines.append(
        f"🔗 <b>Qo'llanma kanal linki:</b> {escape(guide_link) if guide_link else '<i>Kiritilmagan</i>'}\n"
    )
    lines.append("📂 <b>Yuklangan qo'llanma fayllari:</b>")

    buttons: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="➕ Qo'llanma fayli yuklash (PDF/video/matn)", callback_data="res_add:guide")],
        [InlineKeyboardButton(text="🔗 Qo'llanma kanal linkini qo'shish", callback_data="guide_set_link")],
    ]
    if guide_link:
        buttons.append(
            [InlineKeyboardButton(text="🗑 Kanal linkini o'chirish", callback_data="guide_del_link")]
        )

    if guides:
        for g in guides:
            lines.append(f"• #{g['id']} — <b>{escape(g['title'])}</b> ({g['content_type']})")
            buttons.append(
                [InlineKeyboardButton(text=f"🗑 O'chirish #{g['id']}", callback_data=f"lesson_del:{g['id']}:guide")]
            )
    else:
        lines.append("<i>Hozircha fayl yuklanmagan.</i>")

    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_cancel")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


@router.callback_query(F.data == "guide_set_link")
async def cb_guide_set_link(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_guide_link)
    await callback.answer()
    await callback.message.answer(
        "🔗 Foydalanuvchi «Vada qilingan qo'llanmani olish» tugmasini bosganda beriladigan "
        "kanal yoki fayl havolasini yuboring (masalan: <code>https://t.me/...</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_guide_link)
async def handle_guide_link(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip().startswith(("http://", "https://", "tg://")):
        await message.answer("❌ Havola `https://t.me/...` ko'rinishida bo'lishi kerak.")
        return
    await db.set_setting("guide_channel_link", message.text.strip())
    await state.clear()
    await message.answer("✅ Qo'llanma kanal linki saqlandi!", reply_markup=get_admin_reply_keyboard())


@router.callback_query(F.data == "guide_del_link")
async def cb_guide_del_link(callback: CallbackQuery, db: Database) -> None:
    await db.set_setting("guide_channel_link", "")
    text, kb = await _build_guide_view(db)
    await callback.answer("Kanal linki o'chirildi!", show_alert=True)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


# === 2. DARAJANI ANIQLASH TESTINI YUKLASH (PDF / AUDIO / RASM / VIDEO) ===
async def _build_level_test_view(db: Database) -> tuple[str, InlineKeyboardMarkup]:
    items = await db.get_lessons(category="level_test")
    lines = ["📝 <b>Darajani aniqlash testi materiallari</b>\n"]
    buttons: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="➕ Test fayli yuklash (PDF / Audio / Rasm / Video)",
                callback_data="res_add:level_test",
            )
        ]
    ]
    if items:
        for it in items:
            lines.append(f"• #{it['id']} — <b>{escape(it['title'])}</b> ({it['content_type']})")
            buttons.append(
                [
                    InlineKeyboardButton(
                        text=f"🗑 O'chirish #{it['id']}",
                        callback_data=f"lesson_del:{it['id']}:level_test",
                    )
                ]
            )
    else:
        lines.append("<i>Hozircha daraja aniqlash testi fayllari yuklanmagan.</i>")

    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_cancel")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


# === 3. GRAMMATIKA TESTI BOSHQARUVI ===
async def _build_tests_view(db: Database) -> tuple[str, InlineKeyboardMarkup]:
    counts = await db.get_test_question_counts_by_level()
    questions = await db.get_test_questions()
    lines = [
        f"📚 <b>Grammatika testi savollari (Jami: {len(questions)} ta)</b>",
        f"• A1: <b>{counts['A1']}</b> | A2: <b>{counts['A2']}</b> | B1: <b>{counts['B1']}</b> | "
        f"B2: <b>{counts['B2']}</b> | C1: <b>{counts['C1']}</b>\n",
    ]
    buttons: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="➕ Yangi grammatika savoli qo'shish", callback_data="test_add")]
    ]
    for q in questions[-12:]:
        short_q = escape(q["question"][:40])
        lines.append(f"• #{q['id']} [{q['level']}] {short_q}... (Javob: {q['correct_option']})")
        buttons.append(
            [InlineKeyboardButton(text=f"🗑 O'chirish #{q['id']}", callback_data=f"test_del:{q['id']}")]
        )
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_cancel")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


@router.callback_query(F.data.startswith("test_del:"))
async def cb_test_del(callback: CallbackQuery, db: Database) -> None:
    qid = int(callback.data.split(":")[1])
    await db.delete_test_question(qid)
    text, kb = await _build_tests_view(db)
    await callback.answer("Savol o'chirildi!", show_alert=True)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "test_add")
async def cb_test_add(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_test_level)
    await callback.answer()
    await callback.message.answer(
        "1️⃣ Savol darajasini yozing (<code>A1</code>, <code>A2</code>, <code>B1</code>, <code>B2</code> yoki <code>C1</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_test_level)
async def handle_test_level(message: Message, state: FSMContext) -> None:
    lvl = (message.text or "").strip().upper()
    if lvl not in {"A1", "A2", "B1", "B2", "C1"}:
        await message.answer("❌ Faqat A1, A2, B1, B2 yoki C1 dan birini yozing.")
        return
    await state.update_data(t_level=lvl)
    await state.set_state(AdminStates.waiting_test_question)
    await message.answer("2️⃣ Savol matnini yuboring:", reply_markup=get_cancel_kb())


@router.message(AdminStates.waiting_test_question)
async def handle_test_question(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    await state.update_data(t_question=message.text.strip())
    await state.set_state(AdminStates.waiting_test_opt_a)
    await message.answer("3️⃣ <b>A</b> variantini yozing:", parse_mode="HTML", reply_markup=get_cancel_kb())


@router.message(AdminStates.waiting_test_opt_a)
async def handle_test_opt_a(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    await state.update_data(t_a=message.text.strip())
    await state.set_state(AdminStates.waiting_test_opt_b)
    await message.answer("4️⃣ <b>B</b> variantini yozing:", parse_mode="HTML", reply_markup=get_cancel_kb())


@router.message(AdminStates.waiting_test_opt_b)
async def handle_test_opt_b(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    await state.update_data(t_b=message.text.strip())
    await state.set_state(AdminStates.waiting_test_opt_c)
    await message.answer("5️⃣ <b>C</b> variantini yozing:", parse_mode="HTML", reply_markup=get_cancel_kb())


@router.message(AdminStates.waiting_test_opt_c)
async def handle_test_opt_c(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    await state.update_data(t_c=message.text.strip())
    await state.set_state(AdminStates.waiting_test_opt_d)
    await message.answer("6️⃣ <b>D</b> variantini yozing:", parse_mode="HTML", reply_markup=get_cancel_kb())


@router.message(AdminStates.waiting_test_opt_d)
async def handle_test_opt_d(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    await state.update_data(t_d=message.text.strip())
    await state.set_state(AdminStates.waiting_test_correct)
    await message.answer(
        "7️⃣ To'g'ri javob harfini kiriting (<code>A</code>, <code>B</code>, <code>C</code> yoki <code>D</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_test_correct)
async def handle_test_correct(message: Message, state: FSMContext, db: Database) -> None:
    ans = (message.text or "").strip().upper()
    if ans not in {"A", "B", "C", "D"}:
        await message.answer("❌ Faqat A, B, C yoki D harflaridan birini yuboring.")
        return

    data = await state.get_data()
    qid = await db.add_test_question(
        level=data["t_level"],
        question=data["t_question"],
        option_a=data["t_a"],
        option_b=data["t_b"],
        option_c=data["t_c"],
        option_d=data["t_d"],
        correct_option=ans,
    )
    await state.clear()
    await message.answer(
        f"✅ Yangi grammatika savoli (#{qid}) [{data['t_level']}] saqlandi!",
        reply_markup=get_admin_reply_keyboard(),
    )


# === 4. VIDEODARSLIK YUKLASH (GURUH, NOM, VIDEO, IZOH) VA UMUMIY FAYL YUKLASH ===
CATEGORY_LABELS = {
    "guide": "📘 Vada qilingan qo'llanma",
    "level_test": "📝 Daraja aniqlash testi",
    "reward": "🎁 Konkurs sovg'a darsi",
}


async def _build_video_admin_view(db: Database) -> tuple[str, InlineKeyboardMarkup]:
    groups = await db.get_video_groups_with_counts()
    lessons = await db.get_video_lessons()

    lines = ["🎬 <b>Videodarslik yuklash va guruhlar boshqaruvi</b>\n"]
    if groups:
        lines.append("📁 <b>Guruhlar bo'yicha saralangan darslar:</b>")
        for g in groups:
            lines.append(f"\n📂 <b>{escape(g['name'])}</b> ({g['video_count']} ta video)")
            grp_lessons = [l for l in lessons if l["group_id"] == g["id"]]
            for idx, lsn in enumerate(grp_lessons, start=1):
                desc_preview = f" — <i>{escape((lsn.get('description') or '')[:35])}</i>" if lsn.get("description") else ""
                lines.append(f"   {idx}. {escape(lsn['title'])}{desc_preview}")
    else:
        lines.append("<i>Hozircha guruh va videodarslar yaratilmagan.</i>")

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ Guruh qo'shish", callback_data="vg_add"),
                InlineKeyboardButton(text="➕ Videodars yuklash", callback_data="vl_add"),
            ],
            [InlineKeyboardButton(text="🗑 Guruh yoki videoni o'chirish", callback_data="vg_manage")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_cancel")],
        ]
    )
    return "\n".join(lines), kb


@router.callback_query(F.data == "vg_back")
async def cb_vg_back(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, kb = await _build_video_admin_view(db)
    await callback.answer()
    await callback.message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "vg_add")
async def cb_vg_add(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_vg_name)
    await callback.answer()
    await callback.message.answer(
        "📁 <b>Yangi videodars guruhi nomini yozing</b>\n"
        "(masalan: <i>Talaffuz darslari</i>, <i>Grammatika</i>, <i>IELTS Speaking</i>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_vg_name)
async def handle_vg_name(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip():
        await message.answer("Iltimos, guruh nomini matn shaklida yuboring.")
        return
    name = message.text.strip()
    await db.add_video_group(name)
    await state.clear()
    text, kb = await _build_video_admin_view(db)
    await message.answer(
        f"✅ «<b>{escape(name)}</b>» guruhi qo'shildi!\n\n{text}",
        parse_mode="HTML",
        reply_markup=kb,
    )


@router.callback_query(F.data == "vl_add")
async def cb_vl_add(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    groups = await db.get_video_groups_with_counts()
    buttons = [
        [
            InlineKeyboardButton(
                text=f"📁 {g['name']} ({g['video_count']} ta)",
                callback_data=f"vl_pick_grp:{g['id']}",
            )
        ]
        for g in groups
    ]
    buttons.append([InlineKeyboardButton(text="➕ Yangi guruh nomi yozish", callback_data="vl_new_grp")])
    buttons.append([InlineKeyboardButton(text="❌ Bekor qilish", callback_data="vg_back")])
    await callback.answer()
    await callback.message.answer(
        "1️⃣ Videodars qaysi <b>guruhga</b> qo'shilsin? Tanlang yoki yangi guruh yarating:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.callback_query(F.data == "vl_new_grp")
async def cb_vl_new_grp(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_vl_new_group)
    await callback.answer()
    await callback.message.answer(
        "📁 Yangi guruh nomini yozing (masalan: <i>Speaking darslari</i>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_vl_new_group)
async def handle_vl_new_group(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip():
        await message.answer("Iltimos, guruh nomini yozing.")
        return
    gid = await db.add_video_group(message.text.strip())
    await state.update_data(vl_group_id=gid, vl_group_name=message.text.strip())
    await state.set_state(AdminStates.waiting_vl_title)
    await message.answer(
        f"✅ Guruh tanlandi: <b>{escape(message.text.strip())}</b>\n\n"
        "2️⃣ Endi <b>videodars nomini</b> yozing (masalan: <i>1-dars. TH tovushi talaffuzi</i>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.callback_query(F.data.startswith("vl_pick_grp:"))
async def cb_vl_pick_grp(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    gid = int(callback.data.split(":")[1])
    grp = await db.get_video_group(gid)
    if not grp:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    await state.update_data(vl_group_id=gid, vl_group_name=grp["name"])
    await state.set_state(AdminStates.waiting_vl_title)
    await callback.answer()
    await callback.message.answer(
        f"✅ Tanlangan guruh: <b>{escape(grp['name'])}</b>\n\n"
        "2️⃣ Endi <b>videodars nomini</b> yozing (masalan: <i>1-dars. Kirish</i>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_vl_title)
async def handle_vl_title(message: Message, state: FSMContext) -> None:
    if not message.text or not message.text.strip():
        await message.answer("Iltimos, videodars nomini matn shaklida yozing.")
        return
    await state.update_data(vl_title=message.text.strip())
    await state.set_state(AdminStates.waiting_vl_video)
    await message.answer(
        "3️⃣ Endi <b>videoni yuklang</b> (video fayl, hujjat yoki video havola):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_vl_video)
async def handle_vl_video(message: Message, state: FSMContext) -> None:
    if message.video:
        ctype, fid = "video", message.video.file_id
    elif message.document:
        ctype, fid = "document", message.document.file_id
    elif message.text and message.text.strip():
        ctype, fid = "text", message.text.strip()
    else:
        await message.answer("❌ Iltimos, video fayl, hujjat yoki havola yuboring.")
        return

    await state.update_data(vl_ctype=ctype, vl_fid=fid)
    await state.set_state(AdminStates.waiting_vl_desc)
    skip_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Izohsiz saqlash", callback_data="vl_skip_desc")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="adm_cancel")],
        ]
    )
    await message.answer(
        "4️⃣ Endi <b>videoga izoh (tavsif) yozing</b> — o'quvchiga video ostida ko'rinadi:",
        parse_mode="HTML",
        reply_markup=skip_kb,
    )


@router.callback_query(AdminStates.waiting_vl_desc, F.data == "vl_skip_desc")
async def cb_vl_skip_desc(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    await db.add_video_lesson(
        group_id=data["vl_group_id"],
        title=data["vl_title"],
        file_id=data["vl_fid"],
        content_type=data["vl_ctype"],
        description="",
    )
    await state.clear()
    await callback.answer("✅ Videodars saqlandi!")
    await callback.message.answer(
        f"✅ «<b>{escape(data['vl_title'])}</b>» ({escape(data['vl_group_name'])}) saqlandi!",
        parse_mode="HTML",
        reply_markup=get_admin_reply_keyboard(),
    )


@router.message(AdminStates.waiting_vl_desc)
async def handle_vl_desc(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        await message.answer("Iltimos, izohni matn shaklida yozing (yoki «⏭ Izohsiz saqlash» bosing).")
        return
    data = await state.get_data()
    await db.add_video_lesson(
        group_id=data["vl_group_id"],
        title=data["vl_title"],
        file_id=data["vl_fid"],
        content_type=data["vl_ctype"],
        description=message.text.strip(),
    )
    await state.clear()
    await message.answer(
        f"✅ «<b>{escape(data['vl_title'])}</b>» ({escape(data['vl_group_name'])}) izohi bilan saqlandi!",
        parse_mode="HTML",
        reply_markup=get_admin_reply_keyboard(),
    )


@router.callback_query(F.data == "vg_manage")
async def cb_vg_manage(callback: CallbackQuery, db: Database) -> None:
    groups = await db.get_video_groups_with_counts()
    lessons = await db.get_video_lessons()
    buttons: list[list[InlineKeyboardButton]] = []
    for g in groups:
        buttons.append(
            [
                InlineKeyboardButton(
                    text=f"🗑 Guruhni o'chirish: {g['name'][:22]} ({g['video_count']})",
                    callback_data=f"vg_del:{g['id']}",
                )
            ]
        )
    for lsn in lessons[-15:]:
        buttons.append(
            [
                InlineKeyboardButton(
                    text=f"🗑 Video #{lsn['id']}: {lsn['title'][:26]}",
                    callback_data=f"vl_del:{lsn['id']}",
                )
            ]
        )
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="vg_back")])
    await callback.answer()
    await callback.message.answer(
        "🗑 <b>O'chirmoqchi bo'lgan guruh yoki videodarsni tanlang:</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.callback_query(F.data.startswith("vg_del:"))
async def cb_vg_del(callback: CallbackQuery, db: Database) -> None:
    gid = int(callback.data.split(":")[1])
    await db.delete_video_group(gid)
    await callback.answer("Guruh va undagi videolar o'chirildi!", show_alert=True)
    text, kb = await _build_video_admin_view(db)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("vl_del:"))
async def cb_vl_del(callback: CallbackQuery, db: Database) -> None:
    lid = int(callback.data.split(":")[1])
    await db.delete_video_lesson(lid)
    await callback.answer("Videodars o'chirildi!", show_alert=True)
    text, kb = await _build_video_admin_view(db)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("lesson_del:"))
async def cb_lesson_del(callback: CallbackQuery, db: Database) -> None:
    parts = callback.data.split(":")
    lesson_id = int(parts[1])
    source = parts[2] if len(parts) > 2 else "guide"
    await db.delete_lesson(lesson_id)
    await callback.answer("Material o'chirildi!", show_alert=True)

    if source == "guide":
        text, kb = await _build_guide_view(db)
    elif source == "level_test":
        text, kb = await _build_level_test_view(db)
    else:
        text, kb = await _build_gift_lessons_view(db)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("res_add:"))
async def cb_res_add(callback: CallbackQuery, state: FSMContext) -> None:
    cat = callback.data.split(":")[1]
    await state.update_data(lesson_category=cat)
    await state.set_state(AdminStates.waiting_lesson_title)
    await callback.answer()
    await callback.message.answer(
        f"📝 <b>{CATEGORY_LABELS.get(cat, 'Material')}</b> nomini kiriting:",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_lesson_title)
async def handle_lesson_title(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer("Iltimos, material nomini matn ko'rinishida yuboring.")
        return
    await state.update_data(lesson_title=message.text.strip())
    await state.set_state(AdminStates.waiting_lesson_content)
    await message.answer(
        "📤 Endi materialni yuboring (<b>PDF hujjat, audio, ovozli xabar, rasm, video</b> yoki matn/havola):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_lesson_content)
async def handle_lesson_content(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    title = data["lesson_title"]
    category = data.get("lesson_category", "reward")

    if message.video:
        ctype, fid, cap = "video", message.video.file_id, message.caption or ""
    elif message.document:
        ctype, fid, cap = "document", message.document.file_id, message.caption or ""
    elif message.photo:
        ctype, fid, cap = "photo", message.photo[-1].file_id, message.caption or ""
    elif message.audio:
        ctype, fid, cap = "audio", message.audio.file_id, message.caption or ""
    elif message.voice:
        ctype, fid, cap = "voice", message.voice.file_id, message.caption or ""
    elif message.text:
        ctype, fid, cap = "text", None, message.text
    else:
        await message.answer("Qo'llab-quvvatlanmaydigan format. PDF, audio, rasm, video yoki matn yuboring.")
        return

    await db.add_lesson(title=title, content_type=ctype, file_id=fid, caption=cap, category=category)
    await state.clear()
    await message.answer(
        f"✅ «{escape(title)}» ({CATEGORY_LABELS.get(category, '')}) saqlandi!",
        parse_mode="HTML",
        reply_markup=get_admin_reply_keyboard(),
    )


# === 5. MAJBURIY KANALLAR ===
async def _build_channels_view(db: Database) -> tuple[str, InlineKeyboardMarkup]:
    channels = await db.get_required_channels()
    lines = ["📢 <b>Majburiy obuna kanallari ro'yxati:</b>\n"]
    buttons: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="➕ Majburiy kanal qo'shish", callback_data="req_ch_add")]
    ]
    if channels:
        for ch in channels:
            lines.append(
                f"• <b>{escape(ch['title'])}</b> (<code>{escape(ch['chat_id'])}</code>)\n  {escape(ch['invite_url'])}"
            )
            buttons.append(
                [
                    InlineKeyboardButton(
                        text=f"🗑 O'chirish: {ch['title'][:20]}",
                        callback_data=f"req_ch_del:{ch['id']}",
                    )
                ]
            )
    else:
        lines.append("<i>Hozircha majburiy kanal yo'q (obuna tekshiruvi o'chiq).</i>")

    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_cancel")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


@router.callback_query(F.data.startswith("req_ch_del:"))
async def cb_req_ch_del(callback: CallbackQuery, db: Database) -> None:
    row_id = int(callback.data.split(":")[1])
    await db.delete_required_channel(row_id)
    text, kb = await _build_channels_view(db)
    await callback.answer("Kanal o'chirildi!", show_alert=True)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "req_ch_add")
async def cb_req_ch_add(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_req_ch_id)
    await callback.answer()
    await callback.message.answer(
        "📢 <b>Yangi majburiy kanal ID sini, @username ini yoki havolasini yuboring</b>\n"
        "(Masalan: <code>-1001234567890</code>, <code>@kanalingiz</code> yoki <code>https://t.me/kanalingiz</code>)\n"
        "💡 <i>Yoki o'sha kanaldan biror postni shu yerga forward qiling!</i>\n\n"
        "⚠️ Eslatma: Botni avval shu kanalga <b>Admin</b> qiling!",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_req_ch_id)
async def handle_req_ch_id(message: Message, state: FSMContext, bot: Bot) -> None:
    forwarded_chat = getattr(message, "forward_from_chat", None)
    if forwarded_chat:
        raw_input: int | str = forwarded_chat.id
    elif message.text:
        raw_input = message.text.strip()
    else:
        await message.answer("Iltimos, kanal ID, @username, havola yuboring yoki kanaldan post forward qiling.")
        return

    if isinstance(raw_input, str) and ("t.me/+" in raw_input or "joinchat/" in raw_input):
        await message.answer(
            "❌ Yopiq (<code>+...</code>) taklif havolasidan kanal ID sini olib bo'lmaydi.\n"
            "Iltimos, o'sha yopiq kanaldan biror postni shu yerga <b>forward qiling</b> yoki "
            "<code>-100...</code> raqamli ID sini yuboring!",
            parse_mode="HTML",
            reply_markup=get_cancel_kb(),
        )
        return

    chat_arg = normalize_chat_id(raw_input)
    try:
        chat = await bot.get_chat(chat_arg)
        title = chat.title or str(chat_arg)
        url = f"https://t.me/{chat.username}" if chat.username else (chat.invite_link or "")
        await state.update_data(req_ch_id=str(chat.id), req_ch_title=title)
        if url:
            await state.update_data(req_ch_url=url)
            await state.set_state(AdminStates.waiting_req_ch_url)
            await message.answer(
                f"✅ Kanal topildi: <b>{escape(title)}</b> (<code>{chat.id}</code>)\n"
                f"Taklif havolasi aniqlandi: <code>{escape(url)}</code>\n\n"
                "Shu havola qolsin desangiz <code>ha</code> deb yozing, yoki boshqa havola yuboring:",
                parse_mode="HTML",
                reply_markup=get_cancel_kb(),
            )
            return
    except Exception as exc:
        await message.answer(
            f"❌ Kanal topilmadi yoki bot hali u kanalga <b>Admin</b> qilinmagan!\n"
            f"Xatolik: <code>{escape(str(exc))}</code>\n\n"
            "Botni kanalga admin qilib, qayta urinib ko'ring:",
            parse_mode="HTML",
            reply_markup=get_cancel_kb(),
        )
        return

    await state.set_state(AdminStates.waiting_req_ch_title)
    await message.answer("✏️ Tugmada ko'rinadigan kanal nomini yozing:", reply_markup=get_cancel_kb())


@router.message(AdminStates.waiting_req_ch_title)
async def handle_req_ch_title(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer("Iltimos, kanal nomini yozing.")
        return
    await state.update_data(req_ch_title=message.text.strip())
    await state.set_state(AdminStates.waiting_req_ch_url)
    await message.answer(
        "🔗 Endi kanal havolasini (URL) yuboring (masalan: <code>https://t.me/...</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_req_ch_url)
async def handle_req_ch_url(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        await message.answer("Iltimos, havola yuboring.")
        return
    data = await state.get_data()
    txt = message.text.strip()
    url = data.get("req_ch_url", "") if txt.lower() == "ha" else txt
    if not url.startswith(("http://", "https://", "tg://")):
        await message.answer("❌ Havola `https://t.me/...` ko'rinishida bo'lishi kerak.")
        return

    await db.add_required_channel(
        chat_id=data["req_ch_id"],
        title=data.get("req_ch_title", "Kanal"),
        invite_url=url,
    )
    await state.clear()
    await message.answer("✅ Majburiy kanal qo'shildi!", reply_markup=get_admin_reply_keyboard())


# === 6. SOVG'A KANAL LINKI VA SOVG'A DARSLARI ===
async def _build_gift_lessons_view(db: Database) -> tuple[str, InlineKeyboardMarkup]:
    lessons = await db.get_lessons(category="reward")
    lines = ["🎁 <b>Konkurs g'oliblariga yuboriladigan sovg'a darslari:</b>\n"]
    buttons: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="➕ Konkurs sovg'a darsi qo'shish", callback_data="res_add:reward")]
    ]
    if lessons:
        for lsn in lessons:
            lines.append(f"• #{lsn['id']} — <b>{escape(lsn['title'])}</b> ({lsn['content_type']})")
            buttons.append(
                [
                    InlineKeyboardButton(
                        text=f"🗑 O'chirish #{lsn['id']}",
                        callback_data=f"lesson_del:{lsn['id']}:reward",
                    )
                ]
            )
    else:
        lines.append("<i>Hozircha sovg'a darsi yuklanmagan.</i>")
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_cancel")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


@router.callback_query(F.data == "gift_lessons_menu")
async def cb_gift_lessons_menu(callback: CallbackQuery, db: Database) -> None:
    text, kb = await _build_gift_lessons_view(db)
    await callback.answer()
    await callback.message.answer(text, parse_mode="HTML", reply_markup=kb)


async def _build_gift_view(db: Database, config: Config) -> tuple[str, InlineKeyboardMarkup]:
    gift_ch_id = (await db.get_setting("gift_channel_id", "")).strip() or str(config.private_channel_id)
    gift_link = (await db.get_setting("gift_channel_link", "")).strip()

    mode_str = (
        f"🔗 Doimiy kiritilgan link:\n<code>{escape(gift_link)}</code>"
        if gift_link
        else f"♻️ Avtomatik 1 martalik link (kanal ID: <code>{escape(gift_ch_id or 'kiritilmagan')}</code>)"
    )

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔗 Sovg'a kanal linkini kiritish", callback_data="gift_set_link")],
            [InlineKeyboardButton(text="🆔 Sovg'a kanal ID sini kiritish", callback_data="gift_set_id")],
            [InlineKeyboardButton(text="🎫 Hozir 1-martalik link yaratib olish", callback_data="gift_gen_once")],
            [InlineKeyboardButton(text="🎓 Konkurs sovg'a darslari", callback_data="gift_lessons_menu")],
            [InlineKeyboardButton(text="♻️ Avto 1-martalik rejimga qaytarish", callback_data="gift_clear_link")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_cancel")],
        ]
    )
    text = f"🎁 <b>Sovg'a kanal linki sozlamalari</b>\n\nHozirgi rejim:\n{mode_str}"
    return text, kb


@router.callback_query(F.data == "gift_set_link")
async def cb_gift_set_link(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_gift_link)
    await callback.answer()
    await callback.message.answer(
        "🔗 G'oliblarga beriladigan sovg'a kanal havolasini (linkini) yuboring\n"
        "(masalan: <code>https://t.me/+...</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_gift_link)
async def handle_gift_link(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip().startswith(("http://", "https://", "tg://")):
        await message.answer("❌ To'g'ri havola yuboring (`https://t.me/...`).")
        return
    await db.set_setting("gift_channel_link", message.text.strip())
    await state.clear()
    await message.answer("✅ Sovg'a kanal linki saqlandi!", reply_markup=get_admin_reply_keyboard())


@router.callback_query(F.data == "gift_set_id")
async def cb_gift_set_id(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_gift_channel_id)
    await callback.answer()
    await callback.message.answer(
        "🆔 Yopiq sovg'a kanalining ID raqamini yuboring (masalan: <code>-1003540358052</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_gift_channel_id)
async def handle_gift_id(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        await message.answer("Iltimos, kanal ID kiriting.")
        return
    await db.set_setting("gift_channel_id", message.text.strip())
    await state.clear()
    await message.answer("✅ Sovg'a kanal ID si yangilandi!", reply_markup=get_admin_reply_keyboard())


@router.callback_query(F.data == "gift_clear_link")
async def cb_gift_clear_link(callback: CallbackQuery, db: Database, config: Config) -> None:
    await db.set_setting("gift_channel_link", "")
    text, kb = await _build_gift_view(db, config)
    await callback.answer("Avtomatik 1-martalik link rejimi yoqildi!", show_alert=True)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "gift_gen_once")
async def cb_gift_gen_once(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    gift_ch_id = (await db.get_setting("gift_channel_id", "")).strip() or config.private_channel_id
    link = await create_single_use_invite(bot, gift_ch_id, callback.from_user.id)
    if not link:
        await callback.answer(
            "❌ Havola yaratib bo'lmadi. Bot yopiq kanalda Admin ekanligini tekshiring!",
            show_alert=True,
        )
        return
    await callback.answer("✅ 1-martalik link yaratildi!")
    await callback.message.answer(
        f"🎫 <b>Mana yangi 1 martalik sovg'a kanal havolasi:</b>\n<code>{link}</code>",
        parse_mode="HTML",
    )


# === 7. OBUNACHILARGA XABAR YUBORISH (BROADCAST) ===
@router.message(AdminStates.waiting_broadcast_msg)
async def handle_broadcast(message: Message, state: FSMContext, bot: Bot, db: Database) -> None:
    await state.clear()
    user_ids = await db.get_all_user_ids()
    status_msg = await message.answer(f"⏳ Xabar {len(user_ids)} ta foydalanuvchiga yuborilmoqda...")

    sent, blocked, failed = 0, 0, 0
    for uid in user_ids:
        try:
            await bot.copy_message(chat_id=uid, from_chat_id=message.chat.id, message_id=message.message_id)
            sent += 1
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after)
            try:
                await bot.copy_message(chat_id=uid, from_chat_id=message.chat.id, message_id=message.message_id)
                sent += 1
            except Exception:
                failed += 1
        except TelegramForbiddenError:
            blocked += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await status_msg.edit_text(
        f"📊 <b>Xabar tarqatish yakunlandi!</b>\n\n"
        f"✅ Yetkazildi: <b>{sent}</b>\n"
        f"🚫 Botni bloklagan: <b>{blocked}</b>\n"
        f"⚠️ Xatolik: <b>{failed}</b>",
        parse_mode="HTML",
    )


# === 8. STATISTIKA VA KONKURS ===
async def _build_stats_view(db: Database, config: Config) -> tuple[str, InlineKeyboardMarkup]:
    stats = await db.get_stats()
    goal = int(await db.get_setting("referral_goal", str(config.referral_goal)))
    top = await db.get_top_referrers(limit=10)

    top_lines = [
        f"{i}. {escape(u['full_name'] or str(u['user_id']))} — <b>{u['referrals_count']}</b> ta"
        for i, u in enumerate(top, start=1)
    ]
    top_text = "\n".join(top_lines) if top_lines else "Hozircha referallar yo'q."

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"🎯 Referal shartini o'zgartirish (hozir: {goal})", callback_data="adm_set_goal")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_cancel")],
        ]
    )
    text = (
        f"📊 <b>Bot statistikasi</b>\n\n"
        f"• Jami foydalanuvchilar: <b>{stats['total_users']}</b>\n"
        f"• Kanalga obuna bo'lganlar: <b>{stats['subscribed_users']}</b>\n"
        f"• Sovg'ani olgan g'oliblar: <b>{stats['winners']}</b>\n"
        f"• Yuklangan materiallar: <b>{stats['lessons']}</b>\n\n"
        f"🏆 <b>Top-10 referalchilar:</b>\n{top_text}"
    )
    return text, kb


@router.callback_query(F.data == "adm_set_goal")
async def cb_set_goal(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_referral_goal)
    await callback.answer()
    await callback.message.answer(
        "🎯 Sovg'a olish uchun nechta referal kerak bo'lsin? (Raqam kiriting, masalan: 5)",
        reply_markup=get_cancel_kb(),
    )


@router.message(AdminStates.waiting_referral_goal)
async def handle_set_goal(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip().isdigit() or int(message.text.strip()) < 1:
        await message.answer("Iltimos, 1 dan katta butun son kiriting.")
        return
    val = message.text.strip()
    await db.set_setting("referral_goal", val)
    await state.clear()
    await message.answer(
        f"✅ Yangi referal sharti saqlandi: <b>{val} ta</b> do'st!",
        parse_mode="HTML",
        reply_markup=get_admin_reply_keyboard(),
    )
