"""هندلرهای شرکت‌کننده‌ها (کاربران عادی)."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, User

from .. import keyboards, texts
from ..db import Database, LotteryError
from ..utils import is_channel_member

router = Router(name="user")


def _full_name(user: User) -> str:
    return " ".join(part for part in (user.first_name, user.last_name) if part).strip() or "کاربر"


async def _safe_edit(message: Message, text: str, markup=None) -> None:
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


async def _campaign_payload(db: Database, code: str, user: User):
    campaign = await db.campaign_by_code(code)
    if campaign is None:
        return None, None
    joined = await db.is_participating(campaign["id"], user.id)
    return campaign, (texts.campaign_card(campaign, joined), keyboards.campaign(campaign, joined))


async def _send_campaign(message: Message, db: Database, code: str) -> None:
    campaign, payload = await _campaign_payload(db, code, message.from_user)
    if campaign is None:
        await message.answer("❌ این قرعه‌کشی پیدا نشد یا حذف شده است.", reply_markup=keyboards.back_to_menu())
        return
    text, markup = payload
    await message.answer(text, reply_markup=markup)


async def _show_menu(message: Message, db: Database) -> None:
    campaigns = await db.open_campaigns()
    await message.answer(
        texts.welcome(message.from_user.first_name or "دوست عزیز"),
        reply_markup=keyboards.main_menu(campaigns),
    )


async def _attempt_join(bot, db: Database, campaign: dict, user: User) -> tuple[bool, str]:
    if campaign["status"] != "open":
        return False, texts.join_closed()

    channel = campaign.get("required_channel")
    if channel:
        member = await is_channel_member(bot, channel, user.id)
        if member is None:
            return False, texts.membership_unknown()
        if not member:
            return False, texts.must_join_channel(channel)

    try:
        number = await db.join(campaign["id"], user.id, user.username, _full_name(user))
    except LotteryError as exc:
        return False, str(exc)
    return True, texts.join_success(number)


@router.message(CommandStart(deep_link=True))
async def start_deeplink(message: Message, command: CommandObject, db: Database, state: FSMContext) -> None:
    await state.clear()
    payload = (command.args or "").strip()
    code = payload[2:] if payload.startswith("c_") else payload
    await _send_campaign(message, db, code)


@router.message(CommandStart())
async def start_plain(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    await _show_menu(message, db)


@router.message(Command("rules"))
async def cmd_rules(message: Message) -> None:
    await message.answer(texts.rules())


@router.message(Command("help"))
async def cmd_help(message: Message, admin_ids: tuple[int, ...]) -> None:
    await message.answer(
        texts.help_text(message.from_user.id in admin_ids),
    )


@router.message(Command("my"))
async def cmd_my(message: Message, db: Database) -> None:
    await _send_my_prizes(message, db)


@router.callback_query(F.data == "u:menu")
async def cb_menu(callback: CallbackQuery, db: Database) -> None:
    campaigns = await db.open_campaigns()
    await callback.answer()
    await _safe_edit(
        callback.message,
        texts.welcome(callback.from_user.first_name or "دوست عزیز"),
        keyboards.main_menu(campaigns),
    )


@router.callback_query(F.data == "u:list")
async def cb_list(callback: CallbackQuery, db: Database) -> None:
    campaigns = await db.open_campaigns()
    await callback.answer("فهرست بروزرسانی شد ✅")
    await _safe_edit(
        callback.message,
        texts.welcome(callback.from_user.first_name or "دوست عزیز"),
        keyboards.main_menu(campaigns),
    )


@router.callback_query(F.data == "u:noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer("شما ثبت‌نام کرده‌اید ✅")


@router.callback_query(F.data == "u:rules")
async def cb_rules(callback: CallbackQuery) -> None:
    await callback.answer()
    await _safe_edit(callback.message, texts.rules(), keyboards.back_to_menu())


@router.callback_query(F.data.startswith("u:v:"))
async def cb_view(callback: CallbackQuery, db: Database) -> None:
    code = callback.data.split(":", 2)[2]
    campaign, payload = await _campaign_payload(db, code, callback.from_user)
    if campaign is None:
        await callback.answer("قرعه‌کشی پیدا نشد.", show_alert=True)
        return
    await callback.answer()
    text, markup = payload
    await _safe_edit(callback.message, text, markup)


@router.callback_query(F.data.startswith("u:j:"))
async def cb_join(callback: CallbackQuery, db: Database) -> None:
    code = callback.data.split(":", 2)[2]
    campaign = await db.campaign_by_code(code)
    if campaign is None:
        await callback.answer("قرعه‌کشی پیدا نشد.", show_alert=True)
        return

    ok, text = await _attempt_join(callback.bot, db, campaign, callback.from_user)
    if ok:
        await callback.answer("ثبت‌نام شد ✅")
        campaign, payload = await _campaign_payload(db, code, callback.from_user)
        if payload:
            await _safe_edit(callback.message, payload[0], payload[1])
        await callback.message.answer(text)
        return

    await callback.answer("ثبت‌نام انجام نشد", show_alert=True)
    await callback.message.answer(text, reply_markup=keyboards.back_to_menu())


@router.callback_query(F.data.startswith("u:chk:"))
async def cb_check_membership(callback: CallbackQuery, db: Database) -> None:
    code = callback.data.split(":", 2)[2]
    campaign = await db.campaign_by_code(code)
    if campaign is None:
        await callback.answer("قرعه‌کشی پیدا نشد.", show_alert=True)
        return

    channel = campaign.get("required_channel")
    if not channel:
        await callback.answer("این قرعه‌کشی شرط عضویت ندارد.")
    else:
        member = await is_channel_member(callback.bot, channel, callback.from_user.id)
        if member is None:
            await callback.answer()
            await callback.message.answer(texts.membership_unknown(), reply_markup=keyboards.back_to_menu())
            return
        if not member:
            await callback.answer("هنوز عضو کانال نیستید ❌", show_alert=True)
            return

    ok, text = await _attempt_join(callback.bot, db, campaign, callback.from_user)
    if ok:
        await callback.answer("عضویت تایید شد ✅")
        campaign, payload = await _campaign_payload(db, code, callback.from_user)
        if payload:
            await _safe_edit(callback.message, payload[0], payload[1])
        await callback.message.answer(text)
        return

    await callback.answer()
    await callback.message.answer(text, reply_markup=keyboards.back_to_menu())


@router.callback_query(F.data.startswith("u:res:"))
async def cb_results(callback: CallbackQuery, db: Database) -> None:
    code = callback.data.split(":", 2)[2]
    campaign = await db.campaign_by_code(code)
    if campaign is None:
        await callback.answer("قرعه‌کشی پیدا نشد.", show_alert=True)
        return
    winners = await db.results(campaign["id"])
    if not winners:
        await callback.answer("هنوز نتیجه‌ای اعلام نشده است.", show_alert=True)
        return
    await callback.answer()
    await _safe_edit(
        callback.message,
        texts.results_public(campaign, winners),
        keyboards.back_to_menu(),
    )


@router.callback_query(F.data.startswith("u:prize:"))
async def cb_prize(callback: CallbackQuery, db: Database) -> None:
    code = callback.data.split(":", 2)[2]
    campaign = await db.campaign_by_code(code)
    if campaign is None:
        await callback.answer("قرعه‌کشی پیدا نشد.", show_alert=True)
        return
    if campaign["status"] != "drawn":
        await callback.answer("نتیجه این قرعه‌کشی هنوز اعلام نشده است.", show_alert=True)
        return

    result = await db.my_prize(campaign["id"], callback.from_user.id)
    await callback.answer()
    text = texts.my_prize(campaign, result) if result else texts.no_prize(campaign)
    await _safe_edit(callback.message, text, keyboards.back_to_menu())


@router.callback_query(F.data == "u:my")
async def cb_my(callback: CallbackQuery, db: Database) -> None:
    await callback.answer()
    prizes = await db.my_prizes(callback.from_user.id)
    if not prizes:
        await _safe_edit(
            callback.message,
            "🎫 هنوز جایزه‌ای ندارید.\n\nدر قرعه‌کشی‌های فعال شرکت کنید تا شانس خود را امتحان کنید.",
            keyboards.back_to_menu(),
        )
        return
    lines = ["🎫 <b>جوایز من</b>", ""]
    for item in prizes:
        lines.append(
            f"🏆 {texts.esc(item['title'])}\n"
            f"   رتبه {item['rank']} — <code>{texts.esc(item['prize_label'])}</code>"
        )
    await _safe_edit(callback.message, "\n\n".join(lines), keyboards.back_to_menu())


async def _send_my_prizes(message: Message, db: Database) -> None:
    prizes = await db.my_prizes(message.from_user.id)
    if not prizes:
        await message.answer(
            "🎫 هنوز جایزه‌ای ندارید.\n\nاز /start قرعه‌کشی‌های فعال را ببینید.",
            reply_markup=keyboards.back_to_menu(),
        )
        return
    lines = ["🎫 <b>جوایز من</b>", ""]
    for item in prizes:
        lines.append(
            f"🏆 {texts.esc(item['title'])}\n"
            f"   رتبه {item['rank']} — <code>{texts.esc(item['prize_label'])}</code>"
        )
    await message.answer("\n\n".join(lines))


@router.message(F.text & ~F.text.startswith("/"))
async def fallback(message: Message, db: Database) -> None:
    await message.answer(
        "برای دیدن قرعه‌کشی‌های فعال /start را بزنید.",
        reply_markup=keyboards.back_to_menu(),
    )