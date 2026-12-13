# Auto-crop black bars at playback

Model: Claude Sonnet 5.5 (2026-12-09; revised 2026-12-13)

Branch `auto_crop_bars` (rebased onto `dev` ee94a397 on 2026-12-13, worktree
`.claude/worktrees/auto_crop_bars`).

## Goal

Some library videos carry black bars baked into the picture (a widescreen
picture inside a 4:3 frame, or a 4:3 picture floating inside a 16:9 frame).
On the TV the picture then shows smaller than the screen allows. Detect the
bars once per song, store the result, and have mpv crop them at playback when
that makes the picture show noticeably larger. Nothing is re-encoded and no
video file changes.

## Why this shape (decided in the 2026-12-09 conversation)

- **Playback crop, not re-encode.** A re-encode costs a quality generation on
  already soft sources, rewrites files the stems and alignment bundles are
  keyed to, and cropping a letterbox strip does not fill a 16:9 TV anyway.
- **Detect once, not live.** mpv can run `cropdetect` during playback, but dark
  music videos fool it: single readings on one song (`8NJVNkzhJM4`) ranged from
  234x154 to 632x84. A one-time scan over many spots, taking the outermost
  content box, gave stable numbers for the letterbox songs.
- **Store the box, decide at play time.** Whether a crop is worth it depends on
  the window's aspect, so storage holds only the detected content box and the
  frame size; the decision is made when the song starts.

## Rulings (2026-12-13 conversation)

1. **Storage: the song database**, two new columns on `songs`, not a sidecar
   file. A library scan keeps a row across a rename (it pairs gone and new
   files by filename, then by YouTube ID, `library_scanner.py`
   `_detect_moves`), and app renames and deletes already update or drop the
   row, so no `song_files` wiring is needed. The data is a regenerable
   measurement: a row lost to a delete-and-re-add simply gets scanned again.
   Adding columns through `_add_missing_columns` is safe for the other
   worktrees sharing the DB; never drop them later. The DB stays in
   `~/.pikaraoke/` (moving it into the song folder was considered and
   rejected: rows hold absolute paths, so it would not travel anyway).
2. **Default: off.** An admin preference, off until Ken turns it on after
   GATE B0 and the Phase 3 screenshots.
3. **No per-song "never crop" switch** for now.
4. **No resize re-decision.** The TV window is always fullscreen 16:9; decide
   once at song start.
5. **GATE B0 covers the whole library**, not only the 16 probe songs.

## Evidence so far (16 Chinese-probe songs, `cropdetect` over 5 and ~15 spots, 2026-12-09)

Expected to crop on a 16:9 screen: `8NJVNkzhJM4`, `JM9rx_hN1Ko`,
`ocDo3ySyHSI` (letterbox, ~100 px top and bottom of 480), `CvKvXNiXQZc` (black
on all four sides of 1280x720).

Expected to be left alone: `UmTB6E5mU5w` (4:3 picture with 140 px side bars:
cropping gives 4:3, which mpv pillarboxes again, no gain); the thin-fringe
files (4-14 px: `DYptgVvkVLQ`, `OR-0wptI_u0`, `RPWDeLqsN0g`, `cPKfUWDmNbo`,
`tDw_ULjZWA8`, `U_EgeFUTbW4`, `qu_FSptjRic`, `m4nu_F_9dWU`); the full-frame
covers (`7qeShSmmsNg`, `IgvDMB5fR-8`, `RIq7Tz9nYD8`).

Known limits of the detector: it treats burned-in text as picture, so the
Chinese subtitles sitting in the bottom bar of `JM9rx_hN1Ko` and
`ocDo3ySyHSI` are kept (the bottom bar of `ocDo3ySyHSI` read 66 px against 106
px on top for exactly this reason). `CvKvXNiXQZc` read 160 px left against 70
px right, probably dark content. Both point at the symmetry question below.

mpv on this box is v0.42.0 (`libmpv.so.2`), which has the `video-crop`
property.

## Design

1. **Detector** (new `pikaraoke/lib/bar_detect.py`). ffmpeg `cropdetect` over
   about 15 short windows between 8% and 92% of the song (`-ss` before `-i` so
   seeks are fast), outermost box of every reading, rounded to even pixels.
   Returns the frame size and the content box, or None when it cannot decide
   (unreadable file, no readings, box under half the frame: a song that is
   dark throughout must not be cropped to a sliver). ffmpeg runs through the
   existing helper in `pikaraoke/lib/ffmpeg.py`. Parsing the `cropdetect`
   output is a separate pure function so tests feed it saved output.
2. **Decision rule** (pure function in `bar_detect.py`). Given frame size,
   box, and window size: linear scale of the picture uncropped versus cropped;
   crop only when the cropped picture shows at least the threshold larger (10%
   to start, see open question 2). Returns the `video-crop` string
   (`WxH+X+Y`) or None.
