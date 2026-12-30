"""Admin uchun ovozli va matnli AI Yordamchi (Agent + Marketolog) servisi."""

import asyncio
import base64
from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
import tempfile
from typing import Any
import aiohttp
from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
import pytz

from config import Config
from database.db import Database
from services.personal_messenger import send_personal_message
from services.subscription import create_single_use_invite
from services.userbot_service import UserbotService

logger = logging.getLogger(__name__)

# Har bir admin uchun suhbat tarixi (oxirgi xabarlar)
_ADMIN_HISTORIES: dict[int, list[dict[str, Any]]] = {}
MAX_HISTORY_TURNS = 16


def clear_admin_history(admin_id: int) -> None:
    _ADMIN_HISTORIES.pop(admin_id, None)


def _get_tool_declarations() -> list[dict[str, Any]]:
    """Gemini va OpenAI uchun umumiy funksiya ta'riflari."""
    return [
        {
            "name": "get_marketing_analytics",
            "description": (
                "Kanal va bot statistikasini (obunachilar soni, konversiya, top referallar, "
                "darslar, testlar) oladi. Marketolog sifatida tahlil "
                "qilish va strategiya tuzishdan oldin albatta chaqiring."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "name": "broadcast_to_users",
            "description": (
                "Botdagi barcha foydalanuvchilarga ommaviy xabar yuboradi. "
                "Faqat admin aniq barcha foydalanuvchilarga xabar yuborishni buyurganda chaqiring."
            ),
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string", "description": "Yuboriladigan xabar matni."}},
                "required": ["text"],
            },
        },
        {
            "name": "manage_required_channels",
            "description": "Majburiy obuna kanallarini ko'rish, qo'shish yoki o'chirish.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "add", "delete"]},
                    "chat_id": {"type": "string", "description": "Kanal ID (-100...) yoki @username (add uchun)"},
                    "title": {"type": "string", "description": "Kanal nomi (add uchun)"},
                    "invite_url": {"type": "string", "description": "Kanal havolasi https://t.me/... (add uchun)"},
                    "row_id": {"type": "integer", "description": "O'chiriladigan qator ID si (delete uchun)"},
                },
                "required": ["action"],
            },
        },
        {
            "name": "manage_gift_channel",
            "description": "Sovg'a (yopiq) kanal linkini ko'rish, o'rnatish, tozalash yoki 1-martalik link yaratish.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["status", "set_link", "set_id", "clear_link", "create_once_link"],
                    },
                    "gift_link": {"type": "string", "description": "Sovg'a kanal havolasi (set_link uchun)"},
                    "gift_channel_id": {"type": "string", "description": "Yopiq kanal ID (set_id uchun)"},
                },
                "required": ["action"],
            },
        },
        {
            "name": "manage_test_questions",
            "description": "Ingliz tili daraja testi savollarini ko'rish, qo'shish yoki o'chirish.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "add", "delete"]},
                    "level": {"type": "string", "description": "A1, A2, B1, B2 yoki C1"},
                    "question": {"type": "string", "description": "Savol matni"},
                    "option_a": {"type": "string"},
                    "option_b": {"type": "string"},
                    "option_c": {"type": "string"},
                    "option_d": {"type": "string"},
                    "correct_option": {"type": "string", "enum": ["A", "B", "C", "D"]},
                    "question_id": {"type": "integer", "description": "O'chiriladigan savol ID (delete uchun)"},
                },
                "required": ["action"],
            },
        },
        {
            "name": "manage_resources",
            "description": "Talaffuz kursi, bepul qo'llanma yoki sovg'a darslarini (matn/havola) qo'shish, ko'rish, o'chirish.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "add", "delete"]},
                    "category": {
                        "type": "string",
                        "enum": ["pronunciation", "guide", "reward"],
                        "description": "pronunciation=Talaffuz kursi, guide=Bepul qo'llanma, reward=Sovg'a darsi",
                    },
                    "title": {"type": "string"},
                    "content": {"type": "string", "description": "Dars/qo'llanma matni yoki havolasi"},
                    "lesson_id": {"type": "integer"},
                },
                "required": ["action"],
            },
        },
        {
            "name": "update_live_lessons",
            "description": "Doimiy bepul jonli darslar matni va havolasini yangilaydi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "info_text": {"type": "string", "description": "Jonli darslar haqida ma'lumot va jadval"},
                    "live_url": {"type": "string", "description": "Jonli dars havolasi https://..."},
                },
            },
        },
        {
            "name": "update_bot_settings",
            "description": "Konkurs referal sonini, kunlik avto-postni yoki shaxsiy akkount avto-javobini sozlaydi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "referral_goal": {"type": "integer", "description": "Sovg'a uchun kerakli do'stlar soni"},
                    "daily_post_enabled": {"type": "boolean", "description": "Kunlik avto-post yoqilsinmi"},
                    "auto_reply_enabled": {"type": "boolean", "description": "Shaxsiy akkount avto-javob yoqilsinmi"},
                    "business_ai_reply": {"type": "boolean", "description": "Shaxsiy akkountga AI aqlli avto-javob bersinmi"},
                    "auto_reply_text": {"type": "string", "description": "Shaxsiy akkount avto-javob matni"},
                },
            },
        },
        {
            "name": "list_personal_chats",
            "description": "Adminning shaxsiy Telegram Business akkountiga yozgan oxirgi odamlar ro'yxatini ko'rsatadi.",
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "name": "send_message_as_owner",
            "description": (
                "Adminning shaxsiy Telegram akkounti nomidan (Telegram Business yoki Userbot orqali) "
                "boshqa odamga xabar yozadi. 'target' sifatida @username, ism, chat_id yoki 'oxirgi' berilishi mumkin."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "@username, ism, Telegram ID yoki 'oxirgi'"},
                    "text": {"type": "string", "description": "Yoziladigan xabar matni"},
                },
                "required": ["target", "text"],
            },
        },
        {
            "name": "get_crm_segments",
            "description": "Mijozlar CRM bazasini CEFR darajasi (A1-C1) va qiziqishlari (test, pronunciation, live_lessons, guide, contest) bo'yicha hisobotini oladi.",
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "name": "broadcast_to_segment",
            "description": "Faqat ma'lum darajadagi (masalan B1) yoki ma'lum qiziqishdagi (pronunciation, live_lessons, guide, contest, test) mijozlarga alohida xabar yuboradi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "level_prefix": {"type": "string", "description": "Ixtiyoriy CEFR darajasi: A1, A2, B1, B2, C1 yoki NONE"},
                    "interest_tag": {"type": "string", "description": "Ixtiyoriy qiziqish: test, pronunciation, live_lessons, guide, contest"},
                    "text": {"type": "string", "description": "Yuboriladigan xabar matni"},
                },
                "required": ["text"],
            },
        },
    ]


