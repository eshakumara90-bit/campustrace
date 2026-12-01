"""End-to-end integration tests for the CampusTrace college Lost & Found portal."""

from __future__ import annotations

import http.cookiejar
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from campustrace_server import create_server


class _ApiClient:
    """Minimal cookie-aware HTTP client for testing the live server."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        raw_bytes: bytes | None = None,
        content_type: str = "application/json",
    ) -> tuple[int, dict | str | bytes]:
        data: bytes | None = None
        headers: dict[str, str] = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif raw_bytes is not None:
            data = raw_bytes
            headers["Content-Type"] = content_type

        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=5) as resp:
                body = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                if "application/json" in ctype:
                    return resp.status, json.loads(body.decode("utf-8"))
                if ctype.startswith("text/"):
                    return resp.status, body.decode("utf-8")
                return resp.status, body
        except urllib.error.HTTPError as err:
            body = err.read()
            ctype = err.headers.get("Content-Type", "")
            if "application/json" in ctype:
                return err.code, json.loads(body.decode("utf-8"))
            return err.code, body.decode("utf-8", errors="replace")


class CampusLostAndFoundTests(unittest.TestCase):
    """Tests covering auth, uploads, items, matching, claims, and admin controls."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp_dir.name)
        self.db_path = tmp_path / "test.db"
        self.upload_dir = tmp_path / "uploads"
        self.server = create_server("127.0.0.1", 0, db_path=self.db_path, upload_dir=self.upload_dir, seed=True)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp_dir.cleanup()

    def test_bootstrap_and_public_feed_hides_verification_answers(self) -> None:
        client = _ApiClient(self.base_url)
        status, boot = client.request("GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertIsNone(boot["user"])
        self.assertGreater(boot["stats"]["active_lost"], 0)

        status, feed = client.request("GET", "/api/items")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(feed["items"]), 7)
        for item in feed["items"]:
            self.assertNotIn("verification_answer", item)
            self.assertNotIn("poster_email", item)

    def test_college_email_enforcement_and_student_registration(self) -> None:
        client = _ApiClient(self.base_url)
        status, bad = client.request(
            "POST",
            "/api/auth/register",
            {
                "name": "Outside User",
                "email": "outside@gmail.com",
                "student_id": "STU-999",
                "password": "Password123!",
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("college email", bad["error"].lower())

        status, ok = client.request(
            "POST",
            "/api/auth/register",
            {
                "name": "Priya Nair",
                "email": "priya.nair@state.edu",
                "student_id": "STU-2026-2201",
                "password": "Password123!",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(ok["user"]["role"], "student")

        status, me = client.request("GET", "/api/auth/me")
        self.assertEqual(status, 200)
        self.assertEqual(me["user"]["email"], "priya.nair@state.edu")

    def test_image_upload_validation_and_serving(self) -> None:
        client = _ApiClient(self.base_url)
        status, _ = client.request("POST", "/api/auth/login", {"email": "maya.lin@campus.edu", "password": "Student123!"})
        self.assertEqual(status, 200)

        # Fake bytes must be rejected
        status, bad = client.request("POST", "/api/uploads", raw_bytes=b"not a real image", content_type="image/png")
        self.assertEqual(status, 400)

        # Minimal valid 1x1 PNG header + bytes
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01"
            b"\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        status, up = client.request("POST", "/api/uploads", raw_bytes=png_bytes, content_type="image/png")
        self.assertEqual(status, 201)
        self.assertTrue(up["url"].startswith("/uploads/"))

        status, fetched = client.request("GET", up["url"])
        self.assertEqual(status, 200)
        self.assertEqual(fetched, png_bytes)

    def test_full_item_claim_verification_and_contact_unlock_flow(self) -> None:
        finder = _ApiClient(self.base_url)
        owner = _ApiClient(self.base_url)

        finder.request("POST", "/api/auth/login", {"email": "jordan.patel@campus.edu", "password": "Student123!"})
        owner.request("POST", "/api/auth/login", {"email": "maya.lin@campus.edu", "password": "Student123!"})

        # Finder posts a found laptop charger matching Maya's lost MacBook area
        status, created = finder.request(
            "POST",
            "/api/items",
            {
                "type": "found",
                "title": "Found MacBook Pro 14 Felt Sleeve",
                "category": "Electronics",
                "description": "Gray felt laptop sleeve found near quiet study carrels on 3rd floor.",
                "building": "Main Library",
                "location_detail": "3rd Floor Desk 34B",
                "event_date": "2026-11-30",
                "verification_question": "What sticker is inside the sleeve?",
                "verification_answer": "Linux penguin",
                "contact_note": "Meet at Main Library lobby",
                "tags": "macbook,laptop,sleeve",
            },
        )
        self.assertEqual(status, 201)
        item_id = created["item"]["id"]
        self.assertGreaterEqual(len(created["matches"]), 1)

        # Owner views item: cannot see expected answer yet, cannot see poster contact yet
        status, detail = owner.request("GET", f"/api/items/{item_id}")
        self.assertEqual(status, 200)
        self.assertNotIn("verification_answer", detail["item"])
        self.assertNotIn("poster_contact", detail["item"])

        # Owner submits claim
        status, claim_res = owner.request(
            "POST",
            f"/api/items/{item_id}/claims",
            {
                "verification_response": "Linux penguin sticker inside!",
                "message": "Can pick up at 3 PM.",
            },
        )
        self.assertEqual(status, 201)
        claim_id = claim_res["claim_id"]

        # Finder reviews and approves claim
        status, dec = finder.request(
            "POST",
            f"/api/claims/{claim_id}/decision",
            {"action": "approve", "resolve_item": True},
        )
        self.assertEqual(status, 200)
        self.assertEqual(dec["status"], "approved")

        # Now claimant sees unlocked poster contact and resolved status
        status, unlocked = owner.request("GET", f"/api/items/{item_id}")
        self.assertEqual(status, 200)
        self.assertEqual(unlocked["item"]["status"], "resolved")
        self.assertEqual(unlocked["item"]["poster_contact"]["email"], "jordan.patel@campus.edu")

    def test_admin_permissions_settings_and_csv_export(self) -> None:
        student = _ApiClient(self.base_url)
        admin = _ApiClient(self.base_url)

        student.request("POST", "/api/auth/login", {"email": "maya.lin@campus.edu", "password": "Student123!"})
        status, denied = student.request("GET", "/api/admin/overview")
        self.assertEqual(status, 403)

        status, _ = admin.request("POST", "/api/auth/login", {"email": "security@campus.edu", "password": "Admin123!"})
        self.assertEqual(status, 200)

        status, overview = admin.request("GET", "/api/admin/overview")
        self.assertEqual(status, 200)
        self.assertGreater(overview["stats"]["total_items"], 0)
        self.assertGreater(len(overview["building_breakdown"]), 0)

        # Admin updates portal settings live
        status, updated_cfg = admin.request(
            "PATCH",
            "/api/admin/settings",
            {"college_name": "Oakridge Tech University", "require_admin_approval": True},
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated_cfg["settings"]["college_name"], "Oakridge Tech University")

        # Subsequent student post goes to pending_review when require_admin_approval is enabled
        status, pending_post = student.request(
            "POST",
            "/api/items",
            {
                "type": "lost",
                "title": "=HYPERLINK(\"http://bad.example\",\"Lost Keys\")",
                "category": "Keys",
                "description": "Lost brass dorm key near cafeteria entrance this morning.",
                "building": "Dining Commons",
                "event_date": "2026-11-30",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(pending_post["item"]["status"], "pending_review")

        # CSV export neutralizes leading '=' formula character
        status, csv_text = admin.request("GET", "/api/admin/export.csv")
        self.assertEqual(status, 200)
        self.assertIn("'=HYPERLINK", csv_text)


if __name__ == "__main__":
    unittest.main()
