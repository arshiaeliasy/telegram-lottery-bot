#!/usr/bin/env python3
"""نقطه شروع اجرای ربات.

    python run.py

تنظیمات از فایل ``.env`` خوانده می‌شود (نمونه: ``.env.example``).
"""

from __future__ import annotations

import asyncio
import logging
import sys
from logging.handlers import RotatingFileHandler

from app.bot import create_bot, create_dispatcher, setup_commands
from app.config import BASE_DIR, load_settings
from app.db import Database
from app.utils import bot_username

log = logging.getLogger("lottery")

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def setup_logging(level: str) -> None:
    log_dir = BASE_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)

    file_handler = RotatingFileHandler(
        log_dir / "bot.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        handlers=[stream, file_handler],
        force=True,
    )
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


async def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)

    db = Database(settings.db_path)
    await db.connect()
    log.info("دیتابیس آماده است: %s", settings.db_path)

    bot = create_bot(settings)
    dp = create_dispatcher(settings, db, bot)

    try:
        await setup_commands(bot)
        username = await bot_username(bot)
        log.info("ربات @%s با %d ادمین راه‌اندازی شد.", username, len(settings.admin_ids))
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await db.close()
        await bot.session.close()
        log.info("ربات متوقف شد.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("\nخروج.")
    except Exception as exc:  # noqa: BLE001
        logging.getLogger("lottery").exception("اجرای ربات با خطا متوقف شد: %s", exc)
        raise