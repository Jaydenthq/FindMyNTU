import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from coverage_review import estimate, from_archive, load_model, rank


class CoverageReview(unittest.TestCase):
    def test_counts_pixels(self):
        model = Mock()
        # A tie is classified as background, as in the OpenCV Zoo reference.
        model.forward.return_value = np.array(
            [[[[1, 0], [0, 1]], [[0, 1], [0, 0]]]], dtype="float32"
        )
        self.assertEqual(estimate(model, np.zeros((2, 2, 3), dtype="uint8")), 25)
        model.setInput.assert_called_once()

    def test_only_kept_views_ranked_without_reclassification(self):
        records = [
            {
                "file": f"{i:06d}s.jpg",
                "timestamp_sec": str(i),
                "yaw": "",
                "reason": reason,
                "boundary": i == 1,
                "person_coverage_pct": "0",
            }
            for i, reason in enumerate(["kept", "blur", "kept"])
        ]
        snapshot = [r.copy() for r in records]
        with patch("coverage_review.estimate", side_effect=[35.0, 37.0]):
            result = rank("01", records, lambda name: None, None, 35, "original")
        self.assertEqual([r["past_limit"] for r in result], [True, False])
        self.assertEqual([r["scene_start_sec"] for r in result], [1, 0])
        self.assertEqual(records, snapshot)

    def test_unexpected_model_or_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.zip"
            with ZipFile(path, "w") as f:
                f.writestr("summary.json", '{"video_id":"17","preview_max_edge":0}')
            with self.assertRaisesRegex(ValueError, "Expected OpenCV"):
                load_model(path)
            with self.assertRaisesRegex(ValueError, "Video ID differs"):
                from_archive(path, "01", None, 35)
            with self.assertRaisesRegex(ValueError, "grids only"):
                from_archive(path, "17", None, 35)
