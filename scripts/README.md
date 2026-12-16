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
then the short lists (would crop, near the threshold,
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

### Reuse

The scripts do not rebuild the pipeline. They import the same stage classes,
workers and config as `pikaraoke.lib.processing_manager`, and both build the
stage list through `library_regen.build_stages`. They differ in:

1. **Lyrics.** The live app uses `LyricsFetchStage` and the YouTube-ID-keyed
   choice sidecar; the scripts prompt on the command line and write the same
   choice file.
2. **No PTY.** ffmpeg subprocess output goes to `DEVNULL`; Python logging goes
   to stderr.
3. **No queue.** Songs run serially in a simple `for` loop, with no
   cancellation, event system or song manager.

Stage internals, `PipelineConfig` defaults and worker internals reach the
scripts automatically because they import the classes directly. A new stage
goes into `library_regen.build_stages`; renaming a stage class, changing its
constructor, or changing on-disk artifact paths needs the scripts checked.

## Known limitations

- **PreferenceManager** is loaded via the default `config.ini` lookup; there is
  no way to point at a different config from the CLI. Add a `--config` flag if
  needed.

## Files

- `pikaraoke/pipeline/stages/load_vocal.py` - `LoadVocalFromM4aStage`, which
  regen uses to reuse stems already on disk.
