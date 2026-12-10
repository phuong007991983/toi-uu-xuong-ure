"""G4 – Nhật ký xác nhận cảnh báo (SQLite) cho kỹ sư công nghệ.

Lưu trữ trong cùng file SQLite `data/history.sqlite` (bảng `alarm_log`).
Mục đích: kỹ sư ghi nhận Đã xem / Nguyên nhân / Hành động để đưa vào báo cáo ca/ngày/công nghệ.
"""
from __future__ import annotations

import datetime as dt
import os
import sqlite3


class AlarmLogStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL;")
        return con

    def _init_db(self) -> None:
        with self._conn() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS alarm_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    area TEXT NOT NULL,
                    level TEXT NOT NULL,
                    alarm_text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Đã xem',
                    cause TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL DEFAULT '',
                    engineer TEXT NOT NULL DEFAULT ''
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_alarm_log_created ON alarm_log(created_at DESC)")

    def add_log(
        self,
        area: str,
        level: str,
        alarm_text: str,
        status: str = "Đã xem",
        cause: str = "",
        action: str = "",
        engineer: str = "",
        created_at: str | None = None,
    ) -> dict:
        ts = created_at or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._conn() as con:
            cur = con.execute(
                """
                INSERT INTO alarm_log (created_at, area, level, alarm_text, status, cause, action, engineer)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts, area.strip(), level.strip(), alarm_text.strip(), status.strip(),
                 cause.strip(), action.strip(), engineer.strip()),
            )
            row_id = int(cur.lastrowid)
        return {
            "id": row_id, "created_at": ts, "area": area, "level": level,
            "alarm_text": alarm_text, "status": status, "cause": cause,
            "action": action, "engineer": engineer,
        }

    def list_logs(self, limit: int = 50, since: str | None = None) -> list[dict]:
        with self._conn() as con:
            if since:
                rows = con.execute(
                    "SELECT * FROM alarm_log WHERE created_at >= ? ORDER BY created_at DESC, id DESC LIMIT ?",
                    (since, limit),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM alarm_log ORDER BY created_at DESC, id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]
