import hashlib
import itertools
import random
from collections import Counter

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .io_utils import DATA, load, rows, table, write_json

cv2.setNumThreads(1)


def image(path):
    return cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)


def phash(gray):
    patch = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA)
    block = cv2.dct(patch.astype("float32"))[:8, :8]
    return np.packbits(block > np.median(block)).tobytes().hex()


def people_model():
    hog = cv2.HOGDescriptor()
    hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
    face = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    return hog, face


def people(gray, models, c):
    hog, face = models
    h, w = gray.shape
    ratio = min(1, c["person_width"] / max(h, w))
    thumb = cv2.resize(gray, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    area = thumb.size
    minpx = c["min_face_px"]
    faces = face.detectMultiScale(thumb, 1.15, 5, minSize=(minpx, minpx))
    largest = max([int(w) * int(h) for x, y, w, h in faces], default=0)
    mask = np.zeros_like(thumb)
    if thumb.shape[0] >= 128 and thumb.shape[1] >= 64:
        for x, y, w, h in hog.detectMultiScale(thumb, winStride=(8, 8), scale=1.08)[0]:
            mask[y : y + h, x : x + w] = 1
    return round(100 * largest / area, 4), round(100 * mask.mean(), 4)


def measure(meta, samples, c):
    work = DATA / "work" / meta["video_id"]
    path = work / "measurements.json"
    key = hashlib.sha256(
        repr((c, meta["step"], load(work / "index.json")["signature"])).encode()
    ).hexdigest()
    if path.exists():
        saved = load(path)
        if saved["key"] == key:
            return saved["frames"]
    models = people_model()
    last = {}
    result = []
    for i, s in enumerate(samples, 1):
        if i == 1 or i % 25 == 0 or i == len(samples):
            print(
                f"{meta['video_id']} | Checking quality {i} / {len(samples)}",
                flush=True,
            )
        frame = image(work / s["file"])
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_32F).var())
        face, coverage = people(gray, models, c)
        prev = last.get(s["yaw"])
        tiny = cv2.resize(gray, (64, 36), interpolation=cv2.INTER_AREA)
        changed = (
            prev is None or cv2.absdiff(tiny, prev).mean() / 255 >= c["scene_change"]
        )
        last[s["yaw"]] = tiny
        result.append(
            dict(
                s,
                phash=phash(gray),
                sharpness_score=round(sharpness, 4),
                person_coverage_pct=coverage,
                face_pct=face,
                cut=bool(changed),
                mean=round(float(gray.mean()), 4),
            )
        )
    write_json(path, {"key": key, "frames": result})
    return result


def classify(frames, threshold, c, exclusions, boundaries):
    last = {}
    previous = None
    for f in frames:
        yaw = f["yaw"]
        if f["timestamp_sec"] in boundaries and f["timestamp_sec"] != previous:
            last.clear()
        previous = f["timestamp_sec"]
        if f["file"] in exclusions:
            reason = "non_place"
        elif not c["black_mean"] < f["mean"] < c["white_mean"]:
            reason = "transition"
        elif f["face_pct"] > c["max_face_pct"]:
            reason = "face"
        elif f["person_coverage_pct"] > c["max_person_pct"]:
            reason = "people"
        elif f["sharpness_score"] < threshold:
            reason = "blur"
        else:
            prior = last.get(yaw)
            reason = "kept"
            if (
                prior
                and (int(f["phash"], 16) ^ int(prior["phash"], 16)).bit_count()
                <= c["duplicate_bits"]
            ):
                if prior["sharpness_score"] >= f["sharpness_score"]:
                    reason = "duplicate"
                else:
                    prior["reason"] = "duplicate"
            if reason == "kept":
                last[yaw] = f
        f["reason"] = reason


def sheet(frames, vid, path, cols=5, width=244):
    height = int(width * 0.68)
    grid = Image.new(
        "RGB",
        (cols * width, ((len(frames) + cols - 1) // cols) * (height + 24)),
        "#102537",
    )
    draw = ImageDraw.Draw(grid)
    for i, r in enumerate(frames):
        with Image.open(DATA / "work" / vid / r["file"]) as im:
            im = ImageOps.contain(im, (width - 3, height - 1))
            x = i % cols * width
            y = i // cols * (height + 24)
            grid.paste(im, (x + (width - im.width) // 2, y + (height - im.height) // 2))
            label = (
                f"{vid}   {r['timestamp_sec']}s   {r['yaw']}   {r.get('reason', '')}"
            )
            draw.text((x + 4, y + height + 3), label, fill="white", font_size=13)
    path.parent.mkdir(parents=True, exist_ok=True)
    grid.save(path, quality=89)


def filter_video(meta, samples, cfg):
    vid = meta["video_id"]
    c = cfg["filters"]
    frames = measure(meta, samples, c)
    exclude = {r["file"] for r in rows(DATA / "review" / f"{vid}_nonplace.csv")}
    exclude.update(
        f["file"]
        for f in frames
        if any(a <= f["timestamp_sec"] < b for a, b in meta.get("nonplace", []))
    )
    threshold = c["blur_by_video"].get(
        vid,
        float(
            np.percentile([f["sharpness_score"] for f in frames], c["blur_percentile"])
        ),
    )
    times = sorted({f["timestamp_sec"] for f in frames})
    boundaries = {f["timestamp_sec"] for f in frames if f["cut"]} | set(
        meta.get("cuts", [])
    )
    boundaries.update(
        t for prev, t in itertools.pairwise(times) if t - prev > meta["step"]
    )
    for ch in meta.get("chapters", []):
        boundaries.update([next((t for t in times if t >= ch["start"]), None)])
    classify(frames, threshold, c, exclude, boundaries)
    for f in frames:
        f["boundary"] = f["timestamp_sec"] in boundaries
    path = DATA / "work" / vid / "decisions.csv"
    table(path, frames, list(frames[0]))
    counts = Counter(f["reason"] for f in frames)
    rnd = random.Random(cfg["seed"])
    for kind in ["kept", "rejected"]:
        group = [f for f in frames if (f["reason"] == "kept") == (kind == "kept")]
        if group:
            sheet(
                rnd.sample(group, min(len(group), cfg["checks"]["sample"])),
                vid,
                DATA / "contact_sheets" / f"{vid}_{kind}.jpg",
            )
    ratio = counts["kept"] / len(frames)
    info = (
        f"{vid} | {len(times)} timestamps | {len(frames)} views | blur threshold {threshold:.3f} | "
        f"{dict(counts)} | kept {ratio:.1%}"
    )
    if not cfg["checks"]["min_kept"] <= ratio <= cfg["checks"]["max_kept"]:
        info += " | STOP: investigate retention"
    return frames, info
