"""Export a private, size-bounded review copy after a single pilot filter run."""

import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pipeline.io_utils import DATA, MANIFEST, OUT, load, require, rows

LIMIT = 180 * 1024**2
INTRO = """FindMyNTU    /    Gate 1    /    Private review

Open the kept and rejected grids first. Inspect the decisions CSV for the reason
and timestamp of each view. A zero people score can miss seated groups. Inspect
the extra face flags before accepting a reference image. No flags change the
original decisions.

The preview index maps each small JPEG back to the original manifest path.
These are reduced copies for review. The full-resolution frames stay in the
runtime. All location labels are provisional unknowns. Keep this archive off
GitHub and do not use it for publication.
"""


def preview(path, width):
    with Image.open(path) as im:
        im.draft("RGB", (width, width))
        im.thumbnail((width, width), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="JPEG", quality=80)
        return buf.getvalue()


def csv_text(items, fields):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    writer.writerows(items)
    return buf.getvalue()


def export(vid, limit=LIMIT):
    cfg = load("config.yaml")
    require(vid in cfg["pilot"], "Only pilot inputs can be exported")
    work = DATA / "work" / vid
    decisions = rows(work / "decisions.csv")
    manifest = rows(MANIFEST)
    kept = [d for d in decisions if d["reason"] == "kept"]
    require(
        decisions and len(manifest) == len(kept),
        "Run the filter in a fresh single-video workspace",
    )
    require(
        all(m["video_id"] == vid and m["label_source"] == "unknown" for m in manifest),
        "Export one unlabelled pilot video at a time",
    )
    items = []
    for d, m in zip(kept, manifest, strict=True):
        name = d["file"]
        require(re.fullmatch(r"\d+s(?:_yaw\d+)?\.jpg", name), "Unexpected sample name")
        require(
            (d["timestamp_sec"], d["yaw"]) == (m["timestamp_sec"], m["yaw"]),
            "View order does not match manifest",
        )
        items.append(
            {
                "preview": "previews/" + name,
                "timestamp_sec": d["timestamp_sec"],
                "yaw": d["yaw"],
                "frame_path": m["frame_path"],
            }
        )
    report = OUT / "reports/gate1.txt"
    require(f"{vid} |" in report.read_text(), "Mismatched filter report")
    summary = {
        "video_id": vid,
        "views": len(decisions),
        "timestamps": len({x["timestamp_sec"] for x in decisions}),
        "counts": dict(Counter(x["reason"] for x in decisions)),
        "source_sha256": load(work / "index.json")["signature"][0],
        "retention_warning": "STOP:" in report.read_text(),
        "pipeline_version": cfg["pipeline_version"],
    }
    always = [MANIFEST, report, OUT / "reports/gate0.txt", work / "decisions.csv"]
    grids = DATA / "contact_sheets"
    if kept:
        always.append(grids / f"{vid}_kept.jpg")
    if len(kept) < len(decisions):
        always.append(grids / f"{vid}_rejected.jpg")
    for path in [work / "people_review.csv", grids / f"{vid}_people_review.jpg"]:
        if path.is_file():
            always.append(path)
    destination = Path(f"FindMyNTU-{vid}-gate1.zip")
    temp = destination.with_suffix(".partial")
    for width in [960, 640, 400, 240, 0]:
        summary["preview_max_edge"] = width
        summary["previews"] = len(items) if width else 0
        with ZipFile(temp, "w", compression=ZIP_DEFLATED, compresslevel=2) as archive:
            archive.writestr(
                "README.txt",
                INTRO
                if width
                else "Private Gate 1 report. Only the review grids fit within the size budget.",
            )
            archive.writestr("summary.json", json.dumps(summary, indent=2))
            for path in always:
                archive.write(path)
            if width:
                archive.writestr(
                    "preview_index.csv",
                    csv_text(items, ["preview", "timestamp_sec", "yaw", "frame_path"]),
                )
                for item, d in zip(items, kept, strict=True):
                    archive.writestr(
                        item["preview"],
                        preview(work / d["file"], width),
                        compress_type=0,
                    )
                    if temp.stat().st_size > limit:
                        break
        if temp.stat().st_size > limit:
            continue
        with ZipFile(temp) as archive:
            n = sum(name.startswith("previews/") for name in archive.namelist())
            require(
                n == summary["previews"] and archive.testzip() is None,
                "Incomplete review archive",
            )
        temp.replace(destination)
        return destination
    raise ValueError(
        "Even the grids exceed the size budget. Inspect the local reports."
    )


if __name__ == "__main__":
    print(export(sys.argv[1]))
