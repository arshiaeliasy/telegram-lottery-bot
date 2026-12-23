#!/usr/bin/env python3
"""تست خودکار منطق اصلی ربات — بدون نیاز به اتصال تلگرام.

    python tests/selftest.py

اگر همه‌ی بررسی‌ها سبز باشند یعنی موتور قرعه‌کشی، دیتابیس، تخصیص کدها و
صحت‌سنجی درست کار می‌کنند.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import verify  # noqa: E402
from app import texts  # noqa: E402
from app.db import Database, LotteryError  # noqa: E402
from app.lottery import entries_digest, new_seed, seed_hash, shuffle_positions  # noqa: E402

OK = 0
FAILS: list[str] = []


def check(condition: bool, label: str) -> None:
    global OK
    if condition:
        OK += 1
        print(f"  ✓ {label}")
    else:
        FAILS.append(label)
        print(f"  ✗ {label}")


async def raises(coro) -> bool:
    try:
        await coro
    except LotteryError:
        return True
    return False


async def test_engine() -> None:
    print("\n1) موتور قرعه‌کشی")

    seed = new_seed()
    check(len(seed) == 64, "بذر ۲۵۶ بیتی تولید می‌شود")
    check(seed_hash(seed) == seed_hash(seed), "هش بذر پایدار است")
    check(seed_hash(seed) != seed_hash(new_seed()), "بذرهای مختلف هش مختلف دارند")

    a = shuffle_positions(20, seed)
    check(a == shuffle_positions(20, seed), "خروجی برای یک بذر تکرارپذیر است")
    check(a != shuffle_positions(20, new_seed()), "بذر متفاوت ترتیب متفاوت می‌دهد")
    check(sorted(a) == list(range(20)), "شافل هیچ جایگاهی را گم نمی‌کند")

    # توزیع: با ۸ جایگاه و ۴۰۰۰ بذر، هر جایگاه باید حدود ۵۰۰ بار اول شود
    counts = [0] * 8
    for _ in range(4000):
        counts[shuffle_positions(8, new_seed())[0]] += 1
    check(all(380 <= c <= 620 for c in counts), f"توزیع یکنواخت است {counts}")
    check(sum(counts) == 4000, "همه‌ی انتخاب‌ها شمرده شدند")

    digest = entries_digest([(0, 111), (1, 222)])
    check(digest == entries_digest([(0, 111), (1, 222)]), "اثر انگشت لیست پایدار است")
    check(digest != entries_digest([(0, 222), (1, 111)]), "اثر انگشت به ترتیب حساس است")


async def test_database() -> None:
    print("\n2) دیتابیس و چرخه کامل قرعه‌کشی")

    tmp_dir = ROOT / ".testdata"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True)
    try:
        db = Database(tmp_dir / "test.db")
        await db.connect()
        try:
            campaign = await db.create_campaign(
                title="قرعه‌کشی تست",
                description="توضیح تست",
                required_channel=None,
                created_by=1,
            )
            check(campaign["status"] == "draft", "کمپین در وضعیت پیش‌نویس ساخته می‌شود")
            check(len(campaign["seed_hash"]) == 64, "هش بذر از ابتدا موجود است")
            check(campaign["code"].isalnum() and len(campaign["code"]) == 7, "کد کمپین کوتاه و یکتاست")

            labels = [f"CODE-{i:03d}" for i in range(5)] + ["CODE-000"]
            added, skipped, total = await db.add_prizes(campaign["id"], labels)
            check((added, skipped, total) == (5, 1, 5), "کدهای تکراری نادیده گرفته می‌شوند")

            check(
                await raises(db.join(campaign["id"], 1001, "u1", "کاربر ۱")),
                "ثبت‌نام قبل از باز شدن رد می‌شود",
            )

            await db.open_registration(campaign["id"])
            joined = 0
            for i in range(30):
                await db.join(campaign["id"], 1000 + i, f"user{i}", f"کاربر {i}")
                joined += 1
            check(joined == 30, "۳۰ شرکت‌کننده ثبت‌نام شدند")

            check(
                await raises(db.join(campaign["id"], 1000, "user0", "کاربر 0")),
                "ثبت‌نام تکراری رد می‌شود",
            )
            check(
                await raises(db.draw(campaign["id"])),
                "قرعه‌کشی قبل از قفل کردن لیست رد می‌شود",
            )

            locked = await db.close_registration(campaign["id"])
            check(locked["status"] == "closed", "لیست قفل می‌شود")
            check(locked["entries_hash"] == entries_digest([(i, 1000 + i) for i in range(30)]), "هش لیست درست محاسبه می‌شود")
            check(await raises(db.join(campaign["id"], 9999, "late", "دیررسیده")), "ثبت‌نام بعد از قفل شدن رد می‌شود")

            result = await db.draw(campaign["id"])
            winners = result["winners"]
            check(len(winners) == 5, "تعداد برنده‌ها برابر تعداد جوایز است")

            expected = shuffle_positions(30, result["seed"])[:5]
            check([w["pos"] for w in winners] == expected, "ترتیب برنده‌ها با الگوریتم قابل بازتولید است")
            check(len({w["user_id"] for w in winners}) == 5, "هیچ کاربری دو بار برنده نمی‌شود")
            check(len({w["prize"] for w in winners}) == 5, "هر کد فقط یک بار تخصیص می‌یابد")
            check(sum(1 for w in winners if w["prize"] == "CODE-000") == 1, "کد تکراری فقط یک بار استفاده شده")

            drawn = await db.campaign(campaign["id"])
            check(drawn["status"] == "drawn", "وضعیت پس از قرعه‌کشی drawn است")
            check(await raises(db.draw(campaign["id"])), "قرعه‌کشی دوباره روی نتیجه نهایی رد می‌شود")

            prize = await db.my_prize(campaign["id"], winners[0]["user_id"])
            check(prize is not None and prize["prize_label"] == winners[0]["prize"], "برنده جایزه‌اش را می‌بیند")
            check(await db.my_prize(campaign["id"], 999999) is None, "کاربر غیربرنده جایزه ندارد")

            # ---------- متن‌های رابط کاربری ----------
            check("قرعه‌کشی تست" in texts.campaign_card(drawn, False), "کارت کمپین رندر می‌شود")
            check(
                drawn["seed"] in texts.admin_campaign_card(drawn, "https://t.me/b?start=c_x"),
                "کارت ادمین بذر را بعد از قرعه‌کشی نشان می‌دهد",
            )
            result_rows = await db.results(campaign["id"])
            check(all(r["full_name"] for r in result_rows), "نام برندگان در نتایج موجود است")
            public_results = texts.results_public(drawn, result_rows)
            check("CODE-000" not in public_results, "کدهای جایزه در نتایج عمومی افشا نمی‌شوند")
            announce = texts.announce(drawn, result_rows)
            check(
                drawn["seed"] in announce and "CODE-000" in announce,
                "متن اعلام شامل بذر و کدهاست",
            )
            check("#7" in texts.join_success(7), "پیام موفقیت شماره ورود را نشان می‌دهد")
            check(
                result_rows[0]["prize_label"] in texts.my_prize(drawn, result_rows[0]),
                "پیام جایزه کد کاربر را دارد",
            )

            # ---------- صحت‌سنجی مستقل ----------
            proof = await db.proof(campaign["id"])
            check(verify.verify_proof(proof) == [], "فایل اثبات توسط verify.py تایید می‌شود")

            tampered = json.loads(json.dumps(proof))
            tampered["winners"][0]["user_id"] = 424242
            check(verify.verify_proof(tampered) != [], "دستکاری در برندگان تشخیص داده می‌شود")

            tampered2 = json.loads(json.dumps(proof))
            tampered2["seed"] = new_seed()
            check(verify.verify_proof(tampered2) != [], "تعویض بذر تشخیص داده می‌شود")

            # ---------- خروجی‌ها ----------
            csv_bytes = await db.participants_csv(campaign["id"])
            check(csv_bytes.startswith(b"\xef\xbb\xbf"), "CSV با BOM برای اکسل ساخته می‌شود")
            check(csv_bytes.decode("utf-8-sig").count("\n") == 31, "CSV شرکت‌کننده‌ها ۳۰ سطر + سرستون دارد")

            winners_csv = (await db.winners_csv(campaign["id"])).decode("utf-8-sig")
            check("CODE-000" in winners_csv, "کدهای برندگان در CSV موجود است")

            backup = await db.backup_bytes()
            check(len(backup) > 1000, "بکاپ دیتابیس ساخته می‌شود")

            stats = await db.stats()
            check(stats["campaigns"] == 1 and stats["winners"] == 5, "آمار درست است")

            reset = await db.reset_draw(campaign["id"])
            check(reset["status"] == "closed" and reset["seed_hash"] != drawn["seed_hash"], "قرعه‌کشی مجدد بذر جدید می‌سازد")
            check(await db.results(campaign["id"]) == [], "نتایج قبلی پاک می‌شود")
        finally:
            await db.close()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


async def main() -> int:
    await test_engine()
    await test_database()

    print("\n" + "=" * 50)
    if FAILS:
        print(f"❌ {len(FAILS)} بررسی ناموفق، {OK} موفق")
        for fail in FAILS:
            print(f"   - {fail}")
        return 1
    print(f"✅ همه‌ی {OK} بررسی موفق بود.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))