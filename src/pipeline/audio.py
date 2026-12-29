"""Optional, user-triggered local caption fallback. Existing transcripts always win."""

import subprocess

import numpy as np

from .io_utils import DATA, require, save
from .review import transcripts


def stamp(t):
    ms = round(t * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    return f"{h:02}:{m:02}:{ms // 1000:02},{ms % 1000:03}"


def transcribe(meta):
    v = meta["video_id"]
    require(
        not meta.get("exclude"), "Use pre-redacted timed captions for private chapters"
    )
    folder = DATA / "transcripts"
    if transcripts(v):
        print(v, "Using local captions")
        return
    require(
        not list(folder.glob(v + "*.srt")) and not list(folder.glob(v + "*.vtt")),
        "Check existing captions before transcribing",
    )
    try:
        from faster_whisper import WhisperModel
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except ImportError:
        raise ValueError(
            "Install optional faster-whisper to run local transcription"
        ) from None
    # Feed PCM directly so decoding is independent of the installed PyAV version.
    pcm = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            meta["path"],
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "-",
        ]
    )
    samples = np.frombuffer(pcm, dtype="<f4").copy()
    del pcm
    if not len(samples) or not get_speech_timestamps(samples, VadOptions()):
        print(v, "No speech detected. Skipping model download and transcription.")
        return
    model = WhisperModel(
        "small", device="cpu", compute_type="int8", download_root=str(DATA / "models")
    )
    segments, _ = model.transcribe(
        samples,
        vad_filter=True,
        condition_on_previous_text=False,
        language="zh" if v in ("22", "23", "24") else None,
    )
    chunks = []
    for seg in segments:
        if seg.text.strip():
            chunks.append(
                f"{len(chunks) + 1}\n{stamp(seg.start)} --> {stamp(seg.end)}\n{seg.text.strip()}\n\n"
            )
    if chunks:
        save(folder / f"{v}.auto.srt", "".join(chunks))
    else:
        print("No speech found")
