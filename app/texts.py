"""متن‌های فارسی رابط کاربری.

همه‌ی متن‌ها یک‌جا هستند تا تغییر لحن/واژه‌ها برای کارفرما ساده باشد.
"""

from __future__ import annotations

import html

STATUS_FA = {
    "draft": "پیش‌نویس (ثبت‌نام بسته)",
    "open": "ثبت‌نام باز است",
    "closed": "لیست قفل شده — آماده قرعه‌کشی",
    "drawn": "قرعه‌کشی انجام شده",
    "cancelled": "لغو شده",
}

STATUS_ICON = {
    "draft": "📝",
    "open": "🟢",
    "closed": "🔒",
    "drawn": "🏆",
    "cancelled": "⛔",
}

MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def esc(value: object) -> str:
    return html.escape(str(value or ""), quote=False)


def mask_name(full_name: str) -> str:
    parts = [p for p in (full_name or "").split() if p]
    if not parts:
        return "شرکت‌کننده"
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[-1][0]}."


def prize_of(winner: dict) -> str:
    """جایزه را از هر دو شکل رکورد (نتیجه قرعه‌کشی یا ردیف results) می‌خواند."""
    return str(winner.get("prize") or winner.get("prize_label") or "")


def welcome(first_name: str) -> str:
    return (
        f"👋 سلام <b>{esc(first_name)}</b>!\n\n"
        "به ربات قرعه‌کشی خوش آمدید.\n\n"
        "🎯 از دکمه «قرعه‌کشی‌های فعال» یک قرعه‌کشی را انتخاب کنید یا لینک "
        "اختصاصی هر قرعه‌کشی را از برگزارکننده بگیرید.\n\n"
        "🔐 همه قرعه‌کشی‌ها <b>قابل اثبات</b> هستند: هش بذر پیش از قرعه‌کشی اعلام "
        "و بذر پس از آن افشا می‌شود، پس هیچ‌کس نمی‌تواند نتیجه را دستکاری کند."
    )


def rules() -> str:
    return (
        "📜 <b>قواعد و شفافیت قرعه‌کشی</b>\n\n"
        "1️⃣ هر نفر در هر قرعه‌کشی فقط یک بار ثبت‌نام می‌کند (شناسه تلگرام یکتا).\n"
        "2️⃣ هر جایزه/کد فقط یک بار و به یک نفر تخصیص می‌یابد.\n"
        "3️⃣ قبل از قرعه‌کشی، لیست شرکت‌کننده‌ها «قفل» می‌شود و اثری انگشت "
        "(SHA-256) از آن منتشر می‌شود.\n"
        "4️⃣ انتخاب برنده‌ها با بذر تصادفی ۲۵۶ بیتی انجام می‌شود که هش آن "
        "<i>قبل</i> از قرعه‌کشی اعلام شده است.\n"
        "5️⃣ بلافاصله بعد از قرعه‌کشی، بذر افشا می‌شود؛ هر کسی می‌تواند با "
        "اسکریپت <code>verify.py</code> نتیجه را بازتولید کند.\n\n"
        "نتیجه: نه برگزارکننده و نه ربات نمی‌توانند برنده‌ها را از پیش مشخص کنند."
    )


def campaign_card(campaign: dict, joined: bool) -> str:
    icon = STATUS_ICON.get(campaign["status"], "❔")
    lines = [
        f"{icon} <b>{esc(campaign['title'])}</b>",
        "",
    ]
    if campaign["description"]:
        lines += [esc(campaign["description"]), ""]
    lines += [
        f"🎁 تعداد جوایز: <b>{campaign['prizes']}</b>",
        f"👥 شرکت‌کننده‌ها: <b>{campaign['participants']}</b>",
        f"📌 وضعیت: {STATUS_FA.get(campaign['status'], campaign['status'])}",
    ]
    if campaign.get("required_channel"):
        lines.append(f"📣 عضویت الزامی در: {esc(campaign['required_channel'])}")
    if campaign.get("entries_hash"):
        lines += ["", f"🧾 هش لیست (SHA-256):\n<code>{campaign['entries_hash']}</code>"]
    if joined:
        lines += ["", "✅ شما در این قرعه‌کشی ثبت‌نام کرده‌اید."]
    return "\n".join(lines)


