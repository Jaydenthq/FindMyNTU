import random
from collections import Counter, defaultdict

from .io_utils import DATA, MANIFEST, OUT, require, rows, table, truth
from .labels import validate


def flags(records, segments, c):
    result = []
    by_video = defaultdict(list)
    counts = Counter()
    for r in records:
        if r["place_id"] != "unknown":
            counts[r["place_id"]] += 1
            by_video[r["video_id"]].append((int(r["timestamp_sec"]), r["place_id"]))
    for place, n in counts.items():
        if n / sum(counts.values()) > c["max_place_share"]:
            result.append(f"Concentration: {place} {n / sum(counts.values()):.1%}")
    for vid, timeline in by_video.items():
        changes = []
        for t, p in sorted(timeline):
            if changes and changes[-1][1] == p:
                changes[-1] = (t, p)
                continue
            if (
                len(changes) > 1
                and changes[-2][1] == p
                and t - changes[-2][0] <= c["jump_sec"]
            ):
                result.append(f"Jump at {vid}/{t}s: {p} via {changes[-1][1]}")
            changes.append((t, p))
    for s in segments:
        if (
            int(s["end"]) - int(s["start"]) > c["single_anchor_sec"]
            and " | " not in s["evidence"]
        ):
            result.append(f"Long segment: {s['segment_id']}")
    return result


def audit(cfg, places):
    records = rows(MANIFEST)
    require(records, "No frames to audit")
    validate(records, places)
    c = cfg["checks"]
    segments = rows(OUT / "segments.csv")
    warnings = flags(records, segments, c)
    unknown = sum(r["place_id"] == "unknown" for r in records) / len(records)
    if unknown < c["min_unknown"]:
        warnings.append("Too few unknowns")
    videos = defaultdict(set)
    for r in records:
        if r["place_id"] != "unknown" and r["label_source"] != "guess":
            videos[r["place_id"]].add(r["video_id"])
    lines = [
        f"Unknown {unknown:.1%}",
        f"Missing pilot videos: {sorted(set(cfg['pilot']) - {r['video_id'] for r in records})}",
    ]
    for p in places:
        lines.append(
            f"{p}: {len(videos[p])} independent videos "
            + ("SINGLE SOURCE" if len(videos[p]) == 1 else "")
        )
    rejected = []
    for path in sorted((DATA / "work").glob("*/decisions.csv")):
        items = rows(path)
        ratio = sum(f["reason"] == "kept" for f in items) / len(items)
        lines.append(f"{path.parent.name} kept {ratio:.1%}")
        if not c["min_kept"] <= ratio <= c["max_kept"]:
            warnings.append(f"{path.parent.name} retention")
        rejected.extend(
            {"frame_path": (path.parent / f["file"]).as_posix()}
            for f in items
            if f["reason"] != "kept"
        )
    rnd = random.Random(cfg["seed"])
    pool = {
        "usable_rejects": rejected,
        "junk": records,
        "correct": [r for r in records if r["place_id"] != "unknown"],
        "wrong_high": [r for r in records if r["label_confidence"] == "high"],
    }
    for name, items in pool.items():
        path = DATA / "audit" / f"{name}.csv"
        chosen = rnd.sample(items, min(c["sample"], len(items)))
        if not path.exists():
            table(path, chosen, ["frame_path", "result"])
        grades = rows(path)
        if [g["frame_path"] for g in grades] != [r["frame_path"] for r in chosen]:
            warnings.append(f"{name}: stale audit, archive sheet and regenerate")
            continue
        if len(grades) < c["sample"] or any(
            g["result"] not in ["0", "1"] for g in grades
        ):
            warnings.append(f"{name}: pending, {len(grades)}/{c['sample']} available")
            continue
        n = sum(truth(g["result"]) for g in grades)
        lines.append(f"{name}: {n}/{len(grades)}")
        if n < c["min_correct"] if name == "correct" else n > c["max_" + name]:
            warnings.append(f"{name} out of range")
    return lines + ["STOP: " + w for w in warnings]
