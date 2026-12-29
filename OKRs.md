# FindMyNTU pilot OKRs

**Cycle** · Four-video dry run through Gate 3<br>
**Scope** · The Hive, Gaia and North Spine at Nanyang Technological University, Singapore<br>
**Check-in** · After each video and once a week while work is active

[Project overview](README.md) · [Tracking issues](https://github.com/Jaydenthq/FindMyNTU/milestone/1) · [Review a scene](https://github.com/Jaydenthq/FindMyNTU/issues/new?template=scene-review.yml)

The pilot tests whether we can assemble reliable reference images before building photo and text search. Use one GitHub issue per objective. Claim work in a comment, then post the measured result, sample size, evidence link and next blocker. The maintainer checks off results after review. Keep missing measurements pending.

| Objective | Progress at Gate 2 | Tracking issue |
| --- | --- | --- |
| [O1 · Pilot](#o1-complete-a-reproducible-four-video-pilot) | 1/4 videos through filtering | [#1 · Pilot videos](https://github.com/Jaydenthq/FindMyNTU/issues/1) |
| [O2 · Accuracy](#o2-make-the-labels-trustworthy) | 0/4 accuracy checks scored | [#2 · Review labels](https://github.com/Jaydenthq/FindMyNTU/issues/2) |
| [O3 · Coverage](#o3-cover-distinct-places-across-campus) | 0 verified zones | [#3 · Coverage gaps](https://github.com/Jaydenthq/FindMyNTU/issues/3) |

## O1 Complete a reproducible four-video pilot

**Lead** · Pipeline maintainer<br>
**Baseline** · Video 09 reached segment review and [reproduced the original exports](RUNBOOK.md#video-09-reproduction-check). Videos 01, 11 and 17 still need processing.

- [ ] **KR 1.1** Produce filtering counts, segment evidence and private review strips for all four videos. Record a reviewer decision for each video.
- [ ] **KR 1.2** Keep 10–70% of sampled views in each video. Investigate every outlier before continuing. Video 09 retained 146 of 632 views (23.1%).
- [ ] **KR 1.3** Rebuild all four datasets with zero missing or duplicate frame paths, zero unregistered place IDs and zero videos split across partitions.

**Next step** · Process 01, 11 and 17 in an environment with access to the original files. Compare [filter counts](outputs/reports/gate1.txt) with local review samples. Share only the aggregate results.

## O2 Make the labels trustworthy

**Lead** · Review coordinator<br>
**Baseline** · Six of eight scenes in 09 remain unlocated. No frames have human verification. All four accuracy checks are pending.

- [ ] **KR 2.1** Find at most 10 usable views among 50 random rejects and at most 5 unusable views among 50 random keeps.
- [ ] **KR 2.2** Verify at least 45 correct buildings in a random sample of 50 labelled views against the private reference set.
- [ ] **KR 2.3** Find at most 2 wrong labels in 50 randomly sampled high-confidence views. A smaller pool stays pending.

**Next step** · Review [scenes 02–07](README.md#review-video-09). Record the visible evidence for each proposed building. Keep uncertain labels unknown. If the unknown share falls below 5%, investigate possible overlabelling. Keep the answer key private.

## O3 Cover distinct places across campus

**Lead** · Dataset curator<br>
**Baseline** · One video supplies all 76 provisional building labels. No zones have been verified. All three target buildings still need independent coverage.

- [ ] **KR 3.1** Confirm 20–30 distinct spots across The Hive, Gaia and North Spine. Count a verified building and zone combination once, regardless of timestamps or viewing angles.
- [ ] **KR 3.2** Document at least two independent video visits per target building. Flag every single-visit place and record capture gaps.
- [ ] **KR 3.3** For every confirmed spot, identify at least one private reference candidate that shows the spot clearly without a dominant person or added title. Record its source and timestamp. Track display permission separately.

**Next step** · Compare the [segment evidence](outputs/segments.csv) across independent sources. The two-visit and candidate-coverage targets are proposed pilot goals. If the four videos cannot meet them, record the shortfall for the next approved batch.

## Review decisions

The [thresholds](config.yaml) apply to the whole pilot. Investigate any place above 30% of labelled views, a return trip between buildings within 10 seconds, or a segment longer than three minutes supported by a single anchor. With three buildings, at least one must exceed 30% if they account for all labels. Report that constraint and the actual distribution. Keep the threshold unchanged.

**Gate 3** requires a review of the full pilot and explicit approval before processing additional videos. A passing software test does not establish location accuracy.

**Check-in example** · KR 1.2 · Video 09 · 146/632 kept (23.1%) · [evidence](outputs/reports/gate1.txt) · next, review the other three videos.
