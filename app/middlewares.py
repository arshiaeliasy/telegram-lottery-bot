"""میان‌افزارهای مشترک: تزریق وابستگی و محدودیت نرخ درخواست."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject


class InjectMiddleware(BaseMiddleware):
    """وارد کردن دیتابیس/تنظیمات به هندلرها (data["db"] و ...)."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__()
        self._data = kwargs

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data.update(self._data)
        return await handler(event, data)


class ThrottleMiddleware(BaseMiddleware):
    """جلوگیری از اسپم: حداکثر ``limit`` درخواست در ``window`` ثانیه برای هر کاربر."""

    def __init__(self, limit: int = 15, window: float = 10.0) -> None:
        super().__init__()
        self.limit = max(2, limit)
        self.window = max(1.0, window)
        self._hits: dict[int, deque[float]] = defaultdict(deque)

    def _too_fast(self, user_id: int) -> bool:
        now = time.monotonic()
        hits = self._hits[user_id]
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return True
        hits.append(now)
        return False

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        if user is None:
            return await handler(event, data)

        if len(self._hits) > 5000:
            self._hits.clear()

        if self._too_fast(user.id):
            if isinstance(event, CallbackQuery):
                await event.answer("⏳ کمی آرام‌تر! چند لحظه صبر کنید.", show_alert=False)
            elif isinstance(event, Message):
                await event.answer("⏳ کمی آرام‌تر! چند لحظه صبر کنید.")
            return None

        return await handler(event, data)