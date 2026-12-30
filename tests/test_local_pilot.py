"""Portable launcher checks. All media fixtures are synthetic and temporary."""

import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_staged
import local_pilot as local
import windows_deps
import windows_pilot


class LocalPilot(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.input = self.folder / "Input folder & 校园"
        self.input.mkdir()
        self.home = self.folder / "private-results"

    def fixture(self, name, data=b"test"):
        path = self.input / name
        path.write_bytes(data)
        return path

    def test_select_known_only(self):
        for vid, code in local.PILOT.items():
            video = self.fixture(f"{vid} - Tour! [{code}] (1).webm")
            self.assertEqual(list(local.select_files([video])), [vid])
        with self.assertRaisesRegex(ValueError, "Two copies"):
            local.select_files([video, video])
        for name in ("09 - Hive.webm", "19.mp4", "01 - Unrelated.webm", "01.zip"):
            with self.assertRaises(ValueError):
                local.select_files([self.fixture(name)])
        wrong = self.fixture(f"11 - Mismatch [{local.PILOT['01']}].webm")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            local.select_files([wrong])

    def test_private_fingerprint_allows_renamed_original_only(self):
        path = self.fixture("Study tour.mkv")
        fingerprints = {"17": local.sha256(path)}
        self.assertEqual(list(local.select_files([path], fingerprints)), ["17"])
        with self.assertRaisesRegex(ValueError, "differs"):
            local.select_files(
                [self.fixture(f"[{local.PILOT['11']}].webm")], fingerprints
            )
        path.write_bytes(b"partial")
        with self.assertRaisesRegex(ValueError, "differs"):
            local.select_files([path], fingerprints)

    def test_pick_cancel_single_or_multiple(self):
        pick = windows_pilot.chosen_paths
        self.assertEqual(pick("\0\0"), [])
        self.assertEqual(pick("one file.webm\0\0"), [Path("one file.webm")])
        self.assertEqual(
            pick("NTU 校园\0one.webm\0two!!.mkv\0\0"),
            [Path("NTU 校园/one.webm"), Path("NTU 校园/two!!.mkv")],
        )

    def test_content_check_before_install(self):
        cache = self.folder
        good = b"expected"
        pin = (
            "test",
            "https://example.org/package.whl",
            hashlib.sha256(good).hexdigest(),
            len(good),
        )
        dest = cache / "package.whl"
        dest.write_bytes(good)
        with patch("subprocess.run") as call:
            self.assertEqual(windows_deps.download(cache, pin), dest)
            call.assert_not_called()
        dest.write_bytes(b"insecure")

        def fake_curl(cmd, check):
            self.assertTrue(check)
            self.assertIn("=https", cmd)
            Path(cmd[cmd.index("--output") + 1]).write_bytes(b"altered!")

        with (
            patch.dict(os.environ, {"SystemRoot": str(cache)}),
            patch("subprocess.run", side_effect=fake_curl),
            self.assertRaisesRegex(ValueError, "verification"),
        ):
            windows_deps.download(cache, pin)
        self.assertEqual(dest.read_bytes(), b"insecure")

    def test_missing_and_conflicting_review_copies(self):
        source = self.fixture("sample.zip")
        self.assertEqual(local.deliver(source, self.home).read_bytes(), b"test")
        target = local.deliver(source, self.home)
        target.write_bytes(b"preserve")
        with self.assertRaises(FileExistsError):
            local.deliver(source, self.home)
        self.assertEqual(target.read_bytes(), b"preserve")
        self.assertEqual(source.read_bytes(), b"test")

    def test_public_allowlist(self):
        self.assertTrue(check_staged.ALLOWED.fullmatch("Start-Here.cmd"))
        for name in [
            "Other.cmd",
            "data/pilot.fingerprints.json",
            "FindMyNTU-01-gate1.zip",
            "scripts/ffmpeg.exe",
            "data/decisions.csv",
        ]:
            self.assertIsNone(check_staged.ALLOWED.fullmatch(name))

    def test_explicit_input_and_resuming_verified_zip(self):
        video = self.input / f"11 - Gaia & 校园 [{local.PILOT['11']}].webm"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x180:r=5:d=5",
                "-c:v",
                "libvpx-vp9",
                "-threads",
                "1",
                "-speed",
                "7",
                "-deadline",
                "realtime",
                str(video),
            ],
            check=True,
        )
        other = self.fixture("11 - Unrelated file.webm", b"unrelated")
        selected = local.select_files([video])
        digest = local.sha256(video)
        # Tiny fixtures also fit on CI machines with little free space.
        usage = type("Usage", (), {"free": 3 * 1024**3})
        with patch("local_pilot.shutil.disk_usage", return_value=usage):
            review = local.run(selected, self.home)
        path = review / "FindMyNTU-11-gate1.zip"
        original = path.read_bytes()
        with ZipFile(path) as z:
            fields = json.loads(z.read("summary.json"))
            self.assertEqual(fields["source_sha256"], digest)
            self.assertEqual(fields["views"], 5)
            self.assertEqual(z.testzip(), None)
            for name in z.namelist():
                self.assertFalse(name.lower().endswith((".mkv", ".webm", ".mp4")))
                if not name.endswith(".jpg"):
                    self.assertNotIn(b"Input folder", z.read(name))
            rows = list(
                csv.DictReader(
                    io.StringIO(z.read("outputs/metadata_manifest.csv").decode())
                )
            )
            self.assertTrue(rows)
            self.assertTrue(
                all(
                    r["video_id"] == "11"
                    and r["split"] == "test"
                    and r["place_id"] == "unknown"
                    for r in rows
                )
            )
        with self.assertRaisesRegex(ValueError, "check"):
            local.check_archive(path, "17", digest)
        with patch("local_pilot.process", side_effect=AssertionError("reprocessed")):
            local.run(selected, self.home)
            path.unlink()
            local.run(selected, self.home)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(local.sha256(video), digest)
        self.assertEqual(other.read_bytes(), b"unrelated")
        self.assertEqual(len(list(self.home.glob("runs/*/*"))), 1)
        self.assertEqual(list(self.home.rglob("*.webm")), [])
