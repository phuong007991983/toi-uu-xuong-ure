"""Kho lịch sử cục bộ bằng SQLite (data/history.sqlite).

Lưu trữ:
- series_1h  : trung bình giờ của toàn bộ tag quá trình và động cơ
- series_10m : trung bình 10 phút của toàn bộ tag quá trình
- lab_samples: kết quả phân tích phòng thí nghiệm
- sync_state : mốc thời gian đồng bộ gần nhất

Không cần cài đặt database server; dùng sqlite3 chuẩn của Python với chế độ WAL.
"""
from __future__ import annotations

import datetime as dt
import math
import os
import sqlite3
import threading
from typing import Callable, Iterable

import pandas as pd

_TS_FMT = "%Y-%m-%d %H:%M:%S"


def _fmt_ts(t) -> str:
    if isinstance(t, pd.Timestamp):
        t = t.to_pydatetime()
    return t.strftime(_TS_FMT)


class HistoryStore:
    def __init__(self, db_path: str = "data/history.sqlite"):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS series_1h (
                    tag TEXT NOT NULL,
                    ts  TEXT NOT NULL,
                    val REAL,
                    PRIMARY KEY (tag, ts)
                );
                CREATE INDEX IF NOT EXISTS idx_series_1h_ts ON series_1h(ts);

                CREATE TABLE IF NOT EXISTS series_10m (
                    tag TEXT NOT NULL,
                    ts  TEXT NOT NULL,
                    val REAL,
                    PRIMARY KEY (tag, ts)
                );
                CREATE INDEX IF NOT EXISTS idx_series_10m_ts ON series_10m(ts);

                CREATE TABLE IF NOT EXISTS lab_samples (
                    key TEXT NOT NULL,
                    ts  TEXT NOT NULL,
                    val REAL,
                    PRIMARY KEY (key, ts)
                );
                CREATE INDEX IF NOT EXISTS idx_lab_ts ON lab_samples(ts);

                CREATE TABLE IF NOT EXISTS sync_state (
                    name       TEXT PRIMARY KEY,
                    last_ts    TEXT,
                    updated_at TEXT,
                    detail     TEXT
                );
                """
            )

    def save_series(self, df: pd.DataFrame, table: str = "series_1h") -> int:
        if table not in ("series_1h", "series_10m"):
            raise ValueError(f"Bảng không hợp lệ: {table}")
        if df is None or df.empty:
            return 0
        rows = []
        for ts, row in df.iterrows():
            ts_s = _fmt_ts(ts)
            for tag, val in row.items():
                v = None if (val is None or (isinstance(val, float) and math.isnan(val))) else float(val)
                rows.append((str(tag), ts_s, v))
        if not rows:
            return 0
        with self._lock, self._connect() as conn:
            conn.executemany(
                f"INSERT OR REPLACE INTO {table} (tag, ts, val) VALUES (?, ?, ?)",
                rows,
            )
        return len(rows)

    def load_series(
        self,
        tags: Iterable[str],
        start: dt.datetime,
        end: dt.datetime,
        table: str = "series_1h",
    ) -> pd.DataFrame:
        if table not in ("series_1h", "series_10m"):
            raise ValueError(f"Bảng không hợp lệ: {table}")
        tags = list(tags)
        if not tags:
            return pd.DataFrame()
        placeholders = ",".join("?" for _ in tags)
        q = (
            f"SELECT tag, ts, val FROM {table} "
            f"WHERE tag IN ({placeholders}) AND ts >= ? AND ts < ? ORDER BY ts"
        )
        params = tags + [_fmt_ts(start), _fmt_ts(end)]
        with self._lock, self._connect() as conn:
            cur = conn.execute(q, params)
            rows = cur.fetchall()
        if not rows:
            return pd.DataFrame(columns=tags)
        raw = pd.DataFrame(rows, columns=["tag", "ts", "val"])
        raw["ts"] = pd.to_datetime(raw["ts"])
        piv = raw.pivot(index="ts", columns="tag", values="val").sort_index()
        return piv.reindex(columns=tags)

    def save_lab(self, lab: dict[str, pd.Series]) -> int:
        rows = []
        for key, s in lab.items():
            if s is None or s.empty:
                continue
            for ts, val in s.items():
                if val is None or (isinstance(val, float) and math.isnan(val)):
                    continue
                rows.append((str(key), _fmt_ts(ts), float(val)))
        if not rows:
            return 0
        with self._lock, self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO lab_samples (key, ts, val) VALUES (?, ?, ?)",
                rows,
            )
        return len(rows)

    def load_lab(self, keys: Iterable[str], start: dt.datetime, end: dt.datetime) -> dict[str, pd.Series]:
        keys = list(keys)
        out = {k: pd.Series(dtype=float) for k in keys}
        if not keys:
            return out
        placeholders = ",".join("?" for _ in keys)
        q = (
            f"SELECT key, ts, val FROM lab_samples "
            f"WHERE key IN ({placeholders}) AND ts >= ? AND ts <= ? ORDER BY ts"
        )
        with self._lock, self._connect() as conn:
            rows = conn.execute(q, keys + [_fmt_ts(start), _fmt_ts(end)]).fetchall()
        if not rows:
            return out
        df = pd.DataFrame(rows, columns=["key", "ts", "val"])
        df["ts"] = pd.to_datetime(df["ts"])
        for k, grp in df.groupby("key"):
            out[str(k)] = pd.Series(grp["val"].values, index=grp["ts"], dtype=float)
        return out

    def get_sync_state(self, name: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT name, last_ts, updated_at, detail FROM sync_state WHERE name = ?",
                (name,),
            ).fetchone()
        if not row:
            return None
        return {"name": row[0], "last_ts": row[1], "updated_at": row[2], "detail": row[3]}

    def set_sync_state(self, name: str, last_ts: dt.datetime, detail: str = "") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sync_state (name, last_ts, updated_at, detail) VALUES (?, ?, ?, ?)",
                (name, _fmt_ts(last_ts), _fmt_ts(dt.datetime.now()), detail),
            )

    def sync_range(
        self,
        pi,
        cfg_tags: dict,
        start: dt.datetime,
        end: dt.datetime,
        include_10m: bool = True,
        include_lab: bool = True,
    ) -> dict:
        """Đồng bộ một khoảng thời gian từ PI vào SQLite."""
        proc_tags = [t["tag"] for t in cfg_tags["tags"]]
        motor_tags = [m["tag"] for m in cfg_tags.get("motors", [])]
        all_1h = proc_tags + motor_tags

        df_1h = pi.summary(all_1h, start, end, interval="1h")
        n_1h = self.save_series(df_1h, "series_1h")

        n_10m = 0
        if include_10m:
            df_10m = pi.summary(proc_tags, start, end, interval="10m")
            n_10m = self.save_series(df_10m, "series_10m")

        n_lab = 0
        if include_lab:
            lab = {}
            for grp in ("reactor_out", "carbamate", "melt", "product"):
                for k, tag in cfg_tags.get("lab", {}).get(grp, {}).items():
                    lab[f"{grp}.{k}"] = pi.recorded(tag, start, end)
            n_lab = self.save_lab(lab)

        self.set_sync_state("main", end, f"1h={n_1h}, 10m={n_10m}, lab={n_lab}")
        return {"rows_1h": n_1h, "rows_10m": n_10m, "rows_lab": n_lab}

    def sync_incremental(
        self,
        pi,
        cfg_tags: dict,
        end: dt.datetime,
        default_lookback_hours: int = 48,
        include_10m: bool = True,
    ) -> dict:
        """Đồng bộ tăng dần từ mốc gần nhất đến `end`."""
        st = self.get_sync_state("main")
        if st and st.get("last_ts"):
            start = dt.datetime.strptime(st["last_ts"], _TS_FMT) - dt.timedelta(hours=1)
        else:
            start = end - dt.timedelta(hours=default_lookback_hours)
        if start >= end:
            return {"rows_1h": 0, "rows_10m": 0, "rows_lab": 0}
        return self.sync_range(pi, cfg_tags, start, end, include_10m=include_10m, include_lab=True)

    def backfill(
        self,
        pi,
        cfg_tags: dict,
        start: dt.datetime,
        end: dt.datetime,
        chunk_days: int = 7,
        include_10m: bool = True,
        progress_cb: Callable[[int, int, dt.datetime, dt.datetime], None] | None = None,
    ) -> dict:
        """Nạp ngược dữ liệu lịch sử theo từng khối `chunk_days` ngày."""
        chunks: list[tuple[dt.datetime, dt.datetime]] = []
        cur = start
        step = dt.timedelta(days=chunk_days)
        while cur < end:
            nxt = min(cur + step, end)
            chunks.append((cur, nxt))
            cur = nxt

        tot = {"rows_1h": 0, "rows_10m": 0, "rows_lab": 0, "chunks": len(chunks)}
        for i, (a, b) in enumerate(chunks, 1):
            r = self.sync_range(pi, cfg_tags, a, b, include_10m=include_10m, include_lab=True)
            tot["rows_1h"] += r["rows_1h"]
            tot["rows_10m"] += r["rows_10m"]
            tot["rows_lab"] += r["rows_lab"]
            if progress_cb:
                progress_cb(i, len(chunks), a, b)
        return tot

    def stats(self) -> dict:
        with self._lock, self._connect() as conn:
            c1h = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM series_1h").fetchone()
            c10m = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM series_10m").fetchone()
            clab = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM lab_samples").fetchone()
        st = self.get_sync_state("main")
        return {
            "db_path": self.db_path,
            "series_1h": {"rows": c1h[0], "min_ts": c1h[1], "max_ts": c1h[2]},
            "series_10m": {"rows": c10m[0], "min_ts": c10m[1], "max_ts": c10m[2]},
            "lab_samples": {"rows": clab[0], "min_ts": clab[1], "max_ts": clab[2]},
            "last_sync": st,
        }
