# Refine ablation: does the whisper refine pass still earn its cost?

Model: Claude Sonnet 5.5 executes the decision 3 spec (2026-11-28, Opus 5.5);
the sections before it were Opus 5.5 (study) and Sonnet 5.5 (listen build).

Status: **refine stays on in both routes; nothing in the pipeline changed.**
Cue decided 2026-11-14 after the blind listen; joint refine-off closed no-go
2026-11-16 (Ken), untested. A coarser `precision` is **open**: spec ruled
2026-11-28, steps 1-2 done (Results (precision)). Branch `refine_ablation`, rebased
2026-11-28 onto `dev` at `b31ac877` (was off `1016e20`; origin still holds the
pre-rebase `72abbac`).

## Question

Ken, 2026-11-11: look at every whisper pass in every route (cue, joint, UI or
regen scripts) for passes that are extraneous or add little to alignment
accuracy, especially refine, the longest.

The last refine study (`plans/reduce-refine-time.md` on tag `archive/jointrefine`,
2026-06-22) cut `steps` from `"se"` to `"s"` and held off dropping refine: OFF
lost 1.6 points of lines within 0.5 s on align-heavy joint songs. It predates
edge snap (`onset_snap.py`) and the cue route (`cue_align.py`), and it scored
joint songs only.

## Whisper passes per route

Every route (UI processing, `scripts/regen_alignment_bundles.py`,
`scripts/backfill_artifacts.py`) goes through `LyricAlignStage`, so each pass
below has one call site in `pikaraoke/pipeline/stages/lyric_align.py`.

| route | passes |
| --- | --- |
| cue (SRT, 114/134 bundles) | whole-song transcribe, no refine (de-reverb gate; heard words for the bundle) -> [de-reverb retry: transcribe on dry stem] -> align+refine per section (median 7) -> [re-section, 7/114 songs: a second full section pass] -> align+refine per rescued line (median 7, 873 corpus-wide) |
| joint (txt / Genius / custom, 20/134) | whole-song transcribe, no refine -> [de-reverb retry] -> whole-song align+refine -> align+refine per suspect span (windowed re-align; 0-5 spans/song) |
| transcribe (no lyrics, 3 songs) | transcribe + refine |

Structural notes (no measurement needed):

- The cue route's whole-song transcribe is not consumed by the cue aligner, but
  it is the de-reverb gate's input and the song's only heard-words record (movie
  subtitle checks, LRC timing report; Ken 2026-10-29 wants heard words kept for
  every song -- open-issues "Heard words only live in the alignment bundle").
- On a re-sectioned cue song the first section pass is used only by
  `fit_offset`; its refine work is discarded.
- A rescued cue line's section-pass refine is discarded when the one-line
  re-align replaces it.
- `RefineKwargs`: `steps="s"`, `word_level=True`; stable-ts defaults otherwise
  (`precision=0.1`). stable-ts says lower precision costs more time; a coarser
  `precision` is untested.

## Method

`scripts/probe_refine_ablation.py` drives the stage's own `_run_cue_align` /
`_run_joint` with an in-process worker stand-in (stable-ts 2.19.1,
large-v3-turbo, RTX 2060 6 GB, app stopped). Each align result is cached by
(slice audio md5, text): the ON arm runs align then refine, and the OFF arm
reuses the pre-refine words, so the arms differ only by refine. Any slice the
OFF arm needs that ON never ran is aligned fresh. Transcribe words come from
each song's bundle. Post-steps mirror `run()`: evidence veto (joint) then
`snap_line_edges`. LRCLIB fill was skipped. Nothing was written to the library.

Sample: 9 cue + 5 joint songs, picked to include the June study's align-heavy
songs (In Summer, Be Our Guest, Hakuna Matata, A Whole New World) and a spread
of genres. None had a de-reverb stem.

Fidelity: ON-arm final line starts vs the song's bundle `output_line_timings`
(`bundle dmax`). 10 songs at 0.00-0.14 s. Four differ: A Whole New World 2.32,
Golden 0.98, Be Our Guest 0.46, I Want It That Way 0.45. These bundles predate
code changes since their last regen, or the runs are nondeterministic; not
chased.

