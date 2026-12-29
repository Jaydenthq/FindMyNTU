"""Check the public pilot metadata without needing images, network or packages."""

import csv
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "outputs"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def summarize(frames, segments):
    """Count views, timestamps and evidence separately. Never infer label accuracy."""
    by_id = {s["segment_id"]: s for s in segments}
    if not frames or not segments:
        raise ValueError("Both pilot tables must contain records")
    if len(by_id) != len(segments) or "" in by_id:
        raise ValueError("Segment IDs must be unique and nonempty")
    paths, views, timestamps, verified_zones = set(), set(), set(), set()
    counts, places, splits = Counter(), Counter(), {}
    verified = 0
    for r in frames:
        vid, sid, t = r["video_id"], r["segment_id"], int(r["timestamp_sec"])
        place, zone, level = r["place_id"], r["zone"], r["level"]
        view = (vid, t, r["yaw"])
        if not r["frame_path"] or r["frame_path"] in paths or view in views:
            raise ValueError(f"Missing path or duplicate frame at {view}")
        paths.add(r["frame_path"])
        views.add(view)
        timestamps.add((vid, t))
        if splits.setdefault(vid, r["split"]) != r["split"]:
            raise ValueError(f"Multiple splits for video {vid}")
        s = by_id.get(sid)
        if (
            s is None
            or (vid, place, zone, level)
            != (s["video_id"], s["place_id"], s["zone"], s["level"])
            or not int(s["start"]) <= t <= int(s["end"])
        ):
            raise ValueError(f"Segment disagreement at {view}")
        counts[sid] += 1
        places[place] += 1
        if r["human_verified"].lower() in {"true", "1", "yes", "y"}:
            verified += 1
            if place not in ("", "unknown") and zone not in ("", "unknown"):
                verified_zones.add((place, zone))
    for sid, s in by_id.items():
        if not counts[sid] or counts[sid] != int(s["frames"]):
            raise ValueError(f"Frame count mismatch for {sid}")
    unknown = places["unknown"]
    return [
        f"Videos represented: {', '.join(sorted(splits))}",
        f"Views: {len(views)} | Timestamps: {len(timestamps)} | Scenes: {len(by_id)}",
        f"Unknown: {unknown}/{len(views)} ({unknown / len(views):.1%})",
        *(f"Building {p}: {places[p]} views" for p in sorted(places) if p != "unknown"),
        f"Human-verified views: {verified} | Verified building/zone pairs: {len(verified_zones)}",
        "This check covers metadata consistency only. Accuracy requires private review.",
    ]


if __name__ == "__main__":
    try:
        result = summarize(
            read(OUT / "metadata_manifest.csv"), read(OUT / "segments.csv")
        )
    except (ValueError, OSError, KeyError, csv.Error) as e:
        raise SystemExit(f"Pilot check failed: {e}") from None
    print(*result, sep="\n")
