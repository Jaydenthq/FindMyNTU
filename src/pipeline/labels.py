"""Reviewed anchors on an ordered timeline. No appearance-only location guesses."""

import itertools
import os
import re
import shutil
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from .filters import sheet
from .io_utils import DATA, FIELDS, MANIFEST, OUT, SEGMENTS, require, rows, table, truth
from .review import review_path

RANK = {"human": 0, "sign": 1, "chapter": 2, "narration": 3, "guess": 4}


def anchor(r, places):
    source = r.get("source", "").strip()
    place = r.get("place_id", "").strip()
    if not source and not place:
        require(
            not r.get("zone") and not r.get("level"), "Zone or level without evidence"
        )
        return None
    require(r["source"] == source and r["place_id"] == place, "Trim anchor whitespace")
    require(source in RANK and place in places, f"Invalid anchor for {r['file']}")
    require(r["evidence"].strip(), f"Missing evidence for {r['file']}")
    if source == "sign":
        require(
            r["hint"] != "direction" and r.get("sign_type") == "here",
            "Only verified here signs can anchor",
        )
    if source in ("chapter", "narration"):
        require(
            r["chapter" if source == "chapter" else "speech"].strip(),
            "Missing timed evidence",
        )
    for field in ["zone", "level"]:
        if r[field]:
            require(
                r[field] in map(str, places[place][field + "s"]), f"Unapproved {field}"
            )
    return r


def resolve(t, observations, max_age):
    eligible = [
        a
        for a in observations
        if abs(int(a["timestamp_sec"]) - t) <= max_age
        and (a["source"] != "guess" or int(a["timestamp_sec"]) == t)
    ]
    if not eligible:
        return None

    def key(a):
        return (abs(int(a["timestamp_sec"]) - t), RANK[a["source"]])

    best = min(eligible, key=key)
    if any(key(a) == key(best) and a["place_id"] != best["place_id"] for a in eligible):
        return None
    return best


def scene_breaks(frames, meta):
    """Move reviewed manual cuts only. Never erase automatic or chapter breaks."""
    breaks = {int(f["timestamp_sec"]) for f in frames if truth(f["boundary"])}
    corrections = meta.get("label_cut_corrections", {})
    if not corrections:
        return breaks
    times = sorted({int(f["timestamp_sec"]) for f in frames})
    protected = {int(f["timestamp_sec"]) for f in frames if truth(f["cut"])}
    protected.update(b for a, b in itertools.pairwise(times) if b - a > meta["step"])
    for ch in meta.get("chapters", []):
        protected.add(next((t for t in times if t >= ch["start"]), None))
    for old, new in corrections.items():
        require(
            old in meta["cuts"] and old in breaks and new in times,
            "Invalid cut correction",
        )
    return (breaks - (set(corrections) - protected)) | set(corrections.values())


def strip_members(members, limit=6):
    """Include every available camera direction before filling in time gaps."""
    if len(members) <= limit:
        return members
    picked = set()
    for yaw in dict.fromkeys(r["yaw"] for r in members):
        candidates = [i for i, r in enumerate(members) if r["yaw"] == yaw]
        picked.add(
            max(
                candidates,
                key=lambda i: (
                    truth(members[i]["is_hero_candidate"]),
                    members[i]["sign_type"] == "here",
                    float(members[i]["sharpness_score"]),
                ),
            )
        )
        if len(picked) == limit:
            break
    while len(picked) < limit:
        picked.add(
            max(
                (i for i in range(len(members)) if i not in picked),
                key=lambda i: min(abs(i - j) for j in picked),
            )
        )
    return [members[i] for i in sorted(picked)]


def build(meta, cfg, places, reviewed):
    v = meta["video_id"]
    work = DATA / "work" / v
    frames = rows(work / "decisions.csv")
    scenes = defaultdict(list)
    start = None
    breaks = scene_breaks(frames, meta)
    for f in frames:
        if int(f["timestamp_sec"]) in breaks:
            start = int(f["timestamp_sec"])
        if f["reason"] == "kept":
            scenes[start].append(f)
    review = {r["file"]: r for r in rows(review_path(v))} if reviewed else {}
    if reviewed:
        require(
            set(review) == {f["file"] for g in scenes.values() for f in g},
            "Stale or missing review CSV",
        )
    year = meta["upload_date"][:4] or "unknown"
    out = []
    for start, group in scenes.items():
        anchors = [
            a
            for f in group
            if (a := anchor(review.get(f["file"], {}), places))
            and a["source"] != "guess"
        ]
        for f in group:
            r = review.get(f["file"], {})
            t = int(f["timestamp_sec"])
            a = anchor(r, places) or resolve(t, anchors, cfg["evidence"]["max_age"])
            direct = bool(a and a["file"] == f["file"])
            source = a["source"] if direct else ("propagated" if a else "unknown")
            conf = {
                "human": "high",
                "sign": "high",
                "unknown": "low",
                "guess": "low",
            }.get(source, "medium")
            sign = r.get("sign_type") or (
                "direction" if r.get("hint") == "direction" else "none"
            )
            require(sign in ("here", "direction", "none"), "Bad sign_type")
            require(
                sign != "here" or r.get("hint") != "direction",
                "Review directional OCR separately",
            )
            filename = (
                f"{year}_v{v}_{t}s"
                + (f"_yaw{int(f['yaw']):03}" if f["yaw"] else "")
                + ".jpg"
            )
            dest = DATA / "frames" / v / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                try:
                    os.link(work / f["file"], dest)
                except OSError:
                    shutil.copyfile(work / f["file"], dest)
            out.append(
                dict(
                    f,
                    frame_path=dest.as_posix(),
                    video_id=v,
                    source_url=meta["source_url"],
                    upload_date=meta["upload_date"],
                    place_id=a["place_id"] if a else "unknown",
                    zone=r.get("zone") or "unknown",
                    level=r.get("level") or "unknown",
                    quality_tier="tier1_signage"
                    if sign == "here"
                    else "tier2_background",
                    sign_type=sign,
                    ocr_text=r.get("ocr_text", ""),
                    label_source=source,
                    label_confidence=conf,
                    human_verified=source == "human",
                    visual_description=r.get("visual_description", ""),
                    is_hero_candidate=truth(r.get("hero", False)),
                    split=meta["split"],
                    pipeline_version=cfg["pipeline_version"],
                    scene=start,
                    evidence=f"{a['timestamp_sec']}s {a['source']} {a['evidence']}"
                    if a
                    else r.get("evidence", "").strip(),
                )
            )
    return out