Raw per-song results: `scripts/refine_ablation_results/*.json` (each holds the
song stem, both arms' pre-snap and final line/word timings, per-arm align and
refine seconds, and the bundle timings; no lyric text). Tables below:
`python scripts/probe_refine_ablation_report.py`.

## Results (2026-11-11)

### 1. Cost and movement (final timings, after edge snap)

`line d` = |ON - OFF| line start; `word d` = |ON - OFF| start of interior
words (word 0 excluded, it is the snapped line start), on lines where both arms
timed the same word count. Refine % = refine / (align + refine) seconds.

```
cue_a Adele - Someone Like You                 lines= 56 bundle dmax= 0.00 | refine 133.6s align  27.1s (83%) | line d med 0.000 p90 0.367 >0.15: 11 >0.5: 5 >1: 3 | word d p90 0.480 >0.25:26%
cue_a Aladdin (2019) - A Whole New World       lines= 54 bundle dmax= 2.32 | refine 137.6s align  27.4s (83%) | line d med 0.012 p90 0.830 >0.15: 14 >0.5: 8 >1: 4 | word d p90 0.483 >0.25:30%
cue_a Backstreet Boys - I Want It That Way     lines= 59 bundle dmax= 0.45 | refine 106.4s align  22.6s (82%) | line d med 0.000 p90 0.538 >0.15: 16 >0.5: 6 >1: 1 | word d p90 0.465 >0.25:19%
cue_a Beauty and the Beast (1991) - Be Our Gue lines= 92 bundle dmax= 0.46 | refine 122.7s align  28.8s (81%) | line d med 0.000 p90 0.145 >0.15:  9 >0.5: 1 >1: 0 | word d p90 0.115 >0.25:6%
cue_a Justin Timberlake - Selfish              lines= 79 bundle dmax= 0.00 | refine  91.8s align  19.6s (82%) | line d med 0.000 p90 0.495 >0.15: 18 >0.5: 7 >1: 1 | word d p90 0.165 >0.25:9%
cue_a Ne-Yo - Miss Independent                 lines= 75 bundle dmax= 0.00 | refine  97.5s align  34.1s (74%) | line d med 0.000 p90 0.290 >0.15:  9 >0.5: 4 >1: 2 | word d p90 0.155 >0.25:8%
cue_a Rent (2005) - Seasons of Love            lines= 33 bundle dmax= 0.14 | refine  77.8s align  14.7s (84%) | line d med 0.000 p90 0.700 >0.15:  6 >0.5: 4 >1: 3 | word d p90 0.420 >0.25:24%
cue_a The Last Five Years (2014) - The Next Te lines= 58 bundle dmax= 0.05 | refine 110.4s align  23.4s (83%) | line d med 0.000 p90 0.458 >0.15:  7 >0.5: 5 >1: 4 | word d p90 0.435 >0.25:28%
cue_a The Lion King (1994) - Hakuna Matata     lines= 96 bundle dmax= 0.02 | refine 157.1s align  37.1s (81%) | line d med 0.000 p90 0.260 >0.15: 13 >0.5: 5 >1: 1 | word d p90 0.195 >0.25:9%
joint Backstreet Boys - Chances                lines= 43 bundle dmax= 0.05 | refine  42.2s align  10.6s (80%) | line d med 0.000 p90 0.000 >0.15:  2 >0.5: 1 >1: 0 | word d p90 0.100 >0.25:6%
joint Eminem - Lose Yourself                   lines= 87 bundle dmax= 0.00 | refine  58.8s align  17.0s (78%) | line d med 0.000 p90 0.000 >0.15:  1 >0.5: 0 >1: 0 | word d p90 0.000 >0.25:2%
joint Frozen (2013) - In Summer (Sing-Along)   lines= 31 bundle dmax= 0.00 | refine  36.3s align  11.5s (76%) | line d med 0.000 p90 0.020 >0.15:  2 >0.5: 0 >1: 0 | word d p90 0.160 >0.25:8%
joint KPop Demon Hunters (2025) - Golden       lines= 51 bundle dmax= 0.98 | refine  47.1s align  13.4s (78%) | line d med 0.000 p90 0.332 >0.15:  6 >0.5: 2 >1: 0 | word d p90 0.120 >0.25:5%
joint Wicked (2003) - Popular                  lines= 55 bundle dmax= 0.00 | refine  56.0s align  12.2s (82%) | line d med 0.000 p90 0.192 >0.15:  6 >0.5: 4 >1: 2 | word d p90 0.175 >0.25:8%
```

