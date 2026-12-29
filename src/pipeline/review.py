"""Generate local review material, keeping free text out of control flow."""

import re
from difflib import SequenceMatcher

from .filters import image, sheet
from .io_utils import DATA, require, rows, table
from .ocr import read_signs

COLUMNS = [
    "file",
    "timestamp_sec",
    "yaw",
    "hint",
    "ocr_text",
    "chapter",
    "speech",
    "candidate",
    "sign_type",
    "source",
    "place_id",
    "zone",
    "level",
    "evidence",
    "visual_description",
    "hero",
]


def transcripts(vid):
    folder = DATA / "transcripts"
    for suffix in ("srt", "vtt"):
        files = sorted(folder.glob(vid + "*." + suffix))
        if not files:
            continue
        pattern = r"((?:\d+:)?\d{2}:\d{2}[.,]\d+)\s+-->\s+((?:\d+:)?\d{2}:\d{2}[.,]\d+)[^\n]*\n(.+?)(?=\n\s*\n|\Z)"

        def seconds(v):
            total = 0
            for field in v.replace(",", ".").split(":"):
                total = total * 60 + float(field)
            return total

        return [
            (
                seconds(a),
                seconds(b),
                re.sub("<[^>]*>", "", s).replace("\n", " ").strip(),
            )
            for a, b, s in re.findall(
                pattern, files[0].read_text(encoding="utf-8-sig"), re.DOTALL
            )
        ]
    return []


def narration(text, places, limit):
    m = re.search(
        r"(?:\bwe(?:'re| are) (?:now )?at\b|\bthis is\b|这里是|我们现在在)\s*(.*)",
        text,
        re.IGNORECASE,
    )
    if not m or re.search(
        "near|toward|used to|historic|nearest|附近", text, re.IGNORECASE
    ):
        return ""
    candidates = set()
    for p in places:
        for a in p["aliases"]:
            s = m[1][: len(a)]
            if s.casefold() == a.casefold() or (
                len(a) > 5
                and SequenceMatcher(None, a.lower(), s.lower()).ratio() >= limit
            ):
                candidates.add(p["place_id"])
    return next(iter(candidates)) if len(candidates) == 1 else ""


def review_path(vid):
    return DATA / "review" / f"{vid}.csv"


def prepare(meta, cfg, places):
    v = meta["video_id"]
    work = DATA / "work" / v
    timeline = rows(work / "decisions.csv")
    kept = [r for r in timeline if r["reason"] == "kept"]
    path = review_path(v)
    if path.exists():
        require(
            [r["file"] for r in rows(path)] == [r["file"] for r in kept],
            "Decisions changed. Archive current review file before creating another.",
        )
        return
    require(kept, "No kept views for review")
    speech = transcripts(v)
    if not speech:
        print(v, "No timed captions. Review using visual evidence only.")
    result = []
    for r in kept:
        t = int(r["timestamp_sec"])
        chapter = max(
            (c for c in meta.get("chapters", []) if c["start"] <= t),
            key=lambda c: c["start"],
            default={},
        ).get("title", "")
        delta = cfg["evidence"]["speech_window"]
        nearby = " ".join(
            dict.fromkeys(s for a, b, s in speech if a - delta <= t <= b + delta)
        )
        ocr = read_signs(
            image(work / r["file"]), meta.get("ocr_lang", "eng"), cfg["filters"]
        )
        if ocr["text_fraction"] > cfg["filters"]["max_text_fraction"]:
            ocr["hint"] = "check_fullscreen_text"
        result.append(
            dict(
                r,
                **ocr,
                chapter=chapter,
                speech=nearby,
                candidate=narration(nearby, places, cfg["evidence"]["fuzzy_ratio"]),
            )
        )
    for i in range(0, len(kept), 50):
        sheet(kept[i : i + 50], v, DATA / "review" / f"{v}_{i // 50 + 1:03}.jpg")
    table(path, result, COLUMNS)