def join_success(entry_number: int) -> str:
    return (
        "✅ <b>ثبت‌نام شما انجام شد.</b>\n\n"
        f"🎫 شماره ورود شما: <b>#{entry_number}</b>\n\n"
        "منتظر اعلام نتایج باشید. اگر برنده شوید، کد/جایزه همین‌جا برایتان ارسال می‌شود."
    )


def already_joined() -> str:
    return "⚠️ شما قبلاً در این قرعه‌کشی ثبت‌نام کرده‌اید. هر نفر فقط یک شانس دارد."


def join_closed() -> str:
    return "⛔ ثبت‌نام این قرعه‌کشی باز نیست."


def must_join_channel(channel: str) -> str:
    return (
        f"📣 برای شرکت در این قرعه‌کشی باید عضو {esc(channel)} باشید.\n\n"
        "عضو شوید و بعد دکمه «🔄 بررسی عضویت» را بزنید."
    )


def membership_unknown() -> str:
    return (
        "⚠️ الان نمی‌توانیم عضویت شما را بررسی کنیم "
        "(ربات دسترسی لازم به کانال را ندارد).\n"
        "لطفاً چند دقیقه بعد دوباره تلاش کنید یا به پشتیبانی اطلاع دهید."
    )


def results_public(campaign: dict, winners: list[dict]) -> str:
    if not winners:
        return "هنوز نتیجه‌ای برای این قرعه‌کشی ثبت نشده است."
    lines = [
        f"🏆 <b>نتایج قرعه‌کشی «{esc(campaign['title'])}»</b>",
        "",
        f"👥 شرکت‌کننده‌ها: {campaign['participants']} — 🎁 برنده‌ها: {len(winners)}",
        "",
    ]
    for winner in winners:
        medal = MEDALS.get(winner["rank"], f"{winner['rank']}.")
        name = mask_name(winner.get("full_name", ""))
        # محتوای جایزه عمداً عمومی نمایش داده نمی‌شود؛ ممکن است «کد» محرمانه باشد.
        lines.append(f"{medal} {esc(name)}")
    lines += [
        "",
        f"🔐 هش بذر: <code>{campaign['seed_hash']}</code>",
    ]
    if campaign.get("entries_hash"):
        lines.append(f"🧾 هش لیست: <code>{campaign['entries_hash']}</code>")
    lines += ["", "🎁 کد/جایزه هر برنده به‌صورت خصوصی در همین ربات تحویل داده شده است."]
    return "\n".join(lines)


def my_prize(campaign: dict, result: dict) -> str:
    return (
        "🎉 <b>تبریک! شما برنده شدید.</b>\n\n"
        f"🏆 قرعه‌کشی: <b>{esc(campaign['title'])}</b>\n"
        f"🧾 رتبه: {result['rank']}\n"
        f"🎁 جایزه شما:\n<code>{esc(result['prize_label'])}</code>\n\n"
        "این پیام را نگه دارید. جایزه شما مخصوص خودتان است."
    )


def no_prize(campaign: dict) -> str:
    return (
        f"🍀 متأسفانه در قرعه‌کشی «{esc(campaign['title'])}» برنده نشدید.\n\n"
        "در قرعه‌کشی‌های بعدی شانس خود را امتحان کنید."
    )


def announce(campaign: dict, winners: list[dict]) -> str:
    lines = [
        f"🏆 نتایج قرعه‌کشی «{campaign['title']}»",
        "",
        f"👥 تعداد شرکت‌کننده: {campaign['participants']}",
        f"🎁 تعداد برنده: {len(winners)}",
        "",
    ]
    for winner in winners:
        username = f" (@{esc(winner.get('username'))})" if winner.get("username") else ""
        lines.append(
            f"{winner['rank']}. {esc(winner.get('full_name') or 'شرکت‌کننده')}{username} — "
            f"<code>{esc(prize_of(winner))}</code>"
        )
    lines += [
        "",
        "— — — شفافیت — — —",
        f"هش بذر (اعلام‌شده قبل از قرعه‌کشی): <code>{esc(campaign['seed_hash'])}</code>",
    ]
    if campaign.get("entries_hash"):
        lines.append(f"هش لیست شرکت‌کننده‌ها: <code>{esc(campaign['entries_hash'])}</code>")
    lines += [
        f"بذر افشاشده: <code>{esc(campaign['seed'])}</code>",
        "",
        "هر کسی می‌تواند با اسکریپت verify.py و فایل اثبات، همین نتیجه را بازتولید کند.",
    ]
    return "\n".join(lines)


