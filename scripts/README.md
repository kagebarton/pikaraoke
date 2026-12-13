# scripts/

Standalone CLI tools that run from the repo root against a live PiKaraoke
song library.

## Shared core and the web UI

`regen_alignment_bundles.py` and `add_songs.py` keep their command lines, but
the work they share with the app lives in `pikaraoke/lib/`:

- `library_regen.py` — regen plans, the caption gate, backup and wipe, and
  per-song pipeline prep.
- `library_links.py` — URL classification, playlist expansion, and whether a
  video in the library has been processed.

The web UI does the same jobs: Processing → Library tools (Update stale
songs, Reset all, Add playlist) and a song's Song Info page (Regenerate,
Repair lyrics). `pikaraoke/lib/library_tools.py` is the app service that
queues them in the processing manager. The CLI runs its own GPU workers, so
it still needs the app stopped.

## backfill_artifacts.py

Scans the song folder for video files and generates any missing
pipeline outputs (stems, karaoke `.ass`, subtitles `.srt`) using the
same pipeline stages as the running app.

### Usage

```bash
python scripts/backfill_artifacts.py [folder] [--song PATTERN]... [--dry-run] [--yes] \
    [--use-bundle-lyrics]
```

Default `folder` = `get_default_dl_dir()` (e.g. `~/pikaraoke-songs`).
`--dry-run` prints the report and exits. `--yes` skips the
post-report confirmation prompt. Alignment uses the joint matcher
(align + transcribe DP); there is no matcher to select.
`--use-bundle-lyrics` reuses cleaned `lyrics.align_lines` from a saved
`alignment_debug/<stem>.json` bundle instead of prompting Genius (see
"Lyrics resolution" below); songs without a bundle still prompt.

`--song PATTERN` (repeatable) limits the scan to one or more songs, named
by YouTube ID, file name, or a case-insensitive part of it
(`scripts/song_select.py`, shared with `regen_alignment_bundles.py`); an
exact ID or file name wins over a partial match, so `Hello` selects
`Hello.mp4` even when `Adele - Hello.mp4` is also in the library. Each
pattern must match exactly one song. Unlike regen's `--song`, this does
**not** force a run: a selected song with nothing missing is reported as
`<name>: nothing missing (use regen --song to reprocess)` and skipped —
backfill only ever fills in what's absent.

### Flow

1. **Scan** — enumerate video files in `folder`, classify per-song
   missing artifacts:

   - `stems` — both `vocal/<stem>---vocal.m4a` and
     `nonvocal/<stem>---nonvocal.m4a` present?
   - `karaoke` — `karaoke/<stem>.ass` present?
   - `subtitles` — `subtitles/<stem>.srt` OR `<stem>.en.srt` present?
     (The `.en.srt` form is YouTube captions; either counts.)

2. **Report + confirm** — print a table of songs and their missing
   artifacts. Confirm before proceeding unless `--yes`.

3. **Interactive Genius prompt** — for each song needing lyric work
   (`karaoke` or `subtitles` missing), prompt up front:

   ```
   <song name>
     search query [<default>] or s/t/k: <enter, edit, or s/t/k>
     1) Title - Artist (Year)  <- Enter
     ...
     choose [Enter=1, 1-N/s/t/k or new query]:
   ```

   The default is the file name read as a title (artist, film and
   year pulled out, junk words dropped). Enter searches with it: up to
   two Genius queries, best first, and a hit that is surely the song
   is marked `<- Enter`, which then takes it. Each hit shows its year
   when Genius has one. Text you type is searched
   as typed, in Genius's order, with nothing marked. With no mark,
   Enter at the choose prompt searches again.

   Options: numbered hit picks Genius lyrics; `s` = use local SRT;
   `t` = transcribe (no reference lyrics); `k` = skip song entirely;
   any other input is treated as a new search query. `s`, `t` and `k`
   also work at the search prompt, which skips the Genius search.

   Selections are held in memory on each `SongJob` and resolved to a
   concrete lyrics file at run time by `resolve_lyrics()`, so phase
   4 runs unattended.

4. **Run unattended** — per song, build a *minimal* stage list (see
   `build_stages_for`) and run via `PipelineOrchestrator.run_one(song, lyrics_path)`. Stem worker starts only if any job needs stems;
   whisper worker only if any job needs lyric work.

