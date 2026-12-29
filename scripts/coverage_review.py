"""Rank retained views for private people review. Does not alter any decisions."""

import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pipeline.io_utils import DATA, load, require, rows, table, truth

# OpenCV Zoo, human_segmentation_pphumanseg_2023mar.onnx, Apache-2.0.
# Use the original full-precision file. No network or model download at runtime.
MODEL_SHA256 = "552d8a984054e59b5d773d24b9b12022b22046ceb2bbc4c9aaeaceb36a9ddf24"
FIELDS = [
    "video_id",
    "timestamp_sec",
    "yaw",
    "file",
    "previous_pct",
    "estimated_pct",
    "difference_pp",
    "past_limit",
    "scene_start_sec",
    "view_type",
]


def load_model(path):
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    require(digest == MODEL_SHA256, "Expected OpenCV Zoo PPHumanSeg 2023mar weights")
    return cv2.dnn.readNetFromONNX(str(path))


def estimate(net, frame):
    # RGB input scaled to [-1, 1]. Compare the two class channels at the
    # original resolution so the result measures pixels, not box area.
    image = cv2.dnn.blobFromImage(
        frame, 1 / 127.5, (192, 192), (127.5,) * 3, swapRB=True
    )
    net.setInput(image)
    prediction = net.forward()
    require(
        prediction.shape[:2] == (1, 2) and prediction.ndim == 4,
        "Unexpected segmentation shape",
    )
    bg, people = prediction[0]
    margin = cv2.resize(
        people - bg, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_LINEAR
    )
    return float(np.count_nonzero(margin > 0) * 100 / margin.size)


def rank(vid, records, read_image, net, limit, kind):
    start = 0
    output = []
    for record in records:
        if truth(record["boundary"]):
            start = int(record["timestamp_sec"])
        if record["reason"] != "kept":
            continue
        t = int(record["timestamp_sec"])
        yaw = record["yaw"]
        suffix = f"_yaw{int(yaw):03d}" if yaw else ""
        file = f"{t:06d}s{suffix}.jpg"
        require(file == record["file"], "Unexpected sample name")
        pct = estimate(net, read_image(file))
        old = float(record["person_coverage_pct"])
        output.append(
            {
                "video_id": vid,
                "timestamp_sec": t,
                "yaw": yaw,
                "file": file,
                "previous_pct": old,
                "estimated_pct": round(pct, 4),
                "difference_pp": round(pct - old, 4),
                "past_limit": pct > limit,
                "scene_start_sec": start,
                "view_type": kind,
            }
        )
    return sorted(output, key=lambda row: -row["estimated_pct"])


def from_archive(path, vid, net, limit):
    # Read specific entries in memory. Do not unpack untrusted paths.
    with ZipFile(path) as z:
        names = z.namelist()
        require(len(set(names)) == len(names), "Duplicate ZIP member")
        require(
            sum(i.file_size for i in z.infolist()) <= 512 * 1024**2,
            "Oversized review ZIP",
        )
        meta = json.loads(z.read("summary.json"))
        require(vid == meta["video_id"], "Video ID differs from ZIP")
        require(
            meta.get("preview_max_edge", 0) > 0,
            "Archive has grids only. Use the local work directory.",
        )
        records = list(
            csv.DictReader(
                io.StringIO(
                    z.read(f"data/work/{vid}/decisions.csv").decode("utf-8-sig")
                )
            )
        )
        require(
            sum(r["reason"] == "kept" for r in records) == meta["previews"] and records,
            "Inconsistent preview count",
        )

        def preview(name):
            with Image.open(io.BytesIO(z.read("previews/" + name))) as im:
                require(
                    im.format == "JPEG" and max(im.size) <= 960, "Unexpected preview"
                )
                return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)

        return rank(vid, records, preview, net, limit, "preview")


def report(vid, net, archive=None):
    cfg = load("config.yaml")
    require(vid in cfg["pilot"], "Use one pilot video ID")
    limit = cfg["filters"]["max_person_pct"]
    if archive is not None:
        result = from_archive(archive, vid, net, limit)
        dest = DATA / "review" / f"{vid}_coverage_previews.csv"
    else:
        folder = DATA / "work" / vid
        records = rows(folder / "decisions.csv")
        require(records, "Filter the video in this workspace first")

        def read_image(name):
            im = cv2.imdecode(
                np.frombuffer((folder / name).read_bytes(), np.uint8), cv2.IMREAD_COLOR
            )
            require(im is not None, "Unreadable kept frame")
            return im

        result = rank(vid, records, read_image, net, limit, "original")
        dest = DATA / "review" / f"{vid}_coverage.csv"
    table(dest, result, FIELDS)
    print(
        f"{vid}: {len(result)} kept views compared, {sum(r['past_limit'] for r in result)} above the configured limit."
    )
    print(f"Review {dest}. No decisions or labels changed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument(
        "--archive", type=Path, help="Use a private Gate 1 ZIP with reduced previews"
    )
    args = parser.parse_args()
    cv2.setNumThreads(1)
    report(args.video, load_model(args.model), args.archive)