def _parse_time_str(raw: str, tz_name: str) -> datetime | None:
    tz = pytz.timezone(tz_name)
    now_local = datetime.now(tz)
    text = raw.strip()
    for fmt in ("%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M"):
        try:
            return tz.localize(datetime.strptime(text, fmt)).astimezone(pytz.UTC)
        except ValueError:
            continue
    try:
        t = datetime.strptime(text, "%H:%M").time()
        candidate = tz.localize(datetime.combine(now_local.date(), t))
        if candidate <= now_local:
            candidate += timedelta(days=1)
        return candidate.astimezone(pytz.UTC)
    except ValueError:
        return None


async def _resolve_main_channel(db: Database, config: Config) -> int | str:
    if config.main_channel_id:
        return config.main_channel_id
    channels = await db.get_required_channels()
    if channels:
        raw = channels[0]["chat_id"]
        return int(raw) if raw.lstrip("-").isdigit() else raw
    return ""


async def _execute_tool(
    name: str,
    args: dict[str, Any],
    bot: Bot,
    db: Database,
    config: Config,
    userbot: UserbotService,
) -> dict[str, Any]:
    """AI Agent chaqirgan funksiyani amalda bajaradi."""
    try:
        if name == "get_marketing_analytics":
            stats = await db.get_stats()
            goal = int(await db.get_setting("referral_goal", str(config.referral_goal)))
            tests = await db.get_test_questions()
            sched = await db.get_pending_scheduled_posts()
            req_channels = await db.get_required_channels()
            top = await db.get_top_referrers(limit=5)
            lessons_all = await db.get_lessons()

            cat_counts: dict[str, int] = {}
            for lsn in lessons_all:
                c = lsn.get("category", "reward")
                cat_counts[c] = cat_counts.get(c, 0) + 1

            ch_id = await _resolve_main_channel(db, config)
            ch_info: dict[str, Any] = {}
            if ch_id:
                try:
                    chat = await bot.get_chat(ch_id)
                    members = await bot.get_chat_member_count(ch_id)
                    ch_info = {
                        "title": chat.title,
                        "description": chat.description or "",
                        "subscribers_count": members,
                    }
                except Exception as exc:
                    ch_info = {"error": str(exc)}

            total = stats["total_users"]
            sub_rate = round((stats["subscribed_users"] / total) * 100, 1) if total else 0.0
            win_rate = round((stats["winners"] / total) * 100, 1) if total else 0.0

            return {
                "channel": ch_info,
                "bot_stats": {
                    **stats,
                    "subscription_rate_pct": sub_rate,
                    "winner_conversion_pct": win_rate,
                    "referral_goal": goal,
                    "test_questions_count": len(tests),
                    "pending_scheduled_posts": len(sched),
                    "required_channels_count": len(req_channels),
                    "materials_by_category": cat_counts,
                    "top_referrers": top,
                    "userbot_connected": userbot.is_running,
                },
            }

        if name == "broadcast_to_users":
            user_ids = await db.get_all_user_ids()
            sent, blocked, failed = 0, 0, 0
            for uid in user_ids:
                try:
                    await bot.send_message(uid, args["text"], parse_mode="HTML")
                    sent += 1
                except TelegramRetryAfter as exc:
                    await asyncio.sleep(exc.retry_after)
                    try:
                        await bot.send_message(uid, args["text"], parse_mode="HTML")
                        sent += 1
                    except Exception:
                        failed += 1
                except TelegramForbiddenError:
                    blocked += 1
                except Exception:
                    failed += 1
                await asyncio.sleep(0.04)
            return {"ok": True, "sent": sent, "blocked": blocked, "failed": failed}

        if name == "manage_required_channels":
            act = args["action"]
            if act == "list":
                return {"channels": await db.get_required_channels()}
            if act == "add":
                cid = await db.add_required_channel(
                    chat_id=args["chat_id"],
                    title=args.get("title", "Kanal"),
                    invite_url=args["invite_url"],
                )
                return {"ok": True, "id": cid}
            if act == "delete":
                ok = await db.delete_required_channel(int(args["row_id"]))
                return {"ok": ok}

        if name == "manage_gift_channel":
            act = args["action"]
            if act == "status":
                return {
                    "gift_channel_id": await db.get_setting("gift_channel_id", str(config.private_channel_id)),
                    "gift_channel_link": await db.get_setting("gift_channel_link", ""),
                }
            if act == "set_link":
                await db.set_setting("gift_channel_link", args["gift_link"].strip())
                return {"ok": True}
            if act == "set_id":
                await db.set_setting("gift_channel_id", args["gift_channel_id"].strip())
                return {"ok": True}
            if act == "clear_link":
                await db.set_setting("gift_channel_link", "")
                return {"ok": True}
            if act == "create_once_link":
                ch_id = (await db.get_setting("gift_channel_id", "")).strip() or config.private_channel_id
                link = await create_single_use_invite(bot, ch_id, 0)
                return {"ok": bool(link), "invite_link": link}

        if name == "manage_test_questions":
            act = args["action"]
            if act == "list":
                return {"questions": await db.get_test_questions()}
            if act == "add":
                qid = await db.add_test_question(
                    level=args.get("level", "B1"),
                    question=args["question"],
                    option_a=args["option_a"],
                    option_b=args["option_b"],
                    option_c=args["option_c"],
                    option_d=args["option_d"],
                    correct_option=args["correct_option"],
                )
                return {"ok": True, "question_id": qid}
            if act == "delete":
                return {"ok": await db.delete_test_question(int(args["question_id"]))}

        if name == "manage_resources":
            act = args["action"]
            if act == "list":
                return {"resources": await db.get_lessons(category=args.get("category"))}
            if act == "add":
                lid = await db.add_lesson(
                    title=args["title"],
                    content_type="text",
                    file_id=None,
                    caption=args["content"],
                    category=args.get("category", "guide"),
                )
                return {"ok": True, "lesson_id": lid}
            if act == "delete":
                return {"ok": await db.delete_lesson(int(args["lesson_id"]))}

        if name == "update_live_lessons":
            if args.get("info_text"):
                await db.set_setting("live_lessons_info", args["info_text"])
            if args.get("live_url"):
                await db.set_setting("live_lessons_url", args["live_url"])
            return {"ok": True}

        if name == "update_bot_settings":
            if "referral_goal" in args and args["referral_goal"] is not None:
                await db.set_setting("referral_goal", str(int(args["referral_goal"])))
            if "daily_post_enabled" in args and args["daily_post_enabled"] is not None:
                await db.set_setting("daily_post_enabled", "1" if args["daily_post_enabled"] else "0")
            if "auto_reply_enabled" in args and args["auto_reply_enabled"] is not None:
                await db.set_setting("auto_reply_enabled", "1" if args["auto_reply_enabled"] else "0")
            if "business_ai_reply" in args and args["business_ai_reply"] is not None:
                await db.set_setting("business_ai_reply", "1" if args["business_ai_reply"] else "0")
            if args.get("auto_reply_text"):
                await db.set_setting("auto_reply_text", args["auto_reply_text"])
            return {"ok": True}

        if name == "list_personal_chats":
            chats = await db.get_business_chats(limit=15)
            return {"chats": chats}

        if name == "send_message_as_owner":
            ok, info = await send_personal_message(
                args["target"], args["text"], bot, db, config, userbot
            )
            return {"ok": ok, "info": info}

        if name == "get_crm_segments":
            return await db.get_crm_summary()

        if name == "broadcast_to_segment":
            users = await db.query_users_by_segment(
                level_prefix=args.get("level_prefix"),
                interest_tag=args.get("interest_tag"),
            )
            sent, blocked, failed = 0, 0, 0
            for u in users:
                uid = int(u["user_id"])
                try:
                    await bot.send_message(uid, args["text"], parse_mode="HTML")
                    sent += 1
                except TelegramForbiddenError:
                    blocked += 1
                except Exception:
                    failed += 1
                await asyncio.sleep(0.04)
            return {"ok": True, "matched": len(users), "sent": sent, "blocked": blocked, "failed": failed}

        return {"ok": False, "error": f"Noma'lum buyruq: {name}"}
    except Exception as exc:
        logger.exception("AI tool xatoligi (%s): %s", name, exc)
        return {"ok": False, "error": str(exc)}


