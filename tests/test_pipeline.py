import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pipeline import audit, extract, filters, labels, ocr, review
from pipeline.io_utils import MANIFEST, load, rows, table


class Rules(unittest.TestCase):
    def test_signs(self):
        self.assertEqual(
            ocr.CODE.findall("LHSX XLT6 LT4 TR+12 N2-B2b-07 S3.2-B5-01"),
            ["LT4", "TR+12", "N2-B2b-07", "S3.2-B5-01"],
        )
        self.assertEqual(ocr.sign_hint("→ LHS"), "direction")
        with self.assertRaises(ValueError):
            labels.anchor(
                {
                    "file": "x",
                    "place_id": "gaia",
                    "source": "sign",
                    "sign_type": "here",
                    "hint": "direction",
                    "evidence": "to Gaia",
                },
                {"gaia": {}},
            )

    def test_propagation_limit(self):
        r = {"timestamp_sec": 80, "source": "chapter", "place_id": "gaia"}
        self.assertEqual(labels.resolve(20, [r], 60), r)
        self.assertIsNone(labels.resolve(141, [r], 60))
        self.assertIsNone(labels.resolve(81, [dict(r, source="guess")], 60))
        self.assertIsNone(labels.resolve(80, [r, dict(r, place_id="the_hive")], 60))

    def test_reviewed_cut(self):
        frames = [
            {"timestamp_sec": t, "boundary": t == 2, "cut": False} for t in (1, 2, 3, 4)
        ]
        meta = {"cuts": [2], "step": 1, "label_cut_corrections": {2: 3}}
        self.assertEqual(labels.scene_breaks(frames, meta), {3})
        meta["chapters"] = [{"start": 2}]
        self.assertEqual(labels.scene_breaks(frames, meta), {2, 3})
        frames[1]["cut"] = True
        meta["chapters"] = []
        self.assertEqual(labels.scene_breaks(frames, meta), {2, 3})

    def test_strip_angles(self):
        frames = [
            {
                "yaw": i % 4,
                "sharpness_score": i,
                "sign_type": "none",
                "is_hero_candidate": i == 0,
            }
            for i in range(14)
        ]
        chosen = labels.strip_members(frames)
        self.assertEqual(len(chosen), 6)
        self.assertEqual({f["yaw"] for f in chosen}, set(range(4)))
        self.assertIn(frames[0], chosen)

    def test_dedup(self):
        fs = [
            {
                "file": str(t),
                "yaw": "",
                "timestamp_sec": t,
                "phash": h,
                "face_pct": 0,
                "mean": 127,
                "person_coverage_pct": 0,
                "sharpness_score": s,
            }
            for t, (h, s) in enumerate(
                [("00", 50), ("01", 40), ("03", 60), ("03", 70), ("03", 80)]
            )
        ]
        filters.classify(
            fs,
            0,
            {
                "black_mean": 12,
                "white_mean": 245,
                "max_face_pct": 10,
                "max_person_pct": 35,
                "duplicate_bits": 1,
            },
            set(),
            {4},
        )
        self.assertEqual(
            [f["reason"] for f in fs],
            ["kept", "duplicate", "duplicate", "kept", "kept"],
        )

    def test_speech(self):
        p = [{"place_id": "gaia", "aliases": ["Gaia"]}]
        self.assertEqual(review.narration("we're at Gaia", p, 0.78), "gaia")
        self.assertFalse(
            review.narration("this is the nearest canteen to Gaia", p, 0.78)
        )

    def test_jump(self):
        rec = [
            {"video_id": "01", "timestamp_sec": t, "place_id": p}
            for t, p in enumerate(["a", "b", "a"])
        ]
        self.assertTrue(
            any(
                "Jump" in f
                for f in audit.flags(rec, [], {"max_place_share": 0.3, "jump_sec": 10})
            )
        )


class Offline(unittest.TestCase):
    def setUp(self):
        self.root = Path.cwd()
        self.tmp = tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)
        self.cfg = load(self.root / "config.yaml")
        self.places = {
            p["place_id"]: p for p in load(self.root / "places.yaml")["places"]
        }
        self.folder = Path("raw_videos")
        self.folder.mkdir()
        self.video = self.folder / "01 - 示例.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x180:r=5:d=5",
                "-c:v",
                "mpeg4",
                str(self.video),
            ],
            check=True,
        )

    def tearDown(self):
        os.chdir(self.root)
        self.tmp.cleanup()

    def test_panorama(self):
        m = extract.source("01", self.cfg, self.folder)
        m.update(layout="stacked", exclude=[[1, 4]])
        self.cfg["panorama"].update(width=96, height=64)
        s = list(extract.sample(m, self.cfg))
        self.assertEqual(
            [(t, yaw) for t, yaw, _ in s],
            [(t, y) for t in (0, 4) for y in (0, 90, 180, 270)],
        )
        self.assertEqual(s[0][2].shape, (64, 96, 3))
        self.assertTrue(self.video.is_file())

    def test_private(self):
        self.video.rename(self.folder / "19.mp4")
        with self.assertRaisesRegex(ValueError, "Private"):
            extract.source("19", self.cfg, self.folder)

    def test_roundtrip(self):
        m = extract.source("01", self.cfg, self.folder)
        m.update(split="test", cuts=[1, 2, 3, 4])
        frames = extract.extract(m, self.cfg)
        self.assertEqual(frames, extract.extract(m, self.cfg))
        filters.filter_video(m, frames, self.cfg)
        p = self.places
        data = labels.build(m, self.cfg, p, False)
        self.assertGreater(len(data), 1)
        labels.commit_manifest(data, ["01"], p, False)
        self.assertTrue(all(r["split"] == "test" for r in rows(MANIFEST)))
        review.prepare(m, self.cfg, list(p.values()))
        path = review.review_path("01")
        records = rows(path)
        records[0].update(source="human", evidence="fixture", place_id="gaia")
        table(path, records, review.COLUMNS)

        def run():
            data = labels.build(m, self.cfg, p, True)
            labels.commit_manifest(data, ["01"], p, True)

        run()
        self.assertEqual(rows(MANIFEST)[1]["place_id"], "unknown")
        records[0]["place_id"] = "the_hive"
        table(path, records, review.COLUMNS)
        run()
        self.assertEqual(rows(MANIFEST)[0]["place_id"], "gaia")
        labels.rebuild(rows(MANIFEST), p)
        self.assertTrue(any("pending" in s for s in audit.audit(self.cfg, p)))
        bad = rows(MANIFEST)
        bad[0]["split"] = "train"
        with self.assertRaisesRegex(ValueError, "leakage"):
            labels.validate(bad, p)
