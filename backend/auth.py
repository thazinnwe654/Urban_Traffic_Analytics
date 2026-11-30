"""Authentication and role-based access control for the Urban Traffic Analytics API.

Roles (ascending privilege):
    viewer   - basic dashboard: metrics, sensors, time series
    analyst  - full analytics: report, data quality, experiments, predictions
    admin    - everything plus user management

Users are stored in backend/users.json (seeded with defaults on first run).
Passwords are hashed with scrypt; API tokens are HS256 JWTs (8h expiry).
"""
import hashlib
import json
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

BACKEND_DIR = Path(__file__).resolve().parent
USERS_PATH = BACKEND_DIR / "users.json"
SECRET_PATH = BACKEND_DIR / ".secret_key"

ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 8 * 60 * 60

ROLE_RANK = {"viewer": 1, "analyst": 2, "admin": 3}
VALID_ROLES = tuple(ROLE_RANK)
DEFAULT_USERS = {
    "admin": ("admin123", "admin"),
    "analyst": ("analyst123", "analyst"),
    "viewer": ("viewer123", "viewer"),
}
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

_bearer = HTTPBearer(auto_error=False)


def _load_secret() -> str:
    if not SECRET_PATH.exists():
        SECRET_PATH.write_text(secrets.token_hex(32), encoding="utf-8")
    return SECRET_PATH.read_text(encoding="utf-8").strip()


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32
        )
        return secrets.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def _load_users() -> dict:
    if not USERS_PATH.exists():
        users = {
            name: {
                "password_hash": hash_password(pwd),
                "role": role,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            for name, (pwd, role) in DEFAULT_USERS.items()
        }
        _save_users(users)
        return users
    with open(USERS_PATH, encoding="utf-8") as f:
        return json.load(f).get("users", {})


def _save_users(users: dict) -> None:
    with open(USERS_PATH, "w", encoding="utf-8") as f:
        json.dump({"users": users}, f, indent=2)


def authenticate(username: str, password: str) -> Optional[dict]:
    user = _load_users().get(username)
    if not user or not verify_password(password, user.get("password_hash", "")):
        return None
    return {"username": username, "role": user["role"]}


def create_token(username: str, role: str) -> str:
    now = int(time.time())
    payload = {"sub": username, "role": role, "iat": now, "exp": now + TOKEN_TTL_SECONDS}
    return jwt.encode(payload, _load_secret(), algorithm=ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, _load_secret(), algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


def require(min_role: str):
    """FastAPI dependency factory enforcing a minimum role."""
    if min_role not in ROLE_RANK:
        raise ValueError(f"Unknown role: {min_role}")
    min_rank = ROLE_RANK[min_role]

    def dependency(
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    ) -> dict:
        auth_header = {"WWW-Authenticate": "Bearer"}
        if credentials is None:
            raise HTTPException(status_code=401, detail="Not authenticated", headers=auth_header)
        payload = decode_token(credentials.credentials)
        if payload is None:
            raise HTTPException(status_code=401, detail="Invalid or expired token", headers=auth_header)
        role = payload.get("role", "viewer")
        if ROLE_RANK.get(role, 0) < min_rank:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{role}' is not permitted; '{min_role}' role required",
            )
        return {"username": payload.get("sub"), "role": role}

    return dependency


# ---------------- User management (admin) ----------------

def list_users() -> list:
    users = _load_users()
    return [
        {
            "username": name,
            "role": user["role"],
            "created_at": user.get("created_at"),
        }
        for name, user in sorted(users.items())
    ]


def add_user(username: str, password: str, role: str) -> dict:
    if not USERNAME_RE.match(username):
        raise ValueError("Username must be 3-32 chars: letters, digits, _ . -")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters")
    if role not in VALID_ROLES:
        raise ValueError(f"Role must be one of: {', '.join(VALID_ROLES)}")
    users = _load_users()
    if username in users:
        raise ValueError(f"User '{username}' already exists")
    users[username] = {
        "password_hash": hash_password(password),
        "role": role,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _save_users(users)
    return {"username": username, "role": role, "created_at": users[username]["created_at"]}


def set_role(username: str, role: str) -> dict:
    if role not in VALID_ROLES:
        raise ValueError(f"Role must be one of: {', '.join(VALID_ROLES)}")
    users = _load_users()
    if username not in users:
        raise ValueError(f"User '{username}' does not exist")
    if users[username]["role"] == role:
        return {"username": username, "role": role, "created_at": users[username].get("created_at")}
    if users[username]["role"] == "admin" and role != "admin":
        admins = sum(1 for u in users.values() if u["role"] == "admin")
        if admins <= 1:
            raise ValueError("Cannot demote the last admin")
    users[username]["role"] = role
    _save_users(users)
    return {"username": username, "role": role, "created_at": users[username].get("created_at")}


def remove_user(username: str) -> None:
    users = _load_users()
    if username not in users:
        raise ValueError(f"User '{username}' does not exist")
    if users[username]["role"] == "admin":
        admins = sum(1 for u in users.values() if u["role"] == "admin")
        if admins <= 1:
            raise ValueError("Cannot delete the last admin")
    del users[username]
    _save_users(users)


# Seed default accounts on first import.
_load_users()
