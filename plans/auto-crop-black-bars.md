# Auto-crop black bars at playback

Model: Claude Sonnet 5.5 executes every phase; Ken rules GATE B0. (Plan 2026-12-09, rulings
2026-12-13, specified for Sonnet 2026-12-13 by Opus 5.5.)

**Status: Phase 0 done (commit 1 `effa24e7`), GATE B0 ruled 2026-12-13, Phase 1 done (commit 2 `77993640`), Phase 2 done (commit 3 `46c04d5e`), Phase 3 done (commit 4 `9a3e18bb`), Phase 4 done (commits 5 `8e412a19`, 6 `34b04c79`). Waiting for Ken's go to land on `dev`.**

Branch `auto_crop_bars` (off `dev` ee94a397; `dev` has moved one docs-only commit since, no
rebase needed), worktree `.claude/worktrees/auto_crop_bars`.

## Goal

Some library videos carry black bars baked into the picture (a widescreen picture inside a 4:3
frame, or a 4:3 picture floating inside a 16:9 frame). On the TV the picture then shows smaller
than the screen allows. Detect the bars once per song, store the result, and have mpv crop them
at playback when that makes the picture show noticeably larger. Nothing is re-encoded and no
video file changes.

## Why this shape (decided in the 2026-12-09 conversation)

- **Playback crop, not re-encode.** A re-encode costs a quality generation on already soft
  sources, rewrites files the stems and alignment bundles are keyed to, and cropping a letterbox
  strip does not fill a 16:9 TV anyway.
- **Detect once, not live.** mpv can run `cropdetect` during playback, but dark music videos fool
  it: single readings on one song (`8NJVNkzhJM4`) ranged from 234x154 to 632x84. A one-time scan
  over many spots, taking the outermost content box, gave stable numbers for the letterbox songs.
- **Store the box, decide at play time.** Whether a crop is worth it depends on the window's
  aspect, so storage holds only the detected content box and the frame size; the decision is made
  when the song starts.

## Rulings (2026-12-13 conversation)

1. **Storage: the song database**, two new columns on `songs`, not a sidecar file. A library scan
   keeps a row across a rename (it pairs gone and new files by filename, then by YouTube ID,
   `library_scanner.py` `_detect_moves`), and app renames and deletes already update or drop the
   row, so no `song_files` wiring is needed. The data is a regenerable measurement: a row lost to a
   delete-and-re-add simply gets scanned again. Adding columns through `_add_missing_columns` is
   safe for the other worktrees sharing the DB; never drop them later. The DB stays in
   `~/.pikaraoke/` (moving it into the song folder was considered and rejected: rows hold absolute
   paths, so it would not travel anyway).
2. **Default: off.** An admin preference, off until Ken turns it on after GATE B0 and Phase 3.
3. **No per-song "never crop" switch** for now.
4. **No resize re-decision.** The TV window is always fullscreen 16:9; decide once at song start.
5. **GATE B0 covers the whole library**, not only the 16 probe songs.

## Spec decisions (2026-12-13, Opus 5.5, while specifying for Sonnet)

Each changes or fills in the plan above; Ken can overrule any of them.

- **S1. The crop rides on `loadfile` as a per-file option** (`loadfile(path, video_crop=...)`;
  python-mpv 1.0.8 passes keyword options through, mpv >= 0.38). mpv drops a per-file option when
  the file ends. The plan had `play()` set the `video-crop` property every time instead, which
  misses one path: when a song ends, `end_song` loads the idle screen's `placeholder.png` with
  `loadfile` and no `play()`, so the last song's crop would have cropped the idle screen. This also
  settles the plan's "before or after `loadfile`" question: the crop is in place before the first
  frame.
- **S2. The sweep follows `PopularityFiller` (`popularity.py`), not `LoudnessSweep`.** It works
  from a database query and runs at startup, after each library sync and after each download. The
  plan started it only after a library scan, and a download adds its row without a scan, so a new
  song would have waited for the next app start to be scanned.
- **S3. The detector is written once, as the real module, in Phase 0**, with its tests, and a
  small probe script drives it over the library. The plan's throwaway prototype followed by a
  rewrite in Phase 1 is gone; Phase 1 now only applies Ken's B0 rulings.
- **S4. Square pixels assumed.** A tally of all 259 library videos on 2026-12-13: every one is 1:1,
  unset, or 2880:2881 (three 1720x720 files). The decision rule works in stored pixels.
- **S5. "Could not read" is not "could not decide".** A file ffmpeg cannot read stores nothing
  and is retried at the next sync or download. A file that was read but has no usable box (dark
  throughout, or a box under half the frame) stores `''` and is not retried until the detector
  version goes up.
- **S6. libmpv older than 0.38 plays uncropped** (no `video-crop` there; the Windows libmpv DLL
  may be older). One log line at start says so.
- **S7. The sweep runs whether the preference is on or off**, so the data is ready when Ken turns
  it on. First run over the library: about 7 minutes of one CPU thread, in the background.
- **S8. The ffmpeg and ffprobe calls live in `bar_detect.py`.** The plan named "the existing
  helper in `ffmpeg.py`"; there is none (that module holds a few one-purpose probes).
- **S9. Phase 3's check moves off the VM.** Phase 0's live mpv check already proves the pixels
  (crop, lyrics, idle screen) on this box; Phase 3 checks the app's wiring end to end with the
  ui-check skill (on this box since 2026-12-09) by the app's log and database.

## Evidence

**2026-12-09** (16 Chinese-probe songs, `cropdetect` over 5 and ~15 spots). Expected to crop on a
16:9 screen: `8NJVNkzhJM4`, `JM9rx_hN1Ko`, `ocDo3ySyHSI` (letterbox, ~100 px top and bottom of
480), `CvKvXNiXQZc` (black on all four sides of 1280x720). Expected to be left alone:
`UmTB6E5mU5w` (4:3 picture with side bars in a 16:9 frame: cropping gives 4:3, which mpv
pillarboxes again, no gain); the thin-fringe files (4-14 px: `DYptgVvkVLQ`, `OR-0wptI_u0`,
`RPWDeLqsN0g`, `cPKfUWDmNbo`, `tDw_ULjZWA8`, `U_EgeFUTbW4`, `qu_FSptjRic`, `m4nu_F_9dWU`); the
full-frame covers (`7qeShSmmsNg`, `IgvDMB5fR-8`, `RIq7Tz9nYD8`).

