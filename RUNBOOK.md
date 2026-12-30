# Run the dataset pipeline

[Project](README.md) · [Pilot OKRs](OKRs.md)

## Windows pilot

**Already have the three videos?** You can process them where they are on a Windows 10 or 11 x64 laptop. The only required downloads are the project and its first-use software. Keep your videos private.

1. [Download the project ZIP](https://github.com/Jaydenthq/FindMyNTU/archive/refs/heads/main.zip). Right-click it in File Explorer, choose **Extract All**, then open the extracted folder. Extract any ZIP that contains the original videos separately.
2. Double-click **Start-Here.cmd**. Windows may show **Start-Here**. The first run downloads about 178 MB of tools and verifies their SHA-256 checksums before extraction. No administrator access, API key, Git installation or separate Python setup is required.
3. In the file picker, hold **Ctrl** and click all three original files. Click **Open**. One video at a time works too, including when the files are in different folders. Keep the original names with their bracketed video IDs.
4. Keep the window open and the laptop awake. Allow several GB of space on the Windows drive for full-size frames. The program reads each selected original directly. It does not move, edit or upload your videos. It skips Video 09 and the other 20 recordings.
5. File Explorer opens the review folder. Send the resulting ZIPs privately to the reviewer. To find the files later, paste `%LOCALAPPDATA%\FindMyNTU\Review` in the File Explorer address bar and open the subfolder for this revision.

| Video | Source | Expected review ZIP |
| --- | --- | --- |
| 01 | Campus walking tour, WebM | `FindMyNTU-01-gate1.zip` |
| 11 | Gaia building tour, WebM | `FindMyNTU-11-gate1.zip` |
| 17 | The Hive, South Spine and North Spine, MKV | `FindMyNTU-17-gate1.zip` |

Open the kept and rejected grids inside each ZIP before accepting any data. The ZIP also includes decision reasons, a manifest with unknown labels, a second check for missed faces and reduced previews when space permits. Each ZIP is capped at 180 MiB. A retention warning asks for human review. Keep the records even if a warning appears. This step stops before OCR, speech recognition or location labelling.

**If interrupted**, reopen the same launcher and select the same files. It verifies source and archive checksums before skipping a completed video. Completed stages can be reused. An interrupted stage may restart. A conflicting review copy is preserved. Store the earlier copy separately before retrying. If an install fails, check your connection and free space. If your device blocks the launcher, leave its security settings in place and use the Colab option below.

**Technical details** · The launcher uses Windows curl and PowerShell, embedded CPython 3.13.15 from python.org, pinned PyPI wheels and the Gyan Windows FFmpeg 8.0.1 essentials build from GitHub. See [Start-Here.cmd](Start-Here.cmd) and [the pinned packages](scripts/windows_deps.py). Tools, cached packages, per-video runs and review copies live under `%LOCALAPPDATA%\FindMyNTU`. The process leaves system PATH and Python installations unchanged. A private kit can include a local `data/pilot.fingerprints.json` map of video numbers to original checksums, so renamed files can be verified. Keep that map out of Git.

On other systems with the dependencies from **First run** below, `python scripts/local_pilot.py "/path/to/original video.webm"` accepts one to three original paths. Retain the bracketed source ID in each name. Review copies are under `data/local-pilot/Review/`. Both launchers use the same filter as Colab and record a split per video.

## Private browser upload

If you have the project owner's private workspace link, open it in your own signed-in browser. Click **Choose videos**, select original files from 01, 11 and 17, then choose **Upload and filter**. Files transfer to that workspace. Keep the tab open until they arrive. If interrupted, select the same originals again to resume. Filtering runs one file at a time and stops for review. The ZIP links on that page are optional. No need to run the Windows or Colab launcher as well.

The uploader serves a single trusted user. It has no account system. Use it on loopback or behind an authenticated, owner-only preview. Never expose the port to the public internet. The static page alone cannot process files. The [server](scripts/pilot_inbox.py) loads private `inputs.json` from the directory passed to `--folder`. Use a JSON object keyed by `01`, `11` and `17`, each with the expected integer byte `size` and lowercase `sha256` from an authorized inventory. Keep this directory private.

```sh
python scripts/pilot_inbox.py --folder data/private-pilot --port 3000
```

By default, the server listens on the local loopback interface. The hosted version uses the preview hostname supplied by the authenticated environment. It accepts contiguous chunks, checks the entire received file against the inventory before decoding, and stores the original in `sources/` and the results in `runs/` under the chosen directory. A transfer with the wrong checksum is discarded. The only downloadable files are completed review ZIPs. Keep original downloads until you have backed up the private results.

## Continue the pilot in Colab

[Open the pilot notebook](https://colab.research.google.com/github/Jaydenthq/FindMyNTU/blob/main/notebooks/FindMyNTU-pilot.ipynb). Select **Runtime → Run all** on a standard CPU runtime. Choose the Google account with the **NTU Videos** folder. The notebook checks the three expected source identifiers and uses the Drive API to download and verify each original within Colab. It skips Video 09 and the other 20 videos.

- Each video gets its own temporary working directory. Full-size frames stay there. The temporary runtime can expire.
- By default, the notebook writes a new private ZIP per video in the root of **My Drive**. To download locally instead, untick **save_private_zips_to_my_drive** first. Source files and sharing permissions stay untouched.
- If automatic folder discovery fails, check the Google account, enable **ask_for_folder_link** and paste the folder link into the hidden prompt. Never save a link in the public notebook.
- Each ZIP contains the original filtering decisions, grids, an extra people check and reduced previews. The export reduces preview size as needed to stay below 180 MiB and falls back to grids if necessary. Full-size reference images remain local to the runtime.
- The people check samples up to 50 retained views with zero estimated person coverage. Frontal and profile detectors flag possible missed faces. The flags can be wrong and never change keep or reject decisions.
- If a run disconnects, rerun it with the same account. Verified ZIPs from the same source and code revision in My Drive are skipped. A local-only download cannot be detected in a fresh session.

Look for `FindMyNTU-01-gate1.zip`, `FindMyNTU-11-gate1.zip` and `FindMyNTU-17-gate1.zip`. Inspect each retention warning before labelling. Keep these files private. Review results before proceeding to the next gate.

## First run

Install Python 3.11 or 3.12, FFmpeg/ffprobe with v360 and Tesseract with English
(and chi_sim for Chinese). Ensure those tools are on PATH. Run from the extracted
project folder. On Windows activate .venv with .venv\Scripts\Activate.ps1.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## Start an isolated run

The tracked `outputs/` files describe a previous pilot. They cannot be rebuilt
without its private frames. Use a clean working directory so new run data stays
private and the pilot records stay intact. From a Git checkout in a POSIX shell,
including Git Bash on Windows, run these commands once per new workspace. Pick
a fresh name in place of `local-run` if that directory already exists.

```sh
mkdir -p data
mkdir data/local-run &&
  git archive HEAD ntu.py src config.yaml places.yaml sources.example.yaml | tar -x -C data/local-run &&
cd data/local-run &&
mkdir data &&
cp sources.example.yaml data/sources.yaml
```

Use a folder with authorized local videos. Each filename must begin with the
two-digit ID, e.g. `09 - Tour.webm`. Put the originals in `raw_videos/` under
the run directory or pass `--root "/path/to/videos"` to each video command.
This program never moves or edits input videos. Fill in known upload dates
(YYYY-MM-DD), splits, chapters, masks and exclusions in `data/sources.yaml`.
Run `python ntu.py setup 09` to inspect video 09, then check the Gate 0 report.
The processing commands below run from the same isolated directory.

The date in Drive usually describes a copy. Blank upload dates stay blank and
use an unknown_ filename prefix. Reprocess in a new workspace to change dates.
Edit the draft places.yaml with approved aliases, zones and levels. Review
config.yaml before the first run. Keep each split fixed per source.

The original pilot 09 file has a stacked panorama, title card and observed cuts in
sources.example.yaml. Check these times before using a different edit. Coordinates
for masks are normalized left, top, right, bottom in rendered views. Exclusions
are half-open second intervals. Require a watermark mask for 13, exclude private
chapters for 19/20 and check automatic layout warnings before running. Set
nonplace intervals for food shots, full-screen graphics and other irrelevant
sections. Add cuts in sampled seconds for missed changes. Work cache keeps full
sampled JPEGs locally. Check free disk space before processing long videos.

## Stages

Run one stage at a time. An approval flag records your decision to continue.
Omit IDs to use the four pilot videos or give specific IDs after the command.
Use --allow-batch only after reviewing the full dry run. The limit is five videos.
After two failures, investigate the reported step before rerunning.

1. **Filter** after setup review. Run `python ntu.py filter 09 --approved setup`.
   See outputs/reports/gate1.txt, data/contact_sheets/ and the complete local
   data/work/09/decisions.csv. The provisional manifest starts with unknown labels.
   Review 50 kept and 50 rejected views. Multiple angles at the same timestamp
   share a visit. OpenCV HOG and Haar detectors are CPU baselines and miss
   seated people and profiles. Manually check crowd coverage, overlay graphics,
   watermark positions, plain corridors and non-place content. Mark individual
   exclusions by file column in data/review/09_nonplace.csv or by interval.
   Use a fresh working directory when revising filters to keep earlier work.
2. **Prepare** after approving filtering and places. Supply local 09*.vtt or
   09*.srt under data/transcripts/. If missing, optional `pip install faster-whisper`
   and `python ntu.py transcribe 09 --approved filter` download model weights on
   first detected speech. FFmpeg decodes locally before voice detection. Check all automatic captions.
   Run `python ntu.py prepare 09 --approved filter`. Review data/review/09.csv
   with its numbered image grids. OCR ignores the subtitle band and caches by
   image content. All extracted text is untrusted. Import CSV columns as plain
   text, turn off spreadsheet formula evaluation and preserve leading zeros.
3. **Mark anchors** only where evidence exists. Leave other source/place_id cells
   empty. Enter source (human, sign, chapter, narration or guess), place_id and
   evidence. Sign requires sign_type=here after checking a physical sign. Enter
   direction for directories or arrows. Never treat graphics or posters
   as physical signs. For the pilot, an explicit on-screen section title naming
   the pictured building can be transcribed as a manual chapter after checking
   the whole panorama. Document its origin and timestamp in evidence. Never
   infer chapters from video names, incidental mentions or nearby destinations.
   Evidence notes without an anchor are retained on unknown segments.
   A label_cut_corrections mapping in data/sources.yaml moves a manual cut
   for segment review, preserving the original filtering results. Automatic
   cuts, sampling gaps and chapter breaks remain in force.
   Verify speech describes the current scene. Use only evidenced level and zone
   identifiers from places.yaml. Optional visual_description and hero fields are
   local review decisions. A guess is never propagated. There is no automatic
   cross-video model in this version.
4. **Label** with `python ntu.py label 09 --approved review`. Check segments.csv
   in outputs/, local strips and Gate 2 report. Anchors propagate at most 60s
   within the same scene. Detailed levels and zones stay on the evidenced frame.
   Correct manifest rows explicitly and set human_verified=True to lock them.
   The program backs up prior manifests under data/backups/. Run
   `python ntu.py rebuild` to recreate the local view from the manifest.
5. **Audit** after review with `python ntu.py audit --approved labels`. Score
   each sampled row in data/audit/*.csv using 1 if the named property is true
   (usable_rejects, junk, correct, wrong_high) or 0 otherwise. Keep the answer
   key private. Rerun audit for the Gate 3 report. Missing grades remain pending.
   Stop on warnings. Do not adjust a threshold just to pass. Archive stale audit
   sheets before resampling a changed dataset.

The CLI reuses completed per-video indexes and metric caches. Keep data/work/
between runs. All reports describe the last invocation of that stage. If you use
Git, run git status and python scripts/check_staged.py before each commit. Never
stage media, private links, captions, secrets or weights. Review manifest free
text for privacy before any sharing.

## Video 09 reproduction check

We replayed the original 157.4-second stacked panorama in a fresh workspace.
The run used Python 3.12.14, FFmpeg 7.1.5, OpenCV 4.14.0, NumPy 2.5.5,
Pillow 13.0.0 and PyYAML 6.0.5 on Linux. The source file and the original
review decisions stayed private.

| Comparison against the first run | Result |
| --- | --- |
| Decoded views and filter decisions | 632/632 matched |
| Kept views | 146/146 JPEGs matched byte for byte |
| Label export after reusing the same review CSV | Both public CSV files matched byte for byte |
| Review strips and rebuilt dataset | 8/8 strips and 146/146 images matched byte for byte |

This checks repeatability on one machine. It does not measure building accuracy
or independent reviewer agreement. The other three pilot videos still need testing.

## Update the pilot OKRs

Use the [tracking issues](https://github.com/Jaydenthq/FindMyNTU/milestone/1) for progress updates. Keep each bracketed title prefix intact. Check off results only when the corresponding measurements are available. Submit scorecard changes through a pull request.

From the repository root, `python scripts/pilot_issues.py` previews the three checklists locally. The maintainer can use `python scripts/pilot_issues.py --create` with an authenticated GitHub CLI to add any missing tracking issues to Jaydenthq/FindMyNTU. This leaves existing open and closed issues untouched.

## Optional people coverage comparison

Use this separate diagnostic to prioritize crowded scenes for review, especially seated groups. It leaves the original detector, manifest and thresholds intact. The [Video 09 comparison](outputs/reports/people-review.txt) covers a single video.

Obtain the full-precision `human_segmentation_pphumanseg_2023mar.onnx` model from [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/human_segmentation_pphumanseg) under its Apache 2.0 license. Save it locally under `data/models/`. The script verifies the published file checksum before loading. No model weights or images are sent to a service.

From the repository root, replace the ZIP path with your private result and use its two-digit video ID.

```sh
python scripts/coverage_review.py 01 --model data/models/human_segmentation_pphumanseg_2023mar.onnx --archive /path/to/FindMyNTU-01-gate1.zip
```

The output is `data/review/01_coverage_previews.csv`, sorted by estimated person coverage. Omit `--archive` when running the script from a filter workspace containing the original samples and decisions. Original results use `01_coverage.csv`. Ignore small differences between previews and originals. Review the images before acting on a flag.