def _build_system_prompt(config: Config) -> str:
    tz = pytz.timezone(config.timezone)
    now_str = datetime.now(tz).strftime("%Y-%m-%d %H:%M (%A)")
    return (
        "Sen Super Telegram Botning bosh AI Yordamchisi (Agent) va professional Telegram Marketologisan.\n"
        f"Hozirgi mahalliy vaqt ({config.timezone}): {now_str}.\n"
        "Sening vazifang:\n"
        "1. Adminning matnli yoki ovozli buyruqlarini aniq tushunib, kerakli funksiyalarni (tools) chaqirib botni boshqarish: "
        "obunachilarga ommaviy yoki segment bo'yicha xabar yuborish, CRM bazasini ko'rish, majburiy kanallar, sovg'a linki, "
        "ingliz tili test savollari, talaffuz kursi / qo'llanma / jonli darslar, va adminning shaxsiy Telegram akkounti nomidan yozish (`list_personal_chats`, `send_message_as_owner`).\n"
        "2. Marketolog sifatida kanalni tahlil qilish so'ralganda avval `get_marketing_analytics` funksiyasini chaqir, "
        "real raqamlarga asoslanib auditoriya voronkasi, zaif nuqtalar, kontent-reja va konversiyani oshirish bo'yicha aniq tavsiyalar ber.\n"
        "3. O'zbek tilida lo'nda, aniq va amaliy javob ber. Agar ovozli xabarda vaqt nisbiy aytilsa (masalan 'ertaga soat 10 ga'), "
        "uni hozirgi sanadan hisoblab 'YYYY-MM-DD HH:MM' formatiga o'gir.\n"
        "4. Broadcast (`broadcast_to_users`) dan oldin, agar admin xabarni shunchaki tayyorlashni so'ragan bo'lsa avval tasdiq so'ra; "
        "agar aniq 'hammaga yubor' desa bajar."
    )


