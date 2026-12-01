"""Authentication, password hashing, and session helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from typing import Any

SESSION_COOKIE_NAME = "campustrace_session"
SESSION_TTL_DAYS = 14
PBKDF2_ITERATIONS = 260_000


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


def utc_iso(dt: datetime | None = None) -> str:
    """Format a datetime as an ISO-8601 UTC string."""
    target = dt or utc_now()
    return target.strftime("%Y-%m-%dT%H:%M:%SZ")


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash."""
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return hmac.compare_digest(actual, expected)


def hash_session_token(token: str) -> str:
    """Hash a session token before storing or querying in SQLite."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int) -> tuple[str, str]:
    """Create a persistent session token and return (raw_token, expires_at_iso)."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_session_token(raw_token)
    now = utc_now()
    expires = now + timedelta(days=SESSION_TTL_DAYS)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token_hash, user_id, utc_iso(expires), utc_iso(now)),
    )
    conn.commit()
    return raw_token, utc_iso(expires)


def delete_session(conn: sqlite3.Connection, raw_token: str | None) -> None:
    """Revoke a session token if provided."""
    if not raw_token:
        return
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(raw_token),))
    conn.commit()


def extract_session_token(cookie_header: str | None) -> str | None:
    """Parse the session cookie value from an HTTP Cookie header."""
    if not cookie_header:
        return None
    jar = SimpleCookie()
    try:
        jar.load(cookie_header)
    except Exception:
        return None
    morsel = jar.get(SESSION_COOKIE_NAME)
    return morsel.value if morsel and morsel.value else None


def get_user_by_token(conn: sqlite3.Connection, raw_token: str | None) -> dict[str, Any] | None:
    """Look up an active user for a valid, non-expired session token."""
    if not raw_token:
        return None
    row = conn.execute(
        """
        SELECT u.id, u.name, u.email, u.student_id, u.role, u.is_active, u.created_at, s.expires_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ?
        """,
        (hash_session_token(raw_token),),
    ).fetchone()
    if not row:
        return None
    if not row["is_active"]:
        return None
    if row["expires_at"] < utc_iso():
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(raw_token),))
        conn.commit()
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "student_id": row["student_id"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def make_session_cookie(raw_token: str, max_age_seconds: int = SESSION_TTL_DAYS * 86400) -> str:
    """Build Set-Cookie header value for an authenticated session."""
    return f"{SESSION_COOKIE_NAME}={raw_token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={max_age_seconds}"


def make_clear_session_cookie() -> str:
    """Build Set-Cookie header value that clears the session cookie."""
    return f"{SESSION_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
