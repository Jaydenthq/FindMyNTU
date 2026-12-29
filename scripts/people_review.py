"""Flag people-detector blind spots in a small sample without changing the filter."""

import random
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pipeline.filters import sheet
from pipeline.io_utils import DATA, load, require, rows, table


def sample_cases(records, cfg):
    cases = [
        d
        for d in records
        if d["reason"] == "kept" and float(d["person_coverage_pct"]) == 0
    ]
    picked = random.Random(cfg["seed"]).sample(
        cases, min(len(cases), cfg["checks"]["sample"])
    )
    return sorted(picked, key=lambda r: (int(r["timestamp_sec"]), r["yaw"]))


def review(vid):
    cfg = load("config.yaml")
    require(vid in cfg["pilot"], "Expected a pilot video ID")
    work = DATA / "work" / vid
    picks = sample_cases(rows(work / "decisions.csv"), cfg)
    frontal, profile = [
        cv2.CascadeClassifier(cv2.data.haarcascades + f"haarcascade_{name}.xml")
        for name in ("frontalface_default", "profileface")
    ]
    flagged, details = [], []
    for d in picks:
        frame = cv2.imread(str(work / d["file"]), cv2.IMREAD_GRAYSCALE)
        require(frame is not None, "Missing sample")
        # Bound extra work for 4K sources. Retain native size for 960px panoramas.
        if max(frame.shape) > 960:
            scale = 960 / max(frame.shape)
            frame = cv2.resize(
                frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
            )
        views = [(frontal, frame), (profile, frame), (profile, cv2.flip(frame, 1))]
        found = float(d["face_pct"]) > 0 or any(
            len(
                detector.detectMultiScale(
                    im, 1.15, 5, minSize=(cfg["filters"]["min_face_px"],) * 2
                )
            )
            for detector, im in views
        )
        details.append(dict(d, review_flag=found))
        if found:
            flagged.append(dict(d, reason="check people"))
    table(
        work / "people_review.csv",
        details,
        [
            "file",
            "timestamp_sec",
            "yaw",
            "person_coverage_pct",
            "face_pct",
            "review_flag",
        ],
    )
    if flagged:
        sheet(flagged, vid, DATA / "contact_sheets" / f"{vid}_people_review.jpg")
    print(
        f"{vid} | Additional review flags: {len(flagged)} / {len(picks)} sampled zero-coverage views. Decisions unchanged."
    )


if __name__ == "__main__":
    review(sys.argv[1])