The whole-song transcribe pass was not timed (it was replayed from bundles).

### 2. Transcriber witness -- not an independent reference

For words the arms place > 0.25 s apart: distance of each arm's start to the
nearest same-text word in the bundle's `transcribe_words` (within 1.5 s).

```
POOLED cue_align: n 414 refine closer  51 off closer 356 tie 7 med err on 0.39 off 0.03
POOLED joint:     n  89 refine closer  20 off closer  68 tie 1 med err on 0.34 off 0.02
```

The OFF arm sits 0.01-0.05 s (per-song medians) from the transcriber, i.e.
align and transcribe share whisper's word-timing behaviour, and refine is the
step that departs from it. This comparison cannot tell which is right. Per-song
rows: report section 2.

### 3. Shift direction; cue line starts vs uploader cues

Signed refine shift (ON - OFF) of words moved > 0.25 s; and, cue route only,
for lines whose start moved > 0.3 s, distance of each arm to the uploader cue
start plus the fitted display lead (`joint_stats.offset_s`; 0 when the song
re-sectioned, since its spans are pre-shifted).

```
cue_a Adele - Someone Like You                 words moved>0.25:   80, refine later  99%, med shift +0.41s | lines moved>0.3s:  8 closer-to-cue on/off/tie 6/0/2 med err on 0.15 off 1.23
cue_a Aladdin (2019) - A Whole New World       words moved>0.25:   66, refine later  85%, med shift +0.40s | lines moved>0.3s: 13 closer-to-cue on/off/tie 7/5/1 med err on 0.23 off 0.28
cue_a Backstreet Boys - I Want It That Way     words moved>0.25:   53, refine later  96%, med shift +0.47s | lines moved>0.3s: 12 closer-to-cue on/off/tie 3/8/1 med err on 0.50 off 0.19
cue_a Beauty and the Beast (1991) - Be Our Gue words moved>0.25:   32, refine later  97%, med shift +0.37s | lines moved>0.3s:  7 closer-to-cue on/off/tie 3/4/0 med err on 0.41 off 0.22
cue_a Justin Timberlake - Selfish              words moved>0.25:   49, refine later 100%, med shift +0.39s | lines moved>0.3s: 15 closer-to-cue on/off/tie 10/5/0 med err on 0.30 off 0.22
cue_a Ne-Yo - Miss Independent                 words moved>0.25:   34, refine later  88%, med shift +0.44s | lines moved>0.3s:  7 closer-to-cue on/off/tie 1/6/0 med err on 0.69 off 0.29
cue_a Rent (2005) - Seasons of Love            words moved>0.25:   48, refine later 100%, med shift +0.42s | lines moved>0.3s:  6 closer-to-cue on/off/tie 6/0/0 med err on 0.33 off 0.87
cue_a The Last Five Years (2014) - The Next Te words moved>0.25:   77, refine later  97%, med shift +0.41s | lines moved>0.3s:  6 closer-to-cue on/off/tie 4/2/0 med err on 0.47 off 0.68
cue_a The Lion King (1994) - Hakuna Matata     words moved>0.25:   37, refine later  78%, med shift +0.47s | lines moved>0.3s:  8 closer-to-cue on/off/tie 5/3/0 med err on 0.61 off 0.42
joint Backstreet Boys - Chances                words moved>0.25:   22, refine later  86%, med shift +0.38s
joint Eminem - Lose Yourself                   words moved>0.25:   13, refine later 100%, med shift +0.36s
joint Frozen (2013) - In Summer (Sing-Along)   words moved>0.25:   15, refine later  93%, med shift +0.36s
joint KPop Demon Hunters (2025) - Golden       words moved>0.25:   18, refine later  94%, med shift +0.35s
joint Wicked (2003) - Popular                  words moved>0.25:   27, refine later  96%, med shift +0.39s
POOLED words moved 571 later 94% med +0.40s
POOLED cue lines 82 on/off/tie [45, 33, 4] med err on 0.35 off 0.34
```