def commit_manifest(new, vids, places, reviewed):
    old = rows(MANIFEST)
    previous = {r["frame_path"]: r for r in old if r["video_id"] in vids}
    present = {r["frame_path"] for r in new}
    require(
        set(previous) <= present,
        "Existing rows would be lost. Use a fresh workspace for re-extraction.",
    )
    for r in new:
        existing = previous.get(r["frame_path"])
        if existing and (
            truth(existing["human_verified"]) or existing["label_source"] == "human"
        ):
            require(existing["split"] == r["split"], "Do not change a verified split")
            r.update(existing)
            r["evidence"] = "Preserved verified manifest row"
            r["label_source"] = "human"
            r["human_verified"] = True
            r["label_confidence"] = "high"
        elif existing and not reviewed:
            require(
                existing["label_source"] == "unknown", "Refusing to reset labelled data"
            )
    segments = []
    last = None
    for r in new:
        k = tuple(r[x] for x in ("video_id", "scene", "place_id", "zone", "level"))
        if k != last:
            last = k
            sid = f"v{r['video_id']}_{int(r['timestamp_sec']):06d}_{r['yaw'] or 'flat'}"
            segments.append(
                dict(
                    r,
                    segment_id=sid,
                    start=r["timestamp_sec"],
                    members=[],
                    anchors=set(),
                )
            )
        seg = segments[-1]
        r["segment_id"] = seg["segment_id"]
        seg["members"].append(r)
        if r["evidence"]:
            seg["anchors"].add(r["evidence"])
    combined = [r for r in old if r["video_id"] not in vids] + new
    validate(combined, places)
    if old and (reviewed or any(r["video_id"] in vids for r in old)):
        backup = DATA / "backups" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f.csv")
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(MANIFEST, backup)
    if reviewed:
        for s in segments:
            members = s["members"]
            s.update(
                end=members[-1]["timestamp_sec"],
                frames=len(members),
                evidence=" | ".join(sorted(s["anchors"])),
            )
            for key in ["label_confidence", "label_source"]:
                s[key] = "|".join(sorted({str(r[key]) for r in members}))
            strip = DATA / "contact_sheets" / "segments" / (s["segment_id"] + ".jpg")
            chosen = strip_members(members)
            sheet(chosen, s["video_id"], strip, len(chosen))
            s["strip"] = strip.as_posix()
        path = OUT / "segments.csv"
        table(
            path,
            [s for s in rows(path) if s["video_id"] not in vids] + segments,
            SEGMENTS,
        )
    table(MANIFEST, combined, FIELDS)
    return segments


def validate(records, places):
    files = {p.as_posix() for p in (DATA / "frames").glob("*/*.jpg")}
    expected = {r["frame_path"] for r in records}
    require(
        len(expected) == len(records) and files == expected,
        "Manifest and frames disagree",
    )
    splits = {}
    for r in records:
        require(
            r["place_id"] == "unknown" or r["place_id"] in places,
            "Unregistered place_id",
        )
        for k in ("place_id", "zone", "quality_tier"):
            require(re.fullmatch("[A-Za-z0-9_-]+", r[k]), "Unsafe dataset path")
        require(
            splits.setdefault(r["video_id"], r["split"]) == r["split"], "Split leakage"
        )


def rebuild(records, places):
    validate(records, places)
    root = DATA / "labeled_ntu_dataset"
    tmp = DATA / "view_staging"
    tmp.mkdir()
    for r in records:
        target = (
            tmp / "_unsure_needs_review"
            if r["label_source"] in ("unknown", "guess") or r["place_id"] == "unknown"
            else (tmp / r["place_id"] / r["zone"] / r["quality_tier"])
        )
        target.mkdir(parents=True, exist_ok=True)
        dest = target / Path(r["frame_path"]).name
        try:
            os.link(r["frame_path"], dest)
        except OSError:
            shutil.copyfile(r["frame_path"], dest)
    if root.exists():
        root.rename(
            DATA / ("previous_view_" + datetime.now().strftime("%Y%m%d%H%M%S%f"))
        )
    tmp.rename(root)
