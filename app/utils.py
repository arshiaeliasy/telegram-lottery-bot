"""توابع کمکی مشترک."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

log = logging.getLogger(__name__)

MEMBERSHIP_OK = {"creator", "administrator", "member"}
_SKIP_WORDS = {"-", "skip", "/skip", "ندارد", "هیچ", "خیر"}


_USERNAME_CACHE: dict[str, str] = {}


async def bot_username(bot: Bot) -> str:
    """یوزرنیم ربات (برای ساخت لینک اختصاصی)، با کش ساده."""
    cache_key = getattr(bot, "token", "") or str(id(bot))
    if cache_key in _USERNAME_CACHE:
        return _USERNAME_CACHE[cache_key]

    try:
        me = await bot.get_me()
    except AttributeError:  # سازگاری با APIهای متفاوت نسخه‌ها
        me = await bot.me()
    _USERNAME_CACHE[cache_key] = me.username or ""
    return _USERNAME_CACHE[cache_key]


async def is_channel_member(bot: Bot, channel: str, user_id: int) -> bool | None:
    """بررسی عضویت کاربر در کانال.

    ``None`` یعنی بررسی ممکن نبود (مثلاً ربات ادمین کانال نیست).
    """
    if not channel:
        return True
    try:
        member = await bot.get_chat_member(chat_id=channel, user_id=user_id)
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        log.warning("membership check failed for %s in %s: %s", user_id, channel, exc)
        return None

    status = getattr(member, "status", None)
    if status in MEMBERSHIP_OK:
        return True
    if status == "restricted":
        return bool(getattr(member, "is_member", False))
    return False


def normalize_channel(raw: str) -> str | None:
    """ورودی ادمین را به آیدی قابل استفاده برای getChatMember تبدیل می‌کند."""
    value = (raw or "").strip()
    if not value or value.lower() in _SKIP_WORDS:
        return None
    value = value.replace("https://t.me/", "@").replace("http://t.me/", "@")
    value = value.replace("https://telegram.me/", "@").replace("t.me/", "@")
    value = value.strip()
    if value.startswith("@"):
        return value
    if value.lstrip("-").isdigit():
        return value
    return f"@{value}"


def parse_prizes(raw: str, limit: int = 1000) -> list[str]:
    """هر خط ورودی = یک جایزه/کد. خطوط تکراری حذف می‌شوند."""
    seen: set[str] = set()
    prizes: list[str] = []
    for line in raw.splitlines():
        item = line.strip()
        if not item:
            continue
        if item[:2] in {"- ", "* ", "• ", "– "}:
            item = item[2:].strip()
        item = item.strip("\"'` ")
        if not item or item in seen:
            continue
        seen.add(item)
        prizes.append(item[:200])
        if len(prizes) >= limit:
            break
    return prizes


def deep_link(username: str, code: str) -> str:
    return f"https://t.me/{username}?start=c_{code}"


async def notify_admins(bot: Bot, admin_ids: tuple[int, ...], text: str) -> None:
    for admin_id in admin_ids:
        try:
            await bot.send_message(admin_id, text)
        except Exception as exc:  # noqa: BLE001 - نباید اجرای ربات را متوقف کند
            log.warning("notify admin %s failed: %s", admin_id, exc)