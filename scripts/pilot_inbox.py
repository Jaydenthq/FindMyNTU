"""Private, resumable transfer of verified pilot originals into a single user's workspace."""

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile

from local_pilot import PILOT, check_archive, make_review, revision, sha256

PAGE = Path(__file__).with_suffix(".html")
CHUNK = 2 * 1024**2
TYPES = {"01": "webm", "11": "webm", "17": "mkv"}


class Inbox:
    def __init__(self, base):
        self.base = base
        self.catalog = json.loads((base / "inputs.json").read_text(encoding="utf-8"))
        if set(self.catalog) != set(PILOT) or any(
            type(item["size"]) is not int
            or not 0 < item["size"] <= 2 * 1024**3
            or not re.fullmatch("[a-f0-9]{64}", item["sha256"])
            for item in self.catalog.values()
        ):
            raise ValueError("Invalid pilot input sizes or checksums")
        self.sources = base / "sources"
        self.sources.mkdir(exist_ok=True, mode=0o700)
        self.runs = base / "runs" / revision()
        self.token = secrets.token_urlsafe(32)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.lock = threading.RLock()
        self.jobs = {}
        for vid in PILOT:
            source = self.source(vid)
            if source.exists() and sha256(source) != self.catalog[vid]["sha256"]:
                raise ValueError(
                    f"Original for {vid} changed. Check it before restarting."
                )
            self.jobs[vid] = {"state": "uploaded" if source.exists() else "waiting"}
            receipt = self.work(vid) / "receipt.json"
            if receipt.is_file() and self.archive(vid).is_file():
                saved = json.loads(receipt.read_text(encoding="utf-8"))
                digest = self.catalog[vid]["sha256"]
                if (
                    saved["source"] == digest
                    and sha256(self.archive(vid)) == saved["archive"]
                ):
                    self.ready(vid, check_archive(self.archive(vid), vid, digest))

    def source(self, vid):
        return self.sources / f"{vid} [{PILOT[vid]}].{TYPES[vid]}"

    def part(self, vid):
        return self.sources / f"{vid}.partial"

    def work(self, vid):
        return self.runs / (vid + "-" + self.catalog[vid]["sha256"][:12])

    def archive(self, vid):
        return self.work(vid) / f"FindMyNTU-{vid}-gate1.zip"

    def received(self, vid):
        if self.source(vid).is_file():
            return self.catalog[vid]["size"]
        part = self.part(vid)
        return part.stat().st_size if part.is_file() else 0

    def snapshot(self):
        with self.lock:
            return {
                "chunk": CHUNK,
                "videos": {
                    vid: dict(
                        self.jobs[vid],
                        size=self.catalog[vid]["size"],
                        received=self.received(vid),
                        extension=TYPES[vid],
                    )
                    for vid in PILOT
                },
            }

    def append(self, vid, offset, data):
        with self.lock:
            size = self.catalog[vid]["size"]
            if self.jobs[vid]["state"] != "waiting" or self.received(vid) != offset:
                raise ValueError(
                    "Upload position changed. Re-select the file to resume."
                )
            if not 0 < len(data) <= min(CHUNK, size - offset):
                raise ValueError("Unexpected chunk size.")
            if shutil.disk_usage(self.base).free < len(data) + 256 * 1024**2:
                raise OSError("Low disk space")
            with self.part(vid).open("ab") as output:
                output.write(data)
            if offset + len(data) == size:
                self.enqueue(vid)
            return offset + len(data)

    def enqueue(self, vid):
        with self.lock:
            if (
                self.jobs[vid]["state"] not in ("waiting", "uploaded", "failed")
                or self.received(vid) != self.catalog[vid]["size"]
            ):
                raise ValueError("This video is incomplete or already processing.")
            self.jobs[vid] = {"state": "queued"}
            self.pool.submit(self.process, vid)

    def ready(self, vid, report):
        with self.lock:
            self.jobs[vid] = {
                "state": "ready",
                "views": report["views"],
                "counts": report["counts"],
                "warning": report["retention_warning"],
            }

    def process(self, vid):
        try:
            expected = self.catalog[vid]["sha256"]
            source = self.source(vid)
            with self.lock:
                self.jobs[vid] = {"state": "checking"}
            if not source.exists():
                if sha256(self.part(vid)) != expected:
                    with self.lock:
                        # Only discard our rejected transfer buffer, never a source.
                        self.part(vid).unlink()
                        self.jobs[vid] = {
                            "state": "waiting",
                            "message": "File verification failed. Choose the original download.",
                        }
                    return
                with self.lock:
                    self.part(vid).rename(source)
            elif sha256(source) != expected:
                raise ValueError("The saved source has changed.")
            with self.lock:
                self.jobs[vid] = {"state": "filtering"}
            _, summary = make_review(self.work(vid), vid, source, expected)
            self.ready(vid, summary)
        except (
            OSError,
            ValueError,
            RuntimeError,
            BadZipFile,
            subprocess.CalledProcessError,
            KeyError,
        ):
            traceback.print_exc()
            with self.lock:
                self.jobs[vid] = {
                    "state": "failed",
                    "message": f"Filtering paused. Keep the saved upload and report video {vid} in chat.",
                }


