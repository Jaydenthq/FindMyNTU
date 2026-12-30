import argparse
import shutil
import subprocess

from .audio import transcribe
from .audit import audit, flags
from .extract import extract, source
from .filters import filter_video
from .io_utils import MANIFEST, OUT, load, report, require, rows
from .labels import build, commit_manifest, rebuild, validate
from .review import prepare


def main():
    p = argparse.ArgumentParser(description="FindMyNTU | offline dataset preparation")
    p.add_argument(
        "step",
        choices=[
            "setup",
            "filter",
            "transcribe",
            "prepare",
            "label",
            "audit",
            "rebuild",
        ],
    )
    p.add_argument("videos", nargs="*")
    inputs = p.add_mutually_exclusive_group()
    inputs.add_argument("--root", default="raw_videos")
    inputs.add_argument(
        "--input-file", help="Use one explicitly selected local file for one video ID"
    )
    p.add_argument("--approved", choices=["setup", "filter", "review", "labels"])
    p.add_argument(
        "--allow-batch",
        action="store_true",
        help="Use after explicit Gate 3 approval only",
    )
    args = p.parse_args()
    cfg = load("config.yaml")
    vids = args.videos or cfg["pilot"]
    if args.input_file is not None and len(vids) != 1:
        p.error("--input-file requires exactly one video ID")
    places = {v["place_id"]: v for v in load("places.yaml")["places"]}
    try:
        require(
            vids and len(set(vids)) == len(vids) <= cfg["max_batch"],
            "Select up to five unique IDs",
        )
        require(
            all(shutil.which(name) for name in ["ffmpeg", "ffprobe"]),
            "Install FFmpeg and ffprobe",
        )
        if args.step == "setup":
            filters = subprocess.check_output(
                ["ffmpeg", "-hide_banner", "-filters"], text=True
            )
            require("v360" in filters, "Missing FFmpeg v360 filter")
            results = [
                "Gate 0 | No external calls. Draft places require approval.",
                "OCR: "
                + (
                    "Tesseract detected"
                    if shutil.which("tesseract")
                    else "Tesseract is optional for filtering and needed later for reading signs"
                ),
            ]
            for vid in vids:
                try:
                    m = source(vid, cfg, args.root, input_file=args.input_file)
                    results.append(
                        f"{vid}: {m['width']}x{m['height']} {m['duration']:.2f}s {m['layout']}, "
                        f"upload {m['upload_date'] or 'unknown'}"
                    )
                except ValueError as exc:
                    results.append(str(exc))
            return report(0, results)
        if args.step == "rebuild":
            require(MANIFEST.is_file(), "Missing manifest")
            return rebuild(rows(MANIFEST), places)
        gates = {
            "filter": "setup",
            "transcribe": "filter",
            "prepare": "filter",
            "label": "review",
            "audit": "labels",
        }
        require(
            args.approved == gates[args.step],
            f"Pause for review. After approval pass --approved {gates[args.step]}",
        )
        if args.step == "audit":
            return report(3, audit(cfg, places))
        if set(vids) - set(cfg["pilot"]):
            require(
                args.allow_batch and (OUT / "reports/gate3.txt").exists(),
                "Dry run and Gate 3 approval required",
            )
        lines = []
        for vid in vids:
            meta = source(vid, cfg, args.root, input_file=args.input_file)
            print(f"{args.step} {vid}", flush=True)
            if args.step == "transcribe":
                transcribe(meta)
                continue
            if args.step == "prepare":
                prepare(meta, cfg, list(places.values()))
                continue
            if args.step == "filter":
                existing = [r for r in rows(MANIFEST) if r["video_id"] == vid]
                require(
                    not any(r["label_source"] != "unknown" for r in existing),
                    "Use a fresh workspace to re-filter labelled videos",
                )
                require(
                    not existing or existing[0]["upload_date"] == meta["upload_date"],
                    "Upload date changed. Regenerate in a fresh workspace.",
                )

                samples = extract(meta, cfg)
                _, msg = filter_video(meta, samples, cfg)
                lines.append(msg)
                if not meta["upload_date"]:
                    lines.append(f"{vid} missing upload date. Used unknown prefix.")
            reviewed = args.step == "label"
            data = build(meta, cfg, places, reviewed)
            segments = commit_manifest(data, [vid], places, reviewed)
            validate(rows(MANIFEST), places)
            if reviewed:
                unknown = sum(r["place_id"] == "unknown" for r in data)
                lines.append(
                    f"{vid}: {len(segments)} segments, {len({r['timestamp_sec'] for r in data})} timestamps. "
                    f"Unknown: {unknown}/{len(data)} ({unknown / len(data):.1%})"
                )
                lines += flags(data, segments, cfg["checks"])
            print("Saved", vid, flush=True)
        if args.step == "transcribe":
            return
        if args.step == "prepare":
            print("Review data/review/NN.csv before labelling.")
            return
        n = 1 if args.step == "filter" else 2
        missing = set(cfg["pilot"]) - set(vids)
        if missing:
            lines.append("Pilot videos outside this run: " + ", ".join(sorted(missing)))
        report(n, [f"Gate {n} | review required"] + lines)
    except (ValueError, FileNotFoundError, subprocess.CalledProcessError) as e:
        p.error(str(e))
