# Auto-crop black bars at playback

Model: Claude Sonnet 5.5 (2026-12-09)

Branch `auto_crop_bars` (off `dev` dce402f6, worktree `.claude/worktrees/auto_crop_bars`).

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
  the window's aspect, so the sidecar holds only the detected content box and
  the frame size; the decision is made against the live window.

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

## Design

1. **Detector** (new `pikaraoke/lib/bar_detect.py`). ffmpeg `cropdetect` over
   about 15 short windows between 8% and 92% of the song (`-ss` before `-i` so
   seeks are fast), outermost box of every reading, rounded to even pixels.
   Returns the frame size and the content box, or None when it cannot decide
   (unreadable file, no readings, box under half the frame: a song that is
   dark throughout must not be cropped to a sliver). ffmpeg runs through the
   existing helper in `pikaraoke/lib/ffmpeg.py`.
2. **Sidecar** (see open question 1). One small JSON per song with the frame
   size, the box, and the detector version so a later detector change can
   re-scan only stale entries.
3. **Sweep** (new `pikaraoke/lib/bar_sweep.py`, modeled on
   `pikaraoke/lib/loudness_sweep.py`). Background thread, one song at a time,
   inside `ProcessingManager.hold`, started after a library scan next to
   `start_loudness_sweep` in `pikaraoke/karaoke.py`. It covers imports and the
   existing library alike; the pipeline does not need a new stage.
4. **Decision rule** (pure function, next to the detector). Given frame size,
   box, and window size: linear scale of the picture uncropped versus cropped,
   crop only when the cropped picture shows at least 10% larger (threshold to
   tune on the 16 songs). Returns the `video-crop` string (`WxH+X+Y`) or None.
5. **Playback** (`pikaraoke/lib/mpv_controller.py`, `pikaraoke/lib/playback_controller.py`).
   `play()` takes an optional crop, sets mpv's `video-crop` after `loadfile`,
   and always clears it for the next song (the property survives file changes,
   so a missing reset carries one song's crop onto the next). On window resize
   (`_on_osd_dim` already fires) the decision is re-run for the playing song.
6. **Overlay check.** The lyric and QR overlays are positioned from the OSD
   size. Confirm they still sit correctly on a cropped video; the TV-overlay
   screenshot recipe in the dev environment map (minimized libmpv window,
   `screenshot-to-file ... window`) covers this on the VM.

## Phases and commits

| # | Commit | Check |
| --- | --- | --- |
| 0 | Prototype: detector + decision rule as a script run over the 16 songs, printing box, bars and decision per song | Picks exactly the 4 songs above; Ken eyeballs contact sheets for the 4 plus `UmTB6E5mU5w` (GATE B0) |
| 1 | `bar_detect.py` + tests (synthetic videos made with ffmpeg: letterbox, pillarbox, windowbox, all-dark, full frame) | pytest |
| 2 | Sidecar read/write, registered so rename and delete carry it (`song_files` in `pikaraoke/lib/library_regen.py`), + `bar_sweep.py`, wired in `karaoke.py`, + tests | pytest; rename/delete test |
| 3 | Playback: decision rule, `video-crop` set and cleared in `play()`, resize re-decision, + tests | pytest; VM screenshot of a cropped and an uncropped song with the lyric overlay up |
| 4 | Settings: an on/off preference (see open question 3), + tests | pytest; `/ui-check` page walk |

Each commit self-contained with its tests. Self-review per CLAUDE.md before
each; a `/code-review` line after commit 3 (the multi-file playback change),
when Ken asks.

## Open questions for Ken

1. **Where the box is stored.** Recommendation: a sidecar
   `videocrop/<stem>.json` beside the song, added to `song_files` so rename and
   delete carry it, like `lyrics/` and `alignment_debug/`. It survives a
   library rescan. The alternative is a database column, simpler to read but
   lost whenever a rescan re-creates a row, and the standing ruling is that
   every worktree shares one DB and old branches never re-add a dropped column.
2. **Symmetric bars.** Letterbox bars are normally equal top and bottom. On
   `ocDo3ySyHSI` the detector's bottom edge stops short because subtitles sit
   in the bar. Option A: crop exactly what the detector found (keeps the burned-in
   subtitles). Option B: when the bars on one axis are roughly equal but one
   side reads smaller, use the larger bar on both sides (removes the burned-in
   subtitles, risks cutting real content on a song whose picture is dark at one
   edge). Decide on the GATE B0 contact sheets.
3. **Default.** On by default for the whole library, or off until Ken enables it
   (an admin preference)? A per-song "never crop" override is cheap in the
   sidecar; wanted or not?
4. **Threshold.** 10% bigger is a guess; GATE B0 shows the cut line on real
   data.

## Not in scope

- Re-downloading at 1080p or re-encoding (ruled out above).
- Removing burned-in subtitles beyond what Option B of question 2 gives.
- Per-song manual crop rectangles beyond a never-crop flag.

## Production profile (for any review)

One admin (Ken); songs on a local disk on the Linux box, in one library folder
that is not a drive root.

## Results log

(empty)