async def _run_gemini_agent(
    admin_id: int,
    user_parts: list[dict[str, Any]],
    api_key: str,
    model: str,
    bot: Bot,
    db: Database,
    config: Config,
    userbot: UserbotService,
) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    history = _ADMIN_HISTORIES.setdefault(admin_id, [])
    history.append({"role": "user", "parts": user_parts})
    if len(history) > MAX_HISTORY_TURNS:
        del history[:-MAX_HISTORY_TURNS]

    tool_decls = _get_tool_declarations()
    system_text = _build_system_prompt(config)

    async with aiohttp.ClientSession() as session:
        for _ in range(6):
            payload = {
                "system_instruction": {"parts": [{"text": system_text}]},
                "contents": history,
                "tools": [{"functionDeclarations": tool_decls}],
            }
            async with session.post(url, json=payload, timeout=60) as resp:
                data = await resp.json()
                if resp.status != 200:
                    err_msg = data.get("error", {}).get("message", str(data))
                    return f"❌ Gemini API xatosi ({resp.status}): {err_msg}"

            candidates = data.get("candidates") or []
            if not candidates:
                return "⚠️ AI javob qaytarmadi."

            content = candidates[0].get("content", {})
            parts = content.get("parts") or []
            history.append({"role": "model", "parts": parts})

            fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not fn_calls:
                texts = [p["text"] for p in parts if "text" in p]
                return "\n".join(texts).strip() or "✅ Buyruq bajarildi."

            fn_response_parts = []
            for fc in fn_calls:
                result = await _execute_tool(
                    fc["name"], fc.get("args") or {}, bot, db, config, userbot
                )
                fn_response_parts.append(
                    {
                        "functionResponse": {
                            "name": fc["name"],
                            "response": {"result": result},
                        }
                    }
                )
            history.append({"role": "user", "parts": fn_response_parts})

    return "⚠️ Amallar zanjiri juda cho'zilib ketdi, iltimos buyruqni qisqaroq bering."


