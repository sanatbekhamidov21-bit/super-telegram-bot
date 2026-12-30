"""Loyiha konfiguratsiyasi (.env fayldan o'qiladi)."""

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "ha", "on"}


def _parse_int_list(value: str | None) -> list[int]:
    if not value:
        return []
    result: list[int] = []
    for item in value.split(","):
        item = item.strip()
        if item.lstrip("-").isdigit():
            result.append(int(item))
    return result


def _parse_channel_id(value: str | None) -> int | str:
    if not value:
        return ""
    value = value.strip()
    if value.lstrip("-").isdigit():
        return int(value)
    return value


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: list[int]
    main_channel_id: int | str
    main_channel_url: str
    private_channel_id: int | str
    referral_goal: int
    daily_post_time: str
    timezone: str
    auto_publish_daily: bool
    ai_provider: str
    ai_api_key: str
    enable_userbot: bool
    tg_api_id: int | None
    tg_api_hash: str
    tg_session_name: str
    auto_reply_enabled: bool
    auto_reply_cooldown_minutes: int
    db_path: Path
    database_url: str
    templates_path: Path
    generated_dir: Path


def load_config() -> Config:
    raw_api_id = os.getenv("TG_API_ID", "").strip()
    tg_api_id = int(raw_api_id) if raw_api_id.isdigit() else None

    raw_goal = os.getenv("REFERRAL_GOAL", "3").strip()
    referral_goal = int(raw_goal) if raw_goal.isdigit() and int(raw_goal) > 0 else 3

    raw_cooldown = os.getenv("AUTO_REPLY_COOLDOWN_MINUTES", "60").strip()
    cooldown = int(raw_cooldown) if raw_cooldown.isdigit() else 60

    return Config(
        bot_token=os.getenv("BOT_TOKEN", "").strip(),
        admin_ids=_parse_int_list(os.getenv("ADMIN_IDS")),
        main_channel_id=_parse_channel_id(os.getenv("MAIN_CHANNEL_ID")),
        main_channel_url=os.getenv("MAIN_CHANNEL_URL", "https://t.me/").strip(),
        private_channel_id=_parse_channel_id(os.getenv("PRIVATE_CHANNEL_ID")),
        referral_goal=referral_goal,
        daily_post_time=os.getenv("DAILY_POST_TIME", "09:00").strip(),
        timezone=os.getenv("TIMEZONE", "Asia/Tashkent").strip(),
        auto_publish_daily=_parse_bool(os.getenv("AUTO_PUBLISH_DAILY"), False),
        ai_provider=os.getenv("AI_PROVIDER", "template").strip().lower(),
        ai_api_key=os.getenv("AI_API_KEY", "").strip(),
        enable_userbot=_parse_bool(os.getenv("ENABLE_USERBOT"), False),
        tg_api_id=tg_api_id,
        tg_api_hash=os.getenv("TG_API_HASH", "").strip(),
        tg_session_name=os.getenv("TG_SESSION_NAME", "userbot_session").strip(),
        auto_reply_enabled=_parse_bool(os.getenv("AUTO_REPLY_ENABLED"), True),
        auto_reply_cooldown_minutes=cooldown,
        db_path=BASE_DIR / "data" / "bot.db",
        database_url=os.getenv("DATABASE_URL", "").strip(),
        templates_path=BASE_DIR / "data" / "post_templates.json",
        generated_dir=BASE_DIR / "data" / "generated",
    )