`onset_snap.py` documents whisper word onsets as smearing early, which is
the direction refine corrects. A consistent +0.4 s is also what an overshoot
would look like. No word-level ground truth exists in the corpus (as in June:
every reference is start-only).

## Decisions (Ken)

1. **Joint route: refine off?** Saves the per-song figure in table 1 (36-59 s
   here, plus the windowed re-align spans). Output moves little. **Closed
   2026-11-16 (Ken): no-go, exploration ended; not listened to.**
2. **Cue route: refine off?** Saves 78-157 s/song here, and moves word timing
   substantially, mostly later by ~0.4 s. **Decided 2026-11-14 (Ken): keep refine
   on**, after the blind listen below (on tighter on 3 of 4 songs, 1 tie).
3. **Untested middle:** a coarser `RefineKwargs.precision` (stable-ts default
   0.1 s) to cut refine time without dropping it. Closed no-go 2026-11-16
   (Ken), then **reopened the same day** once the option was explained (it is
   the step of refine's search, so a coarser value tries fewer positions per
   word). Untested: no timing or word-start figure exists for it.

Small, certain waste (re-sectioned songs' first-pass refine; rescued lines'
section refine) is recorded above but would need the worker to split align from
refine; not proposed.

## A/B listen session (built 2026-11-14, Claude Sonnet 5.5)

Choices (Ken, 2026-11-14): **blind**, the arms shuffled per song; **four cue
songs**, the three planned plus Ne-Yo - Miss Independent (the cue song whose
uploader-cue row in table 3 leans hardest to refine-off: 1 of 7 moved lines
closer with refine on); **full songs with a jump list** of the most divergent
lines, not clips. Cue route only, so this does not touch open decisions 1 and 3.

Build:

- `scripts/probe_refine_ablation.py` gained `--ass-dir DIR`, which writes each
  arm's `<stem>.on.ass` / `.off.ass` from the final (post edge snap) line
  objects through `LyricAlignStage._generate_ass`. The cue route has no LRCLIB
  fill, so these are the lines `run()` would write.
- The four songs were rerun in a worktree of this branch (same code as
  2026-11-11), RTX 2060, app stopped, into a scratch results dir.
- **Reproduction check:** against `scripts/refine_ablation_results`, the max
  difference over line starts and over word starts is 0.000 s on both arms of
  all four songs. The rendered tracks are exactly the arms in the tables above.
- `scripts/refine_ab_listen.py build` copies the arms to `track1.ass` /
  `track2.ass` per song in a `SystemRandom` order and writes the track-to-arm
  key to `key.json`, unread until the verdicts are in. `play` opens a song in a
  libmpv window with both tracks (`j` switches track, `n` / `b` jump).

ON-arm cost of the rerun (seconds), against the 2026-11-11 figures in table 1:

```
01 Adele - Someone Like You                 56 lines  align 28.8 refine 133.3   (11-11: 27.1 / 133.6)
02 Backstreet Boys - I Want It That Way     59 lines  align 22.6 refine 107.1   (11-11: 22.6 / 106.4)
03 Ne-Yo - Miss Independent                 75 lines  align 34.2 refine  98.1   (11-11: 34.1 /  97.5)
04 Rent (2005) - Seasons of Love            33 lines  align 14.7 refine  78.2   (11-11: 14.7 /  77.8)
```

Jump list: per line, divergence is the largest start-time gap between the arms
over the line start and its interior words (the word term only where both arms
timed the same word count). Lines with divergence >= 0.25 s, top 15 by
divergence, listed in song order, each target 2 s before the line. All four
songs hit the cap of 15. Times are m:ss, truncated:

