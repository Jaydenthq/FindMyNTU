"""Run only the three outstanding pilot inputs in isolated Colab workspaces.

Use the Colab launcher for Google authentication. All pipeline processing is local
to the runtime. No credentials, source titles or Drive IDs go into the ZIP.
"""

import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Public video identifiers keep unrelated files with the same prefix out of the pilot.
PILOT = {"01": "iIejYjaYniA", "11": "158TbMC3CBg", "17": "VrBbuTlD2Zc"}
FOLDER = "application/vnd.google-apps.folder"
CHUNK = 8 * 1024 * 1024


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def list_items(service, query, fields):
    token = None
    while True:
        result = (
            service.files()
            .list(
                q=query,
                spaces="drive",
                fields=f"nextPageToken,files({fields})",
                pageSize=100,
                pageToken=token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute(num_retries=1)
        )
        yield from result.get("files", [])
        token = result.get("nextPageToken")
        if not token:
            return


def find_folder(service, folder_hint=""):
    if folder_hint:
        match = re.fullmatch(
            r"(?:https://drive[.]google[.]com/drive/(?:u/\d+/)?folders/)?([a-zA-Z0-9_-]{10,})(?:[/?#].*)?",
            folder_hint.strip(),
        )
        if not match:
            raise ValueError("Expected a Google Drive folder link")
        return match[1]
    matches = list(
        list_items(
            service,
            f"name = 'NTU Videos' and mimeType = '{FOLDER}' and trashed = false",
            "id",
        )
    )
    if len(matches) != 1:
        raise ValueError(
            "No unique NTU Videos folder. Choose the Google account with access or turn on the folder prompt."
        )
    return matches[0]["id"]


def select_inputs(items):
    selected = {}
    for item in items:
        name = item["name"]
        vid = name[:2]
        if vid not in PILOT:
            continue
        if not re.fullmatch(
            rf"{vid} - .+\[{re.escape(PILOT[vid])}\]\.(webm|mkv|mp4)", name
        ):
            continue
        if vid in selected:
            raise ValueError(f"Two matches for {vid}. Check for duplicate files.")
        if not item.get("capabilities", {}).get("canDownload") or not re.fullmatch(
            "[a-f0-9]{64}", item.get("sha256Checksum", "")
        ):
            raise ValueError(f"Missing download access or SHA-256 metadata for {vid}")
        selected[vid] = item
    missing = sorted(set(PILOT) - set(selected))
    if missing:
        raise ValueError(
            f"Missing pilot video(s) {', '.join(missing)}. Check the Drive account and folder."
        )
    return selected


def inputs(service, folder_hint=""):
    folder = find_folder(service, folder_hint)
    items = list_items(
        service,
        f"'{folder}' in parents and trashed = false",
        "id,name,size,sha256Checksum,capabilities(canDownload)",
    )
    return select_inputs(items)


def fetch_verified(service, item, path, downloader=None):
    if downloader is None:
        from googleapiclient.http import MediaIoBaseDownload as downloader

    def matches(p):
        return (
            p.stat().st_size == int(item["size"])
            and sha256(p) == item["sha256Checksum"]
        )

    if path.exists():
        if not matches(path):
            raise ValueError("Cached video differs from Drive. Use a fresh runtime.")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    req = service.files().get_media(fileId=item["id"], supportsAllDrives=True)
    with partial.open("wb") as output:
        transfer = downloader(output, req, chunksize=CHUNK)
        done = False
        while not done:
            _, done = transfer.next_chunk(num_retries=1)
    if not matches(partial):
        raise ValueError("Incomplete download. Run the cell again to retry.")
    partial.replace(path)


def prepare(work):
    work.mkdir(parents=True, exist_ok=True)
    (work / "data").mkdir(exist_ok=True)
    for filename in ["config.yaml", "places.yaml", "ntu.py"]:
        target = work / filename
        if not target.exists():
            shutil.copyfile(ROOT / filename, target)
    shutil.copytree(
        ROOT / "src",
        work / "src",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    cfg = work / "data/sources.yaml"
    if not cfg.exists():
        shutil.copyfile(ROOT / "sources.example.yaml", cfg)


def process(work, vid, python=sys.executable, *, input_file=None):
    if vid not in PILOT:
        raise ValueError("Only the remaining pilot videos are enabled")

    def call(*args):
        subprocess.run(
            [str(python), "-X", "utf8", "-u", *map(str, args)], cwd=work, check=True
        )

    selected = (
        []
        if input_file is None
        else ["--input-file", Path(input_file).resolve(strict=True)]
    )
    call("ntu.py", "setup", vid, *selected)
    call("ntu.py", "filter", vid, "--approved", "setup", *selected)
    print(vid, "| Checking for missed faces...", flush=True)
    call(ROOT / "scripts/people_review.py", vid)
    print(vid, "| Preparing review ZIP...", flush=True)
    call(ROOT / "scripts/gate1_pack.py", vid)
    return work / f"FindMyNTU-{vid}-gate1.zip"


def already_saved(service, vid, source, revision):
    name = f"FindMyNTU-{vid}-gate1.zip"
    matches = list_items(
        service,
        f"'root' in parents and name = '{name}' and trashed = false",
        "size,sha256Checksum,appProperties,shared,ownedByMe",
    )
    for entry in matches:
        tags = entry.get("appProperties", {})
        if (
            entry.get("ownedByMe")
            and entry.get("shared") is False
            and tags.get("pilot_revision") == revision
            and tags.get("source_hash") == source
            and tags.get("archive_hash")
            and tags["archive_hash"] == entry.get("sha256Checksum")
        ):
            return True
    return False


def save_private(service, archive, source, revision, upload=None):
    if upload is None:
        from googleapiclient.http import MediaFileUpload as upload
    digest = sha256(archive)
    # Create a new file in the user's own root. Never update an existing file or
    # put results in the potentially shared source folder.
    body = {
        "name": archive.name,
        "parents": ["root"],
        "appProperties": {
            "pilot_revision": revision,
            "source_hash": source,
            "archive_hash": digest,
        },
    }
    receipt = (
        service.files()
        .create(
            body=body,
            media_body=upload(
                str(archive),
                mimetype="application/zip",
                resumable=True,
                chunksize=CHUNK,
            ),
            fields="size,sha256Checksum,shared,ownedByMe",
            ignoreDefaultVisibility=True,
        )
        .execute(num_retries=1)
    )
    if receipt.get("shared") is not False or not receipt.get("ownedByMe"):
        raise RuntimeError(
            "Could not confirm a private result. Check the new file in My Drive before continuing."
        )
    if (
        receipt.get("sha256Checksum") != digest
        or int(receipt["size"]) != archive.stat().st_size
    ):
        raise RuntimeError(
            "Review ZIP verification failed. Keep the local archive and check your Drive quota."
        )


def run(
    service, destination, revision, python=sys.executable, folder_hint="", download=None
):
    selected = inputs(service, folder_hint)
    print(
        "Matched 01, 11 and 17. Video 09 and all non-pilot files are excluded.",
        flush=True,
    )
    for vid, code in PILOT.items():
        item = selected[vid]
        source = item["sha256Checksum"]
        if download is None and already_saved(service, vid, source, revision):
            print(vid, "Verified existing private review ZIP. Skipping.", flush=True)
            continue
        work = destination / vid
        prepare(work)
        if shutil.disk_usage(work).free < int(item["size"]) + 2 * 1024**3:
            raise RuntimeError("Insufficient disk space. Use a fresh Colab runtime.")
        print(vid, "Downloading and checking the original...", flush=True)
        path = work / "raw_videos" / f"{vid} [{code}]{Path(item['name']).suffix}"
        fetch_verified(service, item, path)
        print(
            vid, "Filtering frames. Longer walks may take several minutes.", flush=True
        )
        archive = process(work, vid, python)
        if download is None:
            save_private(service, archive, source, revision)
            print("Saved in My Drive and verified:", archive.name, flush=True)
        else:
            download(str(archive))
            print("Requested browser download:", archive.name, flush=True)
    print(
        "Gate 1 review is ready. Keep the archives private. No labelling or extra batches were run."
    )
