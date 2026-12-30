"""Private upload state must never expose or accept arbitrary source files."""

import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pilot_inbox as inbox


class InboxTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.inputs = {v: (b"sample-" + v.encode()) for v in inbox.PILOT}
        self.catalog = {
            v: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for v, data in self.inputs.items()
        }
        (self.folder / "inputs.json").write_text(json.dumps(self.catalog))
        self.app = self.open_app()

    def open_app(self):
        app = inbox.Inbox(self.folder)
        self.addCleanup(app.pool.shutdown)
        return app

    def request(self, method, path, headers=None, data=b""):
        # Exercise the actual HTTP parser without binding a network port in CI.
        class Connection:
            def __init__(self):
                self.response = io.BytesIO()

            def settimeout(self, timeout):
                pass

            def makefile(self, mode, buffering):
                return io.BytesIO(request)

            def sendall(self, b):
                self.response.write(b)

        header = {
            "Content-Length": str(len(data)),
            "Content-Type": "application/octet-stream",
            **(headers or {}),
        }
        lines = [
            f"{method} {path} HTTP/1.1",
            "Host: localhost",
            *(f"{key}: {value}" for key, value in header.items()),
            "",
            "",
        ]
        request = "\r\n".join(lines).encode() + data
        connection = Connection()
        server = SimpleNamespace(app=self.app, origins={"http://localhost"})
        inbox.Handler(connection, ("127.0.0.1", 1), server)
        head, body = connection.response.getvalue().split(b"\r\n\r\n", 1)
        return int(head.split()[1]), body

    def test_only_approved_files_and_same_origin(self):
        code, raw = self.request("GET", "/api/status")
        self.assertEqual(code, 200)
        self.assertEqual(set(json.loads(raw)["videos"]), set(inbox.PILOT))
        self.assertNotIn(b"sha256", raw)
        self.assertNotIn(str(self.folder).encode(), raw)
        self.assertEqual(
            self.request("GET", "/api/status", {"Sec-Fetch-Site": "cross-site"})[0], 403
        )
        for path in [
            "/sources/01.webm",
            "/inputs.json",
            "/../inputs.json",
            "/review/09",
            "/review/01",
        ]:
            self.assertEqual(self.request("GET", path)[0], 404)
        valid = {"X-Pilot-Token": self.app.token, "X-Pilot-Offset": "0"}
        for headers in [{}, dict(valid, Origin="https://example.org")]:
            self.assertEqual(
                self.request("POST", "/api/upload/01", headers, b"a")[0], 403
            )
        self.assertEqual(self.request("POST", "/api/upload/19", valid, b"a")[0], 404)
        self.assertEqual(
            self.request(
                "POST",
                "/api/upload/01",
                dict(valid, **{"Content-Length": str(inbox.CHUNK + 1)}),
                b"x",
            )[0],
            413,
        )
        self.assertEqual(list(self.app.sources.iterdir()), [])

    def test_partial_transfer_survives_restart(self):
        data = self.inputs["11"]
        headers = {"X-Pilot-Token": self.app.token, "X-Pilot-Offset": "0"}
        self.assertEqual(
            self.request("POST", "/api/upload/11", headers, data[:4])[0], 200
        )
        self.assertEqual(
            self.request("POST", "/api/upload/11", headers, data[:4])[0], 409
        )
        self.app = self.open_app()
        self.assertEqual(self.app.snapshot()["videos"]["11"]["received"], 4)
        self.assertEqual(
            self.request("POST", "/api/upload/11", headers, data[4:])[0], 403
        )
        headers.update({"X-Pilot-Token": self.app.token, "X-Pilot-Offset": "4"})
        with patch(
            "pilot_inbox.make_review",
            return_value=(
                None,
                {"counts": {"kept": 1}, "views": 1, "retention_warning": True},
            ),
        ) as job:
            self.assertEqual(
                self.request("POST", "/api/upload/11", headers, data[4:])[0], 200
            )
            self.app.pool.shutdown()
            job.assert_called_once()
        self.assertEqual(self.app.snapshot()["videos"]["11"]["state"], "ready")
        self.assertEqual(self.app.source("11").read_bytes(), data)
        self.assertFalse(self.app.part("11").exists())
        with self.assertRaises(ValueError):
            self.app.append("11", 0, b"x")

    def test_unverified_bytes_never_reach_the_decoder(self):
        with patch("pilot_inbox.make_review") as processor:
            self.app.append("17", 0, b"x" * len(self.inputs["17"]))
            self.app.pool.shutdown()
            processor.assert_not_called()
        self.assertEqual(self.app.received("17"), 0)
        self.assertFalse(self.app.source("17").exists())
        self.assertIn("verification", self.app.snapshot()["videos"]["17"]["message"])

    def test_restored_review_download_only(self):
        vid = "01"
        digest = self.catalog[vid]["sha256"]
        self.app.source(vid).write_bytes(self.inputs[vid])
        work = self.app.work(vid)
        work.mkdir(parents=True)
        archive = self.app.archive(vid)
        with ZipFile(archive, "w") as z:
            z.writestr(
                "summary.json",
                json.dumps(
                    {
                        "video_id": vid,
                        "source_sha256": digest,
                        "counts": {"kept": 1},
                        "views": 1,
                        "retention_warning": True,
                    }
                ),
            )
            z.writestr("data/work/01/decisions.csv", "")
            z.writestr("outputs/metadata_manifest.csv", "")
        (work / "receipt.json").write_text(
            json.dumps({"source": digest, "archive": inbox.sha256(archive)})
        )
        self.app = self.open_app()
        code, body = self.request("GET", "/review/01")
        self.assertEqual(code, 200)
        self.assertEqual(body, archive.read_bytes())
        self.assertEqual(
            self.request("GET", "/review/01", {"Origin": "https://example.org"})[0], 403
        )
        archive.write_bytes(b"damaged")
        self.app = self.open_app()
        self.assertEqual(self.app.snapshot()["videos"]["01"]["state"], "uploaded")
        self.assertEqual(self.request("GET", "/review/01")[0], 404)

    def test_oversize_or_incomplete_upload(self):
        for body in [b"", self.inputs["01"] + b"x"]:
            with self.assertRaises(ValueError):
                self.app.append("01", 0, body)
        self.app.append("01", 0, b"a")
        with self.assertRaises(ValueError):
            self.app.enqueue("01")
        self.assertEqual(self.app.received("01"), 1)