### Lyrics resolution

The pipeline reads only `ctx.artifacts["lyrics_path"]`, which the
orchestrator sets from the `run_one(song, lyrics_path)` argument. The
CLI therefore resolves the user's phase-2 choice to a concrete path
itself (`resolve_lyrics`) and hands it straight to `run_one`:

- **genius** → `genius.fetch_song(id)`, its text written to a temp `<stem>.txt`
  (lives in a run-scoped dir, cleaned up at the end).
- **srt** → existing `subtitles/<stem>.en.srt` or `<stem>.srt`.
- **bundle** → cleaned `lyrics.align_lines` from
  `alignment_debug/<stem>.json` (via `--use-bundle-lyrics`), written to
  a temp `<stem>.txt`.
- **transcribe** → `None`, which makes `LyricAlignStage` transcribe.

This deliberately bypasses the live app's `LyricsFetchStage` +
`genius.write_choice()` sidecar, which is keyed by YouTube ID — that
mechanism can't serve files without an 11-char ID (e.g. manually-added
library songs), so it would silently fall back to transcription even
when a Genius pick was made. Resolving in the CLI removes that
dependency entirely (and leaves no stale sidecar files behind).

Because `LyricsFetchStage` does not run, `resolve_lyrics` also returns what
that stage would have recorded: the lyric origin (`srt`, `genius`, or the
one the reused bundle recorded) and, for a Genius pick, its id, title and
artist. `run_jobs` injects them with `SeedArtifactsStage` ahead of the other
stages. Without them the bundle's `lyrics.origin` reads `unknown`, which
Library status cannot group and a later Regenerate cannot reuse a caption from.

### Stage selection

`build_stages_for(missing, ...)` constructs the per-song stage list:

| Missing                      | Stages                                                                                       |
|------------------------------|----------------------------------------------------------------------------------------------|
| `stems`                      | `FFmpegExtractStage → StemSeparationStage → FFmpegTranscodeStage → StemLoudnessStage`        |
| `stems` + (karaoke/subs)     | `... full stem chain ... → LyricAlignStage`                                                  |
| karaoke and/or subs only     | `LoadVocalFromM4aStage → LyricAlignStage`                                                    |

`LoadVocalFromM4aStage` (in `pikaraoke/pipeline/stages/load_vocal.py`)
decodes the cached `vocal/<stem>---vocal.m4a` back to a WAV in
`tmp_dir` and populates `ctx.artifacts["vocal_wav"]`. This lets the
align path reuse the cached separator output instead of re-running
~50s of stem separation per song.

Tradeoff: whisper sees AAC-decoded audio rather than the raw separator
WAV. Acceptable for alignment (whisper resamples to 16k mono anyway).

## regen_alignment_bundles.py

Re-runs the lyric-alignment stage over library songs so
`alignment_debug/<stem>.json` reflects the current matcher and schema.
Default mode touches only songs whose bundle is missing or older than the
current schema, reusing each one's recorded lyric source; `--reset`
re-resolves every song's lyric source from scratch. See the module
docstring for the full default/`--reset` flow.

### Usage

```bash
python scripts/regen_alignment_bundles.py [folder] [--reset] [--song PATTERN]... [--dry-run] [--yes]
```

`--song PATTERN` (repeatable) limits the run to one or more songs, named by
YouTube ID, file name, or a case-insensitive part of it
(`scripts/song_select.py`); an exact ID or file name wins over a partial
match. Each pattern must match exactly one song. A
selected song runs even if its bundle is already current, and both the
pre-run backup and (with `--reset`) the output wipe are scoped to the
selected songs only — every other song's files are untouched.

**Eyeball session — reprocess one song on current code:**

```bash
python scripts/regen_alignment_bundles.py --song <YouTube-ID-or-part-of-name> --yes
```

Reuses the song's recorded lyric source (add `--reset` to re-resolve it
from scratch instead).

## add_songs.py

Downloads YouTube videos or playlists into the library and runs the
pipeline on them, without the app UI.

### Usage

```bash
python scripts/add_songs.py URL [URL ...] [--folder PATH] [--dry-run] [--yes]
```

Default `folder` = `get_default_dl_dir()`, as in the other tools. A link to
one video downloads only that video, even when it carries `list=`; paste
the playlist page link (`playlist?list=`) to get the whole list.
`--dry-run` prints the report and exits.

