import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import colab_pilot as pilot
from people_review import sample_cases


def item(vid="01", data=b"sample"):
    return {
        "id": "test-source-id",
        "size": str(len(data)),
        "name": f"{vid} - Test tour [{pilot.PILOT[vid]}].webm",
        "capabilities": {"canDownload": True},
        "sha256Checksum": hashlib.sha256(data).hexdigest(),
    }


class ColabReview(unittest.TestCase):
    def test_strict_pilot(self):
        pool = [item(v) for v in pilot.PILOT]
        pool += [
            {"name": "09 - already reviewed.webm"},
            {"name": "19 - private.mp4"},
            {"name": "11 - unrelated [aaaaaaaaaaa].mkv"},
        ]
        self.assertEqual(set(pilot.select_inputs(pool)), {"01", "11", "17"})
        with self.assertRaisesRegex(ValueError, "Two matches"):
            pilot.select_inputs(pool + [item()])
        with self.assertRaisesRegex(ValueError, "Missing pilot"):
            pilot.select_inputs(pool[1:])
        with self.assertRaisesRegex(ValueError, "Only the remaining"):
            pilot.process(Path("."), "09")

    def test_directory_discovery(self):
        service = Mock()
        service.files.return_value.list.return_value.execute.side_effect = [
            {"files": [{"id": "folder-one"}], "nextPageToken": "more"},
            {"files": [{"id": "folder-two"}]},
        ]
        with self.assertRaisesRegex(ValueError, "No unique"):
            pilot.find_folder(service)
        with self.assertRaisesRegex(ValueError, "Expected a Google Drive"):
            pilot.find_folder(service, "bad value WITH QUOTES '")
        self.assertEqual(pilot.find_folder(service, "test_folder_id"), "test_folder_id")

    def test_download_is_atomic_and_checked(self):
        service = Mock()

        class Downloader:
            def __init__(self, output, req, chunksize):
                self.out = output

            def next_chunk(self, num_retries):
                self.out.write(b"sample")
                return None, True

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.webm"
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                pilot.fetch_verified(service, item(data=b"tamper"), path, Downloader)
            self.assertFalse(path.exists())
            pilot.fetch_verified(service, item(), path, Downloader)
            pilot.fetch_verified(service, item(), path, Downloader)
            self.assertEqual(path.read_bytes(), b"sample")
            self.assertEqual(service.files.return_value.get_media.call_count, 2)

    def test_upload_is_private_and_resumable(self):
        service = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "FindMyNTU-01-gate1.zip"
            path.write_bytes(b"test")
            receipt = {
                "size": "4",
                "sha256Checksum": pilot.sha256(path),
                "shared": False,
                "ownedByMe": True,
            }
            call = service.files.return_value.create
            call.return_value.execute.return_value = receipt
            pilot.save_private(service, path, "source", "rev", upload=Mock())
            args = call.call_args.kwargs
            self.assertTrue(args["ignoreDefaultVisibility"])
            self.assertEqual(args["body"]["parents"], ["root"])
            receipt["appProperties"] = args["body"]["appProperties"]
            with patch.object(pilot, "list_items", return_value=[receipt]):
                self.assertTrue(pilot.already_saved(service, "01", "source", "rev"))
                self.assertFalse(pilot.already_saved(service, "01", "source", "rev2"))
                receipt["shared"] = True
                self.assertFalse(pilot.already_saved(service, "01", "source", "rev"))
            with self.assertRaisesRegex(RuntimeError, "private result"):
                pilot.save_private(service, path, "source", "rev", upload=Mock())

    def test_review_uses_only_kept_zero_coverage(self):
        records = [
            {
                "timestamp_sec": "1",
                "yaw": "",
                "reason": "kept",
                "person_coverage_pct": "0.0",
            }
        ]
        records.append(dict(records[0], reason="blur"))
        records.append(dict(records[0], person_coverage_pct="31"))
        self.assertEqual(
            sample_cases(records, {"checks": {"sample": 50}, "seed": 1}), records[:1]
        )

    def test_real_filter_and_zip_on_fixture(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            pilot.prepare(work)
            src = work / "raw_videos"
            src.mkdir()
            path = src / f"01 [{pilot.PILOT['01']}].mp4"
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
                    "mpeg4",
                    str(path),
                ],
                check=True,
            )
            archive = pilot.process(work, "01")
            with ZipFile(archive) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len([n for n in z.namelist() if "raw_video" in n]), 0)
                self.assertIn("data/work/01/decisions.csv", z.namelist())
                self.assertIn("data/work/01/people_review.csv", z.namelist())
                summary = json.loads(z.read("summary.json"))
                self.assertEqual(summary["source_sha256"], pilot.sha256(path))
                self.assertEqual(summary["views"], 5)
                self.assertGreater(summary["previews"], 0)
                index = list(
                    csv.DictReader(z.read("preview_index.csv").decode().splitlines())
                )
                self.assertEqual(len(index), summary["counts"]["kept"])
                self.assertTrue(
                    all(
                        z.read(r["preview"]).startswith(bytes.fromhex("ff d8"))
                        for r in index
                    )
                )