Known limits of the detector: it treats burned-in text as picture, so the Chinese subtitles
sitting in the bottom bar of `JM9rx_hN1Ko` and `ocDo3ySyHSI` are kept (the bottom bar of
`ocDo3ySyHSI` read 66 px against 106 px on top for exactly this reason). That is open question 1.

**2026-12-13 re-check** (Opus, with the exact Phase 0 command below, 15 one-second windows from 8%
to 92%; inclusive pixel edges as `cropdetect` prints them):

| Song | Frame | Content x | Content y | Expected |
| --- | --- | --- | --- | --- |
| `8NJVNkzhJM4` | 656x480 | 8-639 | 102-376 | crop |
| `CvKvXNiXQZc` | 1280x720 | 160-1123 | 88-640 | crop |
| `UmTB6E5mU5w` | 1280x720 | 130-1148 | 0-719 | no gain |
| `7qeShSmmsNg` | 774x720 | 0-773 | 0-719 | full frame |

About 0.1 s per window. An all-black frame prints crossed edges (`x1:639 x2:0 y1:479 y2:0`), and
ffmpeg can glue a reading onto the end of a `frame=` progress line. All 16 probe songs are in
`~/pikaraoke-songs/`; their `.ass` files are in `karaoke/`. mpv on this box: libmpv 0.42
(`libmpv.so.2`), python-mpv 1.0.8; ffmpeg 6.1.1.

## Ground rules