### Flow

1. **Classify** each URL as a video or a playlist, expanding playlists via
   `yt-dlp --flat-playlist`.
2. **Dedupe** the resulting ids and skip any already in `--folder` (a
   song file of any type the app recognises whose `extract_youtube_id`
   matches). A video with neither an alignment bundle nor a karaoke file
   is one an earlier run downloaded but never processed: it isn't
   downloaded again, but it is handed off in step 5.
3. **Report** a table (id, source URL, `new` / `already in library` /
   `in library, not processed`) and confirm, unless `--yes`.
4. **Download** the new ids serially through a real `DownloadManager` —
   the same code path the app UI uses, so the uploader caption and the
   YTASR `.en.asr.json3` are fetched exactly as they would be from the
   app. A download that raises is logged, counted as failed, and the next
   one still runs (Ctrl+C still stops the tool). The tool never writes
   the app's library database.
5. **Hand off to `regen_alignment_bundles`:** each downloaded song, then
   each unprocessed one, goes through regen's run path with no prior
   bundle. The caption the download already saved (the download manager
   files it to `subtitles/<stem>.srt` before `add_songs` ever sees it)
   goes through the same words-per-minute gate right there — there's no
   second fetch for a song that already has one. Then regen runs: the
   Genius prompt for any song without a usable caption, and the
   pipeline. No backup is needed; a song handed off has no bundle and no
   karaoke file, so it has no finished outputs to lose.

`--help` says when to be at the keyboard (the Genius prompts, not the
downloads or the pipeline) and why to run it while the app is idle.

**After it finishes:** the app doesn't know about the new songs until its
next library sync (startup, or the admin "sync library" action) — the
tool prints a reminder.

### Not the app's yt-dlp settings

The app's `youtubedl_proxy` and `additional_ytdl_args` are command-line
flags to the app, not preferences, so this tool doesn't read them; only
`high_quality` (a real preference) applies. `blocked_processing_words`
filtering is also out of scope.

## split_songs.py

Cuts a film's or TV show's songs into one clip and one clip-timed SRT each,
from a TOML config kept next to the source video. Which songs, where each clip
starts and ends, the config format, and how to ingest the clips are in
[movie_split.md](movie_split.md).

```bash
python scripts/split_songs.py <show.toml> plan|cut|srt [song]
```

## movie_srt_fit_report.py

Runs the movie-subtitle slice fit (`pikaraoke/lib/srt_slice_fit.py`) over every
`<name>.srt` in `<folder>/movie_subs/` against the named song's heard words on
disk, and prints a markdown table. A slice is named by a substring of its
song's filename; every video that matches gets its own rows (a lyric video and
the film clip, say), and the script stops only if none does. `--cross` adds each
slice against every video of every other slice, the wrong-song cases a fit must
refuse. The slices are copyrighted text: keep them out of the repo.

```bash
python scripts/movie_srt_fit_report.py [--folder PATH] [--slices PATH] [--cross]
```

## lrc_timing_report.py

Runs the same fit over every joint-timed song that has a usable LRC on disk,
using the LRC's own lines as the cues, against each heard-word stream on its
own. Prints one markdown table of the fit's verdict, numbers, length gap and
flagged lines (with the runs of flagged lines at three minimum lengths), then a
second table of the flagged lines at five tolerances. Read only; the tables carry
line numbers, never lyric text.

```bash
python scripts/lrc_timing_report.py [--folder PATH]
```

## bar_probe.py

Runs black-bar detection (`pikaraoke/lib/bar_detect.py`) over every video in the library and
reports what a playback crop would gain on the TV window: one markdown table sorted by gain,
then the short lists (would crop, changed by the even-bars option B, near the threshold,
cannot decide, errors). `--sheets` draws a contact sheet per song a crop would touch, with
frames from three spots as the TV shows them now and cropped. Read only on the library;
writes only under `--out` (`readings.json`, or `<report>.readings.json` with `--report`, the
report, and `sheets/`).

```bash
python scripts/bar_probe.py [--folder PATH] [--out ~/probes/auto_crop_bars] [--ids ID ...] \
    [--window 1920x1080] [--report report.md] [--sheets]
```