class Handler(BaseHTTPRequestHandler):
    server_version = "FindMyNTU"
    sys_version = ""

    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(90)

    def send(self, code, body, mime="application/json", nonce=None):
        download = isinstance(body, Path)
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        length = body.stat().st_size if download else len(body)
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if nonce:
            self.send_header(
                "Content-Security-Policy",
                f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'",
            )
        if download:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{body.name}"'
            )
        self.end_headers()
        if download:
            with body.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)
        else:
            self.wfile.write(body)

    def same_site(self):
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in (
            "same-origin",
            "none",
        ):
            return False
        origin = self.headers.get("Origin")
        return not origin or origin in self.server.origins

    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/":
            nonce = secrets.token_urlsafe(22)
            body = PAGE.read_text(encoding="utf-8").replace("__NONCE__", nonce)
            return self.send(200, body.encode(), "text/html; charset=utf-8", nonce)
        if not self.same_site():
            return self.send(403, {"error": "Open the private workspace directly."})
        app = self.server.app
        if route == "/api/status":
            return self.send(200, dict(app.snapshot(), token=app.token))
        match = re.fullmatch(r"/review/(01|11|17)", route)
        if match and app.snapshot()["videos"][match[1]]["state"] == "ready":
            return self.send(200, app.archive(match[1]), "application/zip")
        self.send(404, {"error": "Unavailable."})

    def do_POST(self):
        app = self.server.app
        if not self.same_site() or not secrets.compare_digest(
            self.headers.get("X-Pilot-Token", "").encode(), app.token.encode()
        ):
            return self.send(
                403, {"error": "Refresh the page and select your files again."}
            )
        match = re.fullmatch(r"/api/(upload|resume)/(01|11|17)", self.path)
        if not match:
            return self.send(404, {"error": "Unknown pilot video."})
        action, vid = match.groups()
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get("Transfer-Encoding") or not 0 <= length <= CHUNK:
                return self.send(413, {"error": "Unexpected transfer length."})
            if action == "resume" and length == 0:
                app.enqueue(vid)
                return self.send(202, {"ok": True})
            if (
                action != "upload"
                or self.headers.get_content_type() != "application/octet-stream"
            ):
                return self.send(400, {"error": "Use the file picker."})
            offset = int(self.headers.get("X-Pilot-Offset", "-1"))
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError("Incomplete transfer. Select the same file to resume.")
            received = app.append(vid, offset, data)
            self.send(200, {"received": received})
        except ValueError:
            self.send(
                409,
                {
                    "error": "Transfer interrupted or changed. Select the same file to resume."
                },
            )
        except OSError:
            self.send(
                507,
                {
                    "error": "Storage or network problem. Your completed uploads are saved."
                },
            )


def serve(base, port, preview_host=""):
    app = Inbox(base)
    host = "0.0.0.0" if preview_host else "127.0.0.1"
    with ThreadingHTTPServer((host, port), Handler) as server:
        server.app = app
        server.origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        if preview_host:
            server.origins.add(f"https://{preview_host}")
        try:
            print(f"FindMyNTU pilot on port {port}", flush=True)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            app.pool.shutdown()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--folder", type=Path, required=True, help="Private folder with inputs.json"
    )
    p.add_argument("--port", type=int, default=3000)
    args = p.parse_args()
    serve(args.folder.resolve(), args.port, os.environ.get("CODEX_PREVIEW_HOST", ""))
