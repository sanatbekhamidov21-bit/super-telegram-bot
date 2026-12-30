"""Super Telegram Bot — asosiy ishga tushirish fayli."""

import asyncio
import logging
import os
import sys

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from config import load_config
from database.db import Database
from handlers import admin, english_test, start_referral


async def _start_health_server(port: int) -> web.AppRunner:
    """Render/Railway Web Service uchun yengil HTTP healthcheck serveri."""
    app = web.Application()

    async def health(_request: web.Request) -> web.Response:
        return web.Response(text="Super Telegram Bot is running!")

    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=port)
    await site.start()
    return runner


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        stream=sys.stdout,
    )
    logger = logging.getLogger("super_bot")

    config = load_config()
    if not config.bot_token or config.bot_token.startswith("1234567890:"):
        logger.error("Iltimos, .env (yoki Environment Variables) da haqiqiy BOT_TOKEN ni kiriting!")
        sys.exit(1)

    db = Database(config.db_path, database_url=config.database_url)
    await db.init(
        default_referral_goal=config.referral_goal,
        default_auto_reply=config.auto_reply_enabled,
        default_main_channel_id=config.main_channel_id,
        default_main_channel_url=config.main_channel_url,
        default_private_channel_id=config.private_channel_id,
        default_ai_provider=config.ai_provider,
        default_ai_api_key=config.ai_api_key,
    )

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    health_runner: web.AppRunner | None = None
    raw_port = os.getenv("PORT", "").strip()
    if raw_port.isdigit():
        health_runner = await _start_health_server(int(raw_port))
        logger.info("Cloud healthcheck serveri 0.0.0.0:%s da ishga tushdi.", raw_port)

    dp.workflow_data.update({"config": config, "db": db})
    dp.include_router(admin.router)
    dp.include_router(english_test.router)
    dp.include_router(start_referral.router)

    logger.info("Super Telegram Bot ishga tushdi!")
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        if health_runner:
            await health_runner.cleanup()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
