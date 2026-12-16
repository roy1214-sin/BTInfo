"""密码哈希与令牌工具。"""

from __future__ import annotations

import secrets

import bcrypt


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:  # noqa: BLE001
        return False


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def generate_invite_code() -> str:
    return secrets.token_urlsafe(12)
