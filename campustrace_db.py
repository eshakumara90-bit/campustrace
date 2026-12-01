"""SQLite database initialization, runtime settings, and realistic campus seed data."""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

from campustrace_auth import hash_password, utc_iso, utc_now
from campustrace_config import BASE_DIR, load_config

DEFAULT_DB_PATH = BASE_DIR / "data" / "campustrace.db"
DEFAULT_UPLOAD_DIR = BASE_DIR / "data" / "uploads"

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    student_id TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student' CHECK(role IN ('student', 'admin')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK(type IN ('lost', 'found')),
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    building TEXT NOT NULL,
    location_detail TEXT NOT NULL DEFAULT '',
    event_date TEXT NOT NULL,
    image_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active'
        CHECK(status IN ('pending_review', 'active', 'claimed', 'resolved', 'archived')),
    held_at_desk INTEGER NOT NULL DEFAULT 0,
    contact_note TEXT NOT NULL DEFAULT '',
    verification_question TEXT NOT NULL DEFAULT '',
    verification_answer TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    claimant_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    claim_type TEXT NOT NULL DEFAULT 'claim' CHECK(claim_type IN ('claim', 'found_report')),
    verification_response TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    proof_image_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'rejected')),
    reviewer_note TEXT NOT NULL DEFAULT '',
    reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_items_status_type ON items(status, type);
CREATE INDEX IF NOT EXISTS idx_items_building ON items(building);
CREATE INDEX IF NOT EXISTS idx_items_user ON items(user_id);
CREATE INDEX IF NOT EXISTS idx_claims_item ON claims(item_id);
CREATE INDEX IF NOT EXISTS idx_claims_claimant ON claims(claimant_id);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read);
"""


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a configured SQLite connection with row factory and foreign keys enabled."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH, upload_dir: Path = DEFAULT_UPLOAD_DIR, seed: bool = True) -> None:
    """Initialize database schema, ensure upload dir exists, and optionally seed demo data."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        if seed:
            seed_demo_data(conn)
    finally:
        conn.close()


def reset_demo_db(db_path: Path = DEFAULT_DB_PATH, upload_dir: Path = DEFAULT_UPLOAD_DIR) -> None:
    """Clear existing tables and re-seed fresh campus demo data."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            PRAGMA foreign_keys = OFF;
            DROP TABLE IF EXISTS notifications;
            DROP TABLE IF EXISTS claims;
            DROP TABLE IF EXISTS items;
            DROP TABLE IF EXISTS sessions;
            DROP TABLE IF EXISTS users;
            DROP TABLE IF EXISTS settings;
            PRAGMA foreign_keys = ON;
            """
        )
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        seed_demo_data(conn)
    finally:
        conn.close()


def get_effective_config(conn: sqlite3.Connection) -> dict[str, Any]:
    """Combine config.json defaults with runtime admin settings stored in SQLite."""
    cfg = load_config()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    for row in rows:
        key = row["key"]
        try:
            cfg[key] = json.loads(row["value"])
        except json.JSONDecodeError:
            cfg[key] = row["value"]
    return cfg


def update_runtime_settings(conn: sqlite3.Connection, updates: dict[str, Any]) -> dict[str, Any]:
    """Persist allowed runtime configuration updates in SQLite settings table."""
    allowed_keys = {
        "college_name",
        "college_short_name",
        "tagline",
        "security_desk_location",
        "security_desk_phone",
        "enforce_college_email",
        "require_admin_approval",
        "allowed_email_domains",
    }
    for key, val in updates.items():
        if key not in allowed_keys:
            continue
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(val)),
        )
    conn.commit()
    return get_effective_config(conn)


