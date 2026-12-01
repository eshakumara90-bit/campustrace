"""REST API request handlers for the CampusTrace college Lost & Found portal."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import secrets
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from campustrace_auth import (
    create_session,
    delete_session,
    hash_password,
    make_clear_session_cookie,
    make_session_cookie,
    utc_iso,
    verify_password,
)
from campustrace_config import is_allowed_college_email
from campustrace_db import get_effective_config, update_runtime_settings

VALID_ITEM_TYPES = {"lost", "found"}
VALID_ITEM_STATUSES = {"pending_review", "active", "claimed", "resolved", "archived"}
VALID_CLAIM_TYPES = {"claim", "found_report"}

STOPWORDS = {
    "a", "an", "and", "are", "at", "by", "for", "from", "in", "is", "it",
    "my", "near", "of", "on", "or", "the", "to", "with", "found", "lost",
}


class ApiError(Exception):
    """Structured HTTP API exception."""

    def __init__(self, status: int, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.details = details or {}


@dataclass
class ApiResponse:
    """Response container returned by route handlers."""

    status: int = 200
    body: Any = None
    headers: dict[str, str] | None = None
    raw_bytes: bytes | None = None
    content_type: str = "application/json; charset=utf-8"


def _clean_text(value: Any, max_len: int = 500, allow_newlines: bool = False) -> str:
    """Normalize text inputs and strip control characters."""
    text = "" if value is None else str(value)
    if allow_newlines:
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    else:
        text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    return text.strip()[:max_len]


def _validate_image_url(value: Any) -> str:
    """Allow only local uploaded images or bundled sample SVGs."""
    url = _clean_text(value, max_len=240)
    if not url:
        return ""
    if re.fullmatch(r"/uploads/[a-f0-9]{16,64}\.(png|jpg|jpeg|webp|gif)", url):
        return url
    if re.fullmatch(r"/static/samples/[a-z0-9_-]+\.(svg|png|jpg|webp)", url):
        return url
    raise ApiError(400, "Invalid image path. Please upload a valid image file.")


def _detect_image_extension(data: bytes) -> str | None:
    """Verify actual image magic bytes and return a safe file extension."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _require_user(user: dict[str, Any] | None) -> dict[str, Any]:
    """Ensure the request has an authenticated active user."""
    if not user:
        raise ApiError(401, "Please sign in with your college account to continue.")
    return user


def _require_admin(user: dict[str, Any] | None) -> dict[str, Any]:
    """Ensure the request comes from a Campus Security / Admin user."""
    authed = _require_user(user)
    if authed["role"] != "admin":
        raise ApiError(403, "Campus Security / Admin access required.")
    return authed


def _add_notification(
    conn: sqlite3.Connection,
    user_id: int,
    item_id: int | None,
    title: str,
    message: str,
) -> None:
    """Insert an in-app notification for a user."""
    conn.execute(
        "INSERT INTO notifications (user_id, item_id, title, message, is_read, created_at) "
        "VALUES (?, ?, ?, ?, 0, ?)",
        (user_id, item_id, title[:140], message[:400], utc_iso()),
    )


def _notify_admins(conn: sqlite3.Connection, item_id: int | None, title: str, message: str, exclude_id: int | None = None) -> None:
    """Notify all active Campus Security admin accounts."""
    admins = conn.execute("SELECT id FROM users WHERE role = 'admin' AND is_active = 1").fetchall()
    for admin in admins:
        if exclude_id and admin["id"] == exclude_id:
            continue
        _add_notification(conn, admin["id"], item_id, title, message)


