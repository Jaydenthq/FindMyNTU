# FindMyNTU

**Use a photo or a few words to find a place on NTU’s campus in Singapore.** A student might call The Hive the “dim sum building” or remember only a reading corner next to a printer. We’re building a collection of reference views with evidence for each location at Nanyang Technological University.

[**Pilot OKRs**](OKRs.md) · [**Pilot milestone**](https://github.com/Jaydenthq/FindMyNTU/milestone/1) · [**Review a scene**](https://github.com/Jaydenthq/FindMyNTU/issues/new?template=scene-review.yml) · [**Run locally**](RUNBOOK.md)

## Process the three pilot videos

If you have the original downloads on **Windows 10 or 11 x64**, [download the project ZIP](https://github.com/Jaydenthq/FindMyNTU/archive/refs/heads/main.zip), choose **Extract All** and open **Start-Here.cmd**. Hold **Ctrl** to select **01** (campus walk), **11** (Gaia) and **17** (The Hive and the Spines). The [Windows guide](RUNBOOK.md#windows-pilot) covers first use, resuming and where to find the three private review ZIPs.

If your originals are in Drive, [open the pilot in Colab](https://colab.research.google.com/github/Jaydenthq/FindMyNTU/blob/main/notebooks/FindMyNTU-pilot.ipynb) and choose **Runtime → Run all** with the account that can access the source folder. Both options stop after filtering. Keep all media and review ZIPs private.

## What we are testing

| Pilot objective | Target |
| --- | --- |
| [Reproduce the dataset](https://github.com/Jaydenthq/FindMyNTU/issues/1) | Four videos processed with consistent splits and no missing files |
| [Check label quality](https://github.com/Jaydenthq/FindMyNTU/issues/2) | At least 45 correct building labels per 50 reviewed, with at most 2 errors per 50 high-confidence labels |
| [Cover the campus](https://github.com/Jaydenthq/FindMyNTU/issues/3) | 20–30 verified spots across The Hive, Gaia and North Spine |

Open an objective above to track its checklist or read the [nine key results](OKRs.md) together.

## Pilot status

This repository contains the offline dataset pipeline. Photo matching, descriptive search and the user interface are future work.

| Stage | Current result |
| --- | --- |
| Inputs | 1 of 4 pilot videos processed. 01, 11 and 17 are pending. |
| Filtering | [146 of 632 views kept](outputs/reports/gate1.txt) in Video 09. They span 83 timestamps. |
| Labelling | [8 scenes](outputs/segments.csv) with 76 provisional exterior views and 70 unknown views. |
| Accuracy | [Gate 2 review](outputs/reports/gate2.txt) is open. No accuracy scores are available yet. |

A [clean replay](RUNBOOK.md#video-09-reproduction-check) matched every filtering decision and both exported CSVs using the same private review notes.

**Why review matters** · A 360° camera can face four directions at once. Only 24 of the 76 views linked to The Hive face its towers, and 13 of those contain editorial graphics. Even the remaining 11 come from the same daytime viewpoint. Counting them as independent visits would exaggerate coverage.

## Review Video 09

Know the campus? Pick one of the six scenes below, open the original 360° tour at that timestamp and pan around. [Suggest a correction](https://github.com/Jaydenthq/FindMyNTU/issues/new?template=scene-review.yml) with the scene number and evidence, or explain why the location should stay unknown. A reviewer will check it before changing the manifest.

| Scene | Jump to the source | What would help |
| --- | --- | --- |
| 02 | [00:53 · Open atrium](https://www.youtube.com/watch?v=SoIePFkVd5A&t=53s) | Can you identify the atrium near the café and souvenir shop? |
| 03 | [01:15 · Group classroom](https://www.youtube.com/watch?v=SoIePFkVd5A&t=75s) | Is there a room code or other identifying detail? |
| 04 | [01:37 · Planted terrace](https://www.youtube.com/watch?v=SoIePFkVd5A&t=97s) | Which building contains the relief wall beside the planters? |
| 05 | [01:56 · Window lounge](https://www.youtube.com/watch?v=SoIePFkVd5A&t=116s) | Which library has the green carpet and beanbags? |
| 06 | [02:08 · Reading tables](https://www.youtube.com/watch?v=SoIePFkVd5A&t=128s) | Can you tie these curved shelves to a specific library? |
| 07 | [02:14 · Course reserves](https://www.youtube.com/watch?v=SoIePFkVd5A&t=134s) | Which library houses these two collections? |

**Example contribution** · “Scene 07 at 02:14. The sign says Course Reserves. It identifies the collection, but I can’t confirm which library this is.” A clear reason to leave a location unknown is useful too.

The [opening](https://www.youtube.com/watch?v=SoIePFkVd5A&t=6s) and [closing](https://www.youtube.com/watch?v=SoIePFkVd5A&t=146s) titles identify The Hive across the road. The labels remain provisional. Signs pointing elsewhere, edited callouts and a library section name alone cannot establish a room or floor.

**This repository is public.** Share timestamps and evidence in text. Keep media, private links, access keys, transcripts, personal information and the evaluation answer key out of issues, commits and pull requests. Publication rights for images are separate from dataset review.

## How the pipeline works

1. Sample local video and convert 360° recordings to ordinary camera views.
2. Filter for blur, crowding, non-place content and near-duplicates.
3. Review signs, timed captions and shot boundaries. Limit label propagation to 60 seconds within a continuous shot.
4. Export a [frame manifest](outputs/metadata_manifest.csv) and [segment evidence](outputs/segments.csv). Audit privately before expanding the dataset.

The public CSV files document a pilot snapshot. Image paths refer to private local files. Run `python scripts/pilot_status.py` to check the snapshot without downloading media or installing dependencies. For processing your own authorized local video, see the [runbook](RUNBOOK.md).
