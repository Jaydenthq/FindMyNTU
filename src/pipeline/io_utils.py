import csv
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml

DATA = Path("data")
OUT = Path("outputs")
MANIFEST = OUT / "metadata_manifest.csv"
FIELDS = [
    "frame_path",
    "video_id",
    "source_url",
    "upload_date",
    "timestamp_sec",
    "yaw",
    "segment_id",
    "place_id",
    "zone",
    "level",
    "quality_tier",
    "sign_type",
    "ocr_text",
    "sharpness_score",
    "person_coverage_pct",
    "label_source",
    "label_confidence",
    "human_verified",
    "visual_description",
    "is_hero_candidate",
    "phash",
    "split",
    "pipeline_version",
]
SEGMENTS = [
    "segment_id",
    "video_id",
    "start",
    "end",
    "place_id",
    "zone",
    "level",
    "label_source",
    "label_confidence",
    "evidence",
    "frames",
    "strip",
]


def load(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    return json.loads(text) if Path(path).suffix == ".json" else yaml.safe_load(text)


def save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=path.parent, delete=False
    ) as f:
        f.write(text)
    os.replace(f.name, path)


def write_json(path, obj):
    save(path, json.dumps(obj, ensure_ascii=False, indent=2))


def rows(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def table(path, records, fields):
    import io

    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(records)
    save(path, buffer.getvalue())


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def truth(v):
    return str(v).strip().lower() in {"1", "true", "yes", "y"}


def report(n, lines):
    text = "\n".join(lines) + "\n"
    save(OUT / "reports" / f"gate{n}.txt", text)
    print(text)
