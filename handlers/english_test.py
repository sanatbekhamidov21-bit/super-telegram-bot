"""Darajani aniqlash testi materiallari (PDF/audio/rasm/video) va Grammatika bo'yicha test handleri."""

from html import escape
from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import Config
from database.db import Database
from handlers.common import ensure_subscribed_or_prompt, get_subscribe_keyboard
from services.subscription import check_all_subscriptions, send_lesson_item

router = Router()

QUIZ_SIZE = 30


class GrammarTestStates(StatesGroup):
    in_progress = State()


@router.message(F.text == "📝 Ingliz tili darajani tekshirish")
async def btn_level_test_materials(
    message: Message, bot: Bot, db: Database, config: Config
) -> None:
    """Admin yuklagan daraja aniqlash testi materiallarini (PDF, audio, rasm, video) yuboradi."""
    if not await ensure_subscribed_or_prompt(bot, db, config, message):
        return

    await db.track_user_interest(message.from_user.id, "test")
    items = await db.get_lessons(category="level_test")
    if not items:
        await message.answer(
            "📝 <b>Ingliz tili darajani aniqlash testi</b>\n\n"
            "Hozircha test materiallari (PDF/audio/video) yuklanmagan.\n"
            "Hozircha <b>«📚 Grammatika bo'yicha test»</b> tugmasi orqali darajangizni tanlab test yechishingiz mumkin!",
            parse_mode="HTML",
        )
        return

    await message.answer(
        "📝 <b>Ingliz tili darajani aniqlash testi materiallari:</b>",
        parse_mode="HTML",
    )
    for item in items:
        await send_lesson_item(bot, message.from_user.id, item)


@router.message(F.text == "📚 Grammatika bo'yicha test")
async def btn_grammar_test_menu(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    """O'quvchiga grammatika testi uchun daraja tanlash menyusini chiqaradi."""
    if not await ensure_subscribed_or_prompt(bot, db, config, message):
        return

    await state.clear()
    await db.track_user_interest(message.from_user.id, "test")
    counts = await db.get_test_question_counts_by_level()
    total_all = sum(counts.values())

    if total_all == 0:
        await message.answer("📭 Hozircha grammatika test savollari qo'shilmagan.")
        return

    def _lbl(lvl: str) -> str:
        c = counts[lvl]
        take = min(QUIZ_SIZE, c)
        return f"{lvl} ({take} ta / {c} bazadan)"

    buttons = [
        [
            InlineKeyboardButton(text=_lbl("A1"), callback_data="gquiz_lvl:A1", style="success"),
            InlineKeyboardButton(text=_lbl("A2"), callback_data="gquiz_lvl:A2", style="success"),
        ],
        [
            InlineKeyboardButton(text=_lbl("B1"), callback_data="gquiz_lvl:B1", style="primary"),
            InlineKeyboardButton(text=_lbl("B2"), callback_data="gquiz_lvl:B2", style="primary"),
        ],
        [
            InlineKeyboardButton(text=_lbl("C1"), callback_data="gquiz_lvl:C1", style="danger"),
            InlineKeyboardButton(
                text=f"🌐 Aralash ({min(QUIZ_SIZE, total_all)} ta / {total_all} bazadan)",
                callback_data="gquiz_lvl:ALL",
                style="primary",
            ),
        ],
    ]
    await message.answer(
        "📚 <b>Grammatika bo'yicha test</b>\n\n"
        "Har safar zaxira bazadan <b>aralashtirilgan 30 ta yangi savol</b> tushadi.\n"
        "Test yechish uchun <b>darajani tanlang</b>:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


async def _send_grammar_question(target: Message, state: FSMContext) -> None:
    data = await state.get_data()
    questions = data["questions"]
    idx = data["idx"]
    q = questions[idx]
    total = len(questions)

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"A) {q['option_a']}", callback_data="gquiz_ans:A")],
            [InlineKeyboardButton(text=f"B) {q['option_b']}", callback_data="gquiz_ans:B")],
            [InlineKeyboardButton(text=f"C) {q['option_c']}", callback_data="gquiz_ans:C")],
            [InlineKeyboardButton(text=f"D) {q['option_d']}", callback_data="gquiz_ans:D")],
            [InlineKeyboardButton(text="❌ Testni to'xtatish", callback_data="gquiz_stop", style="danger")],
        ]
    )
    await target.answer(
        f"📚 <b>Grammatika testi ({idx + 1} / {total})</b> | Daraja: <b>{escape(q['level'])}</b>\n\n"
        f"<b>{escape(q['question'])}</b>",
        parse_mode="HTML",
        reply_markup=kb,
    )


