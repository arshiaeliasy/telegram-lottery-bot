"""ساخت Bot/Dispatcher و اتصال همه‌ی قطعات."""

from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from .config import Settings
from .db import Database
from .handlers import admin as admin_handlers
from .handlers import user as user_handlers
from .middlewares import InjectMiddleware, ThrottleMiddleware

log = logging.getLogger(__name__)


def create_bot(settings: Settings) -> Bot:
    return Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_dispatcher(settings: Settings, db: Database, bot: Bot) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())

    inject = InjectMiddleware(db=db, settings=settings, admin_ids=settings.admin_ids)
    throttle = ThrottleMiddleware(limit=settings.rate_limit, window=settings.rate_window)

    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(inject)
        observer.outer_middleware(throttle)

    # دسترسی پنل مدیریت فقط برای آیدی‌های مجاز
    admin_handlers.router.message.filter(F.from_user.id.in_(settings.admin_ids))
    admin_handlers.router.callback_query.filter(F.from_user.id.in_(settings.admin_ids))

    dp.include_router(admin_handlers.router)
    dp.include_router(user_handlers.router)

    async def on_error(event: ErrorEvent) -> bool:
        log.error("خطای پیش‌بینی‌نشده", exc_info=event.exception)
        try:
            update = event.update
            chat_id = None
            if update.message is not None:
                chat_id = update.message.chat.id
            elif update.callback_query is not None and update.callback_query.message is not None:
                chat_id = update.callback_query.message.chat.id
            if chat_id is not None:
                await bot.send_message(
                    chat_id,
                    "⚠️ یک خطای غیرمنتظره رخ داد. اگر تکرار شد به پشتیبانی اطلاع دهید.",
                )
        except Exception:  # noqa: BLE001
            pass
        return True

    try:
        dp.errors.register(on_error)
    except Exception as exc:  # noqa: BLE001 - نباید راه‌اندازی ربات را متوقف کند
        log.warning("ثبت هندلر خطا ناموفق بود: %s", exc)

    return dp


async def setup_commands(bot: Bot) -> None:
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="شروع / فهرست قرعه‌کشی‌ها"),
            BotCommand(command="my", description="جوایز و کدهای من"),
            BotCommand(command="rules", description="قواعد و شفافیت"),
            BotCommand(command="help", description="راهنما"),
        ]
    )