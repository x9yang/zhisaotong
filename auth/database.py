"""SQLite 用户数据库"""
import os
import sqlite3
import hashlib
from datetime import datetime
from utils.path_tool import get_abs_path

DB_PATH = get_abs_path("data/auth.db")


def _get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """创建 users 表"""
    conn = _get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE,
            password_hash TEXT,
            role TEXT DEFAULT 'user',
            github_id TEXT UNIQUE,
            avatar_url TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def create_user(username: str, email: str = None, password: str = None,
                role: str = "user", github_id: str = None, avatar_url: str = None) -> dict | None:
    """注册用户，返回用户 dict 或 None（用户名已存在）"""
    conn = _get_conn()
    try:
        password_hash = hash_password(password) if password else None
        cursor = conn.execute(
            "INSERT INTO users (username, email, password_hash, role, github_id, avatar_url) VALUES (?, ?, ?, ?, ?, ?)",
            (username, email, password_hash, role, github_id, avatar_url)
        )
        conn.commit()
        user_id = cursor.lastrowid
        return get_user_by_id(user_id)
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def get_user_by_id(user_id: int) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_username(username: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_github_id(github_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM users WHERE github_id = ?", (github_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def verify_password(username: str, password: str) -> dict | None:
    """验证密码，成功返回用户 dict"""
    user = get_user_by_username(username)
    if user and user.get("password_hash") == hash_password(password):
        return user
    return None


def update_last_login(user_id: int):
    conn = _get_conn()
    conn.execute("UPDATE users SET last_login = ? WHERE id = ?", (datetime.now().isoformat(), user_id))
    conn.commit()
    conn.close()


def list_users() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("SELECT id, username, email, role, github_id, created_at, last_login FROM users ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_user_role(user_id: int, role: str):
    conn = _get_conn()
    conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
    conn.commit()
    conn.close()


def delete_user(user_id: int):
    conn = _get_conn()
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()


# 初始化
init_db()
