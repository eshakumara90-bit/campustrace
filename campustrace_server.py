"""CampusTrace HTTP server entry point serving the REST API, uploads, and dark-mode SPA."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from campustrace_api import ApiError, ApiResponse, handle_api_request
from campustrace_auth import extract_session_token, get_user_by_token
from campustrace_config import BASE_DIR
from campustrace_db import DEFAULT_DB_PATH, DEFAULT_UPLOAD_DIR, get_connection, init_db, reset_demo_db

STATIC_DIR = BASE_DIR / "static"

SAFE_IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


class CampusServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying DB and upload directory configuration."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        db_path: Path = DEFAULT_DB_PATH,
        upload_dir: Path = DEFAULT_UPLOAD_DIR,
        static_dir: Path = STATIC_DIR,
    ) -> None:
        self.db_path = db_path
        self.upload_dir = upload_dir
        self.static_dir = static_dir
        super().__init__(server_address, CampusRequestHandler)


class CampusRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler dispatching API calls, uploaded media, and SPA static files."""

    server: CampusServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Keep console logging concise and readable."""
        print(f"[CampusTrace] {self.address_string()} - {format % args}")

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        parsed = urlsplit(self.path)
        clean_path = unquote(parsed.path)

        if clean_path.startswith("/api/"):
            self._handle_api(method, clean_path, parsed.query)
            return

        if method != "GET":
            self._send_json(405, {"error": "Method not allowed."})
            return

        if clean_path.startswith("/uploads/"):
            self._serve_upload(clean_path[len("/uploads/"):])
            return

        if clean_path.startswith("/static/"):
            self._serve_static(clean_path[len("/static/"):])
            return

        # Serve SPA shell for root and client-side paths
        if clean_path in {"/", "/index.html", "/dashboard", "/admin"}:
            self._serve_static("index.html")
            return

        self._send_json(404, {"error": "Resource not found."})

    def _read_body(self) -> bytes:
        length_header = self.headers.get("Content-Length")
        if not length_header:
            return b""
        try:
            length = int(length_header)
        except ValueError as exc:
            raise ApiError(400, "Invalid Content-Length header.") from exc
        if length < 0 or length > 8 * 1024 * 1024:
            raise ApiError(413, "Request payload too large.")
        return self.rfile.read(length) if length > 0 else b""

    def _handle_api(self, method: str, path: str, query_string: str) -> None:
        conn = get_connection(self.server.db_path)
        try:
            raw_token = extract_session_token(self.headers.get("Cookie"))
            user = get_user_by_token(conn, raw_token)
            body_bytes = self._read_body()
            header_map = {k.lower(): v for k, v in self.headers.items()}
            resp = handle_api_request(
                method=method,
                path=path,
                query_string=query_string,
                body_bytes=body_bytes,
                headers=header_map,
                conn=conn,
                user=user,
                raw_token=raw_token,
                upload_dir=self.server.upload_dir,
            )
            self._send_api_response(resp)
        except ApiError as err:
            self._send_json(err.status, {"error": err.message, **err.details})
        except Exception as exc:  # pragma: no cover - defensive fallback
            print(f"[CampusTrace] Unhandled error on {method} {path}: {exc!r}")
            self._send_json(500, {"error": "Internal server error."})
        finally:
            conn.close()

    def _send_api_response(self, resp: ApiResponse) -> None:
        if resp.raw_bytes is not None:
            payload = resp.raw_bytes
        else:
            payload = json.dumps(resp.body).encode("utf-8")

        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if resp.headers:
            for k, v in resp.headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, status: int, data: dict[str, Any]) -> None:
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def _serve_upload(self, relative: str) -> None:
        base = self.server.upload_dir.resolve()
        target = (base / relative).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            self._send_json(404, {"error": "Uploaded file not found."})
            return
        mime = SAFE_IMAGE_MIME.get(target.suffix.lower())
        if not mime:
            self._send_json(403, {"error": "Unsupported file type."})
            return
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=604800")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _serve_static(self, relative: str) -> None:
        base = self.server.static_dir.resolve()
        target = (base / relative).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            self._send_json(404, {"error": "Static asset not found."})
            return
        mime, _ = mimetypes.guess_type(str(target))
        if target.suffix.lower() == ".svg":
            mime = "image/svg+xml"
        elif not mime:
            mime = "application/octet-stream"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if mime.startswith("text/") or mime == "application/javascript" else mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: Path = DEFAULT_DB_PATH,
    upload_dir: Path = DEFAULT_UPLOAD_DIR,
    seed: bool = True,
) -> CampusServer:
    """Initialize SQLite and create a configured CampusServer instance."""
    init_db(db_path=db_path, upload_dir=upload_dir, seed=seed)
    return CampusServer((host, port), db_path=db_path, upload_dir=upload_dir)


def main() -> None:
    """CLI entry point to run the college Lost & Found server."""
    # Render.com (and most PaaS platforms) pass the port via $PORT env variable
    env_port = int(os.environ.get("PORT", 8000))

    parser = argparse.ArgumentParser(description="CampusTrace College Lost & Found Portal")
    parser.add_argument("--host", default="0.0.0.0" if os.environ.get("PORT") else "127.0.0.1",
                        help="Bind address (default: 127.0.0.1 locally, 0.0.0.0 on PaaS)")
    parser.add_argument("--port", type=int, default=env_port, help="Port number (default: $PORT or 8000)")
    parser.add_argument(
        "--reset-demo",
        action="store_true",
        help="Reset database and re-seed demo campus accounts and items before starting",
    )
    args = parser.parse_args()

    if args.reset_demo:
        reset_demo_db()
        print("[CampusTrace] Demo database reset complete.")

    server = create_server(host=args.host, port=args.port)
    actual_port = server.server_address[1]
    print(f"[CampusTrace] Serving college Lost & Found portal at http://{args.host}:{actual_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[CampusTrace] Shutting down server...")
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