async def _transcribe_dashscope_voice(
    session: aiohttp.ClientSession, voice_bytes: bytes, api_key: str
) -> str:
    """Telegram .ogg ovozli xabarni WAV ga aylantirib Qwen Omni orqali matnga o'giradi."""
    with tempfile.TemporaryDirectory() as tmp:
        ogg_path = Path(tmp) / "voice.ogg"
        wav_path = Path(tmp) / "voice.wav"
        ogg_path.write_bytes(voice_bytes)
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-i", str(ogg_path), "-ar", "16000", "-ac", "1", str(wav_path),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        if not wav_path.exists():
            raise RuntimeError("ffmpeg ovozni WAV formatga o'gira olmadi.")
        wav_b64 = base64.b64encode(wav_path.read_bytes()).decode("ascii")

    payload = {
        "model": "qwen3.5-omni-flash",
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_audio",
                        "input_audio": {"data": f"data:audio/wav;base64,{wav_b64}", "format": "wav"},
                    },
                    {
                        "type": "text",
                        "text": "Ushbu ovozli xabarni so'zma-so'z aniq matn ko'rinishida yozib ber (faqat eshitilgan matnni qaytar).",
                    },
                ],
            }
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    async with session.post(
        "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions",
        json=payload,
        headers=headers,
        timeout=60,
    ) as resp:
        data = await resp.json()
        if resp.status != 200:
            raise RuntimeError(f"Qwen Audio xatosi ({resp.status}): {data}")
        return data["choices"][0]["message"]["content"].strip()


