"""لایه دیتابیس (SQLite).

نکات مهم طراحی:

* از ماژول استاندارد ``sqlite3`` استفاده می‌شود و فراخوانی‌های مسدودکننده داخل
  ``asyncio.to_thread`` اجرا می‌شوند؛ بنابراین هیچ وابستگی خارجی لازم نیست.
* تمام عملیات نوشتن با یک ``asyncio.Lock`` سریال می‌شوند تا تراکنش‌های
  چندمرحله‌ای (مثل رزرو جایزه) هرگز در هم نپیچند.
* هر شرکت‌کننده در هر قرعه‌کشی فقط یک بار ثبت می‌شود (UNIQUE) و هر جایزه فقط
  یک بار تخصیص پیدا می‌کند؛ این محدودیت‌ها در سطح دیتابیس تضمین شده‌اند، نه
  فقط در سطح کد.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import secrets
import sqlite3
import string
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .lottery import entries_digest, new_seed, seed_hash, shuffle_positions

STATUS_DRAFT = "draft"
STATUS_OPEN = "open"
STATUS_CLOSED = "closed"
STATUS_DRAWN = "drawn"
STATUS_CANCELLED = "cancelled"

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    code             TEXT NOT NULL UNIQUE,
    title            TEXT NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    status           TEXT NOT NULL DEFAULT 'draft',
    required_channel TEXT,
    seed             TEXT NOT NULL,
    seed_hash        TEXT NOT NULL,
    entries_hash     TEXT,
    created_by       INTEGER NOT NULL,
    created_at       TEXT NOT NULL,
    opened_at        TEXT,
    closed_at        TEXT,
    drawn_at         TEXT
);

CREATE TABLE IF NOT EXISTS prizes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    label       TEXT NOT NULL,
    position    INTEGER NOT NULL,
    UNIQUE (campaign_id, label)
);

CREATE TABLE IF NOT EXISTS participants (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL,
    username    TEXT,
    full_name   TEXT NOT NULL,
    joined_at   TEXT NOT NULL,
    UNIQUE (campaign_id, user_id)
);

CREATE TABLE IF NOT EXISTS entries (
    campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    pos         INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    username    TEXT,
    full_name   TEXT NOT NULL,
    PRIMARY KEY (campaign_id, pos)
);

CREATE TABLE IF NOT EXISTS results (
    campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    rank        INTEGER NOT NULL,
    pos         INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    prize_label TEXT NOT NULL,
    claimed_at  TEXT,
    PRIMARY KEY (campaign_id, rank)
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER,
    user_id     INTEGER,
    kind        TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_participants_campaign ON participants(campaign_id);
CREATE INDEX IF NOT EXISTS idx_results_user ON results(user_id);
CREATE INDEX IF NOT EXISTS idx_campaigns_status ON campaigns(status);
"""


