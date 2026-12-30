"""Install the pinned x64 tools into the launcher's private embedded runtime."""

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from colab_pilot import sha256

# The wheels are self-contained purelib/platlib trees for CPython x64 3.13.
# Keep the release, wheel platform, size and upstream SHA-256 together.
PACKAGES = (
    (
        "NumPy",
        "https://files.pythonhosted.org/packages/45/74/bb9161943fb65caf24e4bb04c788f5c7815e6cb78ac595e7f46781033c82/numpy-2.5.5-cp313-cp313-win_amd64.whl",
        "e0608d1585557b68dcb6a70a41654f7536567960afad79d91752d2863b242b68",
        12_573_354,
    ),
    (
        "OpenCV",
        "https://files.pythonhosted.org/packages/ad/8d/db8673846ee53cbb5de4c2b4decc11cf733e203eb7d5146297869f69bd48/opencv_python_headless-4.14.0.94-cp37-abi3-win_amd64.whl",
        "cbed65415b8f6a9541c705afe3e64795840524d0ff3bc58f507826284a1dc64b",
        41_028_030,
    ),
    (
        "Pillow",
        "https://files.pythonhosted.org/packages/d7/ed/1b16fb66a37e1b9e41370b93b2c614c7da761a5b2a41dc333f7af4639962/pillow-13.0.0-cp313-cp313-win_amd64.whl",
        "9dda0788a9932776a75d8bcc020076edc308ce2508b51f6739a45e3158b3fc42",
        7_284_777,
    ),
    (
        "PyYAML",
        "https://files.pythonhosted.org/packages/03/5e/5d53fea63184b75c8feac06df4c6ac13b63df5210fbcd1dbc73a99e4e726/pyyaml-6.0.5-cp313-cp313-win_amd64.whl",
        "3070a496f8da53a60a49c809704bb9114f12ddada9eac7c5adabf7b41dd62230",
        154_876,
    ),
    (
        "FFmpeg",
        "https://github.com/GyanD/codexffmpeg/releases/download/8.0.1/ffmpeg-8.0.1-essentials_build.zip",
        "e2aaeaa0fdbc397d4794828086424d4aaa2102cef1fb6874f6ffd29c0b88b673",
        106_259_850,
    ),
)


def download(cache, package):
    label, url, digest, size = package
    path = cache / url.rsplit("/", 1)[1]

    def verified(file):
        return file.is_file() and file.stat().st_size == size and sha256(file) == digest

    if verified(path):
        return path
    print(f"Downloading {label} ({size / 1e6:.1f} MB)...", flush=True)
    curl = Path(os.environ["SystemRoot"]) / "System32/curl.exe"
    partial = path.with_suffix(".partial")
    subprocess.run(
        [
            str(curl),
            "-q",
            "--fail",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--connect-timeout",
            "30",
            "--retry",
            "1",
            "--output",
            str(partial),
            url,
        ],
        check=True,
    )
    if not verified(partial):
        raise ValueError(
            f"{label} download failed verification. Check your connection and try again."
        )
    partial.replace(path)
    return path


def unpack(archive, destination):
    # Only open archives whose bytes matched the pinned upstream hash.
    with ZipFile(archive) as package:
        if archive.suffix == ".whl":
            if any(".data/" in name for name in package.namelist()):
                raise ValueError("Unexpected wheel layout")
            package.extractall(destination)
        else:
            for name in ("ffmpeg.exe", "ffprobe.exe"):
                src = f"ffmpeg-8.0.1-essentials_build/bin/{name}"
                with package.open(src) as f, (destination / name).open("xb") as out:
                    shutil.copyfileobj(f, out)


def install(home):
    # The ._pth file in the launcher references this specific packages folder.
    runtime = home / "python-3.13.15-r1"
    if (
        sys.version_info[:2] != (3, 13)
        or Path(sys.executable).parent.resolve() != runtime.resolve()
    ):
        raise ValueError("Start this installer using Start-Here.cmd")
    packages = runtime / "packages"
    if not packages.is_dir():
        if shutil.disk_usage(home).free < 1024**3:
            raise OSError(
                "Please free at least 1 GB for the Windows tools, plus room for images."
            )
        cache = home / "downloads"
        cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=runtime) as temp:
            stage = Path(temp) / "packages"
            stage.mkdir()
            for package in PACKAGES:
                unpack(download(cache, package), stage)
            stage.rename(packages)
    # The parent Interpreter may have started before this directory existed.
    importlib.invalidate_caches()
    os.environ["PATH"] = str(packages) + os.pathsep + os.environ.get("PATH", "")
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    import cv2
    import numpy
    import PIL
    import yaml

    print(
        f"Ready. OpenCV {cv2.__version__}, NumPy {numpy.__version__}, Pillow {PIL.__version__}, PyYAML {yaml.__version__}."
    )