```
01  0:18 0:22 0:25 0:39 1:09 1:28 1:49 1:55 2:01 2:08 3:12 3:22 3:26 3:50 4:17
02  0:28 0:47 0:52 0:53 1:07 1:26 1:45 2:30 2:44 2:54 3:04 3:07 3:09 3:23 3:27
03  0:40 1:41 1:57 2:35 2:39 2:50 3:04 3:06 3:28 3:31 3:51 3:55 3:59 4:06 4:08
04  0:51 0:55 1:12 1:17 1:23 1:34 1:39 1:46 1:51 2:11 2:39 2:43 2:46 3:01 3:15
```

Where it lives: `~/refine_ab/session/NN/track{1,2}.ass`, `manifest.json` (video path
and jump targets), `key.json`; the unshuffled arms are in `~/refine_ab/ass/`.
These carry lyric text, so they stay out of the repo and the library. Videos
are the library `.mp4` files. Ken plans to play them by hand in VLC (add
`track1.ass` and `track2.ass` as subtitle files, switch with Sub Track); VLC
rendering of the karaoke sweep is untested, and `refine_ab_listen.py play` is
the tested player (headless: tracks load, jump keys seek, clean exit).

## Listen verdicts (Ken, 2026-11-14)

Key opened after the verdicts were given. Track-to-arm per song, Ken's words
verbatim, and the arm they resolve to:

```
01 Adele - Someone Like You              track1 = on,  track2 = off
   "1 is noticeably tighter, 2 feels like the lines are filled in with a nominal
   pace rather than timed"                                          -> ON tighter
02 Backstreet Boys - I Want It That Way  track1 = off, track2 = on
   "2 is tighter, though not as noticeable as someone like you"     -> ON tighter
03 Ne-Yo - Miss Independent              track1 = off, track2 = on
   "they're about the same"                                         -> no difference
04 Rent (2005) - Seasons of Love         track1 = off, track2 = on
   "2 is tighter"                                                   -> ON tighter
```

Three of four songs prefer refine on, one is a tie; no song prefers refine off.
No per-jump-point notes were taken. The Ne-Yo tie is the song whose table 3 row
leaned hardest to refine-off.

## Decision 3 spec: coarser refine precision (2026-11-28)

