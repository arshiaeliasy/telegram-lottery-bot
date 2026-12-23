#!/usr/bin/env python3
"""صحت‌سنجی مستقل قرعه‌کشی (بدون هیچ وابستگی).

استفاده:

    python verify.py proof-abc1234.json

این اسکریپت با پایتون استاندارد کار می‌کند و همان الگوریتم ربات را تکرار می‌کند.
اگر همه‌ی بررسی‌ها موفق باشند، یعنی نتیجه‌ی اعلام‌شده دقیقاً با بذر افشاشده و
لیست شرکت‌کننده‌های قفل‌شده سازگار است و دستکاری نشده است.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

_U64 = 1 << 64


class HashStream:
    """جریان اعداد ۶۴ بیتی از SHA256(seed || counter)."""

    def __init__(self, seed_hex: str) -> None:
        seed = bytes.fromhex(seed_hex)
        if len(seed) < 16:
            raise ValueError("seed باید حداقل ۱۶ بایت باشد")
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
        if n <= 1:
            return 0
        limit = _U64 - (_U64 % n)
        while True:
            value = self.next_u64()
            if value < limit:
                return value % n


def shuffle_positions(count: int, seed_hex: str) -> list[int]:
    order = list(range(count))
    if count < 2:
        return order
    stream = HashStream(seed_hex)
    for i in range(count - 1, 0, -1):
        j = stream.randbelow(i + 1)
        order[i], order[j] = order[j], order[i]
    return order


def entries_digest(entries: list[dict]) -> str:
    h = hashlib.sha256()
    for entry in entries:
        h.update(f"{entry['pos']}:{entry['user_id']}\n".encode())
    return h.hexdigest()


def verify_proof(proof: dict) -> list[str]:
    """لیست مشکلات؛ اگر خالی باشد یعنی اثبات معتبر است."""
    problems: list[str] = []

    seed = str(proof.get("seed") or "")
    try:
        seed_bytes = bytes.fromhex(seed)
    except ValueError:
        return ["seed در فایل اثبات معتبر نیست."]
    if len(seed_bytes) < 16:
        return ["seed کوتاه‌تر از حد انتظار است."]

    # 1) هش بذر باید همان چیزی باشد که قبل از قرعه‌کشی اعلام شده بود
    computed_seed_hash = hashlib.sha256(seed_bytes).hexdigest()
    if computed_seed_hash != proof.get("seed_hash"):
        problems.append(
            "هش بذر با مقدار اعلام‌شده مطابقت ندارد "
            f"(محاسبه‌شده: {computed_seed_hash})"
        )

    # 2) اثر انگشت لیست شرکت‌کننده‌ها
    entries = proof.get("entries") or []
    if not entries:
        problems.append("لیست شرکت‌کننده‌ها در فایل اثبات خالی است.")
        return problems

    computed_entries_hash = entries_digest(entries)
    if computed_entries_hash != proof.get("entries_hash"):
        problems.append(
            "اثر انگشت لیست شرکت‌کننده‌ها مطابقت ندارد "
            f"(محاسبه‌شده: {computed_entries_hash})"
        )

    # 3) بازتولید ترتیب برنده‌ها از روی بذر
    order = shuffle_positions(len(entries), seed)
    winners = proof.get("winners") or []
    if not winners:
        problems.append("هیچ برنده‌ای در فایل اثبات ثبت نشده است.")

    for winner in winners:
        rank = winner.get("rank")
        if not isinstance(rank, int) or not 1 <= rank <= len(order):
            problems.append(f"رتبه نامعتبر در فایل اثبات: {rank!r}")
            continue
        expected_pos = order[rank - 1]
        if winner.get("pos") != expected_pos:
            problems.append(
                f"رتبه {rank}: pos ثبت‌شده {winner.get('pos')} است ولی الگوریتم "
                f"{expected_pos} را می‌دهد."
            )
            continue
        if entries[expected_pos].get("user_id") != winner.get("user_id"):
            problems.append(
                f"رتبه {rank}: کاربر با شناسه {winner.get('user_id')} در جایگاه "
                f"{expected_pos} قرار ندارد."
            )

    if len(set(w.get("user_id") for w in winners)) != len(winners):
        problems.append("یک کاربر بیش از یک بار برنده شده است.")

    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("استفاده: python verify.py <proof.json>")
        return 2

    path = Path(argv[1])
    if not path.exists():
        print(f"فایل پیدا نشد: {path}")
        return 2

    try:
        proof = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"فایل JSON معتبر نیست: {exc}")
        return 2

    print("=" * 60)
    print(f"قرعه‌کشی: {proof.get('campaign_title')}  (کد: {proof.get('campaign_code')})")
    print(f"تعداد شرکت‌کننده: {proof.get('entries_count')}  |  برنده‌ها: {proof.get('winners_count')}")
    print(f"الگوریتم: {proof.get('algorithm')}")
    print("=" * 60)

    problems = verify_proof(proof)

    if problems:
        print("\n❌ این اثبات معتبر نیست:\n")
        for problem in problems:
            print(f"  • {problem}")
        return 1

    order = shuffle_positions(len(proof["entries"]), proof["seed"])
    print("\n✅ همه بررسی‌ها موفق بود.\n")
    print("ترتیب بازتولیدشده برنده‌ها:")
    for winner in proof["winners"]:
        entry = proof["entries"][order[winner["rank"] - 1]]
        username = f" (@{entry['username']})" if entry.get("username") else ""
        print(f"  {winner['rank']}. pos={entry['pos']}  user_id={entry['user_id']}{username}")
    print("\nهش بذر:      ", proof["seed_hash"])
    print("اثر انگشت لیست:", proof["entries_hash"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))