"""Kunlik postlar va aniq vaqtga rejalashtirilgan kanal postlarini yuborish servisi."""

from datetime import datetime, timezone
import logging
from aiogram import Bot
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import pytz

from config import Config
from database.db import Database
from services.content_generator import generate_daily_post

logger = logging.getLogger(__name__)


def build_post_approval_keyboard(post_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Kanalga joylash", callback_data=f"daily_publish:{post_id}"
                ),
                InlineKeyboardButton(
                    text="🔄 Boshqasini yaratish", callback_data=f"daily_regen:{post_id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="❌ Bekor qilish", callback_data=f"daily_cancel:{post_id}"
                )
            ],
        ]
    )


async def dispatch_daily_post(bot: Bot, db: Database, config: Config, force_preview: bool = False) -> None:
    """Kunlik post + rasmni yaratadi va kanalga yoki adminga tasdiqlash uchun yuboradi."""
    enabled = await db.get_setting("daily_post_enabled", "1")
    if enabled != "1" and not force_preview:
        return

    post = await generate_daily_post(config, db=db)
    photo = FSInputFile(post.image_path)

    if config.auto_publish_daily and not force_preview and config.main_channel_id:
        try:
            await bot.send_photo(
                chat_id=config.main_channel_id,
                photo=photo,
                caption=post.caption,
                parse_mode="HTML",
            )
            for admin_id in config.admin_ids:
                await bot.send_message(
                    admin_id,
                    f"✅ Kunlik rejalashtirilgan post avtomatik kanalga joylandi:\n<b>{post.title}</b>",
                    parse_mode="HTML",
                )
            return
        except Exception as exc:
            logger.error("Kunlik postni kanalga avtomatik joylashda xatolik: %s", exc)

    post_id = await db.save_pending_post(post.title, post.caption, str(post.image_path))
    kb = build_post_approval_keyboard(post_id)

    for admin_id in config.admin_ids:
        try:
            await bot.send_photo(
                chat_id=admin_id,
                photo=FSInputFile(post.image_path),
                caption=f"🗓 <b>Kunlik post tayyorlandi:</b>\n\n{post.caption}",
                parse_mode="HTML",
                reply_markup=kb,
            )
        except Exception as exc:
            logger.warning("Adminga (%s) kunlik post preview yuborilmadi: %s", admin_id, exc)


async def process_scheduled_posts(bot: Bot, db: Database, config: Config) -> None:
    """Admin tomonidan aniq vaqtga belgilangan postlarni tekshirib kanalga joylaydi."""
    now_iso = datetime.now(timezone.utc).isoformat()
    due_posts = await db.get_due_scheduled_posts(now_iso)
    if not due_posts:
        return

    target_channel = config.main_channel_id
    if not target_channel:
        channels = await db.get_required_channels()
        if channels:
            raw_id = channels[0]["chat_id"]
            target_channel = int(raw_id) if raw_id.lstrip("-").isdigit() else raw_id

    for post in due_posts:
        post_id = post["id"]
        if not target_channel:
            await db.set_scheduled_post_status(post_id, "failed")
            continue

        try:
            if post.get("message_id"):
                await bot.copy_message(
                    chat_id=target_channel,
                    from_chat_id=post["from_chat_id"],
                    message_id=post["message_id"],
                )
            elif post.get("image_path"):
                await bot.send_photo(
                    chat_id=target_channel,
                    photo=FSInputFile(post["image_path"]),
                    caption=post.get("post_text") or "",
                    parse_mode="HTML",
                )
            else:
                await bot.send_message(
                    chat_id=target_channel,
                    text=post.get("post_text") or post["preview_text"],
                    parse_mode="HTML",
                )
            await db.set_scheduled_post_status(post_id, "sent")
            for admin_id in config.admin_ids:
                await bot.send_message(
                    admin_id,
                    f"✅ Rejalashtirilgan post (#{post_id}) belgilangan vaqtda kanalga joylandi!",
                )
        except Exception as exc:
            logger.error("Rejalashtirilgan postni joylashda xatolik (#%s): %s", post_id, exc)
            await db.set_scheduled_post_status(post_id, "failed")
            for admin_id in config.admin_ids:
                await bot.send_message(
                    admin_id,
                    f"❌ Rejalashtirilgan post (#{post_id}) joylanmadi: {exc}",
                )


def setup_scheduler(bot: Bot, db: Database, config: Config) -> AsyncIOScheduler:
    """APScheduler ni sozlaydi va ishga tushiradi."""
    tz = pytz.timezone(config.timezone)
    hour_str, minute_str = (config.daily_post_time.split(":") + ["00"])[:2]
    hour = int(hour_str) if hour_str.isdigit() else 9
    minute = int(minute_str) if minute_str.isdigit() else 0

    scheduler = AsyncIOScheduler(timezone=tz)
    scheduler.add_job(
        dispatch_daily_post,
        trigger=CronTrigger(hour=hour, minute=minute, timezone=tz),
        args=[bot, db, config, False],
        id="daily_post_job",
        replace_existing=True,
    )
    scheduler.add_job(
        process_scheduled_posts,
        trigger=IntervalTrigger(seconds=30, timezone=tz),
        args=[bot, db, config],
        id="scheduled_posts_poller",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Jadval yoqildi: kunlik post %02d:%02d (%s) va rejalashtirilgan postlar har 30s.", hour, minute, config.timezone)
    return scheduler