async def _run_openai_compatible_agent(
    admin_id: int,
    text_prompt: str | None,
    voice_bytes: bytes | None,
    api_key: str,
    model: str,
    base_url: str,
    provider_name: str,
    bot: Bot,
    db: Database,
    config: Config,
    userbot: UserbotService,
) -> str:
    headers = {"Authorization": f"Bearer {api_key}"}
    async with aiohttp.ClientSession() as session:
        if voice_bytes and not text_prompt:
            if provider_name == "dashscope":
                try:
                    text_prompt = await _transcribe_dashscope_voice(session, voice_bytes, api_key)
                except Exception as exc:
                    return f"❌ Ovozli xabarni tushunishda xatolik: {exc}"
            else:
                form = aiohttp.FormData()
                form.add_field("file", voice_bytes, filename="voice.ogg", content_type="audio/ogg")
                form.add_field("model", "whisper-1")
                async with session.post(
                    f"{base_url}/audio/transcriptions",
                    data=form,
                    headers=headers,
                    timeout=60,
                ) as tr:
                    tr_data = await tr.json()
                    if tr.status != 200:
                        return f"❌ Ovozni matnga aylantirishda xato ({tr.status}): {tr_data}"
                    text_prompt = tr_data.get("text", "").strip()

        if not text_prompt:
            return "Iltimos, xabar yoki ovozli buyruq yuboring."

        history = _ADMIN_HISTORIES.setdefault(admin_id, [])
        history.append({"role": "user", "content": text_prompt})
        if len(history) > MAX_HISTORY_TURNS:
            del history[:-MAX_HISTORY_TURNS]

        openai_tools = [{"type": "function", "function": d} for d in _get_tool_declarations()]

        for _ in range(6):
            messages = [{"role": "system", "content": _build_system_prompt(config)}, *history]
            payload = {"model": model, "messages": messages, "tools": openai_tools}
            async with session.post(
                f"{base_url}/chat/completions",
                json=payload,
                headers={**headers, "Content-Type": "application/json"},
                timeout=60,
            ) as resp:
                data = await resp.json()
                if resp.status != 200:
                    return f"❌ {provider_name.upper()} API xatosi ({resp.status}): {data}"

            msg = data["choices"][0]["message"]
            history.append(msg)
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                return (msg.get("content") or "✅ Bajarildi.").strip()

            for tc in tool_calls:
                fn_name = tc["function"]["name"]
                fn_args = json.loads(tc["function"].get("arguments") or "{}")
                result = await _execute_tool(fn_name, fn_args, bot, db, config, userbot)
                history.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )

    return "⚠️ Amallar limiti tugadi."


