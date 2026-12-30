"""Start the Windows file picker and run only the selected pilot videos."""

import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes as w
from pathlib import Path
from zipfile import BadZipFile

# Embeddable Python excludes the current directory and PYTHONPATH by design.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_pilot
import windows_deps


class OpenFileName(ctypes.Structure):
    """The Unicode OPENFILENAMEW layout from the Windows SDK."""

    _fields_ = [
        ("lStructSize", w.DWORD),
        ("hwndOwner", w.HWND),
        ("hInstance", w.HINSTANCE),
        ("lpstrFilter", w.LPCWSTR),
        ("lpstrCustomFilter", w.LPWSTR),
        ("nMaxCustFilter", w.DWORD),
        ("nFilterIndex", w.DWORD),
        ("lpstrFile", w.LPWSTR),
        ("nMaxFile", w.DWORD),
        ("lpstrFileTitle", w.LPWSTR),
        ("nMaxFileTitle", w.DWORD),
        ("lpstrInitialDir", w.LPCWSTR),
        ("lpstrTitle", w.LPCWSTR),
        ("Flags", w.DWORD),
        ("nFileOffset", w.WORD),
        ("nFileExtension", w.WORD),
        ("lpstrDefExt", w.LPCWSTR),
        ("lCustData", w.LPARAM),
        ("lpfnHook", w.LPVOID),
        ("lpTemplateName", w.LPCWSTR),
        ("pvReserved", w.LPVOID),
        ("dwReserved", w.DWORD),
        ("FlagsEx", w.DWORD),
    ]


def chosen_paths(raw):
    parts = raw.split("\0\0", 1)[0].split("\0")
    if len(parts) == 1:
        return [Path(parts[0])] if parts[0] else []
    return [Path(parts[0]) / name for name in parts[1:]]


def choose():
    dialog = ctypes.WinDLL("comdlg32")
    dialog.GetOpenFileNameW.argtypes = [ctypes.POINTER(OpenFileName)]
    dialog.GetOpenFileNameW.restype = w.BOOL
    buf = ctypes.create_unicode_buffer(65536)
    folder = Path.home() / "Downloads"
    request = OpenFileName(
        lStructSize=ctypes.sizeof(OpenFileName),
        lpstrFilter="Campus videos (*.webm, *.mkv, *.mp4)\0*.webm;*.mkv;*.mp4\0\0",
        nFilterIndex=1,
        lpstrFile=ctypes.cast(buf, w.LPWSTR),
        nMaxFile=len(buf),
        lpstrInitialDir=str(folder) if folder.is_dir() else None,
        lpstrTitle="FindMyNTU - Hold Ctrl and select videos 01, 11 and 17",
        # Explorer, multi-select, require existing files and paths, keep CWD,
        # and do not add these videos to the Windows Recent Items list.
        Flags=0x80000 | 0x200 | 0x1000 | 0x800 | 0x8 | 0x2000000,
    )
    if dialog.GetOpenFileNameW(ctypes.byref(request)):
        return chosen_paths(buf[:])
    error = dialog.CommDlgExtendedError()
    if error:
        raise OSError(f"Could not open the Windows file picker (code {error}).")
    return []


def main():
    if os.name != "nt":
        raise RuntimeError("The double-click launcher requires Windows x64.")
    import msvcrt

    home = Path(os.environ["LOCALAPPDATA"]) / "FindMyNTU"
    home.mkdir(parents=True, exist_ok=True)
    with (home / "run.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError(
                "FindMyNTU is already open. Continue in the first window."
            ) from None
        print("Hold Ctrl and select 01, 11 and 17 together. One at a time also works.")
        paths = choose()
        if not paths:
            print("No files selected. Open Start-Here again when ready.")
            return
        private = local_pilot.ROOT / "data/pilot.fingerprints.json"
        fingerprints = (
            json.loads(private.read_text(encoding="utf-8"))
            if private.is_file()
            else None
        )
        selected = local_pilot.select_files(paths, fingerprints)
        windows_deps.install(home)
        print(
            "Keep this window open while processing. Full-size frames stay on your laptop."
        )
        review = local_pilot.run(selected, home)
        print(
            "Send the selected FindMyNTU ZIPs privately for review. Do not post them on GitHub."
        )
        try:
            os.startfile(str(review))
        except OSError:
            print("Open the Review folder shown above in File Explorer.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Stopped. Reopen Start-Here to resume.") from None
    except subprocess.CalledProcessError as exc:
        raise SystemExit(
            f"Step failed (exit {exc.returncode}). See the message above."
        ) from None
    except (OSError, RuntimeError, ValueError, ImportError, BadZipFile) as exc:
        raise SystemExit(str(exc)) from None
