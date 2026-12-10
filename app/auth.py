"""Quản lý tài khoản & phiên đăng nhập (SQLite + PBKDF2-SHA256, không cần thư viện ngoài).

- Tự động khởi tạo tài khoản mặc định `admin` / `admin123` nếu chưa có người dùng nào.
- Vai trò:
  - `admin`  : Toàn quyền + tạo/khóa/xóa tài khoản cho người khác.
  - `user`   : Xem dữ liệu, tạo báo cáo, nhập Backlog & nhật ký cảnh báo.
  - `viewer` : Chỉ xem dữ liệu & báo cáo.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
import secrets
import sqlite3

SESSION_DAYS = 7


class AuthStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_db()
        self._ensure_default_admin()

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL;")
        return con

    def _init_db(self) -> None:
        with self._conn() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    full_name TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'user',
                    pw_salt TEXT NOT NULL,
                    pw_hash TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
                """
            )

    @staticmethod
    def _hash_pw(password: str, salt_hex: str | None = None) -> tuple[str, str]:
        salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
        return salt.hex(), dk.hex()

    def _ensure_default_admin(self) -> None:
        with self._conn() as con:
            cnt = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if cnt == 0:
                salt, pw_hash = self._hash_pw("admin123")
                con.execute(
                    """
                    INSERT INTO users (username, full_name, role, pw_salt, pw_hash, active, created_at)
                    VALUES (?, ?, 'admin', ?, ?, 1, ?)
                    """,
                    ("admin", "Quản trị viên Xưởng Urê", salt, pw_hash, dt.datetime.now().strftime("%Y-%m-%d %H:%M")),
                )

    @staticmethod
    def _public_user(row: sqlite3.Row | dict) -> dict:
        return {
            "id": row["id"],
            "username": row["username"],
            "full_name": row["full_name"],
            "role": row["role"],
            "active": bool(row["active"]),
            "created_at": row["created_at"],
        }

    def authenticate(self, username: str, password: str) -> tuple[str, dict] | None:
        uname = username.strip().lower()
        with self._conn() as con:
            row = con.execute("SELECT * FROM users WHERE lower(username) = ?", (uname,)).fetchone()
            if not row or not row["active"]:
                return None
            _, cand_hash = self._hash_pw(password, row["pw_salt"])
            if not hmac.compare_digest(cand_hash, row["pw_hash"]):
                return None
            token = secrets.token_urlsafe(32)
            exp = (dt.datetime.now() + dt.timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
            con.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (token, row["id"], exp))
            return token, self._public_user(row)

    def get_user_by_token(self, token: str | None) -> dict | None:
        if not token:
            return None
        with self._conn() as con:
            row = con.execute(
                """
                SELECT u.*, s.expires_at
                FROM sessions s JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
            if not row or not row["active"]:
                return None
            if dt.datetime.fromisoformat(row["expires_at"]) < dt.datetime.now():
                con.execute("DELETE FROM sessions WHERE token = ?", (token,))
                return None
            return self._public_user(row)

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self._conn() as con:
            con.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def list_users(self) -> list[dict]:
        with self._conn() as con:
            rows = con.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
        return [self._public_user(r) for r in rows]

    def create_user(self, username: str, password: str, full_name: str = "", role: str = "user") -> dict:
        uname = username.strip()
        if not uname or len(uname) < 3:
            raise ValueError("Tên đăng nhập phải có ít nhất 3 ký tự.")
        if not password or len(password) < 4:
            raise ValueError("Mật khẩu phải có ít nhất 4 ký tự.")
        if role not in ("admin", "user", "viewer"):
            raise ValueError("Vai trò phải là admin, user hoặc viewer.")
        salt, pw_hash = self._hash_pw(password)
        now_s = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._conn() as con:
            exists = con.execute("SELECT 1 FROM users WHERE lower(username) = ?", (uname.lower(),)).fetchone()
            if exists:
                raise ValueError(f"Tài khoản '{uname}' đã tồn tại.")
            cur = con.execute(
                """
                INSERT INTO users (username, full_name, role, pw_salt, pw_hash, active, created_at)
                VALUES (?, ?, ?, ?, ?, 1, ?)
                """,
                (uname, full_name.strip() or uname, role, salt, pw_hash, now_s),
            )
            row = con.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._public_user(row)

    def change_own_password(self, user_id: int, old_password: str, new_password: str) -> None:
        if len(new_password) < 4:
            raise ValueError("Mật khẩu mới phải có ít nhất 4 ký tự.")
        with self._conn() as con:
            row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                raise ValueError("Không tìm thấy tài khoản.")
            _, cand = self._hash_pw(old_password, row["pw_salt"])
            if not hmac.compare_digest(cand, row["pw_hash"]):
                raise ValueError("Mật khẩu hiện tại không đúng.")
            salt, pw_hash = self._hash_pw(new_password)
            con.execute("UPDATE users SET pw_salt = ?, pw_hash = ? WHERE id = ?", (salt, pw_hash, user_id))

    def update_user(
        self,
        user_id: int,
        full_name: str | None = None,
        role: str | None = None,
        active: bool | None = None,
        new_password: str | None = None,
    ) -> dict | None:
        with self._conn() as con:
            row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return None
            # Không cho hạ quyền hoặc khóa admin cuối cùng
            if row["role"] == "admin" and ((role and role != "admin") or active is False):
                n_adm = con.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1").fetchone()[0]
                if n_adm <= 1:
                    raise ValueError("Không thể khóa hoặc hạ quyền tài khoản admin hoạt động cuối cùng.")

            fn = full_name.strip() if full_name is not None else row["full_name"]
            rl = role if role in ("admin", "user", "viewer") else row["role"]
            ac = int(active) if active is not None else row["active"]
            if new_password:
                if len(new_password) < 4:
                    raise ValueError("Mật khẩu mới phải có ít nhất 4 ký tự.")
                salt, pw_hash = self._hash_pw(new_password)
                con.execute(
                    "UPDATE users SET full_name=?, role=?, active=?, pw_salt=?, pw_hash=? WHERE id=?",
                    (fn, rl, ac, salt, pw_hash, user_id),
                )
            else:
                con.execute("UPDATE users SET full_name=?, role=?, active=? WHERE id=?", (fn, rl, ac, user_id))
            if ac == 0:
                con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            updated = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._public_user(updated)

    def delete_user(self, user_id: int) -> bool:
        with self._conn() as con:
            row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return False
            if row["role"] == "admin":
                n_adm = con.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1").fetchone()[0]
                if n_adm <= 1:
                    raise ValueError("Không thể xóa tài khoản admin cuối cùng.")
            con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            con.execute("DELETE FROM users WHERE id = ?", (user_id,))
            return True