@router.callback_query(F.data.startswith("gquiz_lvl:"))
async def cb_start_grammar_level(
    callback: CallbackQuery, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    if callback.from_user.id not in config.admin_ids:
        all_ok, missing = await check_all_subscriptions(bot, db, callback.from_user.id)
        if not all_ok:
            await callback.answer("❌ Siz hali kanalga obuna bo'lmagansiz!", show_alert=True)
            if callback.message:
                await callback.message.answer(
                    "❌ <b>Siz hali kanalga obuna bo'lmagansiz!</b>\nAvval kanalga obuna bo'ling:",
                    parse_mode="HTML",
                    reply_markup=get_subscribe_keyboard(missing),
                )
            return

    level = callback.data.split(":")[1]
    questions = await db.get_random_test_questions(level=level, limit=QUIZ_SIZE)
    if not questions:
        await callback.answer(
            f"❌ {level} darajasi uchun hozircha savollar yo'q!", show_alert=True
        )
        return

    await state.set_state(GrammarTestStates.in_progress)
    await state.update_data(questions=questions, idx=0, correct_cnt=0, wrong_cnt=0, chosen_level=level)
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(
            f"🎯 <b>{escape(level)} darajadagi grammatika testi boshlandi!</b>\n"
            f"Zaxira bazadan tasodifiy <b>{len(questions)} ta</b> savol tanlandi.",
            parse_mode="HTML",
        )
        await _send_grammar_question(callback.message, state)


@router.callback_query(GrammarTestStates.in_progress, F.data == "gquiz_stop")
async def cb_stop_grammar_quiz(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("Test to'xtatildi.")
    if callback.message:
        await callback.message.edit_text("🛑 Test to'xtatildi.")


@router.callback_query(GrammarTestStates.in_progress, F.data.startswith("gquiz_ans:"))
async def cb_answer_grammar_question(
    callback: CallbackQuery, state: FSMContext, db: Database
) -> None:
    chosen = callback.data.split(":")[1]
    data = await state.get_data()
    questions = data["questions"]
    idx = data["idx"]
    correct_cnt = data["correct_cnt"]
    wrong_cnt = data["wrong_cnt"]
    chosen_level = data["chosen_level"]

    current_q = questions[idx]
    is_correct = chosen == current_q["correct_option"]
    if is_correct:
        correct_cnt += 1
    else:
        wrong_cnt += 1

    await callback.answer(
        "✅ To'g'ri!" if is_correct else f"❌ Xato! To'g'ri javob: {current_q['correct_option']}"
    )

    next_idx = idx + 1
    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass

    if next_idx < len(questions):
        await state.update_data(idx=next_idx, correct_cnt=correct_cnt, wrong_cnt=wrong_cnt)
        if callback.message:
            await _send_grammar_question(callback.message, state)
        return

    total = len(questions)
    pct = round((correct_cnt / max(total, 1)) * 100)
    await db.save_user_test_result(
        callback.from_user.id, f"{correct_cnt}/{total}", chosen_level
    )
    await state.clear()

    if callback.message:
        await callback.message.answer(
            f"🏁 <b>Grammatika testi yakunlandi!</b>\n\n"
            f"📘 Tanlangan daraja: <b>{escape(chosen_level)}</b>\n"
            f"📝 Jami savollar: <b>{total} ta</b>\n"
            f"✅ To'g'ri javoblar: <b>{correct_cnt} ta</b>\n"
            f"❌ Xato javoblar: <b>{wrong_cnt} ta</b>\n"
            f"📊 Natija: <b>{pct}%</b>",
            parse_mode="HTML",
        )