Ruled by Ken 2026-11-28: precisions 0.2 and 0.4, the decision rule below, the
probe on current `dev` code, and a sample trimmed to about an hour of GPU.
Executor: Claude Sonnet 5.5. **Stop at step 6** (Ken's listen) or earlier if
the rule closes it.

### Why these settings

stable-ts refine bisects each word's start between its neighbours and stops
once the half-window is below `precision` (`non_whisper/refinement.py`, the
`sample_precision` check). Each doubling of `precision` removes about one
inference pass per word out of five or six, plus a fixed first pass, so the
expected refine cut is about 15% at 0.2 and about 30% at 0.4. 0.25 was dropped:
it is one-third of a doubling from 0.2 and would mostly run the same passes.

### Why the sample changed (library synced 2026-11-28)

The library was regenerated on the Windows box 11-18..11-26 (249 bundles).
Routes now: cue 224 (uploader `srt` 138, `lrclib_auto_srt` 38, `lrclib_srt`
33, `movie_srt` 15), joint 25 (`genius` 22, 15 of them Chinese/Cantonese;
`custom` 3). Four of the 11-11 joint songs moved to the cue route on LRCLIB
sheets. Since 1016e20 the cue route gained the heard-line rescue, backing
vocal lines and the loud-start snap, all of which change how many refine
calls a song makes, hence the rebase and the probe port.

Sample, 14 songs, grouped by `lyrics.origin`:

| group | songs |
| --- | --- |
| uploader `srt` (4) | Adele - Someone Like You; Backstreet Boys - I Want It That Way; Rent (2005) - Seasons of Love; Aladdin (2019) - A Whole New World (re-sectioned on 11-11) |
| `lrclib_srt` (3) | Ne-Yo - Miss Independent; KPop Demon Hunters (2025) - Golden; Frozen (2013) - In Summer (Sing-Along) |
| `lrclib_auto_srt` (3) | Bruno Mars - When I Was Your Man; YOLO (feat. Adam Levine & Kendrick Lamar); Idina Menzel, AURORA - Into the Unknown |
| `movie_srt` (1) | Beauty and the Beast (1991) - Be Our Guest |
| joint (3) | Wicked (2003) - Popular (`custom`); Where You Are (Moana, `genius`); Jay Chou 周杰倫 - 晴天 (`genius`, Chinese: char-level words, many tight gaps) |

Exact stems (pass these to the probe):

```
Adele - Someone Like You---hLQl3WQQoQ0
Backstreet Boys - I Want It That Way---4fndeDfaWCg
Rent (2005) - Seasons of Love
Aladdin (2019) - A Whole New World---eitDnP0_83k
Ne-Yo - Miss Independent---k6M5C-oKw9k
KPop Demon Hunters (2025) - Golden---yebNIHKAC4A
Frozen (2013) - In Summer (Sing-Along)---9tcaM06eGrY
Bruno Mars - When I Was Your Man (Official Music Video)---ekzHIouo8Q4
YOLO (feat. Adam Levine & Kendrick Lamar)---z5Otla5157c
Idina Menzel, AURORA - Into the Unknown (From 'Frozen 2'_Sing-Along)---mzhv_dg_UBA
Beauty and the Beast (1991) - Be Our Guest---MiraOCjABn8
Wicked (2003) - Popular---22QYya-LGDY
Where You Are (From 'Moana'_Sing-Along)---RTWhvp_OD6s
Jay Chou 周杰倫 - 晴天 (Sunny Day)---DYptgVvkVLQ
```

None has an adopted de-reverb stem or LRCLIB fill. The two Genius bundles'
`source_path` is a Windows tmp path that does not exist here; the joint arm
reads `lyrics.lines` / `align_lines` from the bundle as before.

### Steps

1. **Port the probe to `dev`** (`scripts/probe_refine_ablation.py`, one
   commit). Changes:
   - Arms: `off` plus one per `--precisions` value (default `0.1,0.2,0.4`),
     named `p0.1` etc. Run order per song: `p0.1` (control) first, then the
     coarser arms, `off` last. Each arm runs the whole route; the cache holds
     one raw align result per (slice md5, text), and a slice only one arm needs
     is aligned fresh, as now.
   - Mirror `whisper_worker._do_align_refine` exactly: deepcopy the raw align
     result, `model.refine(..., **_splat(refine), precision=X)`, then
     `_apply_post_process` once, then `_extract_words` with
     `cfg.whisper.align_post_process.min_word_probability`. `off` is the raw
     result post-processed the same way. The 11-11 probe post-processed before
     refine and extracted at probability 0; both are fixed by this, so 11-11
     numbers are not a baseline for this run.
   - Wire the routes to the current signatures, copied from
     `LyricAlignStage.run` rather than from this spec: the gate stub returns a
     `_Gate(stem, bundle transcribe_words, None)`; cue calls
     `_run_cue_align(ctx, gate, lines, align_lines, spans,
     stage._sheet_parens(sheet, origin))` and takes its 6-tuple; joint as now
     plus the veto; the snap call takes the same `heard_words` /
     `heard_timed_sources` arguments `run()` passes.
   - Record per arm what it records now (wall, align_s, refine_s, calls,
     pre-snap and final timings), plus the number of refine calls and the
     song's `lyrics.origin` as `group`. Timings only, no lyric text.
   - Keep `--ass-dir` (one `<stem>.<arm>.ass` per arm).
   - Smoke-import and run pre-commit on the file. No pipeline code changes.
2. **Smoke run** on In Summer alone (shortest, 21 lines), app stopped, into
   `scripts/refine_ablation_results/precision/`. Check: all four arms ran, the
   coarse arms' refine_s is lower than `p0.1`'s, and `p0.1` final line starts vs
   the bundle's `output_line_timings` (fidelity). The bundles came from the
   Windows box, so a small mismatch is expected; **if `p0.1` is off the bundle
   by > 0.5 s on more than a couple of lines, stop and report**: the probe is
   not mirroring `run()`.
3. **Full run**, the other 13 songs, same dir, with `--ass-dir ~/refine_ab/precision_ass`
   (lyric text: outside the repo and library). About an hour; run it in the
   background and do step 4 meanwhile.
4. **Report** (`scripts/probe_refine_precision_report.py`, new, no GPU, reuse
   helpers from `probe_refine_ablation_report.py`). For each coarse arm X vs
   `p0.1`, per song, per group and pooled:
   - refine seconds and % cut; also % cut of align + refine (align is shared);
   - line start |Δ| median, p90, count > X;
   - interior word start |Δ| (word 0 excluded, same-word-count lines only)
     median, p90, share > X ("beyond step");
   - **correction kept**: over words where |`p0.1` − `off`| > 0.25 s, the median
     of (X − off) / (`p0.1` − off), and the share with that ratio in 0.75..1.25;
   - `p0.1` fidelity vs bundle (max and count > 0.15 s) per song.
   Commit the script, the results JSON and the raw tables in a new
   "Results (precision)" section here, no verdicts.
5. **Apply the rule** (ruled by Ken 2026-11-28):
   - If refine time is cut by less than 15% at both 0.2 and 0.4: **no-go**,
     record it and stop. No listen.
   - Otherwise the candidate is the coarsest X with pooled correction kept
     ≥ 0.9, pooled words beyond step ≤ 10%, and no group's correction kept
     below 0.8. If neither X passes: **no-go**, record and stop.
   - Report which X passed and why the other failed, in chat terms.
6. **Build the blind listen** for the candidate: `p0.1` vs X on Adele, Seasons of
   Love, Miss Independent (`lrclib_srt`; the on/off tie). Swap one for an
   `lrclib_auto_srt` song only if that group's numbers stand out from the
   others. Extend `scripts/refine_ab_listen.py build` with `--arms A,B`
   (default `on,off`) and `--min-divergence` (set it to X); session in
   `~/refine_ab/precision_session/`. **STOP: Ken listens** (VLC, track1/track2;
   see `feedback_listening_in_vlc`).

After Ken's verdict (not Sonnet's run): if X wins, one commit on `dev` setting
`RefineKwargs.precision` (with a test that the worker passes it), one real
regen through the app to confirm the time cut, then retire the branch as
`archive/refine_ablation` and rewrite the "Whisper's refine pass may not earn
its cost" entry in `dev` `plans/open-issues.md`. If not, record the no-go and
retire the same way. Either way the branch holds the plan, scripts and
results until it is tagged.

