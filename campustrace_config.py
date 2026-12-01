"""Configuration loader for CampusTrace college Lost & Found portal."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "college_name": "CampusTrace University",
    "college_short_name": "CampusTrace",
    "tagline": "Official College Lost & Found Hub",
    "security_desk_location": "Student Union, Room 104 (24/7 Campus Safety Desk)",
    "security_desk_phone": "(555) 014-8800",
    "allowed_email_domains": [".edu", ".ac.in", ".edu.au", "campus.edu"],
    "enforce_college_email": True,
    "require_admin_approval": False,
    "max_upload_mb": 5,
    "buildings": [
        "Main Library",
        "Student Union",
        "Engineering Hall",
        "Science Center",
        "Dining Commons",
        "Athletic Complex",
        "North Residence Hall",
        "Arts & Humanities",
        "Campus Security Desk",
        "Other Campus Area",
    ],
    "categories": [
        "Electronics",
        "ID & Cards",
        "Keys",
        "Bags & Wallets",
        "Books & Study",
        "Apparel",
        "Accessories",
        "Other",
    ],
}


def load_config(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Load college configuration merged with safe defaults."""
    merged = dict(DEFAULT_CONFIG)
    if config_path.exists():
        try:
            with config_path.open("r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                merged.update(raw)
        except (OSError, json.JSONDecodeError):
            pass
    return merged


def is_allowed_college_email(email: str, cfg: dict[str, Any]) -> bool:
    """Validate basic email structure and optional college domain restriction."""
    normalized = email.strip().lower()
    if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
        return False
    local_part, domain = normalized.split("@", 1)
    if not local_part or "." not in domain or " " in normalized:
        return False
    if not cfg.get("enforce_college_email", True):
        return True
    allowed = cfg.get("allowed_email_domains") or [".edu"]
    for suffix in allowed:
        clean = str(suffix).strip().lower()
        if not clean:
            continue
        if clean.startswith(".") and domain.endswith(clean):
            return True
        if domain == clean or domain.endswith("." + clean):
            return True
    return False