- **Where:** every phase runs on the production box (this Linux box: the library, libmpv 0.42, an
  X display, the ui-check skill in the main checkout's `.claude/skills/ui-check/`). Work in the
  worktree. Never stop, restart or write to Ken's running app, its `~/.pikaraoke/` or the library;
  nothing here needs them.
- **Tests:** `/home/ken/miniconda3/envs/pik/bin/python -m pytest` from the worktree root.
  Pre-commit on the files changed: `pre-commit run --config code_quality/.pre-commit-config.yaml
  --files <files>` (never `--all-files`).
- **Commits:** one per phase step as listed, tests with their code, Self-Review (CLAUDE.md) before
  each. Message endings as the session's attribution reminder gives them. Push the branch after
  each commit.
- **At each phase boundary:** a Results log row (date, model, commit, what ran, raw numbers, no
  verdicts), committed with the plan as `plan(auto_crop_bars): ...`, then a cold-resume prompt for
  Ken (CLAUDE.md Checkpoints). Carry on to the next phase unless it says STOP.
- **Stop for Ken only at GATE B0.** Do not tune a constant to make a check pass; report the
  mismatch with its numbers.
- **Production profile** (write it into any `/code-review` prompt): one admin (Ken); songs on a
  local disk on the Linux box, in one library folder that is not a drive root.

## Phases

| # | What | Executor | Read by |
| --- | --- | --- | --- |
| 0 | `bar_detect.py` + tests + `scripts/bar_probe.py`; whole-library run with contact sheets; live mpv check (GATE B0) | Sonnet | Ken rules B0 |
| 1 | B0's rulings into the detector | Sonnet | Self-Review |
| 2 | DB columns, `bar_sweep.py`, wiring | Sonnet | Self-Review |
| 3 | Playback: preference, decision at song start, crop on `loadfile`; ui-check end to end | Sonnet | `/code-review` line offered |
| 4 | Settings toggle, catalogs | Sonnet | ui-check page walk |

### Phase 0: detector, whole-library probe, live mpv check

#### 0.1 `pikaraoke/lib/bar_detect.py` (new)

Module docstring: finds black bars baked into a video's picture, once per song, so playback can
crop them; the box is stored and the crop decided at song start because the gain depends on the
window (see Why this shape).

Constants, each with a one-line comment saying why:

- `DETECTOR_VERSION = 1`: bump when detection changes; the sweep re-scans rows from older
  versions.
- `WINDOWS = 15`, `FIRST, LAST = 0.08, 0.92`, `WINDOW_S = 1`: where and how long to sample;
  away from intros and outros, which are often black.
- `CROPDETECT = "cropdetect=limit=24:round=2:skip=0:reset=0"`: `round=2` (default 16 throws away
  precision), `skip=0` (the default skips the first 2 frames of each short window), `reset=0` (each
  reading carries the window's box so far).
- `MIN_BOX = 0.5`: a content box under half the frame on either axis is "cannot decide", so a song
  dark throughout is never cropped to a sliver.
- `MIN_GAIN = 0.10`: crop only when the picture shows at least 10% larger (open question 2; B0 sets
  the final value).

Types:

```python
class Box(NamedTuple):
    """A rectangle in the video's stored pixels."""
    x: int
    y: int
    w: int
    h: int

class Detection(NamedTuple):
    """The frame size and the picture's box inside it."""
    frame_w: int
    frame_h: int
    box: Box

    def to_db(self) -> str: ...            # "656x480:632x274+8+102"
    @staticmethod
    def from_db(value: str | None) -> "Detection | None": ...  # None, '' or malformed -> None

class BarDetectError(Exception):
    """ffprobe or ffmpeg could not read the video."""
```

Functions (all subprocess calls through `subprocess.run`, so tests mock one name):

- `probe_video(path: Path) -> tuple[int, int, float]`: width, height, duration from
  `ffprobe -v error -select_streams v:0 -show_entries stream=width,height:format=duration -of json
  <path>` (timeout 30). The JSON is `{"streams": [{"width": 656, "height": 480}], "format":
  {"duration": "205.008980"}}`. Raises `BarDetectError` on `OSError`, `subprocess.SubprocessError`,
  a nonzero exit, no video stream, or a missing or non-numeric field.
- `window_starts(duration: float) -> list[float]`: `WINDOWS` starts evenly from `FIRST` to `LAST`
  of the duration, both ends included, rounded to 0.01 s. Pure.
- `cropdetect_output(path: Path, start: float) -> str`: runs `ffmpeg -hide_banner -nostdin -threads
  1 -ss <start> -t 1 -i <path> -map 0:v:0 -vf <CROPDETECT> -an -sn -f null -` (`-ss` before `-i`
  for a fast seek; `-threads 1` keeps the sweep light while a song plays), text mode with
  `errors="replace"`, timeout 60, returns stderr. Raises `BarDetectError` on `OSError`, a timeout,
  or a nonzero exit (message: the last stderr line).
- `parse_cropdetect(text: str) -> Box | None`: the union of every reading in `text`, found with
  `re.finditer(r"x1:(\d+) x2:(\d+) y1:(\d+) y2:(\d+)", text)` (finditer, not line by line: a
  reading can sit at the end of a progress line). Skip readings whose edges cross (`x2 < x1` or
  `y2 < y1`: an all-black frame). Edges are inclusive: `Box(x1, y1, x2 - x1 + 1, y2 - y1 + 1)` of
  the union. None when no reading is usable. Pure.
- `even_inside(box: Box) -> Box`: left and top edges rounded up to even, right and bottom edges
  (exclusive) rounded down to even, so the crop only ever moves inward. Pure. (Even offsets and
  sizes keep the crop on whole chroma samples of 4:2:0 video.)
- `detect(path: Path) -> Detection | None`: `probe_video`, then `cropdetect_output` at each of
  `window_starts`, `parse_cropdetect` on the joined outputs, None when there is no box or it is
  under `MIN_BOX` of the frame on either axis, else `Detection(w, h, even_inside(box))`. Any
  window's `BarDetectError` propagates (the whole song failed to read).
- `bars(d: Detection) -> tuple[int, int, int, int]`: left, top, right, bottom in pixels. Pure.
- `symmetric_bars(d: Detection, min_ratio: float = 0.5) -> Detection` (open question 1, Option B;
  only the probe calls it until B0): on each axis, when both bars are above 0 and the smaller is at
  least `min_ratio` of the larger, both take the larger; the result goes through `even_inside`.
  Pure.
- `gain(d: Detection, window_w: int, window_h: int) -> float`: how much larger the cropped picture
  shows than the uncropped one, both fitted into the window: `min(window_w / box.w, window_h /
  box.h) / min(window_w / frame_w, window_h / frame_h)`. Pure.
- `video_crop(d: Detection, window_w: int, window_h: int, min_gain: float = MIN_GAIN) -> str |
  None`: mpv's `video-crop` value `f"{w}x{h}+{x}+{y}"` when `gain >= 1 + min_gain`, else None.
  Pure.

Worked numbers for the tests (1920x1080 window): `8NJVNkzhJM4` gives `Detection(656, 480,
Box(8, 102, 632, 274))`, gain 1.35, crop `632x274+8+102`; `CvKvXNiXQZc` gives `Detection(1280,
720, Box(160, 88, 964, 552))`, gain 1.30; `UmTB6E5mU5w` gives `Detection(1280, 720, Box(130, 0,
1018, 720))`, gain 1.00, no crop. The same letterbox in a 1440x1080 (4:3) window: gain 1.04, no
crop.

#### 0.2 Tests: `tests/unit/test_bar_detect.py`, fixtures in `tests/unit/data/bar_detect/`

Fixtures, saved from real runs (keep each small):

- `letterbox.txt` (`8NJVNkzhJM4`), `pillarbox.txt` (`UmTB6E5mU5w`), `windowbox.txt`
  (`CvKvXNiXQZc`), `full_frame.txt` (`7qeShSmmsNg`): for each of the 15 windows, the window's
  last `Parsed_cropdetect` line (with `reset=0` it carries the window's whole box), so the file's
  union equals the song's detection. In `letterbox.txt`, keep one reading glued to the end of its
  `frame=` progress line, as ffmpeg wrote it.
- `all_dark.txt`: two lines from `ffmpeg -hide_banner -nostdin -f lavfi -i
  color=black:s=640x480:d=0.2 -vf <CROPDETECT> -f null -`.

Tests (pure functions directly; `detect` with `subprocess.run` monkeypatched to return the ffprobe
JSON first, then one fixture-derived stderr per window):

- each fixture parses to its box; `all_dark.txt` and empty text give None; a crossed reading
  among good ones is skipped;
- `even_inside` on odd edges moves inward only;
- `window_starts(100.0)` is 15 values from 8.0 to 92.0;
- `detect` returns the worked `Detection` for the letterbox; None for a box under half the frame;
  `BarDetectError` for an ffprobe failure, a missing duration, and one window's nonzero exit;
- `to_db` / `from_db` round trip; `from_db` of None, `''` and `"garbage"` is None;
- `gain` and `video_crop` on the worked numbers, including the 4:3 window and a thin fringe
  (`Detection(656, 480, Box(0, 0, 640, 480))`: no crop);
- `symmetric_bars` on `ocDo3ySyHSI`-like bars (top 106, bottom 66: both become 106) and on bars
  of 100 and 30 (unchanged: under `min_ratio`).

#### 0.3 `scripts/bar_probe.py` (new) and its `scripts/README.md` section

Header like `scripts/lrc_timing_report.py` (`sys.path.insert(0, ...parents[1])`, so the
worktree's `pikaraoke` is imported). Read-only on the library; writes only under `--out`.

```
python scripts/bar_probe.py [--folder ~/pikaraoke-songs] [--out ~/probes/auto_crop_bars]
                            [--ids ID ...] [--window 1920x1080] [--report report.md] [--sheets]
```

- Songs: `list_videos(folder)` (`library_regen.py`), filtered to `--ids` (YouTube IDs, by
  `extract_youtube_id` from `metadata_parser.py`) when given.
- Per song: `detect()`; on `BarDetectError`, record the message. Write `readings.json` (name,
  ID, frame, box or null, error) so the decision can be re-read without ffmpeg.
- `--report` (markdown, under `--out`): one table of every song sorted by gain, highest first:
  ID, name, frame, box, bars L/T/R/B, gain A (as detected), crop A at `MIN_GAIN`, and gain B /
  crop B (after `symmetric_bars`) where B differs. Then short lists: would crop under A; changed
  by B; near the line (gain 1.05 to 1.15, either option); cannot decide; errors. Counts at the top.
- `--sheets`: a contact sheet `sheets/<ID or stem>.jpg` for every song that crops under A or B,
  every song near the line, and `UmTB6E5mU5w`. Three rows (spots at 25%, 50%, 75%) by two or
  three columns: "TV now" (the whole frame fitted into a black 480x270 tile), "Cropped A" (the A
  box fitted the same way), and "Cropped B" only where B differs. A 28 px header with the ID and
  the gains in ASCII (Pillow's default font cannot draw the Chinese names; the report maps ID to
  name). Frames via `ffmpeg -ss <t> -i <path> -frames:v 1 -f image2pipe -vcodec png -`, drawn
  with Pillow (in `pik`).
- `scripts/README.md`: a short section in the style of the others (what it reads, what it writes,
  the command).

**Commit 1:** `feat(bar_detect): find baked-in black bars, with a probe script over the library`.

#### 0.4 The runs

From the worktree root with the `pik` python:

1. The 16 probe songs: `--ids <the 16 IDs from Evidence> --report report_probe16.md --sheets`.
   Compare against the Evidence lists. Pass: under A at 10%, exactly `8NJVNkzhJM4`,
   `JM9rx_hN1Ko`, `ocDo3ySyHSI`, `CvKvXNiXQZc` crop.
2. The whole library: `--report report.md --sheets` (about 7 minutes plus the sheets).

#### 0.5 Live mpv check (a scratchpad script, not committed)

Proves S1 in pixels: the crop applies with the app's audio graph and lyrics, and is gone on the
next file. It opens a 1280x720 window on Ken's desktop for about half a minute; do not make it
fullscreen (that could land on the TV).

- `mpv.MPV(idle=True, force_window=True, image_display_duration="inf",
  sub_ass_scale_with_window=True, sub_ass_force_margins=True,
  sub_ass_style_overrides=KARAOKE_STYLE_OVERRIDES, osd_fonts_dir=str(FONTS_DIR),
  sub_fonts_dir=str(FONTS_DIR), terminal=False, geometry="1280x720")`: the options
  `MpvController.start` uses, without the TV screen ones (`KARAOKE_STYLE_OVERRIDES` from
  `mpv_controller.py`, `FONTS_DIR` from `tv/fonts.py`).
- Song: `8NJVNkzhJM4`, its `.ass` from `karaoke/`, crop from `video_crop(detect(...), 1280, 720)`.
  Seek to the start time of the `.ass`'s fifth `Dialogue` line plus 1 s, wait 2 s, then
  `p.command("screenshot-to-file", <path>, "window")`. Log `p["video-crop"]` and
  `p["video-out-params"]` at each step.
  1. `p.loadfile(song, video_crop=crop)`, wait for `duration`, `p.lavfi_complex =
     MpvController.build_filter(1.0)`, `p.command("sub-add", ass, "select")`: `1_cropped.png`.
  2. The same without `video_crop`: `2_uncropped.png`.
  3. Straight after a cropped load, `p.loadfile(<static/images/placeholder.png>)`:
     `3_placeholder.png`, and `p["video-crop"]` read back.
  4. Only if step 1 shows no crop: set `p["video-crop"] = crop` after the load instead
     (`4_property.png`), and report it at B0; S1 then falls back to setting the property in
     `play()` and clearing it in `stop()` and `load_placeholder()`.
- Screenshots to `~/probes/auto_crop_bars/mpv/`. Pass: 1 shows the picture larger than 2 with
  the lyrics readable; 3 shows the whole placeholder; the read-back crop is empty.

#### 0.6 Hand-off: STOP for GATE B0

Results log row with the raw numbers (counts per list, the 16-song check, timings, mpv read-backs,
any errors). Tell Ken in plain words where to look: `~/probes/auto_crop_bars/report.md`, the
sheets folder, the four mpv screenshots, and the three questions below.

### GATE B0: Ken rules

1. **Symmetric bars: Option A or B.** A crops exactly what the detector found, so burned-in
   subtitles in a bar stay. B evens out the bars on an axis when one side reads short (rule in
   `symmetric_bars`), which removes those subtitles and risks cutting real picture where one edge
   is dark. The report's "changed by B" list and the sheets' third column show every song it
   touches.
2. **Threshold.** 10% to start; the "near the line" list shows where the real gains fall.
3. **Any wrong crop.** There is no per-song switch (ruling 3), so a song Ken does not want cropped
   means a detector change (into Phase 1) or accepting it.

Ken's answers go into a "GATE B0 ruling" entry here (Ken's words, then the effect on Phase 1).

### GATE B0 ruling (2026-12-13, Ken)

- Question 1: "go with crop a" -- Option A.
- Question 2: not answered; `MIN_GAIN` stays 0.10.
- Question 3: on the `CvKvXNiXQZc` stripes, "leave outliers for now" -- no detector change.
  Ken confirmed the bottom of that crop, cut right to the burned-in lyrics, is correct.
- Question 3 re-checked 2026-12-13 after Ken's monitor check (stripes on top, sides and bottom
  fine): ruled (c) leave as is. No detector change, no `DETECTOR_VERSION` bump. See the Results
  log entry "Question 3 re-check".

Effect on Phase 1: delete `symmetric_bars`, its tests, and the B columns and lists in the probe;
no change to `MIN_GAIN` or the detection.

### Phase 1: B0's rulings into the detector

- **Option A:** delete `symmetric_bars`, its tests, and the B columns and lists in the probe.
- **Option B:** `detect` applies `symmetric_bars` before returning; tests updated; the probe
  shows the one result.
- `MIN_GAIN` set to Ken's value; the worked-number tests follow it.
- A detector change Ken asked for under question 3, with a test.
- Re-run the probe on the 16 (`--ids`, no sheets); log the result. `DETECTOR_VERSION` stays 1 (no
  rows exist yet).

**Commit 2:** `feat(bar_detect): <the rulings, e.g. "even bars on an axis, 12% gain">`. If A was
chosen and nothing else changed, the commit only removes Option B.

### Phase 2: storage and sweep

#### 2.1 `pikaraoke/lib/karaoke_database.py`

- `_SCHEMA`'s `CREATE TABLE songs`, after `language`: `video_crop TEXT,  -- bar_detect's
  Detection.to_db(); NULL never scanned, '' could not decide` and `crop_detector_version INTEGER,`.
- `_add_missing_columns`: add both the same way as `language`; the docstring's column list grows.
- A section "Black bars (bar_detect)" with:
  - `set_video_crop(file_path: str, value: str, version: int) -> None` (`''` for "could not
    decide"; `updated_at` as the other setters);
  - `clear_video_crop(file_path: str) -> None` (both columns NULL);
  - `get_video_crop(file_path: str) -> str | None` (the stored value, `''` included; None for no
    row or NULL);
  - `get_songs_needing_crop_scan(version: int, formats: Iterable[str]) -> list[str]`: paths whose
    `format` is in `formats` and whose `video_crop IS NULL OR crop_detector_version IS NULL OR
    crop_detector_version < ?`.

#### 2.2 `pikaraoke/lib/bar_sweep.py` (new): `class BarSweep`

Modeled on `PopularityFiller` (S2). Docstring: detects black bars on each library video in the
background, one at a time; fills every video row with no result or a result from an older
detector, at startup, after each library sync and after each download; not a `ProcessingManager`
job and takes no hold, because it only reads the video and writes its own two columns, and a hold
would make the queue refuse a regen or rename Ken asks for mid-sweep.

- `__init__(self, db: KaraokeDatabase, events: EventSystem, detect: Callable[[Path], Detection |
  None] = bar_detect.detect)`: a `queue.Queue[str]`, a `_pending` set under a lock (queued or in
  flight, so a sync during the first sweep does not queue every song twice), counters for the log
  line. Subscribes `song_downloaded` to `_on_song_downloaded` and `sync_finished` to
  `lambda *_: self._enqueue_missing()`.
- `start()`: starts the daemon worker thread (`name="bar-sweep"`), then `_enqueue_missing()`.
- `_on_song_downloaded(path)`: `db.clear_video_crop(path)`, then `_enqueue_missing()`. Clearing
  first covers a download over an existing file (`register_download`'s insert keeps an existing
  row), whose resolution may differ.
- `_enqueue_missing()`: `db.get_songs_needing_crop_scan(DETECTOR_VERSION, formats)` with
  `formats = {ext.lstrip(".") for ext in VIDEO_EXTS}` (`library_regen.py`); queue each path not
  already pending.
- `_run()`: forever: take a path, `_scan` it, drop it from pending in `finally`; the thread's
  boundary catches `Exception` with `logging.exception` (as `PopularityFiller._run`; it is the only
  worker). When the queue is empty after a scan, one info line with the counts since the last such
  line: `Bar sweep: N scanned, M with bars, K could not decide, E unreadable`.
- `_scan(path)`: `detect(Path(path))`; on `BarDetectError` log a warning with the file name and
  store nothing (S5); else `db.set_video_crop(path, detection.to_db() if detection else "",
  DETECTOR_VERSION)`. A row renamed or deleted meanwhile is simply not matched by the update: no
  error, and a renamed row (still NULL) is picked up at the next sync or download.

#### 2.3 Wiring, `pikaraoke/karaoke.py`

- `self.bar_sweep = BarSweep(self.db, self.events)` right after `self.popularity =
  PopularityFiller(...)` (same reason: before the startup block, so it hears the warm start's
  `sync_finished`; and after `song_manager.register_download` is subscribed, so a download's row
  exists when the sweep hears `song_downloaded`).
- `self.bar_sweep.start()` right after `self.popularity.start()`.

#### 2.4 Tests

`tests/unit/test_karaoke_database.py`: both columns on a fresh DB and added to an old one (a
`songs` table created without them); set/get/clear; the needing-scan query (NULL, stale version,
current version, `''` at current version not returned, a non-video format not returned); a rename
through `update_path` and a move through `apply_scan_diff` keep the crop; a delete drops it.

`tests/unit/test_bar_sweep.py`, real `KaraokeDatabase` on `tmp_path`, real `EventSystem`, a fake
`detect` (records calls, answers by path, can raise `BarDetectError`), the `_wait_for` helper style
of `test_popularity.py`: `start` fills NULL rows with `to_db` and `''`; an unreadable file stays
NULL and the worker carries on; a current row is not scanned; a stale one is; `sync_finished`
queues a newly inserted row; `song_downloaded` on a scanned path clears and re-scans it; a second
`_enqueue_missing` while a scan is in flight does not scan it twice; a row deleted while its scan
runs leaves nothing behind and no error.

**Commit 3:** `feat(bar_sweep): detect black bars on every library video in the background`.

### Phase 3: playback

- `PreferenceManager.DEFAULTS`: `"auto_crop_bars": False` after `"hide_clock"`.
- `MpvController`:
  - `__init__`: `self._video_crop_supported = False`.
  - `start()`: `self._video_crop_supported = p.mpv_version_tuple >= (0, 38, 0)`; when False, one
    `log.info` that black bars will not be cropped on this libmpv.
  - `play(..., video_crop: str | None = None)` (keyword, last): `options = {"video_crop":
    video_crop} if video_crop and self._video_crop_supported else {}`, then
    `p.loadfile(file_path, **options)` in place of `p.loadfile(file_path)`, with a comment that
    a per-file option ends with the file, so the idle screen and the next song start uncropped.
    `log.info("Cropping black bars: %s", video_crop)` when it is passed. With no crop the call is
    exactly as before.
- `PlaybackController`:
  - `__init__(..., stored_crop: Callable[[str], str | None] = lambda _path: None)`: the song's
    stored `video_crop` value (Karaoke passes `self.db.get_video_crop`; the default keeps the
    existing tests' constructors working).
  - `_video_crop(file_path) -> str | None`: None when `auto_crop_bars` is off or
    `Detection.from_db(self._stored_crop(file_path))` is None; else `video_crop(detection,
    *self.mpv.osd_size)` (`osd_size` already falls back to 1920x1080 before mpv reports a size).
  - `play_file`: compute it next to `normalization_db` (before the lock) and pass
    `video_crop=...` to `self.mpv.play`.
- `karaoke.py`: `PlaybackController(..., stored_crop=self.db.get_video_crop)`.

Tests: `test_mpv_controller.py` (with the `ready_controller` fixture): a crop reaches `loadfile` as
`video_crop=`; no crop calls `loadfile(path)` alone; an old libmpv (`_video_crop_supported`
False) drops it. `test_playback_controller.py` (real `PreferenceManager`, as the
`normalize_audio` tests set it): off with a stored letterbox gives `video_crop=None`; on gives the
crop string; on with `''`, with None, and with the pillarbox gives None; on with `osd_size`
1440x1080 gives None for the letterbox.

**Commit 4:** `feat(playback): crop baked-in black bars when the setting is on`.

**End-to-end check (ui-check, S9).** The skill runs the app with a fake `HOME` and `vo=null`, so
it never touches Ken's app; read `.claude/skills/ui-check/SKILL.md` in the main checkout first.

1. In the session scratchpad `W`, port `P` (e.g. 5591): make `lib$P` and copy in only
   `8NJVNkzhJM4`'s and `UmTB6E5mU5w`'s `.mp4` (a non-empty folder stops `launch.sh` adding its
   own four).
2. `launch.sh $P $W <worktree path>` from the main checkout.
3. Wait for the `Bar sweep:` line in `app$P.log` (2 scanned, 1 with bars); read both rows'
   `video_crop` from the fake home's `pikaraoke.db`.
4. As admin, `GET /change_preferences?pref=auto_crop_bars&val=True`; queue the letterbox song:
   the log shows `Cropping black bars: 632x274+8+102`. Skip; queue the pillarbox song: no such
   line. Preference off; the letterbox song again: no such line.
5. Stop the instance by its port (SKILL.md). Log the lines and rows.

**Review due** after commit 4 (sweep concurrency plus the playback path across five files). Offer
Ken this line, filled in with the hashes; run it only when he asks:

```
/code-review high <commit 3>^..<commit 4> files: pikaraoke/lib/bar_sweep.py pikaraoke/lib/karaoke_database.py pikaraoke/lib/mpv_controller.py pikaraoke/lib/playback_controller.py pikaraoke/karaoke.py. Angles: (1) correctness: a crop never reaches the idle screen or the next song, stale and '' rows behave as specified; (2) simplicity: duplication with PopularityFiller, dead paths; (3) robustness: worker survival, rows renamed or deleted mid-scan, libmpv < 0.38. Production profile: one admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a drive root.
```

Carry on to Phase 4 without waiting for the review.

### Phase 4: the settings toggle

- `templates/info.html`, the Display group, after the Hide clock row:
  ```
  {# MSG: Checkbox label for cropping black bars that are part of a video's picture, so the video fills more of the TV. #}
  {% call ip_check('pref-auto-crop', 'auto_crop_bars', _('Crop black bars'), auto_crop_bars) %}
  {# MSG: Note for Crop black bars: it zooms in on videos with black bars in the picture, and applies from the next song. #}{% trans %}Zooms in on videos that have black bars in the picture, so they fill more of the TV. From the next song.{% endtrans %}
  {% endcall %}
  ```
  No mockup: one more row of a kind the group already has.
- `routes/info.py`: `auto_crop_bars=k.preferences.get_or_default("auto_crop_bars")` in the
  render call, next to the other display preferences.
- Tests: `test_info_routes.py`: the row renders, checked when the preference is on;
  `test_preference_routes.py`: `/change_preferences` stores it.

**Commit 5:** `feat(info): Crop black bars setting`.

**Catalogs:** regenerate per `pikaraoke/_TRANSLATION.md` (built with
`scripts/compile_translations.py`), its own commit, **commit 6:** `i18n: regenerate translation
catalogs for the Crop black bars setting` (2 new msgids, untranslated in every locale).

**ui-check page walk:** on a 390 px viewport, `/info` through the SPA, the Display pill: the row
shows with its note; tapping it saves (reload shows it checked); screenshot beside the other
Display rows. Log the screenshot path.

Then the last Results log row and a hand-off to Ken: Phase 4 done, the review line if not yet run,
and that the setting is his to turn on.

## Landing (Ken's go, after Phase 4)

Copy the code commits (1-7) onto `dev` one by one, in order, with their messages; no plan file.
`plans/open-issues.md` on `dev` gets one "Black bars" entry: libmpv < 0.38 plays uncropped; no
re-decision on resize (ruling 4); no per-song switch (ruling 3); what B0 decided about burned-in
subtitles in a bar. Retire the branch as `archive/auto_crop_bars` (CLAUDE.md).

## Not in scope

- Re-downloading at 1080p or re-encoding (ruled out above).
- Removing burned-in subtitles beyond what Option B gives.
- Per-song manual crop rectangles or a never-crop switch (ruling 3).
- Re-deciding on window resize (ruling 4).
- Non-square pixels (S4).

## Production profile (for any review)

One admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a
drive root.

## Results log

### 2026-12-13: specified for Sonnet (Opus 5.5)

Read against `dev` `91be5747`. Checked on this box: the 15-window `cropdetect` command on four
probe songs (Evidence table, 0.1 s per window); ffprobe's JSON shape; `cropdetect`'s output on an
all-black lavfi frame (`x1:639 x2:0 y1:479 y2:0 w:-638 h:-478`); pixel shapes of all 259 library
videos (136 1280x720, 23 640x480, 27 1728x720, the rest in 41 other sizes; all 1:1, unset, or 2880:2881);
python-mpv 1.0.8's `loadfile(filename, mode, index, **options)` sends per-file options on mpv >=
0.38; `end_song` loads `placeholder.png` through `loadfile` after `stop()`; no library videos in
subfolders; the 16 probe songs and their `.ass` files present. Not run: the whole-library probe,
mpv with a crop.

### 2026-12-13: Phase 0 (Claude Sonnet 5.5)

Commit 1 `effa24e7` (`bar_detect.py`, 32 tests, 5 fixtures, `scripts/bar_probe.py`, README section),
pushed. Detector reproduces the worked numbers exactly (`8NJVNkzhJM4` 632x274+8+102,
`CvKvXNiXQZc` 964x552+160+88, `UmTB6E5mU5w` 1018x720+130+0, `7qeShSmmsNg` full frame).

**16-song run** (`report_probe16.md`, 45 s, 6 sheets): under A at 10%, exactly `JM9rx_hN1Ko` 1.37,
`8NJVNkzhJM4` 1.35, `ocDo3ySyHSI` 1.34, `CvKvXNiXQZc` 1.30 crop. `m4nu_F_9dWU` 1.07 is the only
near-the-line song; the 8 thin-fringe files read 1.00-1.03; the three full-frame covers 1.00; no
errors, none undecided. Bars of `ocDo3ySyHSI` read 2/106/2/64 (L/T/R/B). B changed 11 of the 16
but moved gain by at most 0.02 (`JM9rx_hN1Ko` 1.37 to 1.39, `8NJVNkzhJM4` 1.35 to 1.37).

**Whole library** (`report.md`, 260 videos, 936 s on this box with another job running, 14
sheets): 11 crop under A, 11 under B; B changes 21 songs (9 of them read 1.00 under both A and B);
near the line (1.05-1.15) 4; cannot decide 0; errors 0. Gain 1.30 or more: `JM9rx_hN1Ko` 1.37,
`8NJVNkzhJM4` 1.35, `ocDo3ySyHSI` 1.34, `yipoOY56MbM` 1.33 (640x480, bars 66/66), `Bbp9ZaJD_eA`
1.33, `sHD_z90ZKV0` 1.32, `xFYQQPAOz7Y` 1.30 (320x240, bars 28/28), `CvKvXNiXQZc` 1.30. Then
`BV1Jj411c7zG_p1` (no YouTube ID, a Bilibili name) 1.22, `hLQl3WQQoQ0` 1.12 (bars 108/108 and
70/70), `hvvjiE4AdUI` 1.10 (320x240, bars 12/10), `XdEN1b-dwlw` 1.09 (bars 20/20, no crop at 10%),
`m4nu_F_9dWU` 1.07. 243 of 260 read 1.02 or less. Gain B differs from A by at most 0.02 on every
song; B trims the bottom bar that carries subtitles on `ocDo3ySyHSI` (64 to 106 px).

**Live mpv check** (libmpv 0.42, 1280x720 window, `CvKvXNiXQZc`, crop `964x552+160+88`; script in
the session scratchpad, shots in `~/probes/auto_crop_bars/mpv/`). First run was on `8NJVNkzhJM4`
with the same read-backs (crop `632x274+8+102`, display 632x274 then 656x480), but that song is dark
throughout and the shots could not be compared by eye, so the check was redone on a bright song.

| Step | `video-crop` | `video-out-params` (w x h, dw x dh) |
| --- | --- | --- |
| 1 `loadfile(video_crop=...)` | `964x552+160+88` | 1280x720, 964x552 |
| 2 next load, no option | `''` | 1280x720, 1280x720 |
| 3 cropped load, then `placeholder.png` | `''` | 960x540, 960x540, no crop fields |

Step 4 (property fallback) not needed. `CvKvXNiXQZc_1_cropped.png` fills the window with the
picture; `CvKvXNiXQZc_2_uncropped.png` shows the same frame small, black on all four sides. The
lyrics keep their size and stay readable in both (this video also has its own burned-in lyrics, which
the crop keeps). `placeholder.png` is entirely black (1344x768, pixel maximum 0), so
`CvKvXNiXQZc_3_placeholder.png` being black says nothing; the read-back above is the evidence.

Ken's read of the `CvKvXNiXQZc` shots: black stripes remain at the top and sides; the bottom,
cropped right to the burned-in lyrics, is correct. Per-window readings (`windowbox.txt`, y1 top edge,
y2 bottom edge, x2 right edge): y1 is 101-103 in 12 of 15 windows and 88 in windows 1, 6 and 15 (the
union takes 88); y2 runs 630-640; x2 runs 1002-1123 (1115-1123 in 13 windows); x1 is 160-161 in 14
windows and 185 in one. The box 964x552 is 1.746:1, so mpv pillarboxes about 11 px per side in a 16:9
window on top of the right-edge outlier. A detector change (drop an outlier window per edge rather
than take the extreme) is a GATE B0 question 3 candidate; none made.

Deviations and notes:

- `readings.json` is named `<report stem>.readings.json` when `--report` is given, so the 16-song
  run does not overwrite the whole-library one.
- No glued reading (`frame=` progress line with a reading on its end) appeared in the four real-song
  runs, so `letterbox.txt` has none. The `all_dark.txt` fixture, from the lavfi run, has one as
  ffmpeg wrote it, and a test covers it.
- The whole-library run took 936 s, not the plan's ~7 min (about 3.6 s per song).

### 2026-12-13: Phase 1 (Claude Sonnet 5.5)

Commit 2 (Option A: `symmetric_bars` and its 3 tests removed, the probe's B columns, lists and
third sheet column removed, `MIN_GAIN` unchanged at 0.10; 29 tests pass). Probe re-run on the 16
(`report_probe16_phase1.md`, 41 s, no sheets): the same four crop (`JM9rx_hN1Ko` 1.37,
`8NJVNkzhJM4` 1.35, `ocDo3ySyHSI` 1.34, `CvKvXNiXQZc` 1.30), `m4nu_F_9dWU` 1.07 near the line, the
rest 1.03 or less, no errors, none undecided; boxes identical to the Phase 0 A column.
`scripts/bar_probe.py` made executable (pre-commit's shebang check, as its sibling report scripts).

### 2026-12-13: Phase 2 (Claude Sonnet 5.5)

Commit 3 `46c04d5e`: two `songs` columns and the "Black bars" DB section, `BarSweep`
(`bar_sweep.py`), wiring after `popularity` in `karaoke.py`. New tests: `test_bar_sweep.py` 9
(stable over 6 repeated runs), `test_karaoke_database.py` 7 (`TestVideoCrop`). Full suite 6182
passed in 88 s.

Deviation: the sweep's info line says `N scanned, M worth cropping, K could not decide, E
unreadable`, not "with bars". The plan's ui-check expects 1 for the letterbox plus pillarbox pair,
but the pillarbox song has side bars too (130 px), so "with bars" would read 2. "Worth cropping" is
`video_crop` of the stored box on a 1920x1080 window (the TV's shape, for this log line only); the
Phase 3 end-to-end check should expect `2 scanned, 1 worth cropping`. The unreadable-file warning
reads `Could not read <name> for black bars: ...` so it does not share the counts line's prefix.

### 2026-12-13: Phase 3 (Claude Sonnet 5.5)

Commit 4 `9a3e18bb`: `auto_crop_bars` preference (default off), `MpvController.play(video_crop=)`
riding on `loadfile`, `_video_crop_supported` from `mpv_version_tuple` at `start()`,
`PlaybackController(stored_crop=)` and `_video_crop`, wiring with `self.db.get_video_crop`. New
tests: mpv 5 (the crop reaches `loadfile` as `video_crop=`; none leaves `loadfile(path)` alone; an
old libmpv drops it; `start` sets the flag for 0.42 and 0.37), playback 6. The existing defaults
test in `test_preference_manager.py` gained the key; the `started` fixture sets the mocked
libmpv's `mpv_version_tuple`. Full suite 6194 passed in 83 s.

**End-to-end** (ui-check on port 5591, worktree checkout, fake HOME, library of the two `.mp4`s,
`vo=null`; log and database under the session scratchpad `e2e/`):

- Startup: `Bar sweep: 2 scanned, 1 worth cropping, 0 could not decide, 0 unreadable`.
- Rows: `8NJVNkzhJM4` `656x480:632x274+8+102|1`; `UmTB6E5mU5w` `1280x720:1018x720+130+0|1`.
- Setting on (`/change_preferences?pref=auto_crop_bars&val=True`): the letterbox song logs `Cropping
  black bars: 632x274+8+102`; skip; the pillarbox song plays with no such line.
- Setting off: the letterbox song plays with no such line.
- A first pass with fixed sleeps ran the pillarbox song after the setting was already off (the
  app takes about 9 s from enqueue to playing), so it was redone waiting on each `Playing file`
  line; the three results above are from the redo. Instance stopped by its port.

### 2026-12-13: Phase 4 (Claude Sonnet 5.5)

Commit 5 `8e412a19`: the Crop black bars row in the Info page's Display group (after Hide clock,
with its note), `auto_crop_bars` in the info route's render call. Tests: the row renders with its
note and is checked only when on; `/change_preferences` stores it through a real
`PreferenceManager` and a second manager reads it back from disk; the group-order and
control-count tests gained the row (25 to 26). Commit 6 `34b04c79`: catalogs regenerated per
`_TRANSLATION.md`, 2 new msgids, untranslated in all 14 locales, no fuzzy entries added. Full
suite 6197 passed in 83 s.

**ui-check page walk** (port 5591, 390x844 viewport, `/info` reached by the nav link, Display
pill): the row shows between Hide clock and Hide the URL and QR code, with its info tip; unchecked
at first; ticking it saves (config.ini gains `auto_crop_bars = True`, the page toasts "Your
preferences were changed successfully"); a full reload shows it checked; no console errors.
Screenshots in `~/probes/auto_crop_bars/ui/` (`display_off.png`, `display_on.png`,
`info_display_after_reload.png`). Instance stopped by its port. The preference in that fake home is
left on; Ken's own `~/.pikaraoke/` was never touched, so the setting is still off for him.

Commits 1-6 on the branch: `effa24e7`, `77993640`, `46c04d5e`, `9a3e18bb`, `8e412a19`, `34b04c79`.
Commit 2 also carries its plan edits (the ruling entry and Phase 1 row); strip
`plans/auto-crop-black-bars.md` from it when copying onto `dev`.

### 2026-12-13: Review of commits 3-4 (Claude Opus 5.5)

`/code-review high 46c04d5e^..9a3e18bb` over `bar_sweep.py`, `karaoke_database.py`,
`mpv_controller.py`, `playback_controller.py`, `karaoke.py`; angles correctness (crop never reaches
idle screen or next song; stale and '' rows), simplicity (duplication with PopularityFiller),
robustness (worker survival, rows renamed or deleted mid-scan, libmpv < 0.38). 7 findings.

Fixed in commit 7 `4c1b94ec`:

- F2 (Critical): `update_paths` keeps `video_crop` and `format` across a scan-paired move, and an
  in-place overwrite under the same name is never seen by the sync. Fix at song start instead of in
  the move: when a crop would apply, `probe_video` the file and compare with the detection's
  `frame_w`x`frame_h`; on a mismatch or no video stream, play uncropped and `clear_video_crop` (new
  `forget_crop` callable on PlaybackController); on `BarDetectError`, play uncropped, row kept. No
  probe when no crop would apply. The UI rename never changes the extension, so clearing on every
  move was rejected: a batch rename would rescan everything.
- F1 (Critical): `song_downloaded` on a path in `_pending` marks it in `_rescan` before clearing
  the row; the worker re-queues it after the scan (kept in `_pending`). A path still queued but not
  yet started also gets marked, costing one extra scan; accepted over tracking the in-flight path.
  The `finally` became plain code after `except Exception`.
- F5 (Easy): `probe_video` returns None when ffprobe finds no video stream; `detect` returns None,
  so the sweep stores ''.

Tests: the sweep test for a download during its scan (fails on the old code); `FakeDetect` takes a
list for per-call answers; playback tests for resized, no-video, unreadable, and no-probe-without-
a-crop; `TestVideoCrop` patches `probe_video` for all its tests. Full suite 6202 passed in 90 s.

Dropped: F3 (duplicate scan in the read-then-lock window; one wasted scan, identical result, needs
two events at once), F4 (sqlite error in `_video_crop` outside play_file's try; one connection
behind a lock, so "database is locked" needs a second instance, outside the production profile),
F6 (PopularityFiller duplication; second copy, CLAUDE.md refactors at the third), F7 (hard-coded
1920x1080 in the log count; log only, deliberate Phase 2 deviation recorded above).

Commits 1-7 on the branch: `effa24e7`, `77993640`, `46c04d5e`, `9a3e18bb`, `8e412a19`, `34b04c79`,
`4c1b94ec`.

### 2026-12-13: Question 3 re-check (Claude Opus 5.5)

Ruled (c): leave as is. Ken checked `CvKvXNiXQZc`, `ocDo3ySyHSI` and `yipoOY56MbM` on an external
monitor at the TV's resolution and saw stripes at the top only.

- `ocDo3ySyHSI` (top 106 in all 15 windows) and `yipoOY56MbM` (66 in all 15): the bars are pure
  black and the detected edges are exact. A live libmpv run at 1280x720 showed even letterbox
  margins from aspect ratio (48/49 px and 12/12 px), not a detection error.
- `CvKvXNiXQZc`: the 88 top edge is a burned-in "PROMOTIONAL COPY / V-MIX KARAOKE BOX" logo that
  reaches up into the top bar in windows 1, 6 and 15 (bright rows 88-101). The 11/12 px side margins
  come from the box's aspect ratio (1.746:1 in a 16:9 window), not a second detection error.
- Whole library, 260 songs, alternatives tried: top-edge median: `JM9rx_hN1Ko` loses 24 px of picture
  (94 to 118) and `8NJVNkzhJM4` can no longer be decided. All-edge median: `JM9rx_hN1Ko` right
  bar 22 to 156, and `TZ0pXUb5jVU` starts cropping 126 px of picture. Dropping the 3 outlier
  windows: `8NJVNkzhJM4` top 102 to 159.
- Data: `/tmp/claude-1000/s/002470350545/scratchpad/wins.json` (per-window boxes) and `an.txt`
  (comparison). Shots and scripts from this session: `~/probes/auto_crop_bars/mpv2/`.
