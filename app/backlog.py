"""Quản lý Backlog / Tồn đọng Xưởng Urê (SQLite) – tự động đổ vào báo cáo E-report.

Lưu trong `data/history.sqlite` (bảng `backlog_items`), khớp các cột của sheet
`Backlog` và `Xử lý 24h` trong mẫu E-report Đạm Cà Mau.
"""
from __future__ import annotations

import datetime as dt
import os
import sqlite3


class BacklogStore:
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
                CREATE TABLE IF NOT EXISTS backlog_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_date TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'P2',
                    equipment TEXT NOT NULL,
                    area TEXT NOT NULL DEFAULT 'Tổng hợp – Thu hồi',
                    description TEXT NOT NULL,
                    workshop TEXT NOT NULL DEFAULT 'Cơ khí',
                    work_type TEXT NOT NULL DEFAULT 'Xử lý online',
                    wr_no TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Đang mở',
                    note TEXT NOT NULL DEFAULT ''
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_backlog_status ON backlog_items(status, priority)")

    @staticmethod
    def _with_age(row: dict, ref_date: dt.date | None = None) -> dict:
        ref = ref_date or dt.date.today()
        try:
            d0 = dt.date.fromisoformat(row["created_date"][:10])
            age = max(0, (ref - d0).days)
        except Exception:
            age = 0
        out = dict(row)
        out["age_days"] = age
        return out

    def add_item(
        self,
        equipment: str,
        description: str,
        priority: str = "P2",
        area: str = "Tổng hợp – Thu hồi",
        workshop: str = "Cơ khí",
        work_type: str = "Xử lý online",
        wr_no: str = "",
        status: str = "Đang mở",
        note: str = "",
        created_date: str | None = None,
    ) -> dict:
        cdate = (created_date or dt.date.today().isoformat())[:10]
        with self._conn() as con:
            cur = con.execute(
                """
                INSERT INTO backlog_items
                  (created_date, priority, equipment, area, description, workshop, work_type, wr_no, status, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cdate, priority.strip() or "P2", equipment.strip(), area.strip(),
                 description.strip(), workshop.strip(), work_type.strip(),
                 wr_no.strip(), status.strip() or "Đang mở", note.strip()),
            )
            row_id = int(cur.lastrowid)
            row = con.execute("SELECT * FROM backlog_items WHERE id = ?", (row_id,)).fetchone()
        return self._with_age(dict(row))

    def list_items(self, only_open: bool = False, limit: int = 200, ref_date: dt.date | None = None) -> list[dict]:
        with self._conn() as con:
            if only_open:
                rows = con.execute(
                    """
                    SELECT * FROM backlog_items
                    WHERE status != 'Hoàn thành'
                    ORDER BY CASE priority WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 ELSE 3 END, created_date ASC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT * FROM backlog_items
                    ORDER BY CASE WHEN status = 'Hoàn thành' THEN 1 ELSE 0 END,
                             CASE priority WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 ELSE 3 END,
                             created_date DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [self._with_age(dict(r), ref_date=ref_date) for r in rows]

    def update_item(self, item_id: int, status: str | None = None, wr_no: str | None = None, note: str | None = None) -> dict | None:
        with self._conn() as con:
            row = con.execute("SELECT * FROM backlog_items WHERE id = ?", (item_id,)).fetchone()
            if not row:
                return None
            new_status = status.strip() if status is not None else row["status"]
            new_wr = wr_no.strip() if wr_no is not None else row["wr_no"]
            new_note = note.strip() if note is not None else row["note"]
            con.execute(
                "UPDATE backlog_items SET status = ?, wr_no = ?, note = ? WHERE id = ?",
                (new_status, new_wr, new_note, item_id),
            )
            updated = con.execute("SELECT * FROM backlog_items WHERE id = ?", (item_id,)).fetchone()
        return self._with_age(dict(updated))

    def delete_item(self, item_id: int) -> bool:
        with self._conn() as con:
            cur = con.execute("DELETE FROM backlog_items WHERE id = ?", (item_id,))
            return cur.rowcount > 0

    def summary(self, ref_date: dt.date | None = None) -> dict:
        items = self.list_items(only_open=True, limit=500, ref_date=ref_date)
        return {
            "open_total": len(items),
            "p1": sum(1 for x in items if x["priority"] == "P1"),
            "p2": sum(1 for x in items if x["priority"] == "P2"),
            "p3": sum(1 for x in items if x["priority"] == "P3"),
            "has_wr": sum(1 for x in items if x["wr_no"]),
            "over_30d": sum(1 for x in items if x["age_days"] > 30),
        }