class LotteryError(Exception):
    """خطای منطقی که پیامش مستقیماً به کاربر نمایش داده می‌شود."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug() -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(7))


def _csv_bytes(header: list[str], rows: Iterable[Iterable[Any]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    # BOM تا اکسل فارسی را درست باز کند
    return buf.getvalue().encode("utf-8-sig")


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ setup

    def _connect_sync(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.executescript(SCHEMA)
        return conn

    async def connect(self) -> None:
        if self._conn is None:
            self._conn = await asyncio.to_thread(self._connect_sync)

    async def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            await asyncio.to_thread(conn.close)

    async def _run(self, fn, /, *args, **kwargs):
        async with self._lock:
            if self._conn is None:
                raise RuntimeError("اتصال دیتابیس برقرار نیست.")
            return await asyncio.to_thread(fn, *args, **kwargs)

    # ------------------------------------------------------------- low level

    def _all(self, sql: str, params: tuple = ()) -> list[dict]:
        cur = self._conn.execute(sql, params)
        try:
            return [dict(row) for row in cur.fetchall()]
        finally:
            cur.close()

    def _one(self, sql: str, params: tuple = ()) -> dict | None:
        cur = self._conn.execute(sql, params)
        try:
            row = cur.fetchone()
            return dict(row) if row is not None else None
        finally:
            cur.close()

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        return self._conn.execute(sql, params)

    # -------------------------------------------------------------- campaigns

    def _campaign(self, campaign_id: int) -> dict | None:
        return self._one(
            """
            SELECT c.*,
                   (SELECT COUNT(*) FROM participants p WHERE p.campaign_id = c.id) AS participants,
                   (SELECT COUNT(*) FROM prizes z WHERE z.campaign_id = c.id) AS prizes
            FROM campaigns c WHERE c.id = ?
            """,
            (campaign_id,),
        )

    async def campaign(self, campaign_id: int) -> dict | None:
        return await self._run(self._campaign, campaign_id)

    def _campaign_by_code(self, code: str) -> dict | None:
        row = self._one("SELECT id FROM campaigns WHERE code = ?", (code.lower(),))
        return self._campaign(row["id"]) if row else None

    async def campaign_by_code(self, code: str) -> dict | None:
        return await self._run(self._campaign_by_code, code)

    def _list_campaigns(self, limit: int, status: str | None) -> list[dict]:
        if status:
            return self._all(
                """
                SELECT c.*, (SELECT COUNT(*) FROM participants p WHERE p.campaign_id = c.id) AS participants,
                       (SELECT COUNT(*) FROM prizes z WHERE z.campaign_id = c.id) AS prizes
                FROM campaigns c WHERE c.status = ? ORDER BY c.id DESC LIMIT ?
                """,
                (status, limit),
            )
        return self._all(
            """
            SELECT c.*, (SELECT COUNT(*) FROM participants p WHERE p.campaign_id = c.id) AS participants,
                   (SELECT COUNT(*) FROM prizes z WHERE z.campaign_id = c.id) AS prizes
            FROM campaigns c ORDER BY c.id DESC LIMIT ?
            """,
            (limit,),
        )

    async def list_campaigns(self, limit: int = 15, status: str | None = None) -> list[dict]:
        return await self._run(self._list_campaigns, limit, status)

    async def open_campaigns(self, limit: int = 15) -> list[dict]:
        return await self.list_campaigns(limit=limit, status=STATUS_OPEN)

    def _create_campaign(
        self,
        title: str,
        description: str,
        required_channel: str | None,
        created_by: int,
    ) -> int:
        seed = new_seed()
        hashed = seed_hash(seed)
        for _ in range(20):
            code = _slug()
            try:
                cur = self._exec(
                    """
                    INSERT INTO campaigns
                        (code, title, description, status, required_channel, seed, seed_hash, created_by, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (code, title, description, STATUS_DRAFT, required_channel, seed, hashed, created_by, _now()),
                )
            except sqlite3.IntegrityError:
                continue
            campaign_id = int(cur.lastrowid)
            cur.close()
            self._exec(
                "INSERT INTO events (campaign_id, user_id, kind, detail, created_at) VALUES (?, ?, ?, ?, ?)",
                (campaign_id, created_by, "campaign_created", title, _now()),
            )
            return campaign_id
        raise LotteryError("ساخت کد یکتای کمپین ناموفق بود؛ دوباره تلاش کنید.")

    async def create_campaign(
        self,
        *,
        title: str,
        description: str,
        required_channel: str | None,
        created_by: int,
    ) -> dict:
        campaign_id = await self._run(
            self._create_campaign, title, description, required_channel, created_by
        )
        campaign = await self.campaign(campaign_id)
        assert campaign is not None
        return campaign

    # ----------------------------------------------------------------- prizes

    def _add_prizes(self, campaign_id: int, labels: list[str]) -> tuple[int, int, int]:
        campaign = self._campaign(campaign_id)
        if campaign is None:
            raise LotteryError("کمپین یافت نشد.")
        if campaign["status"] == STATUS_DRAWN:
            raise LotteryError("به قرعه‌کشی انجام‌شده نمی‌توان جایزه اضافه کرد.")
        start = self._one(
            "SELECT COALESCE(MAX(position), -1) AS p FROM prizes WHERE campaign_id = ?",
            (campaign_id,),
        )["p"] + 1
        added = 0
        skipped = 0
        for offset, label in enumerate(labels):
            label = label.strip()
            if not label:
                continue
            cur = self._exec(
                "INSERT OR IGNORE INTO prizes (campaign_id, label, position) VALUES (?, ?, ?)",
                (campaign_id, label, start + offset),
            )
            if cur.rowcount:
                added += 1
            else:
                skipped += 1
            cur.close()
        total = self._one(
            "SELECT COUNT(*) AS n FROM prizes WHERE campaign_id = ?", (campaign_id,)
        )["n"]
        return added, skipped, total

    async def add_prizes(self, campaign_id: int, labels: list[str]) -> tuple[int, int, int]:
        return await self._run(self._add_prizes, campaign_id, labels)

    # -------------------------------------------------------------- lifecycle

    def _set_status(self, campaign_id: int, status: str) -> None:
        campaign = self._campaign(campaign_id)
        if campaign is None:
            raise LotteryError("کمپین یافت نشد.")
        now = _now()
        if status == STATUS_OPEN:
            if campaign["status"] == STATUS_DRAWN:
                raise LotteryError("این قرعه‌کشی انجام شده است؛ ابتدا نتایج را بازنشانی کنید.")
            self._exec(
                "UPDATE campaigns SET status = ?, opened_at = COALESCE(opened_at, ?) WHERE id = ?",
                (STATUS_OPEN, now, campaign_id),
            )
        elif status == STATUS_CANCELLED:
            self._exec("UPDATE campaigns SET status = ? WHERE id = ?", (STATUS_CANCELLED, campaign_id))
        else:
            self._exec("UPDATE campaigns SET status = ? WHERE id = ?", (status, campaign_id))
        self._exec(
            "INSERT INTO events (campaign_id, kind, detail, created_at) VALUES (?, ?, ?, ?)",
            (campaign_id, f"status_{status}", "", now),
        )

    async def set_status(self, campaign_id: int, status: str) -> None:
        await self._run(self._set_status, campaign_id, status)

    async def open_registration(self, campaign_id: int) -> None:
        await self.set_status(campaign_id, STATUS_OPEN)

    def _close_registration(self, campaign_id: int) -> dict:
        campaign = self._campaign(campaign_id)
        if campaign is None:
            raise LotteryError("کمپین یافت نشد.")
        if campaign["status"] != STATUS_OPEN:
            raise LotteryError("فقط قرعه‌کشی‌ای که ثبت‌نامش باز است قابل قفل کردن است.")
        people = self._all(
            "SELECT user_id, username, full_name FROM participants WHERE campaign_id = ? ORDER BY id ASC",
            (campaign_id,),
        )
        if not people:
            raise LotteryError("هنوز هیچ شرکت‌کننده‌ای ثبت‌نام نکرده است.")
        self._exec("BEGIN IMMEDIATE")
        try:
            self._exec("DELETE FROM entries WHERE campaign_id = ?", (campaign_id,))
            self._conn.executemany(
                "INSERT INTO entries (campaign_id, pos, user_id, username, full_name) VALUES (?, ?, ?, ?, ?)",
                [(campaign_id, i, p["user_id"], p["username"], p["full_name"]) for i, p in enumerate(people)],
            )
            digest = entries_digest([(i, p["user_id"]) for i, p in enumerate(people)])
            self._exec(
                "UPDATE campaigns SET status = ?, closed_at = ?, entries_hash = ? WHERE id = ?",
                (STATUS_CLOSED, _now(), digest, campaign_id),
            )
            self._exec(
                "INSERT INTO events (campaign_id, kind, detail, created_at) VALUES (?, ?, ?, ?)",
                (campaign_id, "list_locked", f"{len(people)} entries / {digest}", _now()),
            )
        except BaseException:
            self._exec("ROLLBACK")
            raise
        else:
            self._exec("COMMIT")
        return self._campaign(campaign_id)  # type: ignore[return-value]

    async def close_registration(self, campaign_id: int) -> dict:
        return await self._run(self._close_registration, campaign_id)

    def _join(self, campaign_id: int, user_id: int, username: str | None, full_name: str) -> int:
        campaign = self._campaign(campaign_id)
        if campaign is None:
            raise LotteryError("این قرعه‌کشی وجود ندارد.")
        if campaign["status"] != STATUS_OPEN:
            raise LotteryError("ثبت‌نام این قرعه‌کشی باز نیست.")
        self._exec("BEGIN IMMEDIATE")
        try:
            cur = self._exec(
                """
                INSERT INTO participants (campaign_id, user_id, username, full_name, joined_at)
                VALUES (?, ?, ?, ?, ?) ON CONFLICT (campaign_id, user_id) DO NOTHING
                """,
                (campaign_id, user_id, username, full_name, _now()),
            )
            inserted = cur.rowcount
            cur.close()
            if not inserted:
                raise LotteryError("شما قبلاً در این قرعه‌کشی ثبت‌نام کرده‌اید.")
            total = self._one(
                "SELECT COUNT(*) AS n FROM participants WHERE campaign_id = ?", (campaign_id,)
            )["n"]
        except BaseException:
            self._exec("ROLLBACK")
            raise
        else:
            self._exec("COMMIT")
        self._exec(
            "INSERT INTO events (campaign_id, user_id, kind, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            (campaign_id, user_id, "join", f"entry #{total}", _now()),
        )
        return int(total)

    async def join(self, campaign_id: int, user_id: int, username: str | None, full_name: str) -> int:
        return await self._run(self._join, campaign_id, user_id, username, full_name)

    def _is_participating(self, campaign_id: int, user_id: int) -> bool:
        return (
            self._one(
                "SELECT 1 AS x FROM participants WHERE campaign_id = ? AND user_id = ?",
                (campaign_id, user_id),
            )
            is not None
        )

    async def is_participating(self, campaign_id: int, user_id: int) -> bool:
        return await self._run(self._is_participating, campaign_id, user_id)

    # ------------------------------------------------------------------- draw

    def _draw(self, campaign_id: int) -> dict:
        campaign = self._campaign(campaign_id)
        if campaign is None:
            raise LotteryError("کمپین یافت نشد.")
        if campaign["status"] != STATUS_CLOSED:
            raise LotteryError(
                "برای قرعه‌کشی، اول باید لیست شرکت‌کننده‌ها قفل شود "
                "(ثبت‌نام را ببندید و لیست را قفل کنید)."
            )
        entries = self._all(
            "SELECT pos, user_id, username, full_name FROM entries WHERE campaign_id = ? ORDER BY pos ASC",
            (campaign_id,),
        )
        prizes = self._all(
            "SELECT id, label, position FROM prizes WHERE campaign_id = ? ORDER BY position ASC",
            (campaign_id,),
        )
        if not entries:
            raise LotteryError("لیست شرکت‌کننده‌ها خالی است.")
        if not prizes:
            raise LotteryError("هیچ جایزه‌ای برای این قرعه‌کشی ثبت نشده است.")

        count = len(entries)
        winners_count = min(len(prizes), count)
        order = shuffle_positions(count, campaign["seed"])

        self._exec("BEGIN IMMEDIATE")
        try:
            self._exec("DELETE FROM results WHERE campaign_id = ?", (campaign_id,))
            for rank in range(1, winners_count + 1):
                pos = order[rank - 1]
                entry = entries[pos]
                prize = prizes[rank - 1]
                self._exec(
                    """
                    INSERT INTO results (campaign_id, rank, pos, user_id, prize_label)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (campaign_id, rank, pos, entry["user_id"], prize["label"]),
                )
            self._exec(
                "UPDATE campaigns SET status = ?, drawn_at = ? WHERE id = ?",
                (STATUS_DRAWN, _now(), campaign_id),
            )
            self._exec(
                "INSERT INTO events (campaign_id, kind, detail, created_at) VALUES (?, ?, ?, ?)",
                (
                    campaign_id,
                    "draw",
                    f"winners={winners_count} seed_hash={campaign['seed_hash']}",
                    _now(),
                ),
            )
        except BaseException:
            self._exec("ROLLBACK")
            raise
        else:
            self._exec("COMMIT")

        winners = []
        for rank in range(1, winners_count + 1):
            pos = order[rank - 1]
            entry = entries[pos]
            winners.append(
                {
                    "rank": rank,
                    "pos": pos,
                    "user_id": entry["user_id"],
                    "username": entry["username"],
                    "full_name": entry["full_name"],
                    "prize": prizes[rank - 1]["label"],
                }
            )
        return {
            "campaign": self._campaign(campaign_id),
            "winners": winners,
            "order": order,
            "seed": campaign["seed"],
            "seed_hash": campaign["seed_hash"],
            "entries_hash": campaign["entries_hash"],
        }

    async def draw(self, campaign_id: int) -> dict:
        return await self._run(self._draw, campaign_id)

    def _reset_draw(self, campaign_id: int) -> dict:
        campaign = self._campaign(campaign_id)
        if campaign is None:
            raise LotteryError("کمپین یافت نشد.")
        if campaign["status"] != STATUS_DRAWN:
            raise LotteryError("این قرعه‌کشی هنوز انجام نشده است.")
        seed = new_seed()
        self._exec("BEGIN IMMEDIATE")
        try:
            self._exec("DELETE FROM results WHERE campaign_id = ?", (campaign_id,))
            self._exec(
                "UPDATE campaigns SET status = ?, seed = ?, seed_hash = ?, drawn_at = NULL WHERE id = ?",
                (STATUS_CLOSED, seed, seed_hash(seed), campaign_id),
            )
            self._exec(
                "INSERT INTO events (campaign_id, kind, detail, created_at) VALUES (?, ?, ?, ?)",
                (campaign_id, "draw_reset", "بذر جدید صادر شد", _now()),
            )
        except BaseException:
            self._exec("ROLLBACK")
            raise
        else:
            self._exec("COMMIT")
        return self._campaign(campaign_id)  # type: ignore[return-value]

    async def reset_draw(self, campaign_id: int) -> dict:
        return await self._run(self._reset_draw, campaign_id)

    # ---------------------------------------------------------------- results

    def _results(self, campaign_id: int) -> list[dict]:
        return self._all(
            """
            SELECT r.*,
                   COALESCE(e.full_name, '') AS full_name,
                   COALESCE(e.username, '') AS username
            FROM results r
            LEFT JOIN entries e ON e.campaign_id = r.campaign_id AND e.pos = r.pos
            WHERE r.campaign_id = ?
            ORDER BY r.rank ASC
            """,
            (campaign_id,),
        )

    async def results(self, campaign_id: int) -> list[dict]:
        return await self._run(self._results, campaign_id)

    def _my_prize(self, campaign_id: int, user_id: int) -> dict | None:
        return self._one(
            "SELECT * FROM results WHERE campaign_id = ? AND user_id = ? ORDER BY rank ASC LIMIT 1",
            (campaign_id, user_id),
        )

    async def my_prize(self, campaign_id: int, user_id: int) -> dict | None:
        return await self._run(self._my_prize, campaign_id, user_id)

    def _my_prizes(self, user_id: int) -> list[dict]:
        return self._all(
            """
            SELECT r.rank, r.prize_label, r.claimed_at, c.id AS campaign_id, c.code, c.title, c.drawn_at
            FROM results r JOIN campaigns c ON c.id = r.campaign_id
            WHERE r.user_id = ? ORDER BY r.rank ASC
            """,
            (user_id,),
        )

    async def my_prizes(self, user_id: int) -> list[dict]:
        return await self._run(self._my_prizes, user_id)

    def _mark_claimed(self, campaign_id: int, rank: int) -> None:
        self._exec(
            "UPDATE results SET claimed_at = ? WHERE campaign_id = ? AND rank = ?",
            (_now(), campaign_id, rank),
        )

    async def mark_claimed(self, campaign_id: int, rank: int) -> None:
        await self._run(self._mark_claimed, campaign_id, rank)

    # ----------------------------------------------------------------- delete

    def _delete_campaign(self, campaign_id: int) -> None:
        self._exec("DELETE FROM campaigns WHERE id = ?", (campaign_id,))
        self._exec(
            "INSERT INTO events (campaign_id, kind, detail, created_at) VALUES (?, ?, ?, ?)",
            (campaign_id, "campaign_deleted", "", _now()),
        )

    async def delete_campaign(self, campaign_id: int) -> None:
        await self._run(self._delete_campaign, campaign_id)

    # ---------------------------------------------------------------- exports

    def _participants_csv(self, campaign_id: int) -> bytes:
        rows = self._all(
            """
            SELECT COALESCE(e.pos, -1) AS pos, p.user_id, p.username, p.full_name, p.joined_at
            FROM participants p
            LEFT JOIN entries e ON e.campaign_id = p.campaign_id AND e.user_id = p.user_id
            WHERE p.campaign_id = ? ORDER BY pos ASC, p.id ASC
            """,
            (campaign_id,),
        )
        return _csv_bytes(
            ["شماره", "user_id", "username", "نام", "زمان ثبت‌نام"],
            [
                [r["pos"] + 1 if r["pos"] >= 0 else "", r["user_id"], r["username"] or "", r["full_name"], r["joined_at"]]
                for r in rows
            ],
        )

    async def participants_csv(self, campaign_id: int) -> bytes:
        return await self._run(self._participants_csv, campaign_id)

    def _winners_csv(self, campaign_id: int) -> bytes:
        rows = self._all(
            """
            SELECT r.*, COALESCE(e.full_name, '') AS full_name, COALESCE(e.username, '') AS username
            FROM results r
            LEFT JOIN entries e ON e.campaign_id = r.campaign_id AND e.pos = r.pos
            WHERE r.campaign_id = ?
            ORDER BY r.rank ASC
            """,
            (campaign_id,),
        )
        return _csv_bytes(
            ["رتبه", "جایزه", "pos", "user_id", "username", "نام", "زمان تحویل"],
            [
                [
                    r["rank"],
                    r["prize_label"],
                    r["pos"],
                    r["user_id"],
                    r["username"],
                    r["full_name"],
                    r["claimed_at"] or "",
                ]
                for r in rows
            ],
        )

    async def winners_csv(self, campaign_id: int) -> bytes:
        return await self._run(self._winners_csv, campaign_id)

    def _proof(self, campaign_id: int) -> dict:
        campaign = self._campaign(campaign_id)
        if campaign is None:
            raise LotteryError("کمپین یافت نشد.")
        entries = self._all(
            "SELECT pos, user_id, username, full_name FROM entries WHERE campaign_id = ? ORDER BY pos ASC",
            (campaign_id,),
        )
        results = self._results(campaign_id)
        order = shuffle_positions(len(entries), campaign["seed"]) if entries else []
        return {
            "campaign_code": campaign["code"],
            "campaign_title": campaign["title"],
            "status": campaign["status"],
            "entries_count": len(entries),
            "winners_count": len(results),
            "entries_hash": campaign["entries_hash"],
            "seed_hash": campaign["seed_hash"],
            "seed": campaign["seed"],
            "algorithm": "sha256-counter-stream + fisher-yates (rejection sampling)",
            "entries": [
                {"pos": e["pos"], "user_id": e["user_id"], "username": e["username"] or ""}
                for e in entries
            ],
            "winners": [
                {
                    "rank": r["rank"],
                    "pos": order[r["rank"] - 1] if len(order) >= r["rank"] else None,
                    "user_id": r["user_id"],
                    "prize": r["prize_label"],
                }
                for r in results
            ],
        }

    async def proof(self, campaign_id: int) -> dict:
        return await self._run(self._proof, campaign_id)

    def _proof_json(self, campaign_id: int) -> bytes:
        return json.dumps(self._proof(campaign_id), ensure_ascii=False, indent=2).encode("utf-8")

    async def proof_json(self, campaign_id: int) -> bytes:
        return await self._run(self._proof_json, campaign_id)

    def _backup_bytes(self) -> bytes:
        """نسخه‌ی سازگار با WAL از دیتابیس، بدون وابستگی به نسخه پایتون."""
        tmp = self.path.with_name(self.path.name + ".backup")
        tmp.unlink(missing_ok=True)
        dest = sqlite3.connect(tmp)
        try:
            self._conn.backup(dest)
        finally:
            dest.close()
        try:
            return tmp.read_bytes()
        finally:
            tmp.unlink(missing_ok=True)

    async def backup_bytes(self) -> bytes:
        """یک نسخه‌ی سالم (شامل WAL) از دیتابیس برای دانلود ادمین."""
        return await self._run(self._backup_bytes)

    # ------------------------------------------------------------------ stats

    def _stats(self) -> dict:
        row = self._one(
            """
            SELECT
              (SELECT COUNT(*) FROM campaigns) AS campaigns,
              (SELECT COUNT(*) FROM campaigns WHERE status = 'open') AS open,
              (SELECT COUNT(*) FROM campaigns WHERE status = 'drawn') AS drawn,
              (SELECT COUNT(*) FROM participants) AS participants,
              (SELECT COUNT(*) FROM prizes) AS prizes,
              (SELECT COUNT(*) FROM results) AS winners,
              (SELECT COUNT(*) FROM results WHERE claimed_at IS NOT NULL) AS delivered
            """
        )
        return dict(row or {})

    async def stats(self) -> dict:
        return await self._run(self._stats)