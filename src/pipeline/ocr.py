"""Local Tesseract suggestions. Anchoring requires sign context review."""

import csv
import hashlib
import io
import os
import re
import subprocess

import cv2

from .io_utils import DATA, load, write_json

CODE = re.compile(
    r"(?<![\w-])(?:LT\d+|TR\+?\d+|[NS]\d(?:\.\d)?-B?\d+[a-z]?(?:-\d+[a-z]?)?|LHS|LHN)(?![\w-])",
    re.IGNORECASE,
)
DIRECTION = re.compile(
    r"[↑↓→←↖↗↙↘➜]|(?:->|<-)|\b(?:via|towards?|to|exit|directory|bus|route|next|mins?|poster)\b",
    re.IGNORECASE,
)


def sign_hint(text):
    if DIRECTION.search(text):
        return "direction"
    return "check_plaque" if CODE.search(text) else "review" if text.strip() else "none"


def read_signs(frame, lang, c):
    h, w = frame.shape[:2]
    roi = frame[: int(h * c["subtitle_start"])]
    if w > c["max_ocr_width"]:
        roi = cv2.resize(
            roi, None, fx=c["max_ocr_width"] / w, fy=c["max_ocr_width"] / w
        )
    buf = cv2.imencode(".png", roi)[1].tobytes()
    digest = hashlib.sha256(buf + str((lang, c["ocr_confidence"])).encode()).hexdigest()
    cache = DATA / "ocr" / (digest + ".json")
    if cache.exists():
        return load(cache)
    out = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", lang, "--psm", "11", "tsv"],
        input=buf,
        capture_output=True,
        check=True,
        env=dict(os.environ, OMP_THREAD_LIMIT="1"),
    ).stdout.decode("utf8")
    words = [
        r
        for r in csv.DictReader(
            io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        if float(r["conf"]) >= c["ocr_confidence"] and r["text"]
    ]
    text = " ".join(r["text"] for r in words)
    result = {
        "ocr_text": text,
        "hint": sign_hint(text),
        "text_fraction": sum(int(r["width"]) * int(r["height"]) for r in words)
        / roi.size
        * 3,
    }
    write_json(cache, result)
    return result
