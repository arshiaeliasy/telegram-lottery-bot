"""موتور قرعه‌کشی قابل‌اثبات (Provably Fair).

ایده اصلی
---------
هر قرعه‌کشی با یک «بذر» (seed) تصادفی ۲۵۶ بیتی شروع می‌شود. در همان لحظه فقط
هش SHA-256 بذر به کارفرما/شرکت‌کننده‌ها نمایش داده می‌شود و خود بذر تا پایان
قرعه‌کشی جایی منتشر نمی‌شود. بعد از انجام قرعه‌کشی، بذر افشا می‌شود و هر کسی
می‌تواند بررسی کند که:

1. هش بذر همان چیزی است که قبل از قرعه‌کشی اعلام شده بود (یعنی بذر بعد از
   دیدن شرکت‌کننده‌ها عوض نشده است).
2. با همان بذر، همین ترتیب برنده‌ها به دست می‌آید.

الگوریتم انتخاب
---------------
یک جریان بایت با ``SHA256(seed || counter)`` ساخته می‌شود و از آن اعداد ۶۴ بیتی
خوانده می‌شود. جابه‌جایی با الگوریتم Fisher–Yates و با نمونه‌گیری ردّی
(rejection sampling) انجام می‌شود تا هیچ سوگیری آماری وجود نداشته باشد.

پیاده‌سازی این ماژول عمداً بدون هیچ وابستگی خارجی است تا فایل ``verify.py``
نیز بتواند مستقل و فقط با پایتون استاندارد همین محاسبات را تکرار کند.
"""

from __future__ import annotations

import hashlib
import secrets
from typing import Iterable, Sequence

_U64 = 1 << 64


def new_seed() -> str:
    """یک بذر تصادفی ۲۵۶ بیتی به صورت hex."""
    return secrets.token_hex(32)


def seed_hash(seed_hex: str) -> str:
    """هش SHA-256 بذر (همان چیزی که قبل از قرعه‌کشی منتشر می‌شود)."""
    return hashlib.sha256(bytes.fromhex(seed_hex)).hexdigest()


class HashStream:
    """جریان اعداد شبه‌تصادفی قطعی و قابل بازتولید.

    هر بلوک ۳۲ بایتی برابر ``SHA256(seed + counter)`` است؛ counter یک عدد
    ۶۴ بیتی big-endian است. خروجی برای یک seed مشخص همیشه یکسان است.
    """

    __slots__ = ("_seed", "_counter", "_buf")

    def __init__(self, seed_hex: str) -> None:
        try:
            seed = bytes.fromhex(seed_hex)
        except (ValueError, TypeError) as exc:  # noqa: TRY003
            raise ValueError("seed باید یک رشته hex معتبر باشد.") from exc
        if len(seed) < 16:
            raise ValueError("seed باید حداقل ۱۶ بایت (۳۲ کاراکتر hex) باشد.")
        self._seed = seed
        self._counter = 0
        self._buf = b""

    def next_u64(self) -> int:
        while len(self._buf) < 8:
            self._buf += hashlib.sha256(
                self._seed + self._counter.to_bytes(8, "big")
            ).digest()
            self._counter += 1
        value = int.from_bytes(self._buf[:8], "big")
        self._buf = self._buf[8:]
        return value

    def randbelow(self, n: int) -> int:
        """عدد یکنواخت در بازه [0, n) بدون سوگیری."""
        if n <= 0:
            raise ValueError("n باید مثبت باشد.")
        if n == 1:
            return 0
        limit = _U64 - (_U64 % n)
        while True:
            value = self.next_u64()
            if value < limit:
                return value % n


def shuffle_positions(count: int, seed_hex: str) -> list[int]:
    """ترتیب تصادفی شماره‌های ۰ تا count-1 با Fisher–Yates.

    خروجی: لیستی که عضو i-ام آن، شماره‌ی شرکت‌کننده‌ی برنده‌ی رتبه i+1 است.
    """
    if count < 0:
        raise ValueError("count نمی‌تواند منفی باشد.")
    order = list(range(count))
    if count < 2:
        return order
    stream = HashStream(seed_hex)
    for i in range(count - 1, 0, -1):
        j = stream.randbelow(i + 1)
        order[i], order[j] = order[j], order[i]
    return order


def entries_digest(entries: Iterable[tuple[int, int]]) -> str:
    """اثر انگشت لیست شرکت‌کننده‌ها برای قفل‌کردن لیست پیش از قرعه‌کشی.

    هر خط: ``{pos}:{user_id}`` و در انتهای هر خط یک ``\\n``.
    """
    h = hashlib.sha256()
    for pos, user_id in entries:
        h.update(f"{pos}:{user_id}\n".encode())
    return h.hexdigest()


def pick_winners(
    positions: Sequence[int], winners_count: int
) -> list[int]:
    """از ترتیب شافل‌شده، شماره‌ی برنده‌ها را برمی‌گرداند."""
    if winners_count <= 0:
        return []
    return list(positions[:winners_count])