async def _offline_fallback(
    text: str | None,
    has_voice: bool,
    bot: Bot,
    db: Database,
    config: Config,
    userbot: UserbotService,
) -> str:
    if has_voice:
        return (
            "🎙 Ovozli buyruqlarni tushunish va erkin suhbatlashish uchun **AI API kaliti** kerak.\n\n"
            "Pastdagi **«🔑 AI API kalitini ulash»** tugmasi orqali bepul Google Gemini API kalitingizni "
            "(aistudio.google.com dan olinadi) kiriting — shundan keyin ovozli xabar bilan butun botni boshqara olasiz!"
        )

    low = (text or "").lower()
    if any(w in low for w in ["tahlil", "analiz", "marketolog", "statistika", "hisobot"]):
        res = await _execute_tool("get_marketing_analytics", {}, bot, db, config, userbot)
        ch = res["channel"]
        bs = res["bot_stats"]
        return (
            f"📊 <b>Kanal va Bot Marketolog Tahlili (Avto-hisobot)</b>\n\n"
            f"📢 <b>Kanal:</b> {ch.get('title', 'Noma’lum')} | Obunachilar: <b>{ch.get('subscribers_count', '-')}</b>\n"
            f"🤖 <b>Bot foydalanuvchilari:</b> {bs['total_users']} ta\n"
            f"✅ <b>Obuna konversiyasi:</b> {bs['subscribed_users']} ta ({bs['subscription_rate_pct']}%)\n"
            f"🏆 <b>Konkurs g'oliblari:</b> {bs['winners']} ta ({bs['winner_conversion_pct']}%)\n"
            f"📝 <b>Test savollari:</b> {bs['test_questions_count']} ta | ⏰ <b>Rejalashtirilgan postlar:</b> {bs['pending_scheduled_posts']} ta\n\n"
            f"💡 <b>Marketolog tavsiyasi:</b>\n"
            f"1) Kanaldagi har 3-postda bepul daraja testi va talaffuz kursiga havola bering.\n"
            f"2) Referal sharti ({bs['referral_goal']} ta do'st) bo'yicha g'oliblar ulushi {bs['winner_conversion_pct']}% — "
            f"konversiyani oshirish uchun yopiq kanaldagi sovg'a qiymatini postlarda ko'proq yoriting.\n\n"
            f"<i>To'liq AI Agent va ovozli boshqaruv uchun «🔑 AI API kalitini ulash» tugmasini bosing.</i>"
        )

    return (
        "🧠 <b>AI Yordamchi rejimi</b>\n\n"
        "Hozircha AI API kaliti ulanmagani uchun faqat qisqa buyruqlar (<i>tahlil, statistika</i>) ishlayapti.\n"
        "Ovozli buyruqlar va to'liq AI marketolog uchun "
        "<b>«🔑 AI API kalitini ulash»</b> tugmasidan API kalitini kiriting!"
    )


async def handle_ai_assistant_turn(
    admin_id: int,
    text: str | None,
    voice_bytes: bytes | None,
    bot: Bot,
    db: Database,
    config: Config,
    userbot: UserbotService,
) -> str:
    """Adminning matnli yoki ovozli xabarini AI Agent orqali qayta ishlaydi."""
    provider = (await db.get_setting("ai_provider", config.ai_provider or "gemini")).strip().lower()
    api_key = (await db.get_setting("ai_api_key", config.ai_api_key or "")).strip()
    model = (await db.get_setting("ai_model", "gemini-2.5-flash")).strip()

    if not api_key:
        return await _offline_fallback(text, voice_bytes is not None, bot, db, config, userbot)

    if provider == "dashscope":
        use_model = model if model.startswith("qwen") else "qwen-plus"
        return await _run_openai_compatible_agent(
            admin_id,
            text,
            voice_bytes,
            api_key,
            use_model,
            "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
            "dashscope",
            bot,
            db,
            config,
            userbot,
        )

    if provider == "openai":
        use_model = model if not model.startswith(("gemini", "qwen")) else "gpt-4o-mini"
        return await _run_openai_compatible_agent(
            admin_id,
            text,
            voice_bytes,
            api_key,
            use_model,
            "https://api.openai.com/v1",
            "openai",
            bot,
            db,
            config,
            userbot,
        )

    # Default: Google Gemini (ovoz + matn + tools)
    use_model = model if model.startswith("gemini") else "gemini-2.5-flash"
    parts: list[dict[str, Any]] = []
    if voice_bytes:
        parts.append(
            {
                "inline_data": {
                    "mime_type": "audio/ogg",
                    "data": base64.b64encode(voice_bytes).decode("ascii"),
                }
            }
        )
        parts.append(
            {
                "text": text
                or "Admin yuborgan ushbu ovozli xabarni tinglab, undagi buyruqni bajar yoki marketolog sifatida javob ber."
            }
        )
    elif text:
        parts.append({"text": text})
    else:
        return "Iltimos, matnli yoki ovozli xabar yuboring."

    return await _run_gemini_agent(
        admin_id, parts, api_key, use_model, bot, db, config, userbot
    )
