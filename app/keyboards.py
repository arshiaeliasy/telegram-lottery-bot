"""کیبوردهای اینلاین."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from . import texts


def _channel_url(channel: str) -> str | None:
    channel = (channel or "").strip()
    if not channel:
        return None
    if channel.startswith("http://") or channel.startswith("https://"):
        return channel
    if channel.startswith("@"):
        return f"https://t.me/{channel[1:]}"
    if channel.startswith("t.me/"):
        return f"https://{channel}"
    return None


def main_menu(campaigns: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for campaign in campaigns[:8]:
        kb.button(
            text=f"🎁 {campaign['title'][:40]}",
            callback_data=f"u:v:{campaign['code']}",
        )
    kb.button(text="🔄 بروزرسانی فهرست", callback_data="u:list")
    kb.button(text="🎫 جوایز من", callback_data="u:my")
    kb.button(text="📜 قواعد و شفافیت", callback_data="u:rules")
    kb.adjust(1)
    return kb.as_markup()


def campaign(campaign: dict, joined: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    code = campaign["code"]
    status = campaign["status"]

    if status == "open" and not joined:
        kb.button(text="🎟 شرکت در قرعه‌کشی", callback_data=f"u:j:{code}")

    channel_url = _channel_url(campaign.get("required_channel") or "")
    if channel_url and not joined:
        kb.button(text="📣 عضویت در کانال", url=channel_url)
        if status == "open":
            kb.button(text="🔄 بررسی عضویت", callback_data=f"u:chk:{code}")

    if joined:
        kb.button(text="✅ شما ثبت‌نام کرده‌اید", callback_data="u:noop")

    if status == "drawn":
        kb.button(text="🏆 مشاهده نتایج", callback_data=f"u:res:{code}")
        kb.button(text="🎁 جایزه من", callback_data=f"u:prize:{code}")

    kb.button(text="🔙 بازگشت", callback_data="u:menu")
    kb.adjust(1)
    return kb.as_markup()


def back_to_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🔙 بازگشت", callback_data="u:menu")
    return kb.as_markup()


def admin_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ قرعه‌کشی جدید", callback_data="a:new")
    kb.button(text="📋 فهرست قرعه‌کشی‌ها", callback_data="a:list")
    kb.button(text="📊 آمار", callback_data="a:stats")
    kb.button(text="💾 دریافت بکاپ دیتابیس", callback_data="a:backup")
    kb.adjust(1)
    return kb.as_markup()


def admin_campaigns(campaigns: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for campaign in campaigns[:15]:
        icon = texts.STATUS_ICON.get(campaign["status"], "❔")
        kb.button(
            text=f"{icon} {campaign['title'][:32]} ({campaign['participants']} نفر)",
            callback_data=f"a:c:{campaign['id']}",
        )
    kb.button(text="🔙 پنل مدیریت", callback_data="a:menu")
    kb.adjust(1)
    return kb.as_markup()


def admin_campaign(campaign: dict) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    cid = campaign["id"]
    status = campaign["status"]

    if status in ("draft", "closed"):
        kb.button(text="🟢 شروع / بازکردن ثبت‌نام", callback_data=f"a:open:{cid}")
    if status == "open":
        kb.button(text="🔒 بستن ثبت‌نام و قفل لیست", callback_data=f"a:close:{cid}")
    if status != "drawn":
        kb.button(text="🎁 افزودن جایزه/کد", callback_data=f"a:addp:{cid}")
    if status == "closed":
        kb.button(text="🎲 اجرای قرعه‌کشی", callback_data=f"a:draw:{cid}")
    if status == "drawn":
        kb.button(text="🏆 نمایش برندگان", callback_data=f"a:show:{cid}")
        kb.button(text="🎬 متن اعلام نتایج", callback_data=f"a:ann:{cid}")
        kb.button(text="🧾 فایل اثبات (JSON)", callback_data=f"a:proof:{cid}")
        kb.button(text="🔁 قرعه‌کشی مجدد با بذر جدید", callback_data=f"a:reset:{cid}")
    kb.button(text="📥 CSV شرکت‌کننده‌ها", callback_data=f"a:csvp:{cid}")
    if status == "drawn":
        kb.button(text="📥 CSV برندگان و کدها", callback_data=f"a:csvw:{cid}")
    kb.button(text="🗑 حذف قرعه‌کشی", callback_data=f"a:del:{cid}")
    kb.button(text="🔙 فهرست", callback_data="a:list")
    kb.adjust(1)
    return kb.as_markup()


def confirm(action: str, campaign_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ بله، انجام بده", callback_data=f"a:{action}q:{campaign_id}")
    kb.button(text="❌ انصراف", callback_data=f"a:c:{campaign_id}")
    kb.adjust(1)
    return kb.as_markup()


def cancel_wizard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ لغو", callback_data="a:cancel")
    return kb.as_markup()