## compile_translations.py

Compiles every locale's `messages.po` to `messages.mo`, in place of `pybabel compile`,
leaving out plurals nobody translated so they fall back to English. The workflow is in
`pikaraoke/_TRANSLATION.md`.

## Architecture notes

### Why a script as well as the web UI?

Regen and add-songs have a web UI now (see "Shared core and the web UI"), and
both run on the same core. The scripts stay for working on a library with the
app stopped: they run their own workers (the app must be stopped to free GPU
memory), talk to `stdin`/`stdout` directly, and use
`PipelineOrchestrator.run_one()` synchronously, with no PTY streaming, queue
management, or other live-app machinery. The web UI queues the same work in
the app's processing manager instead.

### Reuse vs duplication

The CLI does **not** rebuild the pipeline from scratch — it imports
the same stage classes, workers, and config as
`pikaraoke.lib.processing_manager`. The two diverge in:

1. **Stage list construction.** `processing_manager.start()` hardcodes
   the full stage list; this CLI's `build_stages_for()` picks subsets.
2. **Lyrics resolution.** The live app uses `LyricsFetchStage` + the
   YouTube-ID-keyed choice sidecar; this CLI resolves lyrics itself and
   passes an explicit `lyrics_path` to `run_one` (see "Lyrics
   resolution" above). So `LyricsFetchStage` is **not** in the CLI's
   stage list.
3. **No PTY.** ffmpeg subprocess output goes to `DEVNULL`; Python
   logging goes to stderr.
4. **No queue.** Songs run serially in a simple `for` loop. No
   cancellation, no event system, no song manager.

### What changes in the pipeline propagate automatically?

- Stage internals (`lyric_align.py` matchers, fallbacks, escalation,
  walk/tiling/auto logic) — picked up because the CLI imports the
  stage class directly.
- `PipelineConfig` defaults (thresholds, colors, styling, model paths,
  etc.) — `PipelineConfig()` is instantiated in `main()`.
- Worker internals (stem, whisper subprocess logic).

### What requires updating the CLI?

- **Adding a new pipeline stage.** Both `processing_manager.start()`
  and `scripts/backfill_artifacts.py:build_stages_for()` hardcode the
  stage list. New stages must be threaded into both.
- **Renaming a stage class** or changing its constructor signature.
- **Changing on-disk artifact paths/names** (`vocal/<stem>---vocal.m4a`,
  `karaoke/<stem>.ass`, etc.). Both `_missing_artifacts()` (the
  scanner) and `LoadVocalFromM4aStage` (the m4a→wav decoder) hardcode
  these paths.

### Reducing drift

The cleanest fix for the stage-list duplication would be to extract a
shared `build_full_pipeline_stages(...)` helper that both
`processing_manager.start()` and this CLI consume. Then the CLI only
owns the "which subset for which missing set" logic. Not done yet.

## Known limitations / ideas

- **One song at a time.** No parallelism. Stems and whisper are GPU-bound
  so this is fine on a single-GPU box, but a multi-GPU setup could
  pipeline stems(song N+1) against align(song N).
- **No resume.** A crash mid-run loses no artifacts (they're written
  atomically per stage), but any Genius prompts already answered for
  songs that hadn't run yet are lost — re-running re-prompts them. The
  scan is idempotent, so a `--resume` would mostly just be re-running
  the tool. (Choices live in memory, not on disk, so nothing stale is
  left behind.)
- **No SRT-only generation.** The pipeline writes ASS and SRT together
  from the same line objects; you can't generate `.srt` without also
  rewriting `.ass`. Acceptable for now.
- **Hardcoded VIDEO_EXTS.** Mirrors `SongList.VALID_EXTENSIONS`
  minus `.mp3` and `.zip`. If that set changes, update both.
- **No dry-run for the Genius prompt** — `--dry-run` exits after the
  scan report. A "dry plan" mode that walks the prompts without
  running could help when batching a big backfill.
- **PreferenceManager** is loaded via the default `config.ini` lookup;
  no way to point at a different config from the CLI. Add a
  `--config` flag if needed.

## Files

- `scripts/backfill_artifacts.py` — the CLI.
- `pikaraoke/pipeline/stages/load_vocal.py` — `LoadVocalFromM4aStage`,
  added for this tool but reusable elsewhere.