def admin_panel() -> str:
    return (
        "🛠 <b>پنل مدیریت</b>\n\n"
        "از دکمه‌های زیر برای ساخت و مدیریت قرعه‌کشی استفاده کنید.\n\n"
        "🔹 برای هر قرعه‌کشی یک لینک اختصاصی ساخته می‌شود که با آن شرکت‌کننده‌ها "
        "وارد ربات می‌شوند."
    )


def admin_campaign_card(campaign: dict, deep_link: str) -> str:
    lines = [
        f"{STATUS_ICON.get(campaign['status'], '❔')} <b>{esc(campaign['title'])}</b>",
        "",
        f"📌 وضعیت: {STATUS_FA.get(campaign['status'], campaign['status'])}",
        f"🎁 جوایز: {campaign['prizes']}   👥 شرکت‌کننده: {campaign['participants']}",
        "",
        f"🔗 لینک اختصاصی:\n<code>{esc(deep_link)}</code>",
        f"🆔 کد کمپین: <code>{campaign['code']}</code>",
        "",
        f"🔐 هش بذر (قابل انتشار قبل از قرعه‌کشی):\n<code>{campaign['seed_hash']}</code>",
    ]
    if campaign.get("entries_hash"):
        lines += ["", f"🧾 هش لیست قفل‌شده:\n<code>{campaign['entries_hash']}</code>"]
    if campaign["status"] == "drawn":
        lines += ["", f"🔓 بذر افشاشده:\n<code>{campaign['seed']}</code>"]
    return "\n".join(lines)


def admin_winners(campaign: dict, winners: list[dict]) -> str:
    lines = [
        f"🏆 <b>برندگان «{esc(campaign['title'])}»</b>",
        "",
    ]
    for winner in winners:
        username = f" (@{winner.get('username')})" if winner.get("username") else ""
        lines.append(
            f"{winner['rank']}. <b>{esc(winner.get('full_name') or 'شرکت‌کننده')}</b>"
            f"{esc(username)} — <code>{esc(prize_of(winner))}</code>"
        )
    lines += [
        "",
        f"🔓 بذر: <code>{campaign['seed']}</code>",
        f"🔐 هش بذر: <code>{campaign['seed_hash']}</code>",
        "",
        "برای شفافیت، فایل اثبات را هم می‌توانید دریافت و منتشر کنید.",
    ]
    return "\n".join(lines)


def stats_text(stats: dict) -> str:
    return (
        "📊 <b>آمار کلی</b>\n\n"
        f"🎯 تعداد قرعه‌کشی‌ها: {stats.get('campaigns', 0)}\n"
        f"🟢 در حال ثبت‌نام: {stats.get('open', 0)}\n"
        f"🏆 انجام‌شده: {stats.get('drawn', 0)}\n"
        f"👥 کل ثبت‌نام‌ها: {stats.get('participants', 0)}\n"
        f"🎁 کل جوایز: {stats.get('prizes', 0)}\n"
        f"👑 برندگان: {stats.get('winners', 0)}\n"
        f"📦 تحویل‌شده: {stats.get('delivered', 0)}"
    )


def help_text(is_admin: bool) -> str:
    base = (
        "🤖 <b>راهنمای ربات</b>\n\n"
        "/start — منوی اصلی و فهرست قرعه‌کشی‌های فعال\n"
        "/rules — قواعد و توضیح شفافیت\n"
        "/my — جوایز و کدهای من\n"
        "/help — همین راهنما"
    )
    if is_admin:
        base += "\n\n🛠 <b>دستورات مدیر</b>:\n/admin — پنل مدیریت\n/cancel — لغو عملیات نیمه‌کاره"
    return base