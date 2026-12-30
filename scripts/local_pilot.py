"""Private, resumable Gate 1 run on selected local videos. No uploads."""

import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from colab_pilot import PILOT, ROOT, prepare, process, sha256


def select_files(paths, fingerprints=None):
    """Match the public source ID, or use an optional private map for renamed originals."""
    if not paths or len(paths) > len(PILOT):
        raise ValueError("Select one to three original videos from 01, 11 and 17.")
    selected = {}
    for file in paths:
        path = Path(file).resolve(strict=True)
        if not path.is_file() or path.suffix.lower() not in {".webm", ".mkv", ".mp4"}:
            raise ValueError(
                "Select the extracted WebM, MKV or MP4 files. Leave ZIP files out."
            )
        print("Checking the selected file against the pilot...", flush=True)
        digest = sha256(path)
        matches = [v for v, code in PILOT.items() if f"[{code}]" in path.stem]
        if fingerprints is not None:
            checked = [v for v in PILOT if fingerprints.get(v) == digest]
            if len(checked) != 1 or (matches and checked != matches):
                raise ValueError(
                    "A file differs from the original pilot videos. Check your downloads or select the files individually."
                )
            matches = checked
        if len(matches) != 1:
            raise ValueError(
                "Keep the original video name with its [video ID]. Choose only 01, 11 or 17."
            )
        vid = matches[0]
        prefix = re.match(r"^(\d{1,2})(?:\s*-|\s|$)", path.stem)
        if prefix and prefix[1].zfill(2) != vid:
            raise ValueError(
                f"The filename number conflicts with the identity of video {vid}."
            )
        if vid in selected:
            raise ValueError(f"Two copies of video {vid} selected. Choose just one.")
        selected[vid] = (path, digest)
        print(f"Matched video {vid}.", flush=True)
    return selected


def revision():
    """Don't reuse cached results across code or configuration changes."""
    h = hashlib.sha256()
    files = [
        ROOT / f
        for f in ("ntu.py", "config.yaml", "places.yaml", "sources.example.yaml")
    ]
    files += sorted((ROOT / "src").rglob("*.py"))
    files += [
        ROOT / "scripts" / s
        for s in (
            "local_pilot.py",
            "windows_deps.py",
            "colab_pilot.py",
            "gate1_pack.py",
            "people_review.py",
        )
    ]
    for path in files:
        h.update(path.relative_to(ROOT).as_posix().encode())
        h.update(bytes.fromhex(sha256(path)))
    return h.hexdigest()[:12]


def check_archive(archive, vid, digest):
    with ZipFile(archive) as z:
        summary = json.loads(z.read("summary.json"))
        if (
            summary["video_id"] != vid
            or summary["source_sha256"] != digest
            or sum(summary["counts"].values()) != summary["views"]
            or f"data/work/{vid}/decisions.csv" not in z.namelist()
            or "outputs/metadata_manifest.csv" not in z.namelist()
            or z.testzip() is not None
        ):
            raise ValueError(f"Video {vid} did not pass the review ZIP check.")
    return summary


def make_review(work, vid, path, digest):
    import yaml

    archive = work / f"FindMyNTU-{vid}-gate1.zip"
    receipt = work / "receipt.json"
    if receipt.is_file() and archive.is_file():
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        if saved.get("source") == digest and sha256(archive) == saved.get("archive"):
            print(f"{vid} | Resuming from verified local ZIP.", flush=True)
            return archive, check_archive(archive, vid, digest)
    prepare(work)
    if shutil.disk_usage(work).free < 2 * 1024**3:
        raise OSError(
            "Please free at least 2 GB on the working drive. Then reopen the launcher."
        )
    # Only the public source URL goes into the manifest. Do not copy the video or save its path.
    sources_path = work / "data/sources.yaml"
    sources = yaml.safe_load(sources_path.read_text(encoding="utf-8"))
    item = sources["videos"][vid]
    if not item.get("source_url"):
        item["source_url"] = "https://www.youtube.com/watch?v=" + PILOT[vid]
        temp = sources_path.with_suffix(".partial")
        temp.write_text(yaml.safe_dump(sources, allow_unicode=True), encoding="utf-8")
        temp.replace(sources_path)
    archive = process(work, vid, input_file=path)
    summary = check_archive(archive, vid, digest)
    temp = receipt.with_suffix(".partial")
    temp.write_text(
        json.dumps({"source": digest, "archive": sha256(archive)}), encoding="utf-8"
    )
    temp.replace(receipt)
    return archive, summary


def deliver(archive, folder):
    """A missing copy can be restored. Never overwrite another review file."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / archive.name
    digest = sha256(archive)
    if target.exists():
        if target.is_file() and sha256(target) == digest:
            return target
        raise FileExistsError(
            f"An earlier {archive.name} is in Review. Keep it in a separate folder and re-run."
        )
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        copy = Path(temp) / archive.name
        shutil.copyfile(archive, copy)
        if sha256(copy) != digest:
            raise OSError("The review copy is incomplete. Check free disk space.")
        copy.rename(target)
    return target


def run(selected, home):
    fingerprint = revision()
    review = home / "Review" / fingerprint
    # Shorter files first so a review is available while the long walk runs.
    order = sorted(selected, key=lambda vid: selected[vid][0].stat().st_size)
    for i, vid in enumerate(order, 1):
        path, digest = selected[vid]
        print(f"\n[{i}/{len(order)}] Video {vid}  |  Filtering only", flush=True)
        work = home / "runs" / fingerprint / (vid + "-" + digest[:12])
        archive, summary = make_review(work, vid, path, digest)
        target = deliver(archive, review)
        print(
            f"Saved {target.name}  |  {summary['counts'].get('kept', 0)} of {summary['views']} views kept.",
            flush=True,
        )
        if summary["retention_warning"]:
            print("Review the retention warning before labelling this video.")
    print("\nGate 1 complete for the selected videos. Keep review ZIPs private.")
    print("Review folder:", review)
    return review


if __name__ == "__main__":
    if not sys.argv[1:]:
        sys.exit(
            "Pass the local video files as arguments. On Windows, double-click Start-Here.cmd."
        )
    run(select_files(sys.argv[1:]), ROOT / "data/local-pilot")