3. **Storage** (`pikaraoke/lib/karaoke_database.py`). Two columns added in
   `_add_missing_columns`:
   - `video_crop TEXT`: NULL = never scanned; `''` = scanned, no decision
     (the detector returned None), so the sweep does not retry it on every
     scan; otherwise frame and box, e.g. `640x480:640x272+0+104`.
   - `crop_detector_version INTEGER`: the detector version that wrote it.
     Bumping the module's version constant makes the sweep re-scan only
     stale rows.
     Read and write methods next to the existing per-song ones; a query for
     rows needing a scan (`video_crop IS NULL OR crop_detector_version < ?`).
4. **Sweep** (new `pikaraoke/lib/bar_sweep.py`, modeled on
   `pikaraoke/lib/loudness_sweep.py`). Background thread, one song at a time,
   started after a library scan next to `start_loudness_sweep` /
   `start_chinese_check` (`karaoke.py` calls them through `library_tools`).
   Covers imports and the existing library alike; the pipeline gets no new
   stage. **No `ProcessingManager.hold`**: the sweep only reads the video and
   writes its own columns, and a hold would make the queue refuse a download
   or regen Ken asks for on that song mid-sweep. A song whose row vanished
   (deleted or renamed during the sweep) is skipped without error.
5. **Playback** (`pikaraoke/lib/mpv_controller.py`,
   `pikaraoke/lib/playback_controller.py`). `playback_controller` reads the
   row and the preference; when the preference is on and the row has a box,
   it runs the decision rule against the current OSD size (fallback 16:9 if
   mpv has not reported one) and passes the result to `play()` as an optional
   `video_crop`. `play()` always sets `video-crop`, to the string or to empty,
   because the property survives file changes and a missing reset would carry
   one song's crop onto the next. Whether to set it before or after
   `loadfile` is settled in Phase 0 (before avoids a flash of the uncropped
   frame, if mpv accepts it then).
6. **Overlay check.** The lyric and QR overlays are positioned from the OSD
   size, and the `.ass` lyrics render relative to the video picture: lyrics
   that sat in a black bar land on the picture once it is cropped. Confirm
   both read correctly on a cropped video; the TV-overlay screenshot recipe
   in the dev environment map (minimized libmpv window,
   `screenshot-to-file ... window`) covers this on the VM.

## Phases and commits

| # | Commit | Check |
| --- | --- | --- |
| 0 | Prototype: detector + decision rule as a script, run over the 16 probe songs and then the whole library, printing box, bars and decision per song. Plus one live mpv check: `video-crop` on a cropped song with the pitch `lavfi-complex` active and the `.ass` lyrics on, set before and after `loadfile` | The 16 pick exactly the 4 songs above; whole-library list of would-crop songs; Ken eyeballs contact sheets for every would-crop song plus `UmTB6E5mU5w`, and the mpv screenshots (GATE B0) |
| 1 | `bar_detect.py`: detector, output parser, decision rule, + tests (parser on saved `cropdetect` output: letterbox, pillarbox, windowbox, all-dark, full frame; decision rule as a pure function; ffmpeg call mocked) | pytest |
| 2 | DB columns + read/write/stale query, `bar_sweep.py`, wired after the library scan, + tests (sweep fills and skips correctly, stale version re-scans, `''` not retried, rename keeps the row) | pytest |
| 3 | Playback: `auto_crop_bars` preference (default off, no UI yet), decision at song start, `video-crop` set and always reset in `play()`, + tests (real `PreferenceManager`) | pytest; VM screenshot of a cropped and an uncropped song with the lyric overlay up |
| 4 | Admin settings toggle for the preference, catalogs regenerated, + tests | pytest; `/ui-check` page walk |

Each commit self-contained with its tests. Self-review per CLAUDE.md before
each; a `/code-review` line after commit 3 (the multi-file playback change),
when Ken asks.

## Open questions for Ken (settled at GATE B0)

1. **Symmetric bars.** Letterbox bars are normally equal top and bottom. On
   `ocDo3ySyHSI` the detector's bottom edge stops short because subtitles sit
   in the bar. Option A: crop exactly what the detector found (keeps the
   burned-in subtitles). Option B: when the bars on one axis are roughly equal
   but one side reads smaller, use the larger bar on both sides (removes the
   burned-in subtitles, risks cutting real content on a song whose picture is
   dark at one edge). Decide on the contact sheets.
2. **Threshold.** 10% bigger is a guess; the whole-library run shows the cut
   line on real data.

## Not in scope

- Re-downloading at 1080p or re-encoding (ruled out above).
- Removing burned-in subtitles beyond what Option B of question 1 gives.
- Per-song manual crop rectangles or a never-crop switch (ruling 3).
- Re-deciding on window resize (ruling 4).

## Production profile (for any review)

One admin (Ken); songs on a local disk on the Linux box, in one library folder
that is not a drive root.

## Results log

(empty)
