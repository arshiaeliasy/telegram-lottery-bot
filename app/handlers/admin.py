"""پنل مدیریت: ساخت کمپین، مدیریت جوایز، اجرای قرعه‌کشی و خروجی‌ها."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from .. import keyboards, texts
from ..db import Database, LotteryError
from ..states import AddPrizes, NewCampaign
from ..utils import bot_username, deep_link, normalize_channel, parse_prizes

router = Router(name="admin")
log = logging.getLogger(__name__)

MAX_PRIZES_PER_INPUT = 1000


async def _safe_edit(message: Message, text: str, markup=None) -> None:
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


async def _card_text(bot: Bot, db: Database, campaign_id: int) -> tuple[dict, str, object]:
    campaign = await db.campaign(campaign_id)
    if campaign is None:
        raise LotteryError("کمپین یافت نشد.")
    username = await bot_username(bot)
    link = deep_link(username, campaign["code"])
    return campaign, texts.admin_campaign_card(campaign, link), keyboards.admin_campaign(campaign)


async def _send_card(message: Message, bot: Bot, db: Database, campaign_id: int) -> None:
    campaign, text, markup = await _card_text(bot, db, campaign_id)
    await message.answer(text, reply_markup=markup)


# ---------------------------------------------------------------- entry point


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.admin_panel(), reply_markup=keyboards.admin_menu())


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("عملیات لغو شد.", reply_markup=keyboards.admin_menu())


@router.callback_query(F.data == "a:menu")
async def cb_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    await _safe_edit(callback.message, texts.admin_panel(), keyboards.admin_menu())


@router.callback_query(F.data == "a:cancel")
async def cb_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("لغو شد")
    await _safe_edit(callback.message, texts.admin_panel(), keyboards.admin_menu())


# ------------------------------------------------------------------ campaigns


@router.callback_query(F.data == "a:list")
async def cb_list(callback: CallbackQuery, db: Database) -> None:
    campaigns = await db.list_campaigns(limit=15)
    await callback.answer()
    if not campaigns:
        await _safe_edit(
            callback.message,
            "📋 هنوز قرعه‌کشی‌ای ساخته نشده است.",
            keyboards.admin_menu(),
        )
        return
    await _safe_edit(
        callback.message,
        "📋 <b>قرعه‌کشی‌ها</b>\n\nبرای مدیریت هر مورد روی آن بزنید.",
        keyboards.admin_campaigns(campaigns),
    )


@router.callback_query(F.data.startswith("a:c:"))
async def cb_campaign(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    try:
        campaign, text, markup = await _card_text(callback.bot, db, campaign_id)
    except LotteryError:
        await callback.answer("پیدا نشد.", show_alert=True)
        return
    await callback.answer()
    await _safe_edit(callback.message, text, markup)


@router.callback_query(F.data.startswith("a:open:"))
async def cb_open(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    try:
        await db.open_registration(campaign_id)
    except LotteryError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("ثبت‌نام باز شد ✅")
    campaign, text, markup = await _card_text(callback.bot, db, campaign_id)
    await _safe_edit(callback.message, text, markup)


@router.callback_query(F.data.startswith("a:close:"))
async def cb_close(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    try:
        campaign = await db.close_registration(campaign_id)
    except LotteryError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("لیست قفل شد 🔒")
    _, text, markup = await _card_text(callback.bot, db, campaign_id)
    await _safe_edit(callback.message, text, markup)
    await callback.message.answer(
        f"🔒 لیست {campaign['participants']} شرکت‌کننده قفل شد.\n"
        f"اثر انگشت لیست (SHA-256):\n<code>{campaign['entries_hash']}</code>"
    )


# ----------------------------------------------------------------------- draw


@router.callback_query(F.data.startswith("a:draw:"))
async def cb_draw_confirm(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    campaign = await db.campaign(campaign_id)
    if campaign is None:
        await callback.answer("پیدا نشد.", show_alert=True)
        return
    await callback.answer()
    await _safe_edit(
        callback.message,
        f"🎲 <b>اجرای قرعه‌کشی</b>\n\n"
        f"«{texts.esc(campaign['title'])}»\n"
        f"👥 شرکت‌کننده: {campaign['participants']}\n"
        f"🎁 جایزه: {campaign['prizes']}\n\n"
        "آیا مطمئنید؟ بعد از این مرحله نتیجه نهایی می‌شود و بذر افشا می‌گردد.",
        keyboards.confirm("draw", campaign_id),
    )


@router.callback_query(F.data.startswith("a:drawq:"))
async def cb_draw(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    await callback.answer("در حال قرعه‌کشی…")
    try:
        result = await db.draw(campaign_id)
    except LotteryError as exc:
        await callback.message.answer(f"⚠️ {exc}")
        return

    campaign = result["campaign"]
    winners = result["winners"]

    delivered = 0
    failed = 0
    for winner in winners:
        try:
            await callback.bot.send_message(
                winner["user_id"],
                texts.my_prize(campaign, {"rank": winner["rank"], "prize_label": winner["prize"]}),
            )
            delivered += 1
        except Exception as exc:  # noqa: BLE001
            failed += 1
            log.warning("deliver prize to %s failed: %s", winner["user_id"], exc)

    await _safe_edit(callback.message, texts.admin_winners(campaign, winners), keyboards.admin_campaign(campaign))
    if failed:
        await callback.message.answer(
            f"📦 جایزه {delivered} نفر ارسال شد، {failed} نفر دریافت نکردند "
            "(ربات را بلاک کرده‌اند یا آیدی‌شان در دسترس نیست).\n"
            "کدهای این افراد در CSV برندگان موجود است."
        )
    else:
        await callback.message.answer(f"📦 جایزه برای هر {delivered} برنده در چت ربات ارسال شد.")


@router.callback_query(F.data.startswith("a:reset:"))
async def cb_reset_confirm(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    await callback.answer()
    await _safe_edit(
        callback.message,
        "🔁 <b>قرعه‌کشی مجدد</b>\n\n"
        "نتایج فعلی حذف می‌شود و یک بذر جدید ساخته و هش آن منتشر می‌شود. "
        "این کار فقط وقتی منطقی است که قرعه‌کشی به‌دلیل مشکل فنی باطل شده باشد.\n\n"
        "ادامه می‌دهید؟",
        keyboards.confirm("reset", campaign_id),
    )


@router.callback_query(F.data.startswith("a:resetq:"))
async def cb_reset(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    try:
        await db.reset_draw(campaign_id)
    except LotteryError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("بذر جدید صادر شد 🔁")
    _, text, markup = await _card_text(callback.bot, db, campaign_id)
    await _safe_edit(callback.message, text, markup)


@router.callback_query(F.data.startswith("a:del:"))
async def cb_delete_confirm(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    campaign = await db.campaign(campaign_id)
    if campaign is None:
        await callback.answer("پیدا نشد.", show_alert=True)
        return
    await callback.answer()
    await _safe_edit(
        callback.message,
        f"🗑 <b>حذف «{texts.esc(campaign['title'])}»</b>\n\n"
        "همه شرکت‌کننده‌ها، جوایز و نتایج این قرعه‌کشی حذف می‌شود. "
        "این کار قابل بازگشت نیست.\n\nمطمئنید؟",
        keyboards.confirm("del", campaign_id),
    )


@router.callback_query(F.data.startswith("a:delq:"))
async def cb_delete(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    await db.delete_campaign(campaign_id)
    await callback.answer("حذف شد 🗑")
    campaigns = await db.list_campaigns(limit=15)
    await _safe_edit(
        callback.message,
        "🗑 قرعه‌کشی حذف شد.\n\n📋 فهرست باقی‌مانده:",
        keyboards.admin_campaigns(campaigns) if campaigns else keyboards.admin_menu(),
    )


# ------------------------------------------------------------- show / export


@router.callback_query(F.data.startswith("a:show:"))
async def cb_show(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    campaign = await db.campaign(campaign_id)
    if campaign is None:
        await callback.answer("پیدا نشد.", show_alert=True)
        return
    winners = await db.results(campaign_id)
    if not winners:
        await callback.answer("نتیجه‌ای ثبت نشده است.", show_alert=True)
        return
    await callback.answer()
    await _safe_edit(callback.message, texts.admin_winners(campaign, winners), keyboards.admin_campaign(campaign))


async def _send_document(callback: CallbackQuery, data: bytes, filename: str, caption: str) -> None:
    await callback.message.answer_document(
        BufferedInputFile(data, filename=filename),
        caption=caption,
    )


@router.callback_query(F.data.startswith("a:csvp:"))
async def cb_csv_participants(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    campaign = await db.campaign(campaign_id)
    if campaign is None:
        await callback.answer("پیدا نشد.", show_alert=True)
        return
    await callback.answer()
    data = await db.participants_csv(campaign_id)
    await _send_document(
        callback,
        data,
        f"participants-{campaign['code']}.csv",
        f"📥 شرکت‌کننده‌های «{campaign['title']}» — {campaign['participants']} نفر",
    )


@router.callback_query(F.data.startswith("a:csvw:"))
async def cb_csv_winners(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    campaign = await db.campaign(campaign_id)
    if campaign is None:
        await callback.answer("پیدا نشد.", show_alert=True)
        return
    await callback.answer()
    data = await db.winners_csv(campaign_id)
    await _send_document(
        callback,
        data,
        f"winners-{campaign['code']}.csv",
        f"📥 برندگان و کدهای «{campaign['title']}»",
    )


@router.callback_query(F.data.startswith("a:proof:"))
async def cb_proof(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    campaign = await db.campaign(campaign_id)
    if campaign is None:
        await callback.answer("پیدا نشد.", show_alert=True)
        return
    await callback.answer()
    data = await db.proof_json(campaign_id)
    await _send_document(
        callback,
        data,
        f"proof-{campaign['code']}.json",
        "🧾 فایل اثبات — با دستور زیر بررسی کنید:\n"
        f"python verify.py proof-{campaign['code']}.json",
    )


@router.callback_query(F.data.startswith("a:ann:"))
async def cb_announce(callback: CallbackQuery, db: Database) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    campaign = await db.campaign(campaign_id)
    if campaign is None:
        await callback.answer("پیدا نشد.", show_alert=True)
        return
    winners = await db.results(campaign_id)
    if not winners:
        await callback.answer("نتیجه‌ای ثبت نشده است.", show_alert=True)
        return
    await callback.answer()
    await callback.message.answer(
        "📢 متن آماده انتشار در کانال/اینستاگرام:\n\n" + texts.announce(campaign, winners),
    )


@router.callback_query(F.data == "a:stats")
async def cb_stats(callback: CallbackQuery, db: Database) -> None:
    stats = await db.stats()
    await callback.answer()
    await _safe_edit(callback.message, texts.stats_text(stats), keyboards.admin_menu())


@router.callback_query(F.data == "a:backup")
async def cb_backup(callback: CallbackQuery, db: Database) -> None:
    await callback.answer("در حال ساخت بکاپ…")
    data = await db.backup_bytes()
    await callback.message.answer_document(
        BufferedInputFile(data, filename="lottery-backup.db"),
        caption="💾 بکاپ دیتابیس. این فایل تمام اطلاعات قرعه‌کشی‌ها و کدهاست؛ جای امنی نگه دارید.",
    )


# ------------------------------------------------------------ new campaign FSM


@router.callback_query(F.data == "a:new")
async def cb_new(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(NewCampaign.title)
    await callback.answer()
    await _safe_edit(
        callback.message,
        "➕ <b>ساخت قرعه‌کشی جدید</b>\n\n"
        "1️⃣ عنوان قرعه‌کشی را بفرستید. (بین ۳ تا ۸۰ کاراکتر)\n\n"
        "برای لغو: /cancel",
        keyboards.cancel_wizard(),
    )


@router.message(NewCampaign.title)
async def step_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not (3 <= len(title) <= 80):
        await message.answer("⚠️ عنوان باید بین ۳ تا ۸۰ کاراکتر باشد. دوباره بفرستید.")
        return
    await state.update_data(title=title)
    await state.set_state(NewCampaign.description)
    await message.answer(
        "2️⃣ توضیحات قرعه‌کشی (شرایط، زمان اعلام نتایج و …).\n\n"
        "اگر توضیحی نمی‌خواهید /skip را بفرستید."
    )


@router.message(NewCampaign.description)
async def step_description(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    description = "" if raw.lower() in {"/skip", "skip"} else raw
    if len(description) > 800:
        await message.answer("⚠️ توضیحات حداکثر ۸۰۰ کاراکتر باشد.")
        return
    await state.update_data(description=description)
    await state.set_state(NewCampaign.channel)
    await message.answer(
        "3️⃣ اگر شرکت‌کننده باید عضو کانال/گروهی باشد، آیدی آن را بفرستید "
        "(مثلاً <code>@mychannel</code>).\n\n"
        "⚠️ ربات باید در آن کانال <b>ادمین</b> باشد تا بتواند عضویت را بررسی کند.\n\n"
        "اگر شرط عضویت ندارید /skip را بفرستید."
    )


@router.message(NewCampaign.channel)
async def step_channel(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    channel = normalize_channel(raw)
    if channel:
        try:
            await message.bot.get_chat(channel)
            member = await message.bot.get_chat_member(channel, message.bot.id)
            if getattr(member, "status", "") not in {"creator", "administrator"}:
                raise ValueError("bot is not admin")
        except Exception:  # noqa: BLE001
            await message.answer(
                "⚠️ به این کانال دسترسی ندارم.\n"
                "ربات را ادمین کانال کنید و دوباره آیدی را بفرستید، یا /skip بزنید.\n"
                f"آیدی ورودی: <code>{texts.esc(raw)}</code>"
            )
            return
    await state.update_data(channel=channel)
    await state.set_state(NewCampaign.prizes)
    await message.answer(
        "4️⃣ جوایز را بفرستید.\n\n"
        "🎁 <b>هر خط = یک جایزه</b> و به ترتیب به برنده‌های رتبه ۱، ۲، ۳ … تعلق می‌گیرد.\n"
        "برای هر جایزه می‌توانید یک کد، یک مبلغ یا یک توضیح بنویسید. مثال:\n\n"
        "<code>ABCD-1234-KHODRO\nABCD-5678-KHODRO\nاشتراک ۱ ماهه</code>\n\n"
        "حداکثر ۱۰۰۰ جایزه در هر ارسال."
    )


@router.message(NewCampaign.prizes)
async def step_prizes(message: Message, state: FSMContext) -> None:
    prizes = parse_prizes(message.text or "", limit=MAX_PRIZES_PER_INPUT)
    if not prizes:
        await message.answer("⚠️ حداقل یک جایزه لازم است. خط‌ها را دوباره بفرستید.")
        return
    await state.update_data(prizes=prizes)
    await state.set_state(NewCampaign.confirm)

    data = await state.get_data()
    preview = "\n".join(f"• {texts.esc(p)}" for p in prizes[:5])
    more = "\n…" if len(prizes) > 5 else ""
    await message.answer(
        "📋 <b>پیش‌نمایش قرعه‌کشی</b>\n\n"
        f"🏷 عنوان: {texts.esc(data['title'])}\n"
        f"📝 توضیحات: {texts.esc(data.get('description') or '—')}\n"
        f"📣 شرط عضویت: {texts.esc(data.get('channel') or 'ندارد')}\n"
        f"🎁 تعداد جوایز: {len(prizes)}\n\n"
        f"{preview}{more}\n\n"
        "ثبت شود؟",
        reply_markup=keyboards.cancel_wizard(),
    )
    await message.answer("👇 تایید نهایی", reply_markup=keyboards.confirm("create", 0))


@router.message(NewCampaign.confirm)
async def step_confirm(message: Message) -> None:
    await message.answer(
        "برای ثبت نهایی، دکمه «✅ بله، انجام بده» را بزنید.\n"
        "برای انصراف /cancel را بفرستید."
    )


@router.callback_query(F.data.startswith("a:createq:"))
async def cb_create(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("title") or not data.get("prizes"):
        await callback.answer("اطلاعات ناقص است؛ از /admin شروع کنید.", show_alert=True)
        await state.clear()
        return

    campaign = await db.create_campaign(
        title=data["title"],
        description=data.get("description") or "",
        required_channel=data.get("channel"),
        created_by=callback.from_user.id,
    )
    added, skipped, total = await db.add_prizes(campaign["id"], data["prizes"])
    await state.clear()
    await callback.answer("ساخته شد ✅")

    _, text, markup = await _card_text(callback.bot, db, campaign["id"])
    await _safe_edit(callback.message, text, markup)
    note = f"🎁 {added} جایزه ثبت شد."
    if skipped:
        note += f" ({skipped} مورد تکراری نادیده گرفته شد.)"
    await callback.message.answer(
        f"{note}\n\nهمین حالا می‌توانید با دکمه «🟢 شروع ثبت‌نام» قرعه‌کشی را فعال کنید."
    )


# ---------------------------------------------------------------- add prizes FSM


@router.callback_query(F.data.startswith("a:addp:"))
async def cb_addp(callback: CallbackQuery, state: FSMContext) -> None:
    campaign_id = int(callback.data.split(":", 2)[2])
    await state.clear()
    await state.update_data(campaign_id=campaign_id)
    await state.set_state(AddPrizes.prizes)
    await callback.answer()
    await _safe_edit(
        callback.message,
        "🎁 جوایز/کدهای جدید را بفرستید؛ <b>هر خط یک جایزه</b>.\n\n"
        "کدهای تکراری نادیده گرفته می‌شوند.",
        keyboards.cancel_wizard(),
    )


@router.message(AddPrizes.prizes)
async def step_add_prizes(message: Message, db: Database, state: FSMContext) -> None:
    data = await state.get_data()
    campaign_id = int(data.get("campaign_id", 0))
    prizes = parse_prizes(message.text or "", limit=MAX_PRIZES_PER_INPUT)
    if not prizes:
        await message.answer("⚠️ حداقل یک جایزه بفرستید.")
        return
    try:
        added, skipped, total = await db.add_prizes(campaign_id, prizes)
    except LotteryError as exc:
        await message.answer(f"⚠️ {exc}")
        await state.clear()
        return
    await state.clear()
    await message.answer(f"✅ {added} جایزه اضافه شد. جمع جوایز: {total}" + (f" (تکراری: {skipped})" if skipped else ""))
    await _send_card(message, message.bot, db, campaign_id)