## Results (precision)

Claude Sonnet 5.5, 2026-11-28. Step log; the raw tables arrive at step 4.
Results JSON: `scripts/refine_ablation_results/precision/` (timings only, no
lyric text).

| step | commit | what happened |
| --- | --- | --- |
| 1 probe port | `d8684992` | `scripts/probe_refine_ablation.py` rewritten for `dev` code: arms `p0.1`, `p0.2`, `p0.4`, `off`; worker mirrored (deepcopy raw align, refine at the arm's precision, post-process once, extract at the configured probability); routes and snap called as `run()` calls them. Smoke-imported, pre-commit clean. |
| 2 smoke | this commit | In Summer (`lrclib_srt`, cue, 21 lines, 9 align calls per arm), app stopped. All four arms ran. Fidelity: `p0.1` final line starts vs the bundle's `output_line_timings`, max 0.00 s, 0 lines over 0.15 s (21 of 21 exact). |

Smoke numbers (seconds; `p0.1` pays the align cost, a later arm pays only for
slices no earlier arm aligned):

```
arm    align (fresh slices)  refine  refine cut vs p0.1  line start |d| vs p0.1 (max, n>0.15)
p0.1   14.7 (9)              55.4    --                  --
p0.2    4.4 (5)              43.0    22%                 0.14 s, 0
p0.4    0.0 (0)              34.7    37%                 0.41 s, 1
off     4.4 (5)               0.0    --                  0.41 s, 1
```

Why a coarse arm aligns some slices fresh: rescued-line slices take their
window ends from the arm's own earlier timings, so their audio differs between
arms and misses the cache; the five are the short one-line re-aligns (about 0.9
s each), billed to the arm that needs them. A repeat of the smoke run (per-call
log, scratch, not committed) reproduced the refine totals within 1.5% and shows
a floor: the shortest slices (7-12 tokens) take about 2.5 s of refine at both
0.2 and 0.4, against 3.7-4.9 s at 0.1, so the cut is smaller on short slices.
