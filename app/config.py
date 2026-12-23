"""تنظیمات برنامه.

همه مقادیر از فایل ``.env`` (کنار ``run.py``) یا از متغیرهای محیطی خوانده می‌شوند.
برای اینکه پروژه هیچ وابستگی اضافه‌ای نداشته باشد، خواننده‌ی ``.env`` خودمان
نوشته شده است.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_env_file(ENV_PATH)


def _parse_ids(raw: str) -> tuple[int, ...]:
    ids: list[int] = []
    for chunk in raw.replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            ids.append(int(chunk))
        except ValueError as exc:
            raise SystemExit(f"ADMIN_IDS نامعتبر است: {chunk!r}") from exc
    return tuple(dict.fromkeys(ids))


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    admin_ids: tuple[int, ...]
    db_path: Path
    log_level: str = "INFO"
    rate_limit: int = 15
    rate_window: float = 10.0

    def is_admin(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self.admin_ids


def load_settings() -> Settings:
    token = (os.getenv("BOT_TOKEN") or "").strip()
    if not token:
        raise SystemExit(
            "BOT_TOKEN تنظیم نشده است.\n"
            "فایل .env.example را به .env کپی کنید و توکن ربات (از @BotFather) را در آن بنویسید."
        )

    admin_ids = _parse_ids(os.getenv("ADMIN_IDS", ""))
    if not admin_ids:
        raise SystemExit(
            "ADMIN_IDS خالی است.\n"
            "آیدی عددی خودتان را (از @userinfobot) در .env بنویسید، مثلاً: ADMIN_IDS=123456789"
        )

    db_path = Path((os.getenv("DB_PATH") or "data/lottery.db").strip())
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    log_level = (os.getenv("LOG_LEVEL") or "INFO").strip().upper()
    rate_limit = int(os.getenv("RATE_LIMIT") or "15")
    rate_window = float(os.getenv("RATE_WINDOW") or "10")

    return Settings(
        bot_token=token,
        admin_ids=admin_ids,
        db_path=db_path,
        log_level=log_level,
        rate_limit=rate_limit,
        rate_window=rate_window,
    )