def seed_demo_data(conn: sqlite3.Connection) -> None:
    """Populate realistic college accounts, lost/found reports, and claims when empty."""
    existing = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    if existing > 0:
        return

    now = utc_now()

    def ago(hours: int) -> str:
        return utc_iso(now - timedelta(hours=hours))

    def day_str(days_ago: int) -> str:
        return (now - timedelta(days=days_ago)).strftime("%Y-%m-%d")

    users = [
        ("Maya Lin", "maya.lin@campus.edu", "STU-2026-0412", hash_password("Student123!"), "student", 1, ago(120)),
        ("Jordan Patel", "jordan.patel@campus.edu", "STU-2026-0891", hash_password("Student123!"), "student", 1, ago(110)),
        ("Samira Rivera", "samira.r@campus.edu", "STU-2026-1138", hash_password("Student123!"), "student", 1, ago(95)),
        ("Officer Elena Vance", "security@campus.edu", "SEC-001", hash_password("Admin123!"), "admin", 1, ago(200)),
    ]
    conn.executemany(
        "INSERT INTO users (name, email, student_id, password_hash, role, is_active, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        users,
    )

    items = [
        (
            1,
            "lost",
            'Space Gray MacBook Pro 14" (M3)',
            "Electronics",
            "Left in a dark gray felt sleeve near the quiet study carrels after my algorithms review session. Has a small matte scratch near the hinge and a custom terminal sticker inside.",
            "Main Library",
            "3rd Floor Quiet Zone, Desk 34B",
            day_str(1),
            "/static/samples/laptop.svg",
            "active",
            0,
            "Please message via CampusTrace or turn in to Main Library circulation desk.",
            "What sticker is right next to the trackpad?",
            "Linux penguin sticker",
            "apple,macbook,laptop,sleeve,cs,algorithms",
            ago(18),
            ago(18),
        ),
        (
            4,
            "found",
            "Apple AirPods Pro (2nd Gen) in Navy Case",
            "Electronics",
            "Turned in by a student who found these charging on a booth bench near the espresso bar. Currently secured at the Campus Safety Desk.",
            "Student Union",
            "1st Floor Espresso Lounge, Booth 4",
            day_str(1),
            "/static/samples/airpods.svg",
            "active",
            1,
            "Held safely at Student Union Room 104. Bring Student ID after verification.",
            "What initials or charm are attached to the navy silicone case?",
            "Silver carabiner with K.M. engraving",
            "airpods,headphones,apple,earbuds,navy",
            ago(14),
            ago(14),
        ),
        (
            2,
            "found",
            "Matte Black Hydro Flask (32 oz) with Robotics Stickers",
            "Accessories",
            "Found sitting outside Lecture Hall 202 after the afternoon Embedded Systems lab. No dents, black straw lid.",
            "Engineering Hall",
            "Room 202 Outside Bench",
            day_str(2),
            "/static/samples/bottle.svg",
            "active",
            0,
            "I am in Engineering Hall most afternoons or can drop it at Security Desk.",
            "Name at least two stickers on the bottom half of the bottle.",
            "IEEE and Moon rover decal",
            "water bottle,hydro flask,robotics,engineering",
            ago(28),
            ago(26),
        ),
        (
            3,
            "lost",
            "Sony WH-1000XM5 Wireless Headphones",
            "Electronics",
            "Matte black over-ear headphones inside their original curved gray zip case. Left them after organic chemistry seminar.",
            "Science Center",
            "Auditorium B, Row G",
            day_str(2),
            "/static/samples/headphones.svg",
            "active",
            0,
            "Reward: iced coffee from Commons if returned before finals!",
            "What extra cable or adapter is tucked inside the case mesh?",
            "USB-C to 3.5mm braided cable and airplane adapter",
            "sony,headphones,xm5,audio,chemistry",
            ago(36),
            ago(36),
        ),
        (
            4,
            "found",
            "Student ID & North Hall Brass Dorm Key on Lanyard",
            "ID & Cards",
            "Found along the brick walkway by the west entrance. Name masked for privacy until verified; held at Campus Security Desk.",
            "Dining Commons",
            "West Courtyard Bike Racks",
            day_str(0),
            "/static/samples/keys_id.svg",
            "active",
            1,
            "Pick up at Campus Security Desk (Student Union 104) with backup photo ID.",
            "What color is the lanyard and what graduation year is on the card?",
            "Emerald green lanyard, Class of 2027",
            "id card,dorm key,lanyard,keys,wallet",
            ago(6),
            ago(6),
        ),
        (
            1,
            "lost",
            "Navy Herschel Backpack + Linear Algebra Notes",
            "Bags & Wallets",
            "Medium navy backpack with brown leather straps. Contains a spiral green notebook, black pen pouch, and TI-84 charger.",
            "Athletic Complex",
            "Main Gym Bleachers (North Side)",
            day_str(3),
            "/static/samples/backpack.svg",
            "active",
            0,
            "Urgent: my midterm review notes are inside that green notebook!",
            "What patch is sewn onto the front pocket?",
            "National Park mountain badge",
            "backpack,bag,herschel,notes,math,notebook",
            ago(52),
            ago(40),
        ),
        (
            2,
            "found",
            "TI-84 Plus CE Graphing Calculator (Mint Green)",
            "Books & Study",
            "Found under a workstation desk in the 2nd floor computer lab. Still powered on with a full battery.",
            "Engineering Hall",
            "2nd Floor CAD Lab, Station 12",
            day_str(1),
            "/static/samples/calculator.svg",
            "active",
            0,
            "Available for pickup near Engineering Hall atrium or Security Desk.",
            "What name or phone number is written on the back slide cover?",
            "D. Morales",
            "calculator,ti84,math,engineering,mint",
            ago(21),
            ago(21),
        ),
        (
            3,
            "found",
            "Caramel Leather Cardholder Wallet",
            "Bags & Wallets",
            "Slim leather cardholder found near the campus shuttle stop. Contains a transit pass and two debit cards (safe at Security Desk).",
            "North Residence Hall",
            "Shuttle Shelter Bench",
            day_str(4),
            "/static/samples/wallet.svg",
            "resolved",
            1,
            "Verified and returned at Campus Security Desk.",
            "What transit card color is in the front slot?",
            "Orange Metro Pass",
            "wallet,cardholder,leather,cards",
            ago(90),
            ago(45),
        ),
        (
            2,
            "lost",
            "MacBook USB-C Charger & Braided Cable (67W)",
            "Electronics",
            "White Apple 67W power brick with a 2m white braided USB-C cable wrapped with a Velcro tie. Left plugged into a floor outlet.",
            "Main Library",
            "2nd Floor Collaboration Tables",
            day_str(0),
            "/static/samples/laptop.svg",
            "active",
            0,
            "Has a tiny neon yellow tape strip wrapped near the brick.",
            "What color is the Velcro strap holding the cable?",
            "Teal Velcro strap",
            "charger,apple,macbook,usb-c,cable",
            ago(4),
            ago(4),
        ),
    ]

    conn.executemany(
        """
        INSERT INTO items (
            user_id, type, title, category, description, building, location_detail,
            event_date, image_url, status, held_at_desk, contact_note,
            verification_question, verification_answer, tags, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        items,
    )

    claims = [
        (
            2,
            1,
            "claim",
            "Silver carabiner clipped to the loop, with K.M. engraved on a tiny tag inside the lid.",
            "I lost these yesterday right after grabbing iced matcha at the Union!",
            "",
            "pending",
            "",
            None,
            ago(5),
            ago(5),
        ),
        (
            3,
            3,
            "claim",
            "IEEE chapter sticker and a black-and-white moon rover decal near the base.",
            "That is definitely my bottle from Embedded Systems lab! Happy to pick up today.",
            "",
            "pending",
            "",
            None,
            ago(8),
            ago(8),
        ),
        (
            8,
            1,
            "claim",
            "Orange campus metro pass in the front slot, plus my student gym barcode.",
            "Picked up safely — thank you so much!",
            "",
            "approved",
            "Verified Student ID match at Security Desk.",
            4,
            ago(65),
            ago(45),
        ),
    ]
    conn.executemany(
        """
        INSERT INTO claims (
            item_id, claimant_id, claim_type, verification_response, message,
            proof_image_url, status, reviewer_note, reviewed_by, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        claims,
    )

    notifications = [
        (
            4,
            2,
            "New claim waiting for desk verification",
            "Maya Lin submitted a claim for 'Apple AirPods Pro (2nd Gen) in Navy Case'.",
            0,
            ago(5),
        ),
        (
            2,
            3,
            "New claim on your Found item",
            "Samira Rivera submitted a verification answer for 'Matte Black Hydro Flask (32 oz) with Robotics Stickers'.",
            0,
            ago(8),
        ),
        (
            1,
            8,
            "Your claim was approved!",
            "Campus Security approved your claim for 'Caramel Leather Cardholder Wallet'.",
            1,
            ago(45),
        ),
    ]
    conn.executemany(
        "INSERT INTO notifications (user_id, item_id, title, message, is_read, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        notifications,
    )

    conn.commit()
