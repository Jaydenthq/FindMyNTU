import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from pilot_status import OUT, read, summarize


class PublicSnapshot(unittest.TestCase):
    def setUp(self):
        self.frames = read(OUT / "metadata_manifest.csv")
        self.segments = read(OUT / "segments.csv")

    def test_snapshot_consistency(self):
        self.assertTrue(summarize(self.frames, self.segments))

    def test_frame_repeated(self):
        with self.assertRaisesRegex(ValueError, "duplicate frame"):
            summarize(self.frames + self.frames[:1], self.segments)

    def test_inconsistent_segment(self):
        self.frames[0]["zone"] = "unrelated"
        with self.assertRaisesRegex(ValueError, "Segment disagreement"):
            summarize(self.frames, self.segments)

    def test_missing_frame(self):
        with self.assertRaisesRegex(ValueError, "Frame count mismatch"):
            summarize(self.frames[1:], self.segments)

    def test_views_share_timestamp_and_zone(self):
        scene = dict(self.segments[0], frames="2", place_id="the_hive", zone="test")
        first = dict(
            self.frames[0], place_id="the_hive", zone="test", human_verified="True"
        )
        second = dict(first, frame_path="other.jpg", yaw="other")
        output = summarize([first, second], [scene])
        self.assertIn("Views: 2 | Timestamps: 1 | Scenes: 1", output)
        self.assertIn(
            "Human-verified views: 2 | Verified building/zone pairs: 1", output
        )
