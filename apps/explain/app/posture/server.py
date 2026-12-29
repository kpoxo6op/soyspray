"""Private, append-only takes. Only the authenticated ingress may reach this pod."""

import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote
from uuid import uuid4

CLIENT = Path("/etc/posture/client.crt")
ROOT = Path("/archive")
SITE = Path("/opt/posture")
LIMIT = 512 * 1024**2
ASSETS = {"index.html": "text/html", "app.js": "text/javascript", "app.css": "text/css"}
TYPES = {"webm": "video/webm", "mp4": "video/mp4", "png": "image/png"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data=b"", mime="application/json"):
        if isinstance(data, Path):
            size = data.stat().st_size
        else:
            size = len(data)
        self.send_response(status)
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.end_headers()
        if isinstance(data, Path):
            with data.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)
        else:
            self.wfile.write(data)

    def authenticated(self):
        # Only ingress-nginx can connect. Each virtual host must use its
        # own identity check. Never accept a forwarded GI header on the
        # camera host or a certificate header on the GI host.
        host = self.headers.get("Host")
        if host == "gi.soyspray.vip":
            return bool(self.headers.get("X-authentik-uid"))
        if host != "posture.soyspray.vip" or self.headers.get("ssl-client-verify") != "SUCCESS":
            return False
        certificate = unquote(self.headers.get("ssl-client-cert", "")).strip()
        try:
            return bool(certificate) and certificate == CLIENT.read_text().strip()
        except OSError:
            return False

    def route(self):
        path = self.path.split("?")[0]
        if not self.authenticated() or not path.startswith("/posture/"):
            return ""
        return path[9:] or "index.html"

    def do_GET(self):
        if self.path == "/posture" and self.authenticated():
            self.send_response(302)
            self.send_header("Location", "/posture/")
            self.end_headers()
            return
        if self.path == "/ready":
            return self.reply(200 if os.access(ROOT, os.W_OK) else 503)
        path = self.route()
        if path in ASSETS:
            return self.reply(200, SITE / path, ASSETS[path])
        if path == "entries":
            entries = [
                json.loads(f.read_bytes())
                for f in ROOT.glob("*/entry.json")
                if re.fullmatch("[a-f0-9]{32}", f.parent.name)
            ]
            return self.reply(200, json.dumps(sorted(entries, key=lambda e: e["saved"])).encode())
        if re.fullmatch(r"[a-f0-9]{32}/(take\.(webm|mp4)|[0-3]\.png|entry\.json)", path):
            file = ROOT / path
            if file.is_file():
                return self.reply(200, file, TYPES.get(file.suffix[1:], "application/json"))
        self.reply(404)

    def do_POST(self):
        if (
            self.route() != "entries"
            or self.headers.get("Origin") != "https://" + self.headers["Host"]
            or self.headers.get("X-Posture") != "1"
        ):
            return self.reply(403)
        try:
            length = int(self.headers["Content-Length"])
            if not 1 <= length <= LIMIT:
                return self.reply(413)
            self.connection.settimeout(90)
            # A single JSON line describes the binary parts in wire order.
            line = self.rfile.readline(min(65536, length))
            entry = json.loads(line)
            if not isinstance(entry, dict) or not isinstance(entry.get("parts"), dict):
                return self.reply(400)
            parts = entry["parts"]
            if (
                any(
                    not re.fullmatch(r"take\.(webm|mp4)|[0-3]\.png", k)
                    or type(v) is not int
                    or v <= 0
                    for k, v in parts.items()
                )
                or sum(parts.values()) + len(line) != length
            ):
                return self.reply(400)
            entry.update(id=uuid4().hex, saved=datetime.now(timezone.utc).isoformat())
            data = json.dumps(entry, allow_nan=False).encode()
        except (ValueError, TypeError, RecursionError):
            return self.reply(400)
        tmp = Path(tempfile.mkdtemp(dir=ROOT, prefix=".upload-"))
        try:
            for name, remaining in parts.items():
                with (tmp / name).open("xb") as f:
                    while remaining:
                        block = self.rfile.read(min(remaining, 1024 * 1024))
                        if not block:
                            return self.reply(400)
                        f.write(block)
                        remaining -= len(block)
                    f.flush()
                    os.fsync(f.fileno())
            (tmp / "entry.json").write_bytes(data)
            tmp.rename(ROOT / entry["id"])
        except OSError:
            return self.reply(507)
        finally:
            if tmp.exists():
                shutil.rmtree(tmp)
        self.reply(201, data)


if __name__ == "__main__":
    ThreadingHTTPServer(("", 8080), Handler).serve_forever()
