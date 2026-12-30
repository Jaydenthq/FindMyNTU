"""Decode only local media. Each 360 timestamp produces one group of views."""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from .io_utils import DATA, load, require, write_json


def probe(path):
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    stream = info["streams"][0]
    w, h = stream["width"], stream["height"]
    side = stream.get("side_data_list", [])
    if any(s.get("rotation", 0) % 180 for s in side):
        w, h = h, w
    spherical = any("spherical" in str(s).lower() for s in side)
    return w, h, float(info["format"]["duration"]), spherical


def source(vid, cfg, root, *, input_file=None):
    require(re.fullmatch("[0-9]{2}", vid), "Expected two-digit video id")
    extensions = {".webm", ".mp4", ".mov", ".mkv", ".avi"}
    if input_file is not None:
        path = Path(input_file).resolve(strict=True)
        require(
            path.is_file() and path.suffix.lower() in extensions,
            "Expected a local video",
        )
    else:
        files = [
            p
            for p in Path(root).glob(vid + "*")
            if p.suffix.lower() in extensions and re.match(vid + r"(?:\D|$)", p.name)
        ]
        require(
            len(files) == 1,
            f"Expected one source for {vid}, found {len(files)} in {root}",
        )
        path = files[0]
    item = {}
    if (DATA / "sources.yaml").exists():
        item = load(DATA / "sources.yaml")["videos"].get(vid, {})
    w, h, dur, spherical = probe(path)
    layout = item.get("layout", cfg["layouts"].get(vid))
    if layout is None and (
        spherical or abs(w / h - 2) < 0.02 or "360" in path.stem.split("[")[0]
    ):
        raise ValueError(f"Check video {vid} for 360 projection, then specify layout")
    layout = layout or "flat"
    require(layout in ("flat", "panorama", "stacked"), "Invalid layout")
    require(
        vid not in cfg["require_mask"] or item.get("masks"), "Watermark mask required"
    )
    require(
        vid not in cfg["require_exclusions"] or item.get("exclude"),
        "Private exclusions required",
    )
    for a, b in item.get("exclude", []):
        require(0 <= a < b, "Invalid exclusion")
    for x, y, r, b in item.get("masks", []):
        require(
            0 <= x < r <= 1 and 0 <= y < b <= 1, "Mask requires normalized coordinates"
        )
    match = re.search(r"\[([A-Za-z0-9_-]{11})\]$", path.stem)
    url = item.get("source_url") or (
        "https://www.youtube.com/watch?v=" + match[1] if match else ""
    )
    date = str(item.get("upload_date") or "")
    if date:
        from datetime import date as stamp

        date = stamp.fromisoformat(date).isoformat()
    sample = cfg["sampling"]
    step = sample["long_step_sec" if dur > sample["long_after_sec"] else "step_sec"]
    return dict(
        item,
        video_id=vid,
        width=w,
        height=h,
        duration=dur,
        path=str(path),
        layout=layout,
        step=step,
        upload_date=date,
        source_url=url,
        split=item.get("split", "unassigned"),
    )


def projection(meta, pano):
    start = "fps=1/{}:start_time=0:round=up".format(meta["step"])
    if meta["layout"] == "flat":
        return start, [""], meta["width"], meta["height"]
    if meta["layout"] == "stacked":
        start += ",crop=iw:ih/2:0:0"
    yaws = pano["yaws"]
    w, h = pano["width"], pano["height"]
    # FFmpeg accepts signed angles up to 180 degrees.
    labels = "".join(f"[a{i}]" for i in range(len(yaws)))
    nodes = [f"{start},split={len(yaws)}{labels}"]
    outputs = ""
    for i, y in enumerate(yaws):
        angle = (y + 180) % 360 - 180
        nodes.append(
            f"[a{i}]v360=e:flat:yaw={angle}:pitch=0:h_fov={pano['horizontal']}:"
            f"v_fov={pano['vertical']}:w={w}:h={h}[b{i}]"
        )
        outputs += f"[b{i}]"
    nodes.append(outputs + f"hstack=inputs={len(yaws)}")
    return ";".join(nodes), yaws, w, h


def sample(meta, cfg):
    filt, yaws, w, h = projection(meta, cfg["panorama"])
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-threads",
        "2",
        "-i",
        meta["path"],
        "-map",
        "0:v:0",
        "-an",
        "-filter_threads",
        "2",
        "-vf",
        filt,
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    size = w * h * len(yaws) * 3
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        t = 0
        try:
            while True:
                raw = proc.stdout.read(size)
                if not raw:
                    break
                require(len(raw) == size, "Truncated FFmpeg frame")
                if not any(a <= t < b for a, b in meta.get("exclude", [])):
                    group = np.frombuffer(raw, np.uint8).reshape(h, w * len(yaws), 3)
                    for i, yaw in enumerate(yaws):
                        im = group[:, i * w : (i + 1) * w].copy()
                        for x, y, r, b in meta.get("masks", []):
                            im[int(y * h) : int(b * h), int(x * w) : int(r * w)] = 0
                        yield t, yaw, im
                t += meta["step"]
            require(proc.wait() == 0 and t > 0, "FFmpeg failed or empty input")
        finally:
            if proc.poll() is None:
                proc.kill()


def extract(meta, cfg):
    vid = meta["video_id"]
    work = DATA / "work" / vid
    work.mkdir(parents=True, exist_ok=True)
    with open(meta["path"], "rb") as f:
        source_hash = hashlib.file_digest(f, "sha256").hexdigest()
    signature = [
        source_hash,
        meta["layout"],
        meta["step"],
        meta.get("exclude"),
        meta.get("masks"),
        cfg["panorama"],
        cfg["pipeline_version"],
    ]
    index = work / "index.json"
    if index.exists():
        cache = load(index)
        require(
            cache["signature"] == signature,
            "Source or sampling changed. Use a fresh working directory.",
        )
        if all((work / r["file"]).is_file() for r in cache["frames"]):
            return cache["frames"]
    result = []
    for t, yaw, im in sample(meta, cfg):
        if len(result) % 25 == 0:
            require(
                shutil.disk_usage(work).free >= 256 * 1024**2,
                "Low disk space. Free some space before running the same video again.",
            )
            print(
                f"{vid} | Reading video {t:.0f} / {meta['duration']:.0f} seconds",
                flush=True,
            )
        name = f"{t:06d}s" + ("" if yaw == "" else f"_yaw{yaw:03}") + ".jpg"
        ok, jpg = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 94])
        require(ok, "JPEG encode failed")
        (work / name).write_bytes(jpg.tobytes())
        result.append({"file": name, "timestamp_sec": t, "yaw": yaw})
    require(result, "No samples outside excluded intervals")
    write_json(index, {"signature": signature, "frames": result})
    return result