def _serialize_item(
    row: sqlite3.Row,
    viewer: dict[str, Any] | None,
    include_private: bool = False,
) -> dict[str, Any]:
    """Convert an item row to a public-safe dictionary with conditional private fields."""
    is_owner = bool(viewer and viewer["id"] == row["user_id"])
    is_admin = bool(viewer and viewer["role"] == "admin")
    can_see_secret = include_private or is_owner or is_admin

    item_dict: dict[str, Any] = {
        "id": row["id"],
        "user_id": row["user_id"],
        "poster_name": row["poster_name"],
        "poster_role": row["poster_role"],
        "type": row["type"],
        "title": row["title"],
        "category": row["category"],
        "description": row["description"],
        "building": row["building"],
        "location_detail": row["location_detail"],
        "event_date": row["event_date"],
        "image_url": row["image_url"],
        "status": row["status"],
        "held_at_desk": bool(row["held_at_desk"]),
        "contact_note": row["contact_note"],
        "verification_question": row["verification_question"],
        "tags": row["tags"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "claims_count": row["claims_count"] if "claims_count" in row.keys() else 0,
        "pending_claims_count": row["pending_claims_count"] if "pending_claims_count" in row.keys() else 0,
        "is_owner": is_owner,
    }
    if can_see_secret:
        item_dict["verification_answer"] = row["verification_answer"]
    if is_owner or is_admin:
        item_dict["poster_email"] = row["poster_email"]
        item_dict["poster_student_id"] = row["poster_student_id"]
    return item_dict


def _tokenize(text: str) -> set[str]:
    """Extract normalized alphanumeric search tokens for Lost-Found matching."""
    words = re.findall(r"[a-z0-9]{2,}", text.lower())
    return {w for w in words if w not in STOPWORDS}


def _find_potential_matches(
    conn: sqlite3.Connection,
    source_item: sqlite3.Row,
    viewer: dict[str, Any] | None,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Find opposite-type active items likely matching a lost or found item."""
    opposite_type = "found" if source_item["type"] == "lost" else "lost"
    candidates = conn.execute(
        """
        SELECT i.*, u.name AS poster_name, u.role AS poster_role,
               u.email AS poster_email, u.student_id AS poster_student_id,
               (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id) AS claims_count,
               (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id AND c.status = 'pending') AS pending_claims_count
        FROM items i
        JOIN users u ON u.id = i.user_id
        WHERE i.type = ? AND i.status = 'active' AND i.id != ?
        ORDER BY i.created_at DESC
        LIMIT 60
        """,
        (opposite_type, source_item["id"]),
    ).fetchall()

    source_tokens = _tokenize(
        f"{source_item['title']} {source_item['description']} {source_item['tags']}"
    )
    scored: list[tuple[int, dict[str, Any]]] = []
    for cand in candidates:
        score = 0
        if cand["category"] == source_item["category"]:
            score += 3
        if cand["building"] == source_item["building"]:
            score += 2
        cand_tokens = _tokenize(f"{cand['title']} {cand['description']} {cand['tags']}")
        overlap = len(source_tokens & cand_tokens)
        score += overlap * 2
        if score >= 3:
            item_obj = _serialize_item(cand, viewer)
            item_obj["match_score"] = score
            scored.append((score, item_obj))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:limit]]


def _get_stats(conn: sqlite3.Connection) -> dict[str, int]:
    """Compute summary item and claim metrics for header counters."""
    rows = conn.execute("SELECT status, type, COUNT(*) AS cnt FROM items GROUP BY status, type").fetchall()
    counts = {
        "active_lost": 0,
        "active_found": 0,
        "claimed": 0,
        "resolved": 0,
        "pending_review": 0,
        "total_active": 0,
    }
    for r in rows:
        if r["status"] == "active":
            counts["total_active"] += r["cnt"]
            if r["type"] == "lost":
                counts["active_lost"] += r["cnt"]
            else:
                counts["active_found"] += r["cnt"]
        elif r["status"] == "claimed":
            counts["claimed"] += r["cnt"]
        elif r["status"] == "resolved":
            counts["resolved"] += r["cnt"]
        elif r["status"] == "pending_review":
            counts["pending_review"] += r["cnt"]
    counts["pending_claims"] = conn.execute(
        "SELECT COUNT(*) AS c FROM claims WHERE status = 'pending'"
    ).fetchone()["c"]
    return counts


def _public_config_payload(cfg: dict[str, Any]) -> dict[str, Any]:
    """Return client-safe configuration metadata."""
    return {
        "college_name": cfg["college_name"],
        "college_short_name": cfg["college_short_name"],
        "tagline": cfg["tagline"],
        "security_desk_location": cfg["security_desk_location"],
        "security_desk_phone": cfg["security_desk_phone"],
        "allowed_email_domains": cfg["allowed_email_domains"],
        "enforce_college_email": bool(cfg["enforce_college_email"]),
        "require_admin_approval": bool(cfg["require_admin_approval"]),
        "max_upload_mb": int(cfg["max_upload_mb"]),
        "buildings": cfg["buildings"],
        "categories": cfg["categories"],
    }


def _csv_safe(value: Any) -> str:
    """Prevent spreadsheet formula injection when exporting CSV logs."""
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def handle_api_request(
    method: str,
    path: str,
    query_string: str,
    body_bytes: bytes,
    headers: dict[str, str],
    conn: sqlite3.Connection,
    user: dict[str, Any] | None,
    raw_token: str | None,
    upload_dir: Path,
) -> ApiResponse:
    """Dispatch all /api/* routes and return structured ApiResponse objects."""
    cfg = get_effective_config(conn)
    query = parse_qs(query_string, keep_blank_values=False)

    def json_body() -> dict[str, Any]:
        if not body_bytes:
            return {}
        try:
            parsed = json.loads(body_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(400, "Invalid JSON request body.") from exc
        if not isinstance(parsed, dict):
            raise ApiError(400, "JSON payload must be an object.")
        return parsed

    # ---- Bootstrap & Auth ----
    if method == "GET" and path == "/api/bootstrap":
        unread = 0
        if user:
            unread = conn.execute(
                "SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND is_read = 0",
                (user["id"],),
            ).fetchone()["c"]
        return ApiResponse(
            200,
            {
                "config": _public_config_payload(cfg),
                "user": user,
                "unread_notifications": unread,
                "stats": _get_stats(conn),
            },
        )

    if method == "POST" and path == "/api/auth/register":
        payload = json_body()
        name = _clean_text(payload.get("name"), 80)
        email = _clean_text(payload.get("email"), 120).lower()
        student_id = _clean_text(payload.get("student_id"), 40).upper()
        password = str(payload.get("password") or "")

        if len(name) < 2:
            raise ApiError(400, "Please enter your full name (at least 2 characters).")
        if not is_allowed_college_email(email, cfg):
            domains = ", ".join(cfg.get("allowed_email_domains") or [".edu"])
            raise ApiError(
                400,
                f"Please use a valid college email ({domains}).",
            )
        if len(student_id) < 3:
            raise ApiError(400, "Please provide your Student / Campus ID (e.g., STU-2026-1042).")
        if len(password) < 6:
            raise ApiError(400, "Password must be at least 6 characters long.")

        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise ApiError(409, "An account with that college email already exists.")

        now_iso = utc_iso()
        cur = conn.execute(
            "INSERT INTO users (name, email, student_id, password_hash, role, is_active, created_at) "
            "VALUES (?, ?, ?, ?, 'student', 1, ?)",
            (name, email, student_id, hash_password(password), now_iso),
        )
        conn.commit()
        user_id = cur.lastrowid
        assert user_id is not None
        session_token, _ = create_session(conn, user_id)
        created_user = {
            "id": user_id,
            "name": name,
            "email": email,
            "student_id": student_id,
            "role": "student",
            "is_active": True,
            "created_at": now_iso,
        }
        return ApiResponse(
            201,
            {"user": created_user},
            headers={"Set-Cookie": make_session_cookie(session_token)},
        )

    if method == "POST" and path == "/api/auth/login":
        payload = json_body()
        email = _clean_text(payload.get("email"), 120).lower()
        password = str(payload.get("password") or "")
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            raise ApiError(401, "Invalid email or password.")
        if not row["is_active"]:
            raise ApiError(403, "Your account is currently suspended. Contact Campus Security.")

        session_token, _ = create_session(conn, row["id"])
        logged_user = {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "student_id": row["student_id"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        }
        return ApiResponse(
            200,
            {"user": logged_user},
            headers={"Set-Cookie": make_session_cookie(session_token)},
        )

    if method == "POST" and path == "/api/auth/logout":
        delete_session(conn, raw_token)
        return ApiResponse(
            200,
            {"ok": True},
            headers={"Set-Cookie": make_clear_session_cookie()},
        )

    if method == "GET" and path == "/api/auth/me":
        authed = _require_user(user)
        return ApiResponse(200, {"user": authed})

    # ---- Image Uploads ----
    if method == "POST" and path == "/api/uploads":
        _require_user(user)
        max_bytes = int(cfg.get("max_upload_mb", 5)) * 1024 * 1024
        content_type = headers.get("content-type", "").lower()

        raw_image: bytes
        if "application/json" in content_type:
            payload = json_body()
            data_url = str(payload.get("data_url") or "")
            match = re.match(r"^data:image/[a-zA-Z0-9+.-]+;base64,(.+)$", data_url)
            if not match:
                raise ApiError(400, "Invalid image data URL.")
            try:
                raw_image = base64.b64decode(match.group(1), validate=True)
            except Exception as exc:
                raise ApiError(400, "Corrupt base64 image payload.") from exc
        else:
            raw_image = body_bytes

        if not raw_image:
            raise ApiError(400, "No image file received.")
        if len(raw_image) > max_bytes:
            raise ApiError(413, f"Image exceeds maximum size of {cfg.get('max_upload_mb', 5)} MB.")

        ext = _detect_image_extension(raw_image)
        if not ext:
            raise ApiError(400, "Unsupported image format. Upload PNG, JPEG, WebP, or GIF.")

        upload_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{secrets.token_hex(16)}.{ext}"
        (upload_dir / filename).write_bytes(raw_image)
        return ApiResponse(201, {"url": f"/uploads/{filename}"})

    # ---- Items CRUD & Matching ----
    if method == "GET" and path == "/api/items":
        item_type = (query.get("type") or ["all"])[0].lower()
        status_filter = (query.get("status") or ["open"])[0].lower()
        category = (query.get("category") or ["all"])[0]
        building = (query.get("building") or ["all"])[0]
        held_only = (query.get("held_at_desk") or ["0"])[0] == "1"
        q_text = _clean_text((query.get("q") or [""])[0], 120)
        sort_by = (query.get("sort") or ["newest"])[0].lower()

        clauses = ["1=1"]
        params: list[Any] = []

        is_admin = bool(user and user["role"] == "admin")
        if not is_admin:
            if user:
                clauses.append("(i.status != 'archived' AND (i.status != 'pending_review' OR i.user_id = ?))")
                params.append(user["id"])
            else:
                clauses.append("i.status NOT IN ('pending_review', 'archived')")

        if item_type in VALID_ITEM_TYPES:
            clauses.append("i.type = ?")
            params.append(item_type)

        if status_filter == "open":
            clauses.append("i.status IN ('active', 'claimed')")
        elif status_filter in VALID_ITEM_STATUSES:
            clauses.append("i.status = ?")
            params.append(status_filter)

        if category and category != "all":
            clauses.append("i.category = ?")
            params.append(category)

        if building and building != "all":
            clauses.append("i.building = ?")
            params.append(building)

        if held_only:
            clauses.append("i.held_at_desk = 1")

        if q_text:
            like = f"%{q_text}%"
            clauses.append(
                "(i.title LIKE ? OR i.description LIKE ? OR i.building LIKE ? "
                "OR i.location_detail LIKE ? OR i.tags LIKE ?)"
            )
            params.extend([like, like, like, like, like])

        order_sql = "i.created_at DESC"
        if sort_by == "oldest":
            order_sql = "i.created_at ASC"
        elif sort_by == "updated":
            order_sql = "i.updated_at DESC"

        sql = f"""
            SELECT i.*, u.name AS poster_name, u.role AS poster_role,
                   u.email AS poster_email, u.student_id AS poster_student_id,
                   (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id) AS claims_count,
                   (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id AND c.status = 'pending') AS pending_claims_count
            FROM items i
            JOIN users u ON u.id = i.user_id
            WHERE {' AND '.join(clauses)}
            ORDER BY {order_sql}
            LIMIT 120
        """
        rows = conn.execute(sql, params).fetchall()
        return ApiResponse(
            200,
            {
                "items": [_serialize_item(r, user) for r in rows],
                "stats": _get_stats(conn),
            },
        )

    item_detail_match = re.fullmatch(r"/api/items/(\d+)", path)
    if item_detail_match:
        item_id = int(item_detail_match.group(1))
        row = conn.execute(
            """
            SELECT i.*, u.name AS poster_name, u.role AS poster_role,
                   u.email AS poster_email, u.student_id AS poster_student_id,
                   (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id) AS claims_count,
                   (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id AND c.status = 'pending') AS pending_claims_count
            FROM items i
            JOIN users u ON u.id = i.user_id
            WHERE i.id = ?
            """,
            (item_id,),
        ).fetchone()
        if not row:
            raise ApiError(404, "Item not found.")

        is_owner = bool(user and user["id"] == row["user_id"])
        is_admin = bool(user and user["role"] == "admin")

        if row["status"] == "pending_review" and not (is_owner or is_admin):
            raise ApiError(404, "Item is pending review and not yet public.")
        if row["status"] == "archived" and not (is_owner or is_admin):
            raise ApiError(404, "Item is archived.")

        if method == "GET":
            item_obj = _serialize_item(row, user)
            matches = _find_potential_matches(conn, row, user)

            claims_list: list[dict[str, Any]] = []
            my_claim: dict[str, Any] | None = None
            has_approved_claim = False

            if is_owner or is_admin:
                claim_rows = conn.execute(
                    """
                    SELECT c.*, cu.name AS claimant_name, cu.email AS claimant_email,
                           cu.student_id AS claimant_student_id
                    FROM claims c
                    JOIN users cu ON cu.id = c.claimant_id
                    WHERE c.item_id = ?
                    ORDER BY c.created_at DESC
                    """,
                    (item_id,),
                ).fetchall()
                for c in claim_rows:
                    claims_list.append(
                        {
                            "id": c["id"],
                            "item_id": c["item_id"],
                            "claimant_id": c["claimant_id"],
                            "claimant_name": c["claimant_name"],
                            "claimant_email": c["claimant_email"],
                            "claimant_student_id": c["claimant_student_id"],
                            "claim_type": c["claim_type"],
                            "verification_response": c["verification_response"],
                            "message": c["message"],
                            "proof_image_url": c["proof_image_url"],
                            "status": c["status"],
                            "reviewer_note": c["reviewer_note"],
                            "created_at": c["created_at"],
                            "updated_at": c["updated_at"],
                        }
                    )
            elif user:
                c_row = conn.execute(
                    "SELECT * FROM claims WHERE item_id = ? AND claimant_id = ? ORDER BY created_at DESC LIMIT 1",
                    (item_id, user["id"]),
                ).fetchone()
                if c_row:
                    my_claim = {
                        "id": c_row["id"],
                        "claim_type": c_row["claim_type"],
                        "verification_response": c_row["verification_response"],
                        "message": c_row["message"],
                        "proof_image_url": c_row["proof_image_url"],
                        "status": c_row["status"],
                        "reviewer_note": c_row["reviewer_note"],
                        "created_at": c_row["created_at"],
                    }
                    has_approved_claim = c_row["status"] == "approved"

            if is_owner or is_admin or has_approved_claim:
                item_obj["poster_contact"] = {
                    "name": row["poster_name"],
                    "email": row["poster_email"],
                    "student_id": row["poster_student_id"],
                    "contact_note": row["contact_note"],
                }

            return ApiResponse(
                200,
                {
                    "item": item_obj,
                    "matches": matches,
                    "claims": claims_list,
                    "my_claim": my_claim,
                },
            )

        if method == "PATCH":
            authed = _require_user(user)
            if not (is_owner or is_admin):
                raise ApiError(403, "Only the poster or Campus Security can edit this report.")
            payload = json_body()

            updates: dict[str, Any] = {}
            if "title" in payload:
                title = _clean_text(payload["title"], 120)
                if len(title) < 3:
                    raise ApiError(400, "Title must be at least 3 characters.")
                updates["title"] = title
            if "category" in payload:
                cat = _clean_text(payload["category"], 50)
                if cat not in cfg["categories"]:
                    raise ApiError(400, "Invalid item category.")
                updates["category"] = cat
            if "description" in payload:
                desc = _clean_text(payload["description"], 1200, allow_newlines=True)
                if len(desc) < 10:
                    raise ApiError(400, "Description must be at least 10 characters.")
                updates["description"] = desc
            if "building" in payload:
                bld = _clean_text(payload["building"], 80)
                if bld not in cfg["buildings"]:
                    raise ApiError(400, "Invalid campus building.")
                updates["building"] = bld
            if "location_detail" in payload:
                updates["location_detail"] = _clean_text(payload["location_detail"], 140)
            if "event_date" in payload:
                ev = _clean_text(payload["event_date"], 20)
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ev):
                    raise ApiError(400, "Event date must use YYYY-MM-DD format.")
                updates["event_date"] = ev
            if "image_url" in payload:
                updates["image_url"] = _validate_image_url(payload["image_url"])
            if "contact_note" in payload:
                updates["contact_note"] = _clean_text(payload["contact_note"], 240)
            if "verification_question" in payload:
                updates["verification_question"] = _clean_text(payload["verification_question"], 200)
            if "verification_answer" in payload:
                updates["verification_answer"] = _clean_text(payload["verification_answer"], 200)
            if "tags" in payload:
                updates["tags"] = _clean_text(payload["tags"], 160)
            if "held_at_desk" in payload:
                if not is_admin and row["type"] == "lost":
                    raise ApiError(403, "Only Campus Security can mark lost items as held at desk.")
                updates["held_at_desk"] = 1 if bool(payload["held_at_desk"]) else 0
            if "status" in payload:
                next_status = _clean_text(payload["status"], 30).lower()
                if next_status not in VALID_ITEM_STATUSES:
                    raise ApiError(400, "Invalid status.")
                if next_status == "active" and row["status"] == "pending_review" and not is_admin:
                    raise ApiError(403, "Only Campus Security can approve pending items.")
                updates["status"] = next_status

            if not updates:
                raise ApiError(400, "No valid fields to update.")

            updates["updated_at"] = utc_iso()
            set_sql = ", ".join(f"{col} = ?" for col in updates)
            conn.execute(
                f"UPDATE items SET {set_sql} WHERE id = ?",
                [*updates.values(), item_id],
            )
            if updates.get("status") == "active" and row["status"] == "pending_review" and row["user_id"] != authed["id"]:
                _add_notification(
                    conn,
                    row["user_id"],
                    item_id,
                    "Report approved",
                    f"Campus Security approved and published '{row['title']}'.",
                )
            conn.commit()

            refreshed = conn.execute(
                """
                SELECT i.*, u.name AS poster_name, u.role AS poster_role,
                       u.email AS poster_email, u.student_id AS poster_student_id,
                       (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id) AS claims_count,
                       (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id AND c.status = 'pending') AS pending_claims_count
                FROM items i JOIN users u ON u.id = i.user_id WHERE i.id = ?
                """,
                (item_id,),
            ).fetchone()
            return ApiResponse(200, {"item": _serialize_item(refreshed, user)})

        if method == "DELETE":
            _require_user(user)
            if not (is_owner or is_admin):
                raise ApiError(403, "Only the poster or Campus Security can delete this report.")
            conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
            conn.commit()
            return ApiResponse(200, {"deleted": True})

    if method == "POST" and path == "/api/items":
        authed = _require_user(user)
        payload = json_body()

        item_type = _clean_text(payload.get("type"), 10).lower()
        title = _clean_text(payload.get("title"), 120)
        category = _clean_text(payload.get("category"), 50)
        description = _clean_text(payload.get("description"), 1200, allow_newlines=True)
        building = _clean_text(payload.get("building"), 80)
        location_detail = _clean_text(payload.get("location_detail"), 140)
        event_date = _clean_text(payload.get("event_date"), 20) or utc_iso()[:10]
        image_url = _validate_image_url(payload.get("image_url"))
        held_at_desk = 1 if bool(payload.get("held_at_desk")) else 0
        contact_note = _clean_text(payload.get("contact_note"), 240)
        verification_question = _clean_text(payload.get("verification_question"), 200)
        verification_answer = _clean_text(payload.get("verification_answer"), 200)
        tags = _clean_text(payload.get("tags"), 160)

        if item_type not in VALID_ITEM_TYPES:
            raise ApiError(400, "Report type must be 'lost' or 'found'.")
        if len(title) < 3:
            raise ApiError(400, "Please enter an item title (at least 3 characters).")
        if category not in cfg["categories"]:
            raise ApiError(400, "Please choose a valid category.")
        if len(description) < 10:
            raise ApiError(400, "Please provide a helpful description (at least 10 characters).")
        if building not in cfg["buildings"]:
            raise ApiError(400, "Please choose a valid campus building.")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", event_date):
            raise ApiError(400, "Event date must use YYYY-MM-DD format.")

        initial_status = (
            "pending_review"
            if cfg.get("require_admin_approval") and authed["role"] != "admin"
            else "active"
        )
        now_iso = utc_iso()
        cur = conn.execute(
            """
            INSERT INTO items (
                user_id, type, title, category, description, building, location_detail,
                event_date, image_url, status, held_at_desk, contact_note,
                verification_question, verification_answer, tags, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                authed["id"],
                item_type,
                title,
                category,
                description,
                building,
                location_detail,
                event_date,
                image_url,
                initial_status,
                held_at_desk,
                contact_note,
                verification_question,
                verification_answer,
                tags,
                now_iso,
                now_iso,
            ),
        )
        new_id = cur.lastrowid
        assert new_id is not None

        if initial_status == "pending_review":
            _notify_admins(
                conn,
                new_id,
                "New report awaiting moderation",
                f"{authed['name']} submitted '{title}' ({item_type.upper()}).",
                exclude_id=authed["id"],
            )

        conn.commit()
        created = conn.execute(
            """
            SELECT i.*, u.name AS poster_name, u.role AS poster_role,
                   u.email AS poster_email, u.student_id AS poster_student_id,
                   0 AS claims_count, 0 AS pending_claims_count
            FROM items i JOIN users u ON u.id = i.user_id WHERE i.id = ?
            """,
            (new_id,),
        ).fetchone()
        matches = _find_potential_matches(conn, created, user)
        return ApiResponse(
            201,
            {
                "item": _serialize_item(created, user),
                "matches": matches,
            },
        )

    # ---- Claims & Verification Workflow ----
    claims_create_match = re.fullmatch(r"/api/items/(\d+)/claims", path)
    if method == "POST" and claims_create_match:
        authed = _require_user(user)
        item_id = int(claims_create_match.group(1))
        item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not item or item["status"] in ("archived", "pending_review"):
            raise ApiError(404, "Item is not available for claims.")
        if item["status"] == "resolved":
            raise ApiError(400, "This item has already been reunited and resolved.")
        if item["user_id"] == authed["id"]:
            raise ApiError(400, "You cannot submit a claim on your own posting.")

        duplicate = conn.execute(
            "SELECT id FROM claims WHERE item_id = ? AND claimant_id = ? AND status = 'pending'",
            (item_id, authed["id"]),
        ).fetchone()
        if duplicate:
            raise ApiError(409, "You already have a pending claim awaiting review on this item.")

        payload = json_body()
        default_claim_type = "found_report" if item["type"] == "lost" else "claim"
        claim_type = _clean_text(payload.get("claim_type") or default_claim_type, 20).lower()
        if claim_type not in VALID_CLAIM_TYPES:
            raise ApiError(400, "Invalid claim type.")

        verification_response = _clean_text(payload.get("verification_response"), 500, allow_newlines=True)
        message = _clean_text(payload.get("message"), 600, allow_newlines=True)
        proof_image_url = _validate_image_url(payload.get("proof_image_url"))

        if len(verification_response) < 3:
            raise ApiError(
                400,
                "Please enter your verification answer or specific identifying details (at least 3 characters).",
            )

        now_iso = utc_iso()
        cur = conn.execute(
            """
            INSERT INTO claims (
                item_id, claimant_id, claim_type, verification_response, message,
                proof_image_url, status, reviewer_note, reviewed_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending', '', NULL, ?, ?)
            """,
            (
                item_id,
                authed["id"],
                claim_type,
                verification_response,
                message,
                proof_image_url,
                now_iso,
                now_iso,
            ),
        )
        claim_id = cur.lastrowid

        verb = "reported finding" if claim_type == "found_report" else "submitted a claim for"
        _add_notification(
            conn,
            item["user_id"],
            item_id,
            "New verification request",
            f"{authed['name']} {verb} '{item['title']}'.",
        )
        if item["held_at_desk"]:
            _notify_admins(
                conn,
                item_id,
                "Security Desk claim submitted",
                f"{authed['name']} submitted a claim on desk-held item '{item['title']}'.",
                exclude_id=item["user_id"],
            )
        conn.commit()
        return ApiResponse(201, {"claim_id": claim_id, "status": "pending"})

    claim_decision_match = re.fullmatch(r"/api/claims/(\d+)/decision", path)
    if method == "POST" and claim_decision_match:
        authed = _require_user(user)
        claim_id = int(claim_decision_match.group(1))
        claim = conn.execute(
            """
            SELECT c.*, i.user_id AS item_owner_id, i.title AS item_title, i.status AS item_status
            FROM claims c
            JOIN items i ON i.id = c.item_id
            WHERE c.id = ?
            """,
            (claim_id,),
        ).fetchone()
        if not claim:
            raise ApiError(404, "Claim not found.")

        is_owner = authed["id"] == claim["item_owner_id"]
        is_admin = authed["role"] == "admin"
        if not (is_owner or is_admin):
            raise ApiError(403, "Only the item poster or Campus Security can review this claim.")
        if claim["status"] != "pending":
            raise ApiError(400, f"This claim has already been {claim['status']}.")

        payload = json_body()
        action = _clean_text(payload.get("action"), 20).lower()
        reviewer_note = _clean_text(payload.get("reviewer_note"), 300)
        resolve_item = bool(payload.get("resolve_item", False))
        if action not in {"approve", "reject"}:
            raise ApiError(400, "Decision action must be 'approve' or 'reject'.")

        now_iso = utc_iso()
        new_claim_status = "approved" if action == "approve" else "rejected"
        conn.execute(
            "UPDATE claims SET status = ?, reviewer_note = ?, reviewed_by = ?, updated_at = ? WHERE id = ?",
            (new_claim_status, reviewer_note, authed["id"], now_iso, claim_id),
        )

        if action == "approve":
            next_item_status = "resolved" if resolve_item else "claimed"
            conn.execute(
                "UPDATE items SET status = ?, updated_at = ? WHERE id = ?",
                (next_item_status, now_iso, claim["item_id"]),
            )
            other_pending = conn.execute(
                "SELECT id, claimant_id FROM claims WHERE item_id = ? AND id != ? AND status = 'pending'",
                (claim["item_id"], claim_id),
            ).fetchall()
            for other in other_pending:
                conn.execute(
                    "UPDATE claims SET status = 'rejected', reviewer_note = ?, reviewed_by = ?, updated_at = ? WHERE id = ?",
                    ("Another verification claim was approved for this item.", authed["id"], now_iso, other["id"]),
                )
                _add_notification(
                    conn,
                    other["claimant_id"],
                    claim["item_id"],
                    "Claim update",
                    f"Another claim was approved for '{claim['item_title']}'.",
                )
            _add_notification(
                conn,
                claim["claimant_id"],
                claim["item_id"],
                "Claim approved!",
                f"Your verification for '{claim['item_title']}' was approved. Open the item to view handoff contact details.",
            )
        else:
            note_suffix = f" Note: {reviewer_note}" if reviewer_note else ""
            _add_notification(
                conn,
                claim["claimant_id"],
                claim["item_id"],
                "Claim not approved",
                f"Your claim on '{claim['item_title']}' was declined.{note_suffix}",
            )

        conn.commit()
        return ApiResponse(200, {"status": new_claim_status})

    # ---- Student Dashboard & Notifications ----
    if method == "GET" and path == "/api/dashboard":
        authed = _require_user(user)
        my_items_rows = conn.execute(
            """
            SELECT i.*, u.name AS poster_name, u.role AS poster_role,
                   u.email AS poster_email, u.student_id AS poster_student_id,
                   (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id) AS claims_count,
                   (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id AND c.status = 'pending') AS pending_claims_count
            FROM items i JOIN users u ON u.id = i.user_id
            WHERE i.user_id = ?
            ORDER BY i.created_at DESC
            """,
            (authed["id"],),
        ).fetchall()

        incoming_rows = conn.execute(
            """
            SELECT c.*, i.title AS item_title, i.type AS item_type, i.building AS item_building,
                   i.verification_question, i.verification_answer,
                   cu.name AS claimant_name, cu.email AS claimant_email, cu.student_id AS claimant_student_id
            FROM claims c
            JOIN items i ON i.id = c.item_id
            JOIN users cu ON cu.id = c.claimant_id
            WHERE i.user_id = ?
            ORDER BY CASE WHEN c.status = 'pending' THEN 0 ELSE 1 END, c.created_at DESC
            """,
            (authed["id"],),
        ).fetchall()

        my_claims_rows = conn.execute(
            """
            SELECT c.*, i.title AS item_title, i.type AS item_type, i.status AS item_status,
                   i.building AS item_building, i.held_at_desk, i.contact_note,
                   ou.name AS poster_name, ou.email AS poster_email, ou.student_id AS poster_student_id
            FROM claims c
            JOIN items i ON i.id = c.item_id
            JOIN users ou ON ou.id = i.user_id
            WHERE c.claimant_id = ?
            ORDER BY c.created_at DESC
            """,
            (authed["id"],),
        ).fetchall()

        notif_rows = conn.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 30",
            (authed["id"],),
        ).fetchall()

        my_claims_out = []
        for c in my_claims_rows:
            entry = {
                "id": c["id"],
                "item_id": c["item_id"],
                "item_title": c["item_title"],
                "item_type": c["item_type"],
                "item_status": c["item_status"],
                "item_building": c["item_building"],
                "held_at_desk": bool(c["held_at_desk"]),
                "claim_type": c["claim_type"],
                "verification_response": c["verification_response"],
                "message": c["message"],
                "status": c["status"],
                "reviewer_note": c["reviewer_note"],
                "created_at": c["created_at"],
                "poster_name": c["poster_name"],
            }
            if c["status"] == "approved":
                entry["unlocked_contact"] = {
                    "email": c["poster_email"],
                    "student_id": c["poster_student_id"],
                    "contact_note": c["contact_note"],
                }
            my_claims_out.append(entry)

        incoming_out = [
            {
                "id": c["id"],
                "item_id": c["item_id"],
                "item_title": c["item_title"],
                "item_type": c["item_type"],
                "item_building": c["item_building"],
                "verification_question": c["verification_question"],
                "verification_answer": c["verification_answer"],
                "claimant_name": c["claimant_name"],
                "claimant_email": c["claimant_email"],
                "claimant_student_id": c["claimant_student_id"],
                "claim_type": c["claim_type"],
                "verification_response": c["verification_response"],
                "message": c["message"],
                "proof_image_url": c["proof_image_url"],
                "status": c["status"],
                "reviewer_note": c["reviewer_note"],
                "created_at": c["created_at"],
            }
            for c in incoming_rows
        ]

        return ApiResponse(
            200,
            {
                "my_items": [_serialize_item(r, authed) for r in my_items_rows],
                "incoming_claims": incoming_out,
                "my_claims": my_claims_out,
                "notifications": [dict(n) for n in notif_rows],
            },
        )

    if method == "POST" and path == "/api/notifications/read":
        authed = _require_user(user)
        payload = json_body()
        notif_id = payload.get("id")
        if notif_id is not None:
            conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                (int(notif_id), authed["id"]),
            )
        else:
            conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (authed["id"],))
        conn.commit()
        return ApiResponse(200, {"ok": True})

    # ---- Admin / Campus Security Panel ----
    if method == "GET" and path == "/api/admin/overview":
        _require_admin(user)
        stats = _get_stats(conn)
        total_items = conn.execute("SELECT COUNT(*) AS c FROM items").fetchone()["c"]
        held_count = conn.execute(
            "SELECT COUNT(*) AS c FROM items WHERE held_at_desk = 1 AND status IN ('active', 'claimed')"
        ).fetchone()["c"]
        stats["total_items"] = total_items
        stats["held_at_desk"] = held_count
        stats["resolution_rate"] = (
            round((stats["resolved"] / total_items) * 100) if total_items else 0
        )

        building_rows = conn.execute(
            "SELECT building, COUNT(*) AS count FROM items GROUP BY building ORDER BY count DESC"
        ).fetchall()
        category_rows = conn.execute(
            "SELECT category, COUNT(*) AS count FROM items GROUP BY category ORDER BY count DESC"
        ).fetchall()

        all_items_rows = conn.execute(
            """
            SELECT i.*, u.name AS poster_name, u.role AS poster_role,
                   u.email AS poster_email, u.student_id AS poster_student_id,
                   (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id) AS claims_count,
                   (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id AND c.status = 'pending') AS pending_claims_count
            FROM items i JOIN users u ON u.id = i.user_id
            ORDER BY CASE WHEN i.status = 'pending_review' THEN 0 ELSE 1 END, i.created_at DESC
            LIMIT 200
            """
        ).fetchall()

        claims_rows = conn.execute(
            """
            SELECT c.*, i.title AS item_title, i.type AS item_type, i.status AS item_status,
                   i.building AS item_building, i.held_at_desk,
                   i.verification_question, i.verification_answer,
                   cu.name AS claimant_name, cu.email AS claimant_email, cu.student_id AS claimant_student_id,
                   ou.name AS owner_name
            FROM claims c
            JOIN items i ON i.id = c.item_id
            JOIN users cu ON cu.id = c.claimant_id
            JOIN users ou ON ou.id = i.user_id
            ORDER BY CASE WHEN c.status = 'pending' THEN 0 ELSE 1 END, c.created_at DESC
            LIMIT 200
            """
        ).fetchall()

        users_rows = conn.execute(
            """
            SELECT u.id, u.name, u.email, u.student_id, u.role, u.is_active, u.created_at,
                   (SELECT COUNT(*) FROM items i WHERE i.user_id = u.id) AS items_count,
                   (SELECT COUNT(*) FROM claims c WHERE c.claimant_id = u.id) AS claims_count
            FROM users u
            ORDER BY u.role ASC, u.created_at DESC
            """
        ).fetchall()

        return ApiResponse(
            200,
            {
                "stats": stats,
                "building_breakdown": [dict(r) for r in building_rows],
                "category_breakdown": [dict(r) for r in category_rows],
                "items": [_serialize_item(r, user, include_private=True) for r in all_items_rows],
                "claims": [dict(r) for r in claims_rows],
                "users": [dict(r) for r in users_rows],
                "settings": _public_config_payload(cfg),
            },
        )

    admin_user_match = re.fullmatch(r"/api/admin/users/(\d+)", path)
    if method == "PATCH" and admin_user_match:
        authed = _require_admin(user)
        target_id = int(admin_user_match.group(1))
        if target_id == authed["id"]:
            raise ApiError(400, "You cannot change your own active status or admin role.")

        target = conn.execute("SELECT id, role, is_active FROM users WHERE id = ?", (target_id,)).fetchone()
        if not target:
            raise ApiError(404, "User not found.")

        payload = json_body()
        updates: dict[str, Any] = {}
        if "is_active" in payload:
            updates["is_active"] = 1 if bool(payload["is_active"]) else 0
        if "role" in payload:
            role = _clean_text(payload["role"], 20).lower()
            if role not in {"student", "admin"}:
                raise ApiError(400, "Role must be 'student' or 'admin'.")
            updates["role"] = role
        if not updates:
            raise ApiError(400, "No valid user updates provided.")

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE users SET {set_sql} WHERE id = ?", [*updates.values(), target_id])
        if updates.get("is_active") == 0:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
        conn.commit()
        return ApiResponse(200, {"ok": True})

    if method == "PATCH" and path == "/api/admin/settings":
        _require_admin(user)
        payload = json_body()
        updates: dict[str, Any] = {}
        if "college_name" in payload:
            val = _clean_text(payload["college_name"], 80)
            if len(val) < 2:
                raise ApiError(400, "College name cannot be empty.")
            updates["college_name"] = val
        if "college_short_name" in payload:
            val = _clean_text(payload["college_short_name"], 30)
            if len(val) < 2:
                raise ApiError(400, "Short name cannot be empty.")
            updates["college_short_name"] = val
        if "tagline" in payload:
            updates["tagline"] = _clean_text(payload["tagline"], 120)
        if "security_desk_location" in payload:
            updates["security_desk_location"] = _clean_text(payload["security_desk_location"], 140)
        if "security_desk_phone" in payload:
            updates["security_desk_phone"] = _clean_text(payload["security_desk_phone"], 40)
        if "enforce_college_email" in payload:
            updates["enforce_college_email"] = bool(payload["enforce_college_email"])
        if "require_admin_approval" in payload:
            updates["require_admin_approval"] = bool(payload["require_admin_approval"])
        if "allowed_email_domains" in payload:
            raw_domains = payload["allowed_email_domains"]
            if isinstance(raw_domains, str):
                domains = [d.strip().lower() for d in raw_domains.split(",") if d.strip()]
            elif isinstance(raw_domains, list):
                domains = [str(d).strip().lower() for d in raw_domains if str(d).strip()]
            else:
                raise ApiError(400, "allowed_email_domains must be a list or comma-separated string.")
            updates["allowed_email_domains"] = domains

        merged = update_runtime_settings(conn, updates)
        return ApiResponse(200, {"settings": _public_config_payload(merged)})

    if method == "GET" and path == "/api/admin/export.csv":
        _require_admin(user)
        rows = conn.execute(
            """
            SELECT i.id, i.type, i.status, i.title, i.category, i.building,
                   i.location_detail, i.event_date, i.held_at_desk,
                   u.name AS poster_name, u.email AS poster_email, i.created_at
            FROM items i
            JOIN users u ON u.id = i.user_id
            ORDER BY i.created_at DESC
            """
        ).fetchall()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "ID", "Type", "Status", "Title", "Category", "Building",
            "Location Detail", "Event Date", "Held at Security Desk",
            "Reporter", "Reporter Email", "Created At",
        ])
        for r in rows:
            writer.writerow([
                r["id"],
                _csv_safe(r["type"]),
                _csv_safe(r["status"]),
                _csv_safe(r["title"]),
                _csv_safe(r["category"]),
                _csv_safe(r["building"]),
                _csv_safe(r["location_detail"]),
                _csv_safe(r["event_date"]),
                "Yes" if r["held_at_desk"] else "No",
                _csv_safe(r["poster_name"]),
                _csv_safe(r["poster_email"]),
                _csv_safe(r["created_at"]),
            ])
        return ApiResponse(
            200,
            raw_bytes=buf.getvalue().encode("utf-8"),
            content_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="campus_lost_and_found_log.csv"'},
        )

    raise ApiError(404, f"Unknown API endpoint: {method} {path}")
