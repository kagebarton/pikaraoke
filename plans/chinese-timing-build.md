Model: Claude Sonnet 5.5 (executor, every phase); Claude Opus 5.5 reads GATE F, GATE K, GATE H and
GATE C. Phase 1 runs
in Ken's Claude session on the production box. Plan written by Claude Opus 5.5, 2026-12-09.

# Chinese character timing — build (Mandarin + Cantonese)

**Goal.** Mandarin and Cantonese songs get per-character karaoke timing in the app, as the probe
measured it: the Mandarin character-CTC model (H) and the Cantonese one (Hal) at half precision,
on the language the user picks, drawn by the app's own `.ass` writer. Success is Ken's listen on
the sixteen probe songs as the build times them (ruling 25).

**Status: Phase 1 done, GATE F passed (2026-12-09). Phases 2 and 3 built and reviewed
(2026-12-09). Phase 4 built (2026-12-11). Phase 5 run on the Windows GPU (2026-12-11): all sixteen
timed, all sixteen called. GATE K read (2026-12-11): fifteen singable, #2 only on custom
lyrics; fix first (rulings 28-29). Phases 6 and 7 specified (2026-12-11, rulings 30-32); next:
Phase 6.1 and Phase 7.1-7.3, built before landing. Phase 8 (the language toggle restyle, ruling
33) specified 2026-12-12; it runs any time before landing, ideally before 7.5. GATE C read
2026-12-12: Ken ruled a line mean under 0.002 (ruling 34). 7.4 built and reviewed (2026-12-12,
fixes `dae86ec6`, ruling 35). Phase 8 built (2026-12-12, `43b47422`); next: 7.5, 6.2
after GATE H.**

**Branch** `chinese_build`, off `dev` at `631fb24e`, worktree `.claude/worktrees/chinese_build`.
**Probe record:** `plans/chinese-character-timing.md` on `chinese_karaoke` at `40abf9f8` (pushed to
`gh-ssh`): rulings 1-25 at its top; the Results log entries "Phase 3 write-up", "Rulings 11 and 12",
"GATE ZS read" and "The build ruled" are this plan's inputs. Read it with
`git show chinese_karaoke:plans/chinese-character-timing.md` (on the production box:
`git show gh-ssh/chinese_karaoke:...`). Probe code to read, never import:
`scripts/zh_probe/arms.py` (models, windowed emission, `forced_align`, token lookup, untimed fill),
`track.py` (the writer rules Ken heard), `sheet.py` (units), `phase1b_half.py` (device readings).

## Rulings this build rests on

Numbering is the probe plan's. Short form; the probe plan has the full text and the why.

- **2, 12.** The lyrics show as the source gives them: no pinyin, no Traditional/Simplified
  conversion on screen.
- **11, 14.** The user picks Mandarin or Cantonese (two choices, no "Other"): required in the
  download dialog and the YouTube playlist add; songs the trigger misses wait for a pick; the
  song's edit page has the setting and retimes. Design: probe Results log, "Rulings 11 and 12".
- **13.** fp16. While a Chinese song aligns, the whisper worker is stopped, then started again.
- **15.** The app's `.ass` writer, fed the probe's timing: each character ends where the next one
  starts, a line's last character gets 0.2 s; Chinese-only writer changes: no added spaces, a long
  line shrunk to one row. The app's 0.8 s lead-in. (The font needs no work: playback draws Lato and
  libass falls back to Noto Sans CJK; "The build ruled" entry.)
- **16, 17.** The source's own line breaks. The lyric source is the Genius pick; when the Chinese
  trigger fires the dialog skips the YouTube caption shortcut and requires a Genius pick; a song
  with a language set never falls back to a `.srt`. No NetEase, LRCLIB or transcript matching.
- **19.** OpenCC (`opencc-python-reimplemented`) for the aligner's token lookup only.
- **20.** `transformers` accepted. Each model downloads as its weights files only, pinned to a
  revision, when its language is first picked, never while a song is processing.
- **21.** Phase 1 is one device-wide fit reading on the Linux production box (RTX 2060 6 GB), run by
  Ken's Claude session there.
- **22.** No end snap in the first build; held endings are tried later, by Ken's ear.
- **23.** Existing Chinese songs take the same backstop: Chinese lyrics and no language set put a
  song on the list waiting for a pick; the edit page's language setting reprocesses.
- **24.** The kana veto reads the YouTube title only.
- **25.** A long sweep inside a line gets a warning; every whisper caller is listed and skips
  Chinese songs; the Chinese align step waits for whisper to be idle and back-to-back Chinese songs
  share one stop and restart; the English-caption hole goes into `plans/open-issues.md` at landing;
  success is Ken's listen on the sixteen.

## Ken's rulings (2026-12-09, at the plan)

26. **Chinese lines drop the writer's 10 cs floor.** Each character's `\kf` comes from rounded
    absolute times, as the probe's writer drew it; English lines keep the floor. Why: fed
    end = next start, `generate_ass`'s floor still bites 69 of 5525 characters on the sixteen probe
    tracks, worst line 0.42 s late (#1), 0.22 s (#2), 0.16 s (#3) (Results log, plan entry).
27. **Kana in the lyrics wins.** A song whose lyric text is Japanese (test below) is timed the
    normal way whatever language was picked. The pick itself stays as ruled and is still asked.
    Why: rulings 14 and 24 together give a Japanese song with an all-kanji YouTube title (紅蓮華,
    千本桜, 残響散歌) a required Mandarin/Cantonese pick with no way out; this makes a needless pick
    harmless. The same test (below, "Chinese text") also sends mostly-English lyrics the normal way
    under a picked language, which follows from it; flagged for Ken's review.

## Ken's rulings (2026-12-11, after the GATE K read)

28. **Fix first: the end snap and a failure flag land with the build.** Phase 6 (held endings) runs
    before landing, and a new Phase 7 adds the flag. Why: Ken's listen "we definitely need end
    snap"; and a Chinese song is always 100% timed (alignment only), so a gross failure such as #2
    on the Genius text shows only one song-page sentence.
29. **The flag: held lines plus the confidence score.** A Chinese line with a long sweep counts as
    not timed, so the existing poor flag (Timed tile, poor list) picks the song up. The CTC
    per-character confidence that `forced_align` computes (thrown away today) is kept and measured
    on the sixteen before it gets a threshold. The share of song time in long sweeps is not built;
    it is recorded as the option to revisit when more failures appear.

## Ken's rulings (2026-12-11, at the Phase 6-7 spec)

Asked in chat before the spec was written; each is the option recommended.

30. **The end-snap listen: four whole songs plus about twenty spots.** Two Mandarin and two
    Cantonese songs played through with the snap on, one call each; about twenty short
    before/after clips of the longest holds and the holds that run to the next line. Why: the snap
    would move 406 of the 547 line ends on the sixteen (Results log, "Phases 6 and 7 specified"),
    too many for a per-line listen like the probe's eight onset rows.
31. **Confidence measured on two texts per song.** The Genius text Ken heard and the probe's
    checked sheet, in one Windows run (32 alignments). Why: the probe sheets are lyrics known to
    match (#2's full sheet sang well), so the cutoff has measured lines on both sides.
32. **Chinese wording for lines counted as not timed.** On the song page, a Chinese song's Timed
    tile reads "N unsure" and the Alignment tab says those lines may not match the singing, in
    place of "guessed" and "placed between their neighbours". The poor rule and the lists are
    unchanged.

## Ken's rulings (2026-12-12, at the download dialog's UI review)

33. **The Mandarin / Cantonese choice takes the UI reference's look, on all three pages.** The
    two-way segmented toggle (Browse's By artist / By song, `.sr-toggle`) replaces the round
    `.lang-pill` buttons in the download dialog, the pick page and each playlist row; the picked
    language is blue `#375a7f` with a white bold label; the dialog's label is a field label like
    "Lyrics"; a disabled toggle has grey labels and the picked one keeps a faded outline; each
    group is named for screen readers and each button carries `aria-pressed`; All Mandarin / All
    Cantonese on the playlist add are grey outline buttons. Why: the review against the reference
    palette ("Blue: chosen", "Grey outline: an action", "a white label always means it can be
    tapped") found the pills broke all three rules. Mockup ratified by Ken 2026-12-12: canvas
    `f426f30c-0cde-4c23-9c33-6d19b9768476`, five boards (Results log, "Phase 8 specified").

## Ken's rulings (2026-12-12, at the GATE C read)

34. **The cutoff: a line's mean unit score under 0.002, one value for Mandarin and Cantonese.**
    Read from the bundle's 3-place unit scores; a line whose mean is under 0.002 counts as unsure,
    together with the sweep lines, each line once (7.4). Why: of the three aggregates only the
    mean passes C-1 and C-2 (window 0.00025 < cutoff <= 0.011, pooled and Mandarin alone); 0.002
    sits near the window's log-scale middle and adds 8 lines on the fifteen singable Genius texts,
    most of them spots Ken heard (Results log, "GATE C read").

## Ken's rulings (2026-12-12, at the 7.4 review)

35. **A line the model timed none of the units of counts as unsure.** `fill_untimed` places
    its units between their neighbours, so it counted as timed and, with no score, was never
    flagged. A line with no unit at all is still not counted (it is not shown). Ruling 34's
    "3-place unit scores" no longer holds: the bundle keeps the score to 6 places so the cutoff
    reads as it did on GATE C's unrounded scores; bundles timed before `dae86ec6` keep 3 places
    until reprocessed. Bundles from before scores were kept count sweep lines only.

## Ken's rulings (2026-12-12, at the GATE H read)

36. **The end snap goes on for every Chinese line, with no restriction (GATE H option 1).** 6.2
    as specified; no keyword argument on `snap_line_ends`. Why: 22 of 24 calls better; the two
    worse rows (#3 lines 53, 54) are a short shout ending over a held background voice, which the
    snap reads as a held note and runs to the next line. Ken: the scenario is general and will
    hit more than 哼, so it goes in `plans/open-issues.md` at landing, to revisit when the Chinese
    library is larger; no character list.

## Ground rules

- **Branch and landing** per CLAUDE.md: commits grouped by feature, tests with their code; land by
  copying the code commits onto `dev` in order, plan edits stripped.
- **No probe imports.** Nothing under `pikaraoke/` or `scripts/zh_build/` imports
  `scripts/zh_probe/`. Reimplement from reading it; cite the probe file in the docstring.
- **Environment.** VM: conda `pik` (`/home/ken/miniconda3/envs/pik/bin/python`), no GPU, no `uv`.
  Tests: `/home/ken/miniconda3/envs/pik/bin/python -m pytest`; pre-commit on changed files only.
  The sixteen probe songs and `zh_probe/` outputs are in the Windows library, on the VM at
  `/home/ken/shared-drives/D:/Shared/pikaraoke-songs` only while an RDP session is connected.
  Production box: conda `pik`, library `/home/ken/pikaraoke-songs`, RTX 2060 6 GB.
- **One GPU inference at a time** (`concurrent-gpu-inference-rejected`). Phase 1's back-to-back
  check holds a model *resident* beside a separation; it never runs two inferences at once.
- **Executor and judge.** Gate phases save artifacts and paste raw tables with paths, no verdicts;
  Opus reads the gate against the rule written here; Ken's ear rules on timing.
- **Production profile, for every `/code-review` prompt:** one admin (Ken); songs on a local disk on
  the Linux box, in one library folder that is not a drive root.
- **Stop after each phase's relay** for a `/compact` or `/clear` (CLAUDE.md "Checkpoints").

## What the code has today (`dev` at `631fb24e`)

Facts the design rests on, checked while writing this plan.

- **Workers.** `StemWorker` and `WhisperWorker` (`pipeline/workers/`) are spawned subprocesses whose
  models load at start and stay loaded; a model leaves the card only when its process exits.
  `ProcessingManager` (`lib/processing_manager.py`) owns both, starts them on its loop thread, and
  after every job (`_run_job`'s `finally`) restarts whichever is not alive.
- **One loop runs every job.** `ProcessingManager._run_loop` takes the download lane first and the
  regen lane only when it is empty; a job's stages run on the orchestrator's thread while the loop
  waits for it. So no two jobs use the GPU at once, and a Chinese align step inside a job already
  runs only when whisper is idle (ruling 25's wait holds by construction).
- **Whisper callers (ruling 25's list).** Only `LyricAlignStage` (`pipeline/stages/lyric_align.py`)
  calls the worker: `transcribe_refine` (transcription mode), `transcribe_words` (the de-reverb gate
  and its retry), `align_refine` (the joint route, the windowed re-align, the cue route's slice
  align). The stage is built in three places: `ProcessingManager.start` (download lane),
  `library_regen.build_stages` (regen lane), and the CLI tools `scripts/regen_alignment_bundles.py`
  and `scripts/backfill_artifacts.py` (each with its own workers).
- **Lyric source.** `LyricsFetchStage` (`pipeline/stages/lyrics_fetch.py`): a Genius choice →
  that text; `raw` → transcribe; `srt` choice → the caption; no choice → the caption if one exists,
  else transcribe. The choice is a file per video id (`lib/genius.py` `write_choice`), written by
  `/lyrics_select` (`routes/search.py`) and `LibraryTools.pick_lyrics`, deleted once read.
- **Waiting for a pick.** A download with no usable lyric source is listed
  (`LibraryTools._check_download`, reasons `no_caption` and `sparse_caption`; page `pick_pass.html`
  at `/library/needs_pick`); the pick writes the choice file and enqueues the song. A `ready` song
  cannot go back through `enqueue` (`_process_song` returns early), only through the regen lane.
- **Database.** `songs` table (`lib/karaoke_database.py`); new columns go in `_add_missing_columns`.
- **Writer.** `generate_ass` (`lyric_align.py`): per word `\kf` = `max(10, round(span in cs))`, the
  cursor advanced from the real word ends, a space between words, lead-in 0.8 s, lead-out 0.2 s,
  style Arial 60. At playback mpv overrides the style to Lato Bold 66
  (`lib/mpv_controller.py` `KARAOKE_STYLE_OVERRIDES`) with `sub-ass-override=scale`, which keeps
  inline tags. Lato has no Han glyphs; libass falls back to Noto Sans CJK, which
  `lib/tv/text_fit.py` measures (`WIDE_EM`, `text_width`). Installed on the VM; on the production
  box unchecked until Phase 1.
- **Onset snap.** `lib/onset_snap.py`: `snap_line_onsets`, `snap_line_ends`, `snap_line_edges`.
  Ken heard the shipped onset snap on the probe's tracks as better on all eight moved lines (probe
  Results log, "Onset snap listening: Ken's calls").
- **Packages on the VM's `pik`:** huggingface_hub 1.12.0, safetensors 0.7.0, tokenizers 0.23.1,
  torch and torchaudio 2.11.0, numpy 2.4.4; no transformers, no OpenCC. Latest on PyPI today:
  transformers 5.27.0 (the probe's VM smoke test used it), opencc-python-reimplemented 0.1.7.

## The models (ruling 20)

Checked against the Hugging Face API 2026-12-09; both repositories were last changed before the
probe ran, so these revisions are the ones the probe used.

| lang | user sees | repo | revision | weights | frame | folder under `models/` |
|---|---|---|---|---|---|---|
| `zh` | Mandarin | `jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn` | `99ccb2737be22b8bb50dcfcc39ad4d567fb90cfd` | `pytorch_model.bin` 1276.3 MB | 0.02 s | `zh-align/mandarin` |
| `yue` | Cantonese | `alvanlii/wav2vec2-BERT-cantonese` | `5644c5d64120b3110af5b4f761d3ffa5c02dd1f0` | `model.safetensors` 2433.9 MB | 0.04 s | `zh-align/cantonese` |

Files fetched per model: `config.json`, `preprocessor_config.json`, `special_tokens_map.json`,
`vocab.json` and the weights file; nothing else (the repos also hold a Flax copy, and Hal's an
optimizer state, 2.1 GB). Both apache-2.0. Downloaded with `huggingface_hub.hf_hub_download(repo,
file, revision=..., local_dir=...)`. Loaded the probe's way: `AutoModelForCTC.from_pretrained` on
the CPU, cast to fp16, then moved to the card, so fp32 weights never reach it; logits cast back to
fp32 before `log_softmax`. Risk to watch: transformers 5 loads a `.bin` only on torch 2.6 or later;
the VM has 2.11, the production box's torch is recorded in Phase 1.

## Design

### Chinese text and the trigger

New `pikaraoke/lib/chinese_text.py`, pure:

- Han: the probe's range `[㐀-䶿一-鿿豈-﫿\U00020000-\U0002fa1f]`. Kana: U+3040-30FF, U+31F0-31FF,
  U+FF66-FF9F.
- `title_triggers(title, channel, genius_title=None, genius_artist=None) -> bool`: Han in any of
  them, and no kana in the YouTube title (rulings 11, 24).
- `is_chinese_text(text) -> bool` for lyrics: count units as the probe's sheet splits a line (a
  Han character or a Latin word), plus each kana character as one unit; Chinese when Han units
  are at least half of all units and kana are under 10% of the Han and kana characters. Japanese
  lyrics run far above 10% kana; a stray の in a Chinese lyric is far below. Used by the backstop,
  the align stage (ruling 27) and the CLI tools.
- The pages never compute the trigger themselves: the server returns a `chinese` flag with the
  data they already fetch (one source of truth).

### Language data

- `songs.language TEXT`, NULL when not set, else `zh` or `yue`. `SongManager.get_language`,
  `set_language`.
- Before a song exists: the dialog's language rides its choice file (`/lyrics_select` gains
  `language`); a playlist add holds it per video id beside `_playlist_ids` (in memory, as that set
  is). `LibraryTools.on_song_downloaded` copies it into the row before it decides anything else.
  The choice file is deleted by the fetch stage later; the row keeps the language.
- Every pipeline run gets the song's language in `ctx.artifacts["language"]`, passed in by
  `ProcessingManager` for both lanes (`run_one_async` gains the argument). The CLI tools pass None.

### The backstop and the pick (rulings 11, 17, 23, 27)

- One new needs-pick reason, `chinese`: "Chinese song: pick its language and lyrics".
- **Fetch stage** (download lane, before any audio work): a song with a language set and no Genius
  text (no choice, a `raw` or `srt` choice, a failed Genius fetch) raises `ChinesePickNeeded`; a
  Genius text that `is_chinese_text` with no language set raises it too.
- **Align stage** (every lane, the last guard): alignment mode with Chinese lyric lines and no
  language raises `ChinesePickNeeded`; language set with no lyrics raises it. Language set and
  lyrics not Chinese text: the normal route, with a log line (ruling 27).
- `ProcessingManager` turns `ChinesePickNeeded` into a listing, not a failure: an event that
  `LibraryTools` handles by adding the song with reason `chinese` (as it already listens to
  `processing_complete`); `pipeline_state` is left alone.
- **Existing songs** (ruling 23): once per app start, on `LibraryTools`' background thread, every
  processed song whose bundle's lyric lines are Chinese text and whose language is unset is listed
  with reason `chinese`; nothing is queued. `SongStatus` (`lib/library_status.py`) gains the flag,
  read from the bundle it already loads.
- **The pick page** for a `chinese` entry, and for any listed song whose title, channel or chosen
  Genius hit triggers: a required Mandarin/Cantonese choice (the current language preset when one
  is set) and a Genius pick; no transcribe, no caption. Saving sets the language, writes the Genius
  choice, starts the model download, and queues the song: a fresh download through `enqueue`, a
  processed song as a regen job with that Genius pick.
- **`_pick_reason`** for a song with a language set and no Genius choice: reason `chinese`, even
  when its caption passes the gate (ruling 17). This also answers the probe's open check of the
  playlist path: a playlist song has no choice file, so it always comes to the pick page.
- The fetch stage raises before it deletes the choice file, so a Genius pick already made stays
  and the pick page offers it preselected.

### The model files (ruling 20)

New `pikaraoke/lib/chinese_models.py`: the table above as the one source of truth;
`is_ready(lang)` (every file present at its size); `request_download(lang)` (a background thread,
one download at a time, idempotent, logs, keeps `downloading`/`failed` state with the message).
Called where a language is picked: `/lyrics_select`, the playlist add, the pick page, the song
page. Never from the pipeline. A Chinese job whose model is not ready: if a download is running,
the job waits for it before its first stage (the Processing row says so; the queue behind it waits
too, once per language per machine); if none is running or it failed, the song is listed with
reason `chinese`, and the pick starts the download again.

### The CTC align worker

New `pikaraoke/pipeline/workers/ctc_align_worker.py`, `CtcAlignWorker`, shaped like
`WhisperWorker`: a spawned subprocess, IPC pipes, the PTY path, a ready handshake with a load
timeout, `start(language)`, `stop()` (sentinel, then kill), `kill()`, `is_alive()`, `language`.

- `start(language)` loads that language's model at fp16 on CUDA (fp32 on CPU, where fp16 is slow
  or unsupported), with `PYTORCH_CUDA_ALLOC_CONF` set as the other workers set it.
- `align(vocal_path, units, cancel_event) -> list[tuple[float, float] | None]`: the stem decoded to
  16 kHz mono; emission in 30 s windows with 2 s of context each side, context frames dropped
  (`arms.chunked_emission`); cancel checked between windows; `torchaudio.functional.forced_align`
  and `merge_tokens` on the CPU emission; per unit its first and end frame in seconds, None for a
  unit with no token. Token lookup per character: as written, upper, lower, OpenCC `t2s`, `s2t`
  (`arms.HfArm.char_id`, ruling 19); a Latin word looks up each letter; any letter or character
  with no token makes the unit None. `transformers` and OpenCC are imported in the subprocess only.
- Out of memory in the subprocess comes back as an error with that text; the job fails with it.

### GPU room (rulings 13, 25)

New `pikaraoke/pipeline/gpu_room.py`, `GpuRoom`, owned by `ProcessingManager`, the only code that
starts or stops the whisper and CTC workers after startup. Invariants:

1. Whisper and a CTC model are never loaded together. The stem worker is never touched.
2. `for_chinese(lang)` stops whisper if it is up, stops a CTC worker of the other language, starts
   one of this language if none is up, and returns it.
3. `for_whisper()` stops the CTC worker if it is up and starts whisper if it is down.
4. The align stage calls `for_chinese` in its Chinese branch and `for_whisper` before its first
   whisper call; so a job finds what it needs whichever lane it came from.
5. When the loop goes idle, `for_whisper()`: the idle app is in today's state.
6. Back-to-back Chinese songs: whisper stays stopped between them and a same-language CTC model
   stays loaded through the next song's stem separation, **if GATE F-2 passes**; if it fails, the
   Chinese branch releases the CTC worker after its align (the whisper stop is still shared).
   F-2 passed (Results log, "GATE F read"): the model stays.
7. After every job, `GpuRoom.recover()` (from `_run_job`'s `finally`) restarts whisper only when no
   CTC worker holds the card (a deliberate stop is not a crash); the stem worker's restart stays
   as today.

Calls come from the loop thread or the job thread the loop is waiting on, never both at once; a
lock in `GpuRoom` makes that safe to rely on. Without a `GpuRoom` (the CLI tools, which skip
Chinese songs) the normal route runs as today.

### The Chinese branch of the align stage

New `pikaraoke/lib/chinese_timing.py`, pure (no torch):

- `split_units(line)`: a Han character or a Latin word per unit, with the untimed text before it
  (`pre`) and after the line's last unit (`tail`); the line rebuilt from them equals the display
  text (`sheet.parse_sheet`).
- `fill_untimed(spans)`: units with no timing placed evenly between timed neighbours, 0.25 s each
  at a song edge (`arms.fill_untimed`, `place_between`).
- `line_objects(lines, units, spans)`: words are units, each word's text `pre + text` (plus `tail`
  on the last), each word's end the next unit's start, the last word's end
  `max(own end, start + 0.2 s)` (ruling 15); starts kept non-decreasing across the song
  (`track.write_ass`); the shape the writer, the snap and the SRT writer expect (read a joint-route
  line object for it); a line marker the writer reads (`cjk: True`).
- `long_sweeps(line_objects, threshold_s=5.0)`: (line, unit, gap) where one character's sweep
  inside a line exceeds 5 s. On the sixteen probe tracks, after the onset snap, that marks #5's
  missing-line crawl (6.18 s), and #4 (12.18 s) and #15 (6.12 s), both called *as is*; no other
  song has a sweep over 4 s (Results log, plan entry). The warning reads as a prompt to check the
  lyrics, not a failure.

In `LyricAlignStage.run`, alignment mode, language set and `is_chinese_text` over the display lines:
the display lines (a `.txt`'s `parse_lyric_lines` text; a `.srt`'s cue text, cue times ignored);
units; `gpu_room.for_chinese(lang).align(...)` inside `_model_call(ctx, Phase.ALIGN, ...)`;
`fill_untimed`; `line_objects`; `snap_line_onsets` on the stem's envelope with no heard words and
no doubted sources (as Ken heard it); then the writer. Not run for these songs: the de-reverb gate,
LRCLIB auto timing and fill, the YouTube ASR source, the evidence veto, the end snap (ruling 22;
Phase 6.2 turns it on if GATE H passes),
`show_parens` (the display text already carries the sheet's brackets). The debug bundle is written
by the same `_write_debug_capture`, `method_used = "ctc"`, plus a `ctc` section: language, repo,
revision, unit count, untimed count, long sweeps, each unit's start and end. `lyric_method` is
`<origin>+ctc`. `SongStatus` exposes the long-sweep count; the song page shows a warning line when
it is not zero.

### The writer (rulings 15, 26)

`generate_ass`, for lines marked `cjk` only: no space between words (each word carries the
sheet's own spaces and punctuation); no 10 cs floor, each `\kf` the difference of rounded absolute
times, so the line's sum cannot drift; a line wider than the frame at the playback style shrinks to
one row with `{\fscx<p>\fscy<p>}`, `p = floor(100 × room / width)`, the width from
`text_fit.text_width` at the size and weight in `KARAOKE_STYLE_OVERRIDES` (read from that constant)
and the room `1920 - MarginL - MarginR`. A scale tag, not `\fs`, so the shrink stays relative to
whatever size playback sets. English lines unchanged.

### Out of scope

Lyric-fit routing (ruling 11; Ken: revisit the miss rate as the Chinese set grows); an "Other" or
Hokkien choice (ruling 14); Traditional/Simplified display (ruling 12); NetEase/LRCLIB for Chinese
(ruling 17); the English-caption hole (ruling 25, into open issues at landing); hiding the repair
page's caption and LRCLIB sources for Chinese songs (an admin's explicit repair pick is aligned
as text by the Chinese branch); the end snap until Phase 6; a per-language CJK font (Noto Sans CJK
draws Japanese glyph forms for a few Han characters; Phase 5 notes it if Ken sees it).

## Phases

| Phase | What | Where | Executor | Read by |
|---|---|---|---|---|
| 1 | fit reading (GATE F): write, test and run the script | production box | Ken's Claude session there | Opus |
| 2 | the language pick: data, backstop, pick page, song page, dialog, playlist | VM | Sonnet | Self-Review, `/code-review` |
| 3 | model files, CTC worker, Chinese branch, GPU room | VM (CPU checks) | Sonnet | `/code-review` |
| 4 | the writer | VM | Sonnet | Self-Review |
| 5 | Ken's listen on the sixteen (GATE K) | production box | Sonnet prepares | Opus tabulates, Ken rules |
| 6 | held endings (GATE H) | VM; Ken listens on Windows | Sonnet | Ken's calls, Opus reads, Ken rules |
| 7 | failure flag: long-sweep lines, CTC confidence (GATE C) | VM; confidence measured on the Windows GPU | Sonnet | Opus reads the measurement, Ken rules |
| 8 | the language toggle in the reference look (ruling 33) | VM | Sonnet | Self-Review |

Phase 2 does not depend on GATE F and may run on the VM at the same time as Phase 1 (fetch
before each commit; Phase 1 touches only `scripts/zh_build/` and the Results log). Phase 3 waits for the GATE F
read.

### Phase 1 — fit reading on the production box (GATE F)

**Question.** With the app's stem model resident, whisper stopped and a video playing in mpv, do H
and Hal at fp16 load and align on the RTX 2060, and can Hal stay resident through the next song's
stem separation? And what do the stop, load, align and restart cost there?

**One session on the production box** (Ken's Claude session there; that box doubles as a dev box).
It writes the script, tests it on the GPU, runs the reading, and records the raw rows. No VM step.

**Setup** (if the checkout is not `/home/ken/pikaraoke`, use its path):

```
cd /home/ken/pikaraoke
git fetch gh-ssh chinese_build chinese_karaoke
git worktree add -b chinese_build .claude/worktrees/chinese_build gh-ssh/chinese_build
/home/ken/miniconda3/envs/pik/bin/python -m pip install transformers==5.27.0
```

`transformers` goes straight into `pik` (ruling 20 accepts it; Phase 3 needs it); copy pip's
"Successfully installed ..." line into the Results log. Read the probe code with
`git show gh-ssh/chinese_karaoke:scripts/zh_probe/arms.py` (and `phase1b_half.py`).

**The script.** `scripts/zh_build/fit_reading.py`, one file. Self-contained: it
imports the standard library, numpy, torch, transformers, huggingface_hub, python-mpv, and from the
installed app only `pikaraoke.pipeline.workers.stem_worker.StemWorker`,
`pikaraoke.pipeline.workers.whisper_worker.WhisperWorker`, `pikaraoke.pipeline.config.PipelineConfig`
and `pikaraoke.lib.ffmpeg.probe_duration`, all unchanged on this branch, so the checkout's
installed (editable) copy serves whatever branch it is on. Nothing from `scripts/zh_probe/` or from this branch's new
code. It carries its own copy of the model table above.

Arguments: `--library DIR` (picks the first top-level video by sorted file name, `.mp4`/`.webm`/`.mkv`, whose
`probe_duration` is 200-300 s) or `--song FILE`; `--out DIR` (results go to a new
`<out>/<YYYYmmdd-HHMMSS>/`); `--models-dir` (default `PipelineConfig().separator_model_dir`, the
installed app's `models/`; fails at once if the stem or whisper checkpoint is missing there);
`--clip-s N` (cut the audio, smoke runs only); `--no-mpv`.

What it does, in order. The parent never calls into CUDA, so every reading holds the workers, the
CTC child and mpv only. It sets `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` before spawning
anything, as `ProcessingManager.start` does. Device-wide used memory comes from `nvidia-smi
--query-gpu=memory.used,memory.total` polled on a thread through every step (`phase1b_half.py`'s
`DeviceMonitor`), per-process memory from `nvidia-smi --query-compute-apps=pid,used_memory` at each
reading. Each step is wrapped (`phase1b_half.py`'s `attempt`): an out-of-memory or error is
recorded with its first line and the run goes on where it can. Every worker, the child and mpv are
torn down in a `finally` (an `ExitStack`), so a crash leaves nothing on the card.

| step | what | reading after |
|---|---|---|
| `download` | fetch any model file missing from `<models-dir>/zh-align/` (bytes, seconds) | |
| `baseline` | nothing started | yes |
| `mpv` | libmpv playing the song on loop, muted, 5 s settle | yes |
| `stem_job` | `StemWorker` started, one separation of the song (ffmpeg to 44.1 kHz stereo s16 WAV as `FFmpegExtractStage`); seconds include the model load | yes |
| `whisper_start` | `WhisperWorker.start()` (blocks until loaded) | yes |
| `whisper_job` | `transcribe_words(vocal stem, refine=False)`, the de-reverb gate's call | yes: the state a Chinese song meets |
| `whisper_stop` | `WhisperWorker.stop()`, reading 2 s later | yes |
| `ctc_load zh` | spawned child loads H at fp16 (seconds, torch peak allocated and reserved) | yes |
| `ctc_align zh` | child aligns the vocal stem (16 kHz mono) against a synthetic text (seconds, torch peaks, frames, non-finite count) | yes |
| `ctc_exit zh` | child exits | yes |
| `ctc_load yue`, `ctc_align yue` | the same for Hal | yes |
| `stem_beside yue` | a second separation of the song while the Hal child stays loaded and idle | yes |
| `ctc_exit yue` | child exits | yes |
| `whisper_restart` | `WhisperWorker.start()` again | yes |

The child is a `multiprocessing` spawn of a module-level function: it loads the model from the
local folder the probe's way (above), builds a synthetic text of `round(1.6 × duration s)`
characters cycling through the model's Han vocabulary entries in id order (the sixteen averaged
about 1.6 characters a second; the text's fit to the audio does not change memory or the
`forced_align` cost), aligns with 30 s windows and 2 s of context, `forced_align` on the CPU, then
waits for the parent's word to exit.

Each row: step, status (`ok`/`oom`/`error`), seconds, device used after, device peak during and
sample count, MB per process (stem worker, whisper worker, CTC child), torch peaks (child steps),
frames and non-finite count (align steps), message. Saved as `fit_reading.json` (rows plus the
environment) and `fit_reading.txt` (a TSV of the rows, then the environment lines). Environment:
GPU name, driver, total MB; Python, torch (and its CUDA), transformers, huggingface_hub versions;
`PYTORCH_CUDA_ALLOC_CONF`; `pikaraoke.__file__` and that checkout's branch and HEAD; the models
folder; each model's revision and on-disk size; the song, its duration and any clip; the synthetic
text's length per model; mpv on or off; the lines of `fc-list` naming Noto Sans CJK.

**Test runs** (PiKaraoke closed, not during a party; `nvidia-smi
--query-compute-apps=pid,process_name,used_memory --format=csv` shows no python first). While
writing, run with `--clip-s 30 --out <session scratchpad>` until every step comes back `ok`; those
numbers are not data. The first run downloads 3.7 GB into `/home/ken/pikaraoke/models/zh-align/`,
where the build will look for it. Also load each model folder with `AutoProcessor` and
`AutoModelForCTC` and record vocabulary size and blank id (the probe loaded full snapshots; the
weights-only folders must give the same). Commit the script
(`feat(zh_build): Phase 1 fit reading script`).

**The reading** (exact command, from `/home/ken/pikaraoke`):

```
/home/ken/miniconda3/envs/pik/bin/python .claude/worktrees/chinese_build/scripts/zh_build/fit_reading.py \
    --library /home/ken/pikaraoke-songs --out /home/ken/pikaraoke-songs/zh_build/phase1
```

Then paste `fit_reading.txt` into a new Results log entry (the script's commit, paths, raw rows, no
verdicts), commit (`docs(plans): Phase 1 fit reading on the production box`) and
`git push gh-ssh chinese_build`.

**GATE F (pre-registered).** Total is the card's MB; headroom 256 MB, as GATE Z1b.

- **F-1, fits (per language):** its `ctc_load` and `ctc_align` rows are `ok` and their device peaks
  are at most total − 256.
- **F-2, back-to-back:** `stem_beside yue` is `ok` with a device peak at most total − 256.
- **F-3, whisper comes back:** `whisper_restart` is `ok` and the whisper worker's own MB there is
  within 150 MB of its MB at `whisper_start` (its own figure, since the second separation in
  between may change the stem worker's).

Outcomes. F-1 and F-3 pass for both languages: Phase 3 builds the GPU room as designed, and F-2
decides invariant 6. F-1 or F-3 fails: Phase 3 waits for Ken's ruling; the read says what the rows
show, without proposing new runs. The read also prices a Chinese song from the rows (stop whisper,
load, align; restart once per run of Chinese songs) and reports the Noto Sans CJK line.

### Phase 2 — the language pick (rulings 11, 12, 14, 17, 23, 24, 27)

Commits, in order. Each with tests (mocked I/O; real `EventSystem` and `PreferenceManager`); pages
checked with the `ui-check` skill (`.claude/skills/ui-check/`; join form, port and Genius-token
notes in memory).

1. **`chinese_text.py` and `songs.language`.** The text tests (cases: the sixteen titles from the
   probe's corpus table, #5's kana channel, 紅蓮華 and 千本桜 titles, a Chinese lyric with one の,
   a Japanese lyric, an English lyric with one Chinese line), the column, the `SongManager` calls.
2. **The backstop.** `ChinesePickNeeded`, the fetch-stage and align-stage guards, the
   `ProcessingManager` event, the `chinese` reason in `LibraryTools`, `_pick_reason`'s rule, the
   language passed into runs, existing songs listed at start (`SongStatus` flag).
3. **The pick page.** The language choice and Genius-only pick for `chinese` entries and for any
   listed song that triggers; a processed song's pick queues a regen job.
4. **The song page.** A Language setting (Mandarin, Cantonese) shown when the language is set or
   the song's lyrics are Chinese text. A change sets the language and regenerates with the
   recorded Genius pick or custom sheet; a song with neither is listed with reason `chinese`
   instead.
5. **The download dialog.** `/lyrics_search` returns `chinese` for the video (title, channel) and
   per hit (title, artist); when the video's or the selected hit's flag is set: the caption view is
   skipped, no YouTube group in the list, a Genius pick required, the Mandarin/Cantonese choice
   above Queue with nothing preselected, Queue off until both are made. `/lyrics_select` takes and
   validates `language`; `on_song_downloaded` writes it to the row.
6. **The playlist add.** `check_playlist` returns `chinese` per new video; each ticked Chinese row
   gets the choice; All Mandarin / All Cantonese at the head of the new videos when any row
   triggers; Add off until every ticked Chinese row has one; `add_playlist` carries it to the row.
7. **i18n.** Regenerate the catalogs (`pikaraoke/_TRANSLATION.md`), its own commit as the repo does.

The model-download calls at the pick points come in Phase 3, commit 1. Until Phase 3, a song with a
language set and Chinese lyrics goes down today's route on this branch; nothing reaches `dev`
before landing.

**Review due** after commit 6 (multi-file; pipeline control flow): `/code-review` over Phase 2's
range, the production profile, three finder angles: correctness (a song that skips or loops the
pick, a language lost between pick and row), simplicity (duplicate trigger logic, the
listing path), robustness (choice-file and row races in the download handler, stale pages).

### Phase 3 — the Chinese align step and the GPU fallback (rulings 13, 19, 20, 22, 25)

Starts after the GATE F read; invariant 6 per F-2.

1. **Dependencies and model files.** `pyproject.toml`: `transformers>=5.27,<6`,
   `opencc-python-reimplemented>=0.1.7`; `uv.lock` cannot be regenerated on the VM (no `uv`): note it
   in the Results log for Ken (`uv lock` on Windows). Install both in the VM's `pik`
   (`transformers==5.27.0`), and fetch the weights into the VM's `models/zh-align/` with
   `chinese_models` once it exists (3.7 GB; check free disk first), for the CPU checks below.
   `chinese_models.py` and its calls at the four pick points. Tests mock `hf_hub_download`.
2. **`CtcAlignWorker`.** Tests for the pure parts (windowing, the token lookup, span conversion,
   untimed units) with a fake model; the subprocess lifecycle with a stub load, as the whisper
   worker's tests do.
3. **`chinese_timing.py`.** Tests: unit split round trip on the sixteen titles' shapes (spaces,
   brackets, Latin words, digits), fill, line objects (end = next start, last 0.2 s, monotonic),
   long sweeps.
4. **The Chinese branch, `GpuRoom` and the wiring.** The stage branch, the debug section,
   `SongStatus` long sweeps and the song page warning, `GpuRoom` in `ProcessingManager` (the
   invariants above, the model-ready wait), the idle restore, the `finally` change. Tests with fake
   workers: whisper never up beside a CTC worker across mixed queues (zh, en, yue, yue, en, idle).
5. **The CLI tools skip Chinese songs.** `regen_alignment_bundles.py` and `backfill_artifacts.py`
   skip a song whose lyric text is Chinese, with a log line naming the song page.

**Checks on the VM (CPU, D: library connected).** Saved under
`<D: library>/zh_build/phase3/`, raw tables in the Results log, no verdicts.

- **Same timing as the probe.** The worker on CPU (fp32) with the probe's confirmed sheets
  (`zh_probe/sheets/<id>.txt`) on #1 (H) and #9 (Hal): each unit's start against the probe's
  Phase 1 fp32 JSON (`zh_probe/phase1/<id>/<arm>.json`). Expected: equal to the frame; any unit
  that is not is listed.
- **Same snap as Ken heard.** `line_objects` built from the sixteen probe JSONs, then
  `snap_line_onsets` as the stage runs it: the lines moved and their new starts, against the eight
  in the probe's snap listening entry (#12 lines 0, 1, 22, 28, 33, 49; #13 line 0; #1 line 13).
- **One song through the stage.** #9 (its vocal stem and Genius text from the library, language
  `yue`) through `LyricAlignStage` with `GpuRoom` on CPU workers: the `.ass`, the bundle's `ctc`
  section, the log.

**Review due** after commit 5: `/code-review` over Phase 3's range, the production profile, three
finder angles: correctness (the worker's spans against the probe's, the stage's guards), simplicity
(one owner of worker starts and stops, no duplicated probe logic), robustness (whisper and CTC
loaded together on any queue order, a cancel mid-align, a dead worker, the model-ready wait).

### Phase 4 — the writer (rulings 15, 26)

One commit: `generate_ass`'s Chinese-only rules, with tests (no spaces, no floor, the telescoping
sum, the shrink on a long line, English lines byte-identical to before).

**Checks on the VM.**

- **Same sweeps as Ken heard.** For each of the sixteen probe JSONs, built into line objects and
  written by the build's `generate_ass`: every character's `\kf` against the probe's saved `.ass`
  (`zh_probe/phase1/<id>/H.ass` or `Hal.ass` for the pilot four, `zh_probe/phase2/<id>/...` for the
  twelve). Only the line's lead-in `\k` and the event bounds should differ (0.8 s against 1.5 s).
  Mismatches counted and listed.
- **Render.** libmpv on the VM's RDP display with the playback overrides (memory: a minimized
  1920x1080 window renders, `screenshot-to-file <path> window`): #1's longest line, a #3 line,
  #11's longest line. Glyphs drawn (Noto Sans CJK), no added spaces, the long line on one row.
  Screenshots under `<D: library>/zh_build/phase4/` for Ken.

### Phase 5 — Ken's listen on the sixteen (GATE K)

On the production box, so the listen covers fp16 on the 2060 and the production fonts (ruling 21's
consequence). Proposed, Ken picks at the start of the phase: Ken adds the sixteen through the
branch's own download dialog, picking the language and the Genius lyrics the probe's GATE ZS read
lists as the Genius pick (its "The Genius pick ... against D" table), which tests Phase 2 end to
end; the branch app runs from the `chinese_build` worktree on a scratch `HOME` database copy (the
standing practice for branch apps). The other way: copy the sixteen from the Windows library and
set each language on the song page.

The executor prepares a listening sheet (per song: the play command or the app's queue, the
long-sweep warnings, where the Genius text differs from the probe's sheet per the GATE ZS read:
#1, #2 repeats not written out, #4, #5, #13, #15) and records Ken's calls on the probe's three-way
scale (*as is* / *few bad* / *not singable*) with his notes.

**GATE K.** Ken's listen is the bar (ruling 25). Opus tabulates his sixteen calls against the
probe's (Phase 1 and Phase 2 H/Hal calls) and, for each song called worse, says whether the
difference is the lyric text (the Genius pick against the probe's sheet) or the timing, from the
bundles; Ken rules: land, or fix first.

### Phase 6 — held endings (rulings 22, 28, 30; GATE H)

**Question.** Does the shipped end snap, run after the onset snap on the Chinese line objects,
make line endings better to Ken's ear?

**What the snap does on this track** (read from `onset_snap.py`; sized in the Results log entry
"Phases 6 and 7 specified"). A line's characters run edge to edge (each ends where the next
starts), so `_run_last_indices` finds one voiced run per line and `snap_line_ends` only touches
the line's last character, whose CTC end is a spike held for `LAST_SWEEP_MIN_S` (0.2 s). Where
the voice is still near the line's sung level at that end, the end moves forward to the first
sustained fall, bounded by the next line's first character less 0.1 s (`to_bound` when no fall is
found first). On the sixteen it moves 406 of 547 line ends, 154 of them to the bound. A character
before a breath inside a line keeps sweeping to the next phrase as today; trimming those sweeps is
out of scope (an open-issues entry at landing if Ken hears crawls).

**6.1 — listening files** (VM, CPU, D: library connected). One commit,
`feat(zh_build): Phase 6 end-snap listening files`: `scripts/zh_build/end_snap_listen.py`, shaped
like `probe_equal.py` (app code from this checkout, nothing from `scripts/zh_probe/`). Inputs: the
Phase 5 bundles in `<D: library>/zh_build/phase5/after/alignment_debug/` (the state Ken heard) and
each song's `vocal/*<id>---vocal.m4a`. #2 is left out: its Genius text is known misplaced, so its
endings say nothing about the snap.

Per song, rebuild what `_run_chinese` wrote: `parse_lines(bundle lyrics.lines)`, the bundle's
`ctc.units` through `fill_untimed` and `line_objects`, the envelope decoded once
(`decode_env_db`), `snap_line_onsets(objs, stem, env)`. Two checks before anything is written:

- **A.** The onset moves equal the bundle's `ctc.onset_snap.snaps`.
- **B.** `generate_ass(objs, PipelineConfig())` is byte-identical to
  `phase5/after/karaoke/<stem>.ass` (line endings as saved).

If A or B fails on any song, stop and report it: the rebuild is not the stage's and no listening
file is valid. Otherwise write `original.ass` (B's output), run `snap_line_ends(objs, stem, env)`,
write `snapped.ass`, and check **C**: everything outside `[Events]` identical, and the events that
differ are the extended lines plus any line whose event bounds follow a neighbour's move (listed,
as the probe's #12 line 32 was).

Saved under `<D: library>/zh_build/phase6/`: `<id>/original.ass`, `<id>/snapped.ass`,
`<id>/extends.json` (the snap's stats, and per extended line: line id, text, last character, its
start, old end, new end, `extend_s`, `to_bound`); `summary.txt` (per song: lines, fired, extended,
to bound, low reference, extension min/median/max, and checks A-C); `LISTEN.txt`:

- **Part A, whole songs.** Per language the two songs with the most extended lines, #4 forced in
  for Mandarin (its 4.78 s extension is the longest). From the sizing that is #4 and #8
  (Mandarin), #12 and #13 (Cantonese); the script picks by the rule and prints its counts. Per
  song: one mpv command playing the video with `snapped.ass`, and an answer line: *better* /
  *same* / *worse* than Phase 5, with times for anything heard.
- **Part B, spots.** About twenty rows from the eleven songs not played whole: the 8 largest
  extensions not to the bound, the 8 largest to the bound, 4 at the median extension; at most 3
  rows per song (take the next one when a song is full). Per row: song, line id, line text, last
  character, old end, new end, `to_bound`, two mpv commands (`original.ass`, `snapped.ass`) with
  `--start` 4 s before the last character's start and `--end` 3 s after the new end, and an
  answer line: *snapped better* / *original better* / *same* / *both wrong*.
- Commands use Windows paths (`D:\shared\pikaraoke-songs\...`, `--sub-file=`), as the probe's
  `LISTEN.txt` did. Its head says plain mpv draws the `.ass` file's own style, not the app's Lato
  override; the timing is what is judged.

Results log entry: the commit, paths, `summary.txt` raw, checks A-C; no verdicts. Stop for Ken's
listen. Phase 7's commits do not depend on Phase 6 and may be built while Ken listens.

**GATE H (pre-registered).** The executor records Ken's calls (Part A per song, Part B per row,
his words) in a Results log entry. Opus reads:

- **H-1, on:** all four songs *better* or *same* and no row *original better* or *both wrong*:
  6.2 turns the end snap on.
- **H-2, mixed:** a song *worse* or any row *original better* / *both wrong*: Opus says what
  those rows share, from `extends.json` (to the bound, extension size, song, language); Ken rules:
  on, on with a stated restriction (such as no extension to the bound), or off. No detector
  tuning in this phase.
- **H-3, off:** no song *better*: the end snap stays off for Chinese lines; an open-issues entry
  at landing.

**6.2 — turn it on** (after GATE H, unless H-3). One commit, `feat(lyrics): end snap on Chinese
lines`. In `_run_chinese`: `snap_line_edges(line_objects, vocal_wav)` in place of
`snap_line_onsets` (onsets then ends on one decode; no heard words, no doubted sources); the
bundle's `ctc` section keeps `onset_snap` (from the result's `onset` stats) and adds `end_snap`
(`n_extended`, `extends`); `long_sweeps` still counted after the snaps (they are inside lines,
which the end snap never touches); the docstring's list of what does not run loses the end snap.
A restriction ruled under H-2 goes in as a keyword argument of `snap_line_ends`, default off, so
the English route is unchanged. Tests (`tests/unit/test_lyric_align.py`): the Chinese branch runs
both snaps on one envelope decode (stubbed envelope), a held last character's `\kf` lengthened in
the written `.ass`, `ctc.end_snap` in the bundle. Self-Review covers it. Existing Chinese songs get
the snap on their next retime; no bulk rerun in this phase.

### Phase 7 — failure flag (rulings 29, 31, 32; GATE C)

**Why.** Every Chinese line gets character times (alignment only), so the Timed tile reads 100%
even when the text does not fit the song (#2 on Genius 425304). Two signals: long sweeps (built,
counted per character, shown only as a sentence) and the CTC confidence `forced_align` computes
(thrown away in `unit_spans`). Commits on the VM, in order; the measurement on the Windows GPU.

**7.1 — long-sweep lines count as not timed.** `feat(lyrics): a Chinese line with a long sweep
counts as unsure`.

- `SongStatus.unsure_lines: int = 0`: the distinct `line` values in the bundle's
  `ctc.long_sweeps` (two sweeps in one line count once). `guessed` adds it. The Timed tile's
  percent, `poor`, the poor list, the Processing row's note (`pipeline_tracker._finished_status`)
  and every list that reads `guessed` follow from that one property; no other reader changes.
- Song page wording (ruling 32), for `method == "ctc"` only: the Timed tile's sub reads
  "%(n)d unsure" in place of "%(n)d guessed"; the Alignment tab's segment label "Unsure" in place
  of "Guessed", and under the count "The other %(guessed)s may not match the singing. Check the
  lyrics." in place of "placed between their neighbours" (`Alignment` gains a `chinese` flag the
  template reads, as it reads `cue`). The long-sweep sentence under the bar stays. The lists
  (poor list, Processing row, library run, pick page) keep "guessed" (ruling 32 covers the song
  page).
- On the sixteen as Phase 5 left them, only #2 changes: its five sweeps sit in lines 17, 18, 19
  and 20 (0-based), 4 of 26 lines (15.4%), over the 15% poor bar by one line. With the probe's
  sheets, #4, #5 and #15 would have one line each, not poor.
- Tests: `tests/unit/test_library_status.py` (#2's shape: sweeps in lines 17, 18, 19, 20, 20 of
  26 give 4 unsure and poor; three lines of 26 not poor; a bundle with no `ctc` section
  unchanged); `tests/unit/test_library_routes.py` or wherever the song page's tiles are tested
  (the Chinese wording on a `ctc` song; a joint song's wording unchanged).

**7.2 — keep the confidence.** `feat(ctc): keep each unit's alignment confidence`.

- `unit_spans` already passes per-frame probabilities (`scores[0].exp()`) to `merge_tokens`,
  whose `TokenSpan.score` is that token's mean probability over its frames. A unit's score is the
  mean of its tokens' scores (a Latin word averages its letters). Each unit comes back as
  `(start, end, score)`, None for a unit with no token; the IPC result and
  `CtcAlignWorker.align` carry it; the stage hands `(start, end)` to `fill_untimed` (unchanged)
  and keeps the scores for the bundle.
- Bundle: `ctc.units` entries become `[start, end, score]`, each rounded to 3 places; None stays
  None. No schema bump: the `ctc` section is new on this branch, and a two-element entry (the
  Phase 5 bundles) reads as no score.
- Tests: `tests/unit/test_ctc_align_worker.py` (a hand-built emission where one unit's token is
  near-certain and another's weak: scores ordered and within 0-1; a two-letter Latin unit gets
  the mean of its letters; a unit with no token None); `tests/unit/test_lyric_align.py` (bundle
  entries carry three values).

**7.3 — the measurement (GATE C).** `feat(zh_build): Phase 7 confidence measurement`:
`scripts/zh_build/confidence.py`, shaped like `probe_equal.py`. Arguments `--library`, `--out`,
`--song-id` (repeatable, for the smoke run). The sixteen ids, languages and Genius ids as a table
in the script, from the Phase 5 per-song table.

- Two texts per song (ruling 31): `genius`, the library bundle's `lyrics.lines` (the script
  checks `lyrics.origin == "genius"` and the Genius id against its table, #2 at 425304, and stops
  naming the song if either differs); `probe`, `zh_probe/sheets/<id>.txt`, non-empty lines (as
  `probe_equal.py` reads it). Stem `vocal/*<id>---vocal.m4a`. One `CtcAlignWorker` per language,
  started once; each song's two texts aligned back to back.
- Per run, the stage's steps before the writer: `fill_untimed`, `line_objects`,
  `snap_line_onsets` (envelope decoded once per song), `long_sweeps`. The end snap is left out: it
  changes neither scores nor sweeps.
- Saved under `--out`: `<id>/<text>.json` (per unit: line, text, start, end, score, None when
  untimed; per line: id, text, units, timed units, mean, min and 10th percentile of its timed
  units' scores, start, end, whether it holds a long sweep); `lines.tsv` (one row per line per
  run: song #, id, language, text kind, line id, units, timed, mean, min, p10, sweep, start, end,
  line text); `runs.txt` (one row per run: song #, id, language, text kind, units, untimed, lines,
  sweep lines, and the song's unit-score mean, median and 10th percentile; then the environment:
  GPU, torch, transformers, dtype, branch and HEAD).
- Smoke on the VM CPU (`--song-id 8NJVNkzhJM4`, #9; fp32, not data), commit, then hand Ken the
  Windows block, app closed:

  ```
  git fetch vm; git checkout -B chinese_build vm/chinese_build
  uv run python scripts/zh_build/confidence.py --library D:\shared\pikaraoke-songs --out D:\shared\pikaraoke-songs\zh_build\phase7
  ```

- Results log entry: commit, paths, `runs.txt` raw; from `lines.tsv` the rows for #2's Genius
  lines 16-21 and #1's Genius lines 27-30, and each run's five lowest-mean lines; no verdicts.
  Stop for the read.

**GATE C (pre-registered; Opus reads, Ken rules).** A cutoff is a per-line aggregate (the mean,
min or 10th percentile of its timed units' scores) and a value; a line under it counts as unsure,
together with 7.1's sweep lines, each line once. Opus looks for a cutoff that:

- **C-1, catches:** #2 on its Genius text is poor (unsure lines at least 15%), and #1's Genius
  lines 28 and 29 (還要多久 我才能在你身邊？ and 等到放晴的那天 也許我會比較好一點, the extra
  lines Ken heard) are under it;
- **C-2, spares:** no other run is poor: the fifteen Genius texts Ken called singable, and the
  sixteen probe sheets (the probe's calls: *as is*, #5 *few bad*).

The read gives the margin (the closest line on each side), and how many unsure lines the cutoff
adds on the fifteen singable Genius texts and on the sixteen probe sheets. If a cutoff passes
both, Opus proposes it and Ken rules the value. If none does, Opus says where the two sides
overlap and Ken rules: sweeps alone, or the song-time-in-sweeps option ruling 29 recorded. The
read notes the scores are fp16 on the Windows RTX A2000, not the production RTX 2060.

**7.4 — the cutoff** (after Ken's ruling). `feat(lyrics): a Chinese line the model is unsure of
counts as unsure`.

- `chinese_timing`: the ruled aggregate and value as one constant, and a pure
  `low_confidence_lines(sheet, scores) -> list[int]` (a line with no timed unit is not counted:
  it is already not timed).
- `SongStatus` applies it when the status is read, so a later change of the value needs no
  reprocessing: `parse_lines(lyrics.lines)` groups the bundle's `ctc.units` scores by line;
  `unsure_lines` becomes the union of sweep lines and low-confidence lines. A bundle with no
  scores, or whose unit count differs from the sheet's (logged), counts sweep lines only.
- The stage logs a warning naming the first such line, as it does for sweeps.
- Tests: the union (a line with both counts once), a bundle with no scores, the value's
  boundary, #2's shape.

**7.5 — i18n.** Regenerate the catalogs (`pikaraoke/_TRANSLATION.md`), its own commit.

**Review due** after 7.4: `/code-review` over Phase 6's and Phase 7's code commits, the
production profile, three finder angles: correctness (the unsure count across sweeps and scores,
old and new bundles, the Chinese wording only on `ctc` songs), simplicity (one property feeds
every poor reader, the score carried once through the worker, the stage and the bundle),
robustness (a two-element `ctc.units` entry, a units-to-lines count mismatch, untimed units' None
scores).

### Phase 8 — the language toggle in the reference look (ruling 33)

**Why.** Phase 2 drew the Mandarin / Cantonese choice as round outline pills (`.lang-pill`,
`custom.css`) with a light-grey picked state, no disabled look and, in the dialog and playlist,
an unnamed group. The UI reference's palette gives a picked choice blue, an outline to actions,
and a two-way choice the segmented toggle. Markup and CSS only: no route, no data, no new
behaviour. Runs on the VM, independent of GATE H and GATE C; best before 7.5 so its catalog
regen covers this phase too.

**The mockup** (open it before writing code): canvas `f426f30c-0cde-4c23-9c33-6d19b9768476`
(https://claude.ai/artifact/X9e4X4QYPitrdWwWuMThbK). Boards: `Main.dc.html` (today's pills, for
comparison), `DialogProposedEmpty` (nothing picked, Queue off), `DialogProposedPicked`
(interactive), `DialogProposedHeld` (after Queue is tapped), `OtherPagesProposed` (pick page,
playlist add). The blue note beside them repeats ruling 33.

**8.1 — the boards into the UI reference.** Move the five boards into the Phone UI reference
canvas (`c524b8e6-c9ec-42ea-bb1d-20a7a3dd6489`) as a section under the Download dialog section
(its `dialogTitle` sits at y 9520, its boards at y 9820): `copy_file` each board under a
descriptive name (`DialogZhNow`, `DialogZhEmpty`, `DialogZhPicked`, `DialogZhHeld`,
`ZhOtherPages`), add a `title1` note and the blue note (fill `blue`, text from the mockup's
`langNote`) to `project/canvas.json` with `edit_version` and `path`, the usual layout (title
~300 px above a row of 390 px boards 470 px apart, the 520 px note to the right of the row) in
free space that covers no other frame or note, then delete the standalone mockup canvas. No
commit (the canvas is not in the repo).

**8.2 — one code commit.** `style(zh_build): the language choice takes the reference toggle`.

- **Shared toggle, disabled look** (`static/phone-rows.css`, after the pressed rule of
  `.sr-toggle`): a disabled toggle button gets `color: var(--dark-text-muted)` and
  `cursor: default`; a disabled pressed one also loses its fill (`background: transparent`) and
  keeps `box-shadow: inset 0 0 0 1px rgb(94 109 111 / 50%)` and its bold, so which one was
  picked still shows. Check the specificity beats `.sr-toggle > :is(a, button)[aria-pressed="true"]`
  (a `button[aria-pressed="true"]:disabled` selector under `.sr-toggle >` does). No other
  `.sr-toggle` disables today, so Browse, Processing and the renamer do not change.
- **Download dialog** (`templates/search.html`):
  - Markup: `#lyrics-language` holds a `<div class="lyrics-label-row">` with
    `<span id="lyrics-language-label">` "Language of the song" (the string already exists; keep
    its `MSG` comment), then `<div class="sr-toggle" role="group"
    aria-labelledby="lyrics-language-label">` with the two buttons: classes
    `lyrics-language-btn` only, `data-language` as today, `aria-pressed="false"`.
  - CSS: delete the `#lyrics-language`, `#lyrics-language-row` and `.lyrics-language-btn` rules;
    add `#lyrics-language .sr-toggle { margin: 0; }`. With no top margin the block sits at the
    section's 12 px gap; Queue keeps its own 8 px.
  - JS: `renderLyrics` sets `aria-pressed` (`String(d.language === lang)`) in place of
    `toggleClass("is-on", …)`, and keeps `.prop("disabled", d.sent)`; `resetDialog` sets
    `aria-pressed="false"` and enables them, in place of `removeClass("is-on")`.
- **Pick page** (`templates/pick_pass.html`): link `phone-rows.css` in the head beside
  `library-pages.css` (its selectors are all class-scoped `.sr-*`/`.pr-*`/`.pin-top`; none is used
  here). `languageChoice` builds `el('div', 'sr-toggle')` with its `role` and `aria-label` as
  today; each button is a plain `el('button', null, label)` with its `type`, `aria-pressed` and
  click as today. CSS: delete `.pp-lang` and `.pp-lang-btn`; add
  `.pp-picker .sr-toggle { margin: 0; background: var(--dark-bg-primary); }`: the picker panel is
  already the toggle's `#282f2f`, so the track goes one step darker (mockup board 5). The pick
  page's own filter chips (`.pp-chip.is-on`, light grey) are older than this branch: leave them.
- **Playlist add** (`templates/playlist.html`):
  - `languageLine`: `el('div', 'sr-toggle pl-lang')` with `role="group"` and
    `aria-label` = a new `T.language: {{ _('Language') | tojson }}` (the msgid exists already,
    from the pick page). `languageButton`: `el('button', null, label)`, `aria-pressed` and click
    as today.
  - CSS: replace `.pl-lang` / `.pl-lang-btn` with
    `.sr-toggle.pl-lang { width: fit-content; margin: -2px 8px 8px 56px; }` and
    `.sr-toggle.pl-lang > button { flex: none; height: 36px; padding: 0 12px; font-size: 14px; }`
    (Now Playing's Karaoke / Off size; it keeps the 56 px line-up with the row's title).
  - `allLanguages`: All Mandarin / All Cantonese are actions, so
    `el('button', 'button pr-btn is-outline', label)`; `.pl-all` keeps its row and may wrap.
- **`static/custom.css`**: delete `.lang-pill` and `.lang-pill.is-on`. After the commit,
  `grep -rn "lang-pill\|is-on" pikaraoke/templates/search.html pikaraoke/templates/playlist.html`
  and `grep -rn lang-pill pikaraoke/` find nothing.
- **Processing's toggle handler** (`templates/processing.html`,
  `$(document).on('click.processing', '.sr-toggle button', …)`): scope the selector to
  `'#pr-pin .sr-toggle button'`. Why: the SPA re-runs a page's script on each visit and Processing
  drops its `.processing` handlers only when it is visited again, so after Processing, a tap on
  any `.sr-toggle` button elsewhere also runs `showTab(undefined)`, which throws at
  `hash.split`; in the dialog it is bound before the dialog's own delegated handler, so the throw
  stops the pick from registering. The new toggles are the first `.sr-toggle` buttons outside
  Processing that a visit can reach after it.

**Checks.** pytest (the suite has no test on these classes; `test_search_render.py` and the
playlist and pick tests must still pass); pre-commit on the changed files. A Playwright check, as
`ui-check` is not on this box: a short harness in `.claude/ui-check/lang_toggle/` built on
`processing_phone/pr_app.py` (main checkout; it imports `now_playing_remote/np_app.py`), stubbing
the YouTube search to return one card with `data-chinese` and `/lyrics_search` to return one
Genius hit. On a 390 px viewport, screenshot and confirm: (1) the dialog with nothing picked
(Queue disabled), (2) Mandarin tapped (blue, `aria-pressed="true"`, Queue green), (3) after
Queue (both buttons disabled, grey labels, Mandarin outlined), (4) the same pick working after
first visiting `/processing` through the SPA (the handler fix), (5) the pick page picker for a
Chinese song (`SEED=1` sample, one song flagged Chinese), (6) the playlist add with two Chinese
rows and the All buttons (the harness's `check_playlist` stub). Compare each against the
mockup's boards; save the screenshots under the harness folder and list their paths in the
Results log.

**8.3 — i18n.** No new msgid (`Language` exists). If 7.5 has not run, its regen covers this
phase; if it has, regenerate the catalogs in a commit of their own only if the extract changes
(the new `playlist.html` reference to `Language` adds a source line to `messages.pot`).

**Self-Review covers it** (styling and markup, one handler selector; no new logic). Relay the
screenshots' paths to Ken.

### Landing

After GATE K and Phases 6, 7 and 8 (rulings 28, 33): copy the code commits onto `dev` in order; pip
install OpenCC into `pik` on the production box (transformers is there from Phase 1; the VM has
both from Phase 3);
Ken regenerates `uv.lock` on Windows. `plans/open-issues.md` on `dev`: the "Mandarin on the joint route breaks" bullet points to
this build; new entries for the English-caption hole (a Chinese song the trigger misses that has a
manual English caption is timed as English with the translation as lyrics; the probe's GATE ZS
read), an "Other"/Hokkien choice (ruling 14), lyric-fit routing as the Chinese set grows (ruling
11), the share of song time in long sweeps as the flag to revisit when more failures appear
(ruling 29), sweeps across a breath inside a Chinese line (Phase 6, if Ken heard them), the end
snap running a short shout over a held backing voice on to the next line's bound (ruling 36: #3
lines 53-54 the only case heard; revisit with more Chinese songs, not by character). In the UI reference canvas, the Phase 8 section's note turns from blue
"Proposed, not built" to gray, built (as the canvas's other built sections read). Retire
`chinese_karaoke` and later `chinese_build` as archive tags (CLAUDE.md).

## Results log

### 2026-12-09 — plan written (Opus 5.5)

Written from the probe plan at `40abf9f8` (rulings 1-25; "Phase 3 write-up", "Rulings 11 and 12",
"GATE ZS read", "The build ruled"), the probe code (`arms.py`, `track.py`, `sheet.py`,
`phase1b_half.py`) and `dev` at `631fb24e` (files named under "What the code has today"). Ken
answered two questions in chat before it was written; rulings 26 and 27 record his answers (both
the recommended option). Two read-only measurements on the sixteen probe tracks (the pilot four
from `zh_probe/phase1/<id>/<arm>.json`, the twelve from `zh_probe/phase2/<id>/<arm>.json`); the
one-off scripts were in the session scratchpad, not saved.

**`generate_ass`'s 10 cs floor with end = next start** (ruling 26). Per song: intervals between
consecutive characters' starts inside a line (starts made non-decreasing as the probe's writer
does), how many are under 0.10 s, and the worst line's drift at its last character from summing
`max(10, round(span cs))` per character (floor and per-word rounding), then from rounding alone.

| song | arm | intervals | under 0.10 s | worst line drift s, floor | worst, rounding only |
|---|---|---|---|---|---|
| `8NJVNkzhJM4` (#9) | Hal | 268 | 0 | 0.00 | 0.00 |
| `DYptgVvkVLQ` (#1) | H | 427 | 17 | 0.42 | 0.00 |
| `RPWDeLqsN0g` (#2) | H | 455 | 8 | 0.22 | 0.01 |
| `qu_FSptjRic` (#11) | Hal | 324 | 2 | 0.06 | 0.00 |
| `7qeShSmmsNg` (#10) | Hal | 498 | 0 | 0.00 | 0.00 |
| `CvKvXNiXQZc` (#13) | Hal | 348 | 0 | 0.00 | 0.00 |
| `IgvDMB5fR-8` (#5) | H | 161 | 0 | 0.00 | 0.00 |
| `JM9rx_hN1Ko` (#7) | H | 272 | 0 | 0.00 | 0.00 |
| `OR-0wptI_u0` (#3) | H | 556 | 38 | 0.16 | 0.00 |
| `RIq7Tz9nYD8` (#8) | H | 498 | 0 | 0.00 | 0.00 |
| `U_EgeFUTbW4` (#15) | Hal | 212 | 1 | 0.02 | 0.00 |
| `UmTB6E5mU5w` (#12) | Hal | 368 | 0 | 0.00 | 0.00 |
| `cPKfUWDmNbo` (#16) | Hal | 310 | 0 | 0.00 | 0.00 |
| `m4nu_F_9dWU` (#6) | H | 212 | 1 | 0.08 | 0.00 |
| `ocDo3ySyHSI` (#4) | H | 271 | 2 | 0.08 | 0.00 |
| `tDw_ULjZWA8` (#14) | Hal | 345 | 0 | 0.00 | 0.00 |
| total | | 5525 | 69 | | |

**Longest sweeps inside a line** (the long-sweep threshold). Gap = next character's start minus
this one's, same line, on the saved JSONs (before any snap). Top three per song as
`gap s (line @ start s)`, and counts over 2, 3, 4 and 6 s.

| song | arm | top three | >2 | >3 | >4 | >6 |
|---|---|---|---|---|---|---|
| `8NJVNkzhJM4` (#9) | Hal | 2.64 (1 @ 24.84), 2.56 (21 @ 177.72), 2.44 (3 @ 40.56) | 3 | 0 | 0 | 0 |
| `DYptgVvkVLQ` (#1) | H | 2.22 (13 @ 97.84), 2.2 (26 @ 195.88), 1.34 (20 @ 153.46) | 2 | 0 | 0 | 0 |
| `RPWDeLqsN0g` (#2) | H | 2.4 (18 @ 201.3), 1.32 (2 @ 60.54), 1.24 (9 @ 113.88) | 1 | 0 | 0 | 0 |
| `qu_FSptjRic` (#11) | Hal | 2.96 (5 @ 44.48), 2.76 (0 @ 19.68), 2.72 (14 @ 103.92) | 5 | 0 | 0 | 0 |
| `7qeShSmmsNg` (#10) | Hal | 1.0 (39 @ 225.88), 0.88 (39 @ 222.84), 0.88 (35 @ 201.48) | 0 | 0 | 0 | 0 |
| `CvKvXNiXQZc` (#13) | Hal | 10.88 (0 @ 0.0), 1.04 (25 @ 129.52), 1.04 (9 @ 47.6) | 1 | 1 | 1 | 1 |
| `IgvDMB5fR-8` (#5) | H | 6.18 (3 @ 32.74), 2.04 (3 @ 30.7), 1.46 (24 @ 190.52) | 2 | 1 | 1 | 1 |
| `JM9rx_hN1Ko` (#7) | H | 2.58 (1 @ 24.76), 2.54 (21 @ 177.7), 2.3 (3 @ 40.56) | 3 | 0 | 0 | 0 |
| `OR-0wptI_u0` (#3) | H | 1.64 (55 @ 168.22), 0.76 (1 @ 34.64), 0.64 (50 @ 157.34) | 0 | 0 | 0 | 0 |
| `RIq7Tz9nYD8` (#8) | H | 0.86 (35 @ 202.26), 0.86 (27 @ 157.5), 0.8 (11 @ 76.74) | 0 | 0 | 0 | 0 |
| `U_EgeFUTbW4` (#15) | Hal | 6.12 (20 @ 199.36), 4.0 (16 @ 170.4), 4.0 (11 @ 119.28) | 13 | 3 | 1 | 1 |
| `UmTB6E5mU5w` (#12) | Hal | 33.64 (0 @ 0.0), 2.48 (13 @ 90.4), 2.44 (40 @ 234.28) | 7 | 1 | 1 | 1 |
| `cPKfUWDmNbo` (#16) | Hal | 2.0 (24 @ 198.4), 1.32 (19 @ 147.56), 1.28 (17 @ 136.44) | 0 | 0 | 0 | 0 |
| `m4nu_F_9dWU` (#6) | H | 1.06 (4 @ 54.5), 1.06 (2 @ 37.14), 1.06 (2 @ 35.78) | 0 | 0 | 0 | 0 |
| `ocDo3ySyHSI` (#4) | H | 12.18 (27 @ 106.9), 2.22 (67 @ 244.26), 2.22 (27 @ 104.08) | 3 | 1 | 1 | 1 |
| `tDw_ULjZWA8` (#14) | Hal | 1.68 (15 @ 137.56), 1.6 (24 @ 181.12), 1.6 (13 @ 122.96) | 0 | 0 | 0 | 0 |

#12's and #13's line-0 gaps are the first character pinned to 0.00 s, which the onset snap fixes
(probe snap entry); with those gone, the gaps over 4 s are #5's 6.18, #4's 12.18 and #15's 6.12.

**Other checks.** Hugging Face API, 2026-12-09: the revisions and file sizes in "The models".
VM `pik` packages and PyPI versions as under "What the code has today"; `which uv` finds nothing
on the VM; `fc-list` on the VM lists Noto Sans CJK (`NotoSansCJK-Regular.ttc`).

### 2026-12-09 — Phase 1 fit reading on the production box (Sonnet 5.5)

Script `scripts/zh_build/fit_reading.py`, commit `40ca4ec6`. Results:
`/home/ken/pikaraoke-songs/zh_build/phase1/20261209-171632/` (`fit_reading.json`, `fit_reading.txt`);
the TSV below is `fit_reading.txt` unedited. Raw rows, no verdicts.

**Setup as run.** The checkout here is `/home/ken/projects/pikaraoke` (branch `chinese_build` is
checked out in it, so no worktree was added; the installed editable `pikaraoke` is that checkout).
The remote here is `origin` (same GitHub repo); there is no `gh-ssh` remote on this box, and
`origin/chinese_karaoke` is there for the probe code. PiKaraoke was closed and
`nvidia-smi --query-compute-apps` listed no process before the run. pip, into `pik`:

```
Successfully installed click-8.5.1 hf-xet-1.8.2 httpcore2-2.18.1 httpx2-2.18.1 huggingface-hub-2.6.0 idna-3.21 kernels-0.19.1 safetensors-0.8.0 tokenizers-0.23.3 tomlkit-0.15.3 transformers-5.27.0 truststore-0.10.5
```

It replaced huggingface_hub 1.8.0 and tokenizers 0.22.2 (the two the install's tail shows
uninstalled); `pip check` finds no broken requirements. Nothing in `pikaraoke/` imports
`huggingface_hub` or `transformers`. torch 2.11.0+cu126, torchaudio 2.11.0, numpy 2.4.4.

**Test runs.** Two `--clip-s 30` smoke runs in the session scratchpad (the first downloaded 3.7 GB
into `models/zh-align/`, 151 s); every step `ok`; their numbers are not data. Vocabulary check on the
weights-only folders (`AutoProcessor`, `AutoConfig`, CPU), the Hub's file lists at the pinned
revisions showing the same files the folders hold (H: `config.json`, `preprocessor_config.json`,
`special_tokens_map.json`, `vocab.json`, weights; Hal the same plus training leftovers; neither repo
has `tokenizer_config.json` or `added_tokens.json`):

| lang | processor | `vocab.json` entries | `get_vocab()` | `config.vocab_size` | blank (`pad_token_id`) | single-Han entries |
|---|---|---|---|---|---|---|
| zh (H) | `Wav2Vec2Processor` | 3503 | 3503 | 3503 | 0 | 3439 |
| yue (Hal) | `Wav2Vec2BertProcessor` | 2697 | 2699 (adds `<s>`, `</s>`) | 2699 | 2696 | 2635 |

**The reading** (command run from `/home/ken/projects/pikaraoke`, the script in this checkout):

```
/home/ken/miniconda3/envs/pik/bin/python scripts/zh_build/fit_reading.py \
    --library /home/ken/pikaraoke-songs --out /home/ken/pikaraoke-songs/zh_build/phase1
```

Song picked by the script: `A-Lin - 幸福在歌唱 (Happiness Is Singing)---jeRu6h4XbUU.mp4`. Used-MB
columns are `nvidia-smi` on the whole card (6144 MB); `stem_mb`, `whisper_mb`, `ctc_mb`, `parent_mb`
are the per-process figures from `--query-compute-apps` at the reading. The display here is on the
integrated GPU (`Xorg` holds 4 MiB on the RTX 2060 at baseline); mpv reported `vo gpu-next` and
`time-pos` 4.875 s after its 5 s settle, with the card's used MB unchanged at 6.

```
step	status	seconds	device_used_mb	device_peak_mb	device_samples	stem_mb	whisper_mb	ctc_mb	parent_mb	other_mb	torch_alloc_mb	torch_reserved_mb	frames	nonfinite	message
download	ok	0.11		6	4										fetched 0 bytes
baseline	ok	0.02	6	6	2	0	0	0	0	0					
mpv	ok	5.14	6	6	166	0	0	0	0	0					vo gpu-next, time-pos 4.875
stem_job	ok	68.58	1043	2199	2444	1034	0	0	0	0					
whisper_start	ok	10.48	4231	4231	353	1034	3188	0	0	0					
whisper_job	ok	17.32	4281	4453	641	1034	3238	0	0	0					
whisper_stop	ok	1.03	1043	4281	40	1034	0	0	0	0					
ctc_load zh	ok	8.09	1751	1751	284	1034	0	708	0	0	609	624			vocab 3503 blank 0
ctc_align zh	ok	2.51	2261	2261	94	1034	0	1218	0	0	1057	1108	13999	0	synthetic text 448 characters
ctc_exit zh	ok	1.22	1043	2261	50	1034	0	0	0	0					
ctc_load yue	ok	7.06	2291	2291	232	1034	0	1248	0	0	1161	1164			vocab 2699 blank 2696
ctc_align yue	ok	6.1	2943	2943	222	1034	0	1900	0	0	1749	1790	7000	0	synthetic text 448 characters
stem_beside yue	ok	61.97	2943	4139	2135	1034	0	1900	0	0					
ctc_exit yue	ok	1.08	1043	2943	39	1034	0	0	0	0					
whisper_restart	ok	11.05	4231	4231	351	1034	3188	0	0	0					

# gpu: NVIDIA GeForce RTX 2060, driver 580.196.07, 6144 MB
# python: 3.11.15
# torch: 2.11.0+cu126 (CUDA 12.6)
# transformers: 5.27.0
# huggingface_hub: 2.6.0
# PYTORCH_CUDA_ALLOC_CONF: expandable_segments:True
# pikaraoke: /home/ken/projects/pikaraoke/pikaraoke/__init__.py, chinese_build @ 40ca4ec6
# models_dir: /home/ken/projects/pikaraoke/models
# models: zh jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn@99ccb273 1217.2 MB (pytorch_model.bin, 0.02 s frames); yue alvanlii/wav2vec2-BERT-cantonese@5644c5d6 2321.2 MB (model.safetensors, 0.04 s frames)
# song: /home/ken/pikaraoke-songs/A-Lin - 幸福在歌唱 (Happiness Is Singing)---jeRu6h4XbUU.mp4 (280.0 s audio)
# clip_s: None
# mpv: on
# noto_sans_cjk: ['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc: Noto Sans CJK JP:style=Regular', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc: Noto Sans CJK HK:style=Regular', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc: Noto Sans CJK KR:style=Regular', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc: Noto Sans CJK SC:style=Regular', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc: Noto Sans CJK TC:style=Regular', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc: Noto Sans CJK JP:style=Bold', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc: Noto Sans CJK KR:style=Bold', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc: Noto Sans CJK HK:style=Bold', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc: Noto Sans CJK TC:style=Bold', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc: Noto Sans CJK SC:style=Bold']
```

### 2026-12-09 — GATE F read (Opus 5.5)

Read against GATE F as pre-registered (Phase 1), on the rows in the entry above
(`/home/ken/pikaraoke-songs/zh_build/phase1/20261209-171632/fit_reading.txt`, script `40ca4ec6`).
Total 6144 MB; limit total − 256 = 5888 MB.

| check | rows | status | figure | bar | result |
|---|---|---|---|---|---|
| F-1 zh | `ctc_load zh`, `ctc_align zh` | ok, ok | device peaks 1751, 2261 MB | ≤ 5888 MB | pass |
| F-1 yue | `ctc_load yue`, `ctc_align yue` | ok, ok | device peaks 2291, 2943 MB | ≤ 5888 MB | pass |
| F-2 | `stem_beside yue` | ok | device peak 4139 MB | ≤ 5888 MB | pass |
| F-3 | `whisper_restart` against `whisper_start` | ok | `whisper_mb` 3188 against 3188, difference 0 | within 150 MB | pass |

**Outcome, as pre-registered.** F-1 and F-3 pass for both languages: Phase 3 builds `GpuRoom` as
designed. F-2 passes: invariant 6 holds as written. Back-to-back Chinese songs keep whisper
stopped, and a same-language CTC worker stays loaded through the next song's stem separation; the
Chinese branch does not release it after its align.

**What the pass rests on** (from the rows; no new runs):

- The CTC peaks are not a polling artefact. The child's per-process MB at each reading sits above
  its torch reserved peak (load 624 → 708 and 1164 → 1248; align 1108 → 1218 and 1790 → 1900): the
  allocator still held its high-water mark when read. The separation's rise is polled only (one
  sample about every 29 ms); over what was resident it rose 1156 MB in `stem_job` and 1196 MB in
  `stem_beside`.
- Hal was read in `stem_beside` at 1900 MB, its post-align state (the allocator cache kept), not
  its 1248 MB after load, so F-2 saw the state the worker is in after a real align. H's post-align
  figure is smaller (1218 MB), so a Mandarin run has more room.
- The emission goes to the CPU window by window (`_chunked_emission`, `.cpu()` per window), so the
  align peak does not grow with song length; the 280 s song is not a ceiling on memory.
- mpv used nothing on the RTX 2060: the display runs on the integrated GPU (`Xorg` 4 MiB on the
  2060 at baseline, the `mpv` row unchanged at 6 MB). Every peak assumes the display stays there.
  F-2 leaves 1749 MB under the limit.
- fp16 gave no non-finite values in either emission (`nonfinite` 0; 13999 frames H, 7000 Hal).

**Price of a Chinese song** (seconds, from the rows). The song is 280 s; align seconds scale with
length (one emission window per 30 s). The model files are on a SATA SSD (`/dev/sda`,
non-rotational); the loads ran just after two smoke runs had read the same files, so they may have
come from the page cache, and a first load after a reboot may be slower.

| | Mandarin (H) | Cantonese (Hal) |
|---|---|---|
| stop whisper (`whisper_stop`) | 1.03 | 1.03 |
| load (`ctc_load`) | 8.09 | 7.06 |
| align (`ctc_align`) | 2.51 | 6.10 |
| first song of a run: stop + load + align | 11.63 | 14.19 |
| each further song, same language (invariant 6): align only | 2.51 | 6.10 |
| switching into this language inside a run: other model's exit + load + align | 1.08 + 8.09 + 2.51 = 11.68 | 1.22 + 7.06 + 6.10 = 14.38 |
| once per run, at its end: `ctc_exit` + `whisper_restart` | 1.22 + 11.05 = 12.27 | 1.08 + 11.05 = 12.13 |

For scale, from the same rows: the separation every song pays is 61.97 s (`stem_beside`, stem
model already loaded); the de-reverb gate's whisper call alone, which a Chinese song skips, is
17.32 s (`whisper_job`). The end-of-run restart falls on idle time unless an English song is next
(invariant 5).

**Noto Sans CJK** (the environment's `noto_sans_cjk` line). Installed on the production box:
`/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc` and `NotoSansCJK-Bold.ttc`, each with the
SC, TC, HK, JP and KR families. The Bold face is there for the playback style's Lato Bold to fall
back to, so ruling 15's "the font needs no work" holds on this box, as does `text_fit.WIDE_EM`
(which assumes Noto Sans CJK is the fallback). One read-only check beyond the rows (session shell,
`LANG=en_US.UTF-8`): `fc-match -s 'sans-serif:outline=true'` ranks `Noto Sans CJK JP` first of the
CJK families, and `fc-match 'sans-serif:charset=5e78:weight=bold'` (幸) gives
`Noto Sans CJK JP:style=Bold`. libass's fallback walks the same `sans-serif` list (without the
locale's language), so this is a close reading, not the app's own pick: the box will likely draw
the Japanese glyph forms "Out of scope" names. Phase 5 notes it if Ken sees it, as planned.

### 2026-12-09 — Phase 2 built on the production box (Sonnet 5.5)

Seven commits on `chinese_build`, `50f3fc6b..efd38980`; suite 5993 passed (from 5884 at the
start of the phase's first full run). Run on the production box rather than the VM: nothing in
Phase 2 touches CUDA or a model. Pages driven with the `ui-check` skill (fake jobs) and Playwright
route stand-ins for YouTube and Genius answers.

| # | Commit | What |
|---|---|---|
| 1 | `10938d1d` | `chinese_text.py` (`title_triggers`, `is_chinese_text`, `LANGUAGES`), `songs.language`, `SongManager.get_language` / `set_language` |
| 2 | `baf4bc3f` | `ChinesePickNeeded`, fetch and align guards, `chinese_pick_needed` event, reason `chinese`, source `library`, `SongStatus.chinese_lyrics`, startup listing, `language` through `run_one_async` |
| 3 | `74719c20` | pick page: language choice, no Transcribe for a Chinese song; saving sets the language and queues (download by choice file, processed song by `repair`) |
| 4 | `1802708b` | Song Info Language row; `LibraryTools.set_language`, `POST /song_info/language` |
| 5 | `94cc453b` | download dialog: `data-chinese` on the card, `/lyrics_search` flags, `/lyrics_select` `language`, copied to the row on download |
| 6 | `7cdea716` | playlist add: `check_playlist` flag, per-row choice, All Mandarin / All Cantonese, Add waits |
| 7 | `efd38980` | i18n catalogs, 12 new msgids |

**Where the build differs from the design text above** (each is in the code and its tests):

- **Card flag.** The video's trigger rides each search card as `data-chinese` (`SearchRow.chinese`),
  as well as in `/lyrics_search`'s `chinese`. Why: the dialog shows the caption shortcut as soon as
  the caption check passes, whether or not Genius has answered; with the flag only in the Genius
  answer, Queue could be tapped on a Chinese video's captions first. `/lyrics_search` also flags
  each hit; a typed search takes `video_title` so a kana in the title still vetoes.
- **Hit trigger.** The pick page and the dialog ask the language when the selected hit is flagged.
  The server does not require a language for a hit-triggered pick (the backstop catches Chinese
  lyrics with none). A listed song's own trigger (reason `chinese`, or a Han file name with no
  kana) is enforced by `pick_lyrics`.
- **Listing.** A job stopped by `ChinesePickNeeded` emits `chinese_pick_needed`; `LibraryTools`
  lists the song and then emits the existing `needs_pick`, so the tracker row and a held queue item
  reuse that path. A song not listed yet gets source `library` when its state is `ready`, else
  `download`. The startup listing (source `library`) emits nothing, so a song in the queue is not
  held. Processing rows say why through `pick_reason` (tracker rows) and `reason` (database rows).
- **Song page.** A change reuses only a Genius pick or a custom text sheet (`seed` origin
  `genius` or `custom`); a caption, LRCLIB or movie-subtitle song, or an unprocessed one, is listed
  with reason `chinese`. A queued retime drops the song from the pick list; a failed queue puts the
  old language back. The regen's label is `Regenerate`.
- **Playlist.** The language waits in memory (`_playlist_languages`) beside `_playlist_ids`; the
  add refuses a language that is not one before queueing anything. The info line on Add playlist
  that says a real-lyrics caption is processed right away is unchanged and wrong for a Chinese
  song (it always waits).

**Not done here, by plan:** the model-download calls at the four pick points (Phase 3, commit 1).
Until then a song with a language and Chinese Genius lyrics goes down today's route.

**ui-check reads** (pages, not a real job): pick page on a Chinese `library` entry, a Han-named
`no_caption` entry and an English entry: language chips only on the first two, Transcribe only on
the third, Use pick off until a hit and a language, language saved as `yue` in the database. Song
Info: Language row on Chinese lyrics only; Mandarin on a Genius song queued, Cantonese on a caption
song listed. Dialog (stand-in answers): Chinese card has no caption view, no YouTube group, Queue
off until a language, posted choice carried `language: zh`; English card unchanged
(`mode: srt`); an English video with a Chinese hit asked for the language once that hit was
selected. Playlist (stand-in check): Add off until both ticked Chinese rows had a language, All
Cantonese set both, an unticked row dropped out of the requirement, the add carried `language`
for the Chinese row only.

### 2026-12-09 — Phase 2 review and fixes (Opus 5.5)

`/code-review high 50f3fc6b..efd38980`, production profile, the plan's three finder angles.
10 findings (7 Important, 3 Nit); all survived the profile; all fixed in one commit, `1267ba93`.
Suite 6009 passed (from 5993); pre-commit clean on the changed files. Each new test for #1, #3 and
#7 was run once against the code with its fix reverted and failed.

| # | Finding (review's words, short) | Fix |
|---|---|---|
| 1 | Repair/reset of a Chinese song wipes outputs, then stops for a pick: no karaoke while it waits | `snapshot_lyric_files(song, reset=True)` also snapshots `reset_files(song)` (what the per-song wipe deletes); `_run_regen` takes it for a reset job, so any unfinished reset regen puts them back |
| 2 | CLI regen never passes the stored language: every Chinese song fails | `run_one(..., language=)`; `run_jobs(..., language_of)` in `regen_alignment_bundles.py` and `backfill_artifacts.py`, given `KaraokeDatabase().get_language` |
| 3 | Pick on a processed song with state `skipped` takes the download path and is dropped | `_is_processed`: `file_status(...) != NOT_PROCESSED` (bundle or `.ass` on disk), in `_queue_pick` and `_on_chinese_pick_needed` |
| 4 | Startup-listed Chinese songs can't be renamed | `pick_blocks_rename` (source not `library`) replaces `is_waiting_for_pick` in `song_change_refusal`; the rename route calls `song_renamed(old, new)`, which moves the entry |
| 5 | Typed Genius search on the pick page drops the kana veto | `libraryPages.geniusParams` sends `video_title: start.file_title` with `q` (Repair's box too) |
| 6 | Genius outage sends a fully picked Chinese song back to the pick list | `GeniusUnavailable` with a language raises `RuntimeError` ("Retry when Genius answers"); the choice file stays |
| 7 | A failed/cancelled playlist download's language attaches to a later download | `download_error` / `download_cancelled` drop the video's `_playlist_ids` and `_playlist_languages` entries |
| 8 | `set_language` repeats the reuse test | `is_genius_reuse(plan) or is_custom_plan(plan)` |
| 9 | Third copies: library walk, pill CSS | `_library_songs(in_list)` shared by `songs_in_list` and the start check; `.lang-pill` in `custom.css`, each page keeps its sizing |
| 10 | Four docstring lines over 100 | Three wrapped; `routes/search.py:268` is 99 characters (the arrow is multi-byte) |

**Where the fixes differ from the review's suggestions:**

- **#1** restores on any unfinished reset regen (error, cancel, pick stop), not only the pick stop,
  and does not check the language before the wipe: a caption plan's text is only known after the
  wipe, and a check there would be a third copy of the trigger rule. Files a failed run newly
  created (not in the snapshot) stay.
- **#2** also fixes `backfill_artifacts.py`, which had the same `run_one` call.
- **#4** moves the needs-pick entry only. A regen that stopped for a pick (source `library`) also
  has a tracker row under the old path, which stays as it is after a rename.

**Supersedes in the Phase 2 entry:** "Listing": a song not listed yet gets source `library` when it
is processed by its files (`_is_processed`), not when its state is `ready`.

**Still true after the fixes:** the CLI's `--reset` wipes the selected outputs up front, so a
Chinese song with no language picked fails its run and is left without karaoke (the backup holds
it), as any failed song there is.

### 2026-12-09 — Phase 3 built on the production box (Sonnet 5.5)

Six commits on `chinese_build`, `27a30ccd..5ca58bec`; suite 6103 passed (from 6009 at the start of the phase). Run on the production
box, not the VM: it has the GPU, `transformers` (Phase 1), the models in `models/zh-align/`, and
the probe's pilot four under `/home/ken/pikaraoke-songs/zh_probe/` (JSONs and sheets for #1, #2,
#9, #11 only). OpenCC 0.1.7 installed into `pik` with pip. `uv.lock` is not regenerated: Ken runs
`uv lock` on Windows (`transformers`, `huggingface_hub`, `opencc-python-reimplemented` added to
`pyproject.toml` and `requirements.txt`).

| # | Commit | What |
|---|---|---|
| 1 | `27a30ccd` | `chinese_models.py` (the table, `is_ready`, `status`, `request_download`), called at `/lyrics_select`, `add_playlist`, `pick_lyrics`, `set_language`; `MODELS_DIR` public in `config.py`; conftest stops tests starting a real download |
| 2 | `c7aa3431` | `CtcAlignWorker`; `_ipc.redirect_stdio_to_pty` replaces the copy in each of the three workers |
| 3 | `1888354d` | `chinese_timing.py`: `split_units`, `parse_lines`, `fill_untimed`, `line_objects`, `long_sweeps` |
| 4 | `3793cb0b` | stage Chinese branch, `GpuRoom`, `ProcessingManager` wiring, bundle `ctc` section, `SongStatus.long_sweeps`, song page route line and warning |
| 5 | `3668000b` | CLI tools skip Chinese songs (`library_status.is_chinese_song`, `CHINESE_SKIP`) |
| 6 | `5ca58bec` | i18n catalogs, 2 new msgids |

**Where the build differs from the design text above:**

- **Model-ready wait.** In `LyricAlignStage._wait_for_model`, just before the Chinese branch's
  `for_chinese`, not a stage ahead of the fetch stage. Why: the stage knows by then that the
  lyrics are Chinese text, so a Japanese song with a needless pick (ruling 27) never waits for or
  fails on a model it does not use; and the download overlaps the separation. Cost: a song held for
  a failed or absent download is listed (`ChinesePickNeeded`) after its separation, and the pick
  repeats it. The Processing row does not say the job is waiting; the log does.
- **`GpuRoom`** has `release_if_idle` (the loop's empty pass, only when a CTC model holds the
  card) beside `for_chinese`, `for_whisper`, `recover`, `stop`. `ProcessingManager.stop` stops the
  CTC worker before the orchestrator stops whisper.
- **`SCHEMA_VERSION` stays 12.** A bump marks every song "behind" in `library_status`; `ctc` is
  documented in `alignment_capture.py` as additive.
- **Stage without a room** (CLI): a Chinese song with a language takes the normal route with a
  warning; the CLI tools skip such songs first when their bundle's lyrics are Chinese.
- **Third copy left alone.** `CtcAlignWorker`'s start/stop/kill/job loop is a third near-copy of
  the whisper and stem workers' lifecycle; only the PTY redirect was extracted.
- **Line object `source`** is `ctc`; `snap_line_onsets` is called with no heard words and no
  doubted sources. Debug `ctc.onset_snap` keeps `n_snapped`, `snaps`, `bailed` only.
- **Writer unchanged.** The `.ass` still has the writer's spaces between words and 10 cs floor
  until Phase 4 (visible in the first run's output below).

**Checks** (`/home/ken/pikaraoke-songs/zh_build/phase3/`; script `scripts/zh_build/probe_equal.py`).

Same timing as the probe, worker on CPU fp32 (`CUDA_VISIBLE_DEVICES=` empty), the probe's confirmed
sheet, each unit's start against the probe's Phase 1 JSON after the same untimed fill; a unit is
listed when its start differs by more than half a frame:

| song | arm | units | untimed by the model | probe notes | units differing | load s | align s |
|---|---|---|---|---|---|---|---|
| #1 `DYptgVvkVLQ` | H | 467 | 4 | 4 | 0 | 3.9 | 66.1 |
| #9 `8NJVNkzhJM4` | Hal | 290 | 3 | 3 | 0 | 4.4 | 103.0 |

Same snap as Ken heard: probe JSONs built into line objects, `snap_line_onsets` on the library's
vocal stem (`snap_check.txt`). Only the pilot four are on this box, so the #12 and #13 lines of the
probe's snap entry are not checked here (VM or Windows library).

| song | arm | lines | lines moved (line, old start s, new start s) | long sweeps after the snap |
|---|---|---|---|---|
| #1 | H | 40 | 13: 97.84 to 99.48 | none |
| #2 | H | 24 | none | none |
| #9 | Hal | 22 | none | none |
| #11 | Hal | 35 | none | none |

One song through the stage: #9, language `yue`, its Genius lines from the library bundle, its
vocal stem decoded to wav, a scratch folder (`stage_cpu/`, `stage_gpu/`), `GpuRoom` with the real
worker classes.
- CPU (`CUDA_VISIBLE_DEVICES` empty, whisper never started): `lyric_method` `genius+ctc`; `.ass` and
  `.srt` written; bundle `method_used` `ctc`, `ctc` section: 290 units, 3 untimed, no long sweeps,
  `onset_snap.n_snapped` 0; `output_summary` 22 lines, 22 with words, first start 16.56 s, last end
  181.72 s. First event: `Dialogue: 0,0:00:15.75,0:00:23.11,...{\k80}{\kf24}若 {\kf24}這 ...` (a
  space after each character: the old writer). Log: `stage_cpu.log`.
- GPU (fp16, real whisper worker started first; `nvidia-smi` used MB): with whisper 3197; after the
  Chinese song, whisper not alive, CTC worker alive, 1305; after `for_whisper()`, whisper alive, no
  CTC worker, 3197. Log: `stage_gpu.log`.

**Not run:** the Phase 3 review (due); the VM-only parts of the plan's checks (#12, #13 snap lines);
the pick-point download calls and the model-ready wait were tested with mocks only, never with a
real Hub download in the app; no job went through a running `ProcessingManager` (Phase 5 does).

### 2026-12-09 — Phase 3 review and fixes (Opus 5.5)

`/code-review high 5ca58bec^..3d505074` (code range `27a30ccd..3668000b` plus the i18n commit),
production profile, three finder angles (correctness, simplicity, robustness). 10 findings (4
Important, 1 pre-existing, 5 Nit); all survived the profile. Ken approved the triage: 8 fixed in
four commits `a46aa8e3..63e65d68`, 2 logged in `plans/open-issues.md` (`b3b24084`). Suite 6107
passed (from 6103: 8 tests added, 4 removed with the code they covered); pre-commit clean on the
changed files. The test for #1 was run once against the code with its fix reverted and failed with
the review's error (`window frame counts differ: [1500, 1499, 0]`).

| # | Finding (review's words, short) | Triage | Fix |
|---|---|---|---|
| 1 | Stem running just past a 30 s mark: second-to-last window one frame short, song fails | Critical | `chunked_emission`: a tail shorter than `CONTEXT_S` joins the window before it (whose input already reached the song's end); `a46aa8e3` |
| 2 | `is_chinese_song` reads the old bundle: a Chinese song with no bundle, or an old non-Chinese one, is whisper-timed by the CLI | Worthwhile (Ken: language alone) | `is_chinese_song` removed; both tools skip on `language_of(song)`; `d2f5afdf` |
| 3 | Backfill skips a Chinese song missing only its stems | Easy | skip only when KARAOKE or SUBTITLES is missing; `d2f5afdf` |
| 4 | A line with no Han character and no ASCII word vanishes from the screen | Worthwhile (Ken: cheap option) | `chinese_timing.unshown_lines`; stage warning, bundle `ctc.unshown_lines`, `SongStatus.unshown_lines`, Song Info flagged note; `dae13ecd` |
| 5 | Parent and child both drain the cancel pipe after a job: a late cancel can block the parent forever (copied from WhisperWorker) | Worthwhile, pre-existing | logged in open-issues, with #9 |
| 6 | Song Info warns "No LRCLIB match was found." on every Chinese Genius song | Easy | `lrclib_state` is `n/a` for `method == "ctc"`; LRCLIB tile "not used for Chinese songs"; `dae13ecd` |
| 7 | Chinese route leaves `ytasr` set: bundle says the caption was used, regen seeds it | Easy | `_run_chinese` pops it; `dae13ecd` |
| 8 | `Optional[...]` hints in `ctc_align_worker.py` | Easy | `X \| None`; `a46aa8e3` |
| 9 | Worker lifecycle is a third near-copy | Worthwhile | logged in open-issues: its own commit, touches the whisper and stem workers |
| 10 | A cancel during the model swap is held until the swap ends | Easy | `_check_cancelled(ctx)` before `for_chinese` and inside `_room_for_whisper`; `dae13ecd` |

**Where the fixes differ from the review's suggestions:**

- **#2** drops `run_one(..., language=)` from both tools (added in Phase 2 fix #2): every lyric
  run it reached is now skipped first, and a stems-only run has no lyric stage. The two tests of
  that hand-off went with it. A song with a needless pick (ruling 27: language set, non-Chinese
  lyrics) is now skipped by the CLI too; the app times it the normal way.
- **#4** flags only, as Ken chose; no placeholder timing. Song Info shows one note under the bar,
  so a song with both unshown lines and long sweeps shows the unshown-lines note.
- **#10** checks only before the swap. After it, `_model_call`'s activity already raises on a
  cancel that arrived during the swap; the swap itself still cannot be interrupted.

### 2026-12-11 — Phase 4 built on the VM (Sonnet 5.5)

Code `892c35d0`. `generate_ass` splits into `_spaced_karaoke_text` (English, unchanged) and
`_cjk_karaoke_text` / `_one_row_scale` for lines marked `cjk`. The playback size (66, bold) now
lives in `lib/tv/fonts.py` as `KARAOKE_PLAYBACK_PX`; `KARAOKE_STYLE_OVERRIDES` is built from it, so
the writer reads one constant without importing libmpv. Suite 6112 passed (from 6107: 5 tests
added); pre-commit clean on the changed files. English output checked byte-identical to the
pre-change writer on 200 random lines (gaps, overlaps, sub-10 cs words).

**Same-sweeps check** (`zh_build/phase4/sweep.py`): each of the sixteen probe JSONs built with
`parse_lines` + `line_objects` (the probe's saved sheet and units), written by the build's
`generate_ass`, every `\kf` compared with the probe's saved `.ass` (H or Hal, whichever the
probe wrote for that id).

| set | runs | characters | `\kf` mismatches |
|---|---|---|---|
| phase1 (pilot four) | 4 | 1595 | 0 |
| phase2 (twelve) | 12 | 4517 | 0 |
| total | 16 | 6112 | 0 |

**Render** (libmpv, vo x11, minimized 1920x1080 on `DISPLAY=:10.0`, `KARAOKE_STYLE_OVERRIDES`
applied, a plain dark background clip; `render.py` beside the shots): the widest line of #1, #3
and #11, mid-sweep. Glyphs drawn, no added spaces, one row each. No line in the sixteen sheets is
wider than the 1820 px room (widest 1509 px, #2), so the shrink never fires on real data; a
synthetic 43-character line (`synthetic_long_line_shrunk.png`) got `\fscx71\fscy71` and drew on
one row. Caveat: the harness did not set mpv's `sub-fonts-dir`, so the Latin parts (`Baby`, `Oh
yeah`) fell back to a non-Lato font and the shrunk line's drawn width (about 1400 px) is not a
verdict on the `text_width` estimate; the real player loads Lato.

Shots: `<D: library>/zh_build/phase4/` (`zh_1_longest.png`, `zh_3_longest.png`,
`zh_11_longest.png`, `synthetic_long_line_shrunk.png`).

### 2026-12-11 — Phase 5 prepared (Sonnet 5.5)

Ken's pick: the sixteen go in through the branch's download dialog, run on the Windows GPU (not the
production box). Deviation from the phase text: the listen then covers fp16 on the Windows card and
Windows fonts, not the 2060 and production fonts (ruling 21's consequence goes unchecked); GATE K
should say so. `uv.lock` is not regenerated (Ken's job on Windows; `uv run` will relock).

Listening sheet: `<D: library>/zh_build/phase5/listening-sheet.md` (VM:
`/home/ken/shared-drives/D:/Shared/pikaraoke-songs/zh_build/phase5/`). Per song: video id, language,
the Genius page to pick (preselect or rank 1, with its Genius id, from the GATE ZS read's table),
the probe call, the long-sweep warning expected (#4 12.18 s, #5 6.18 s, #15 6.12 s; none elsewhere),
and where the Genius text differs from the probe's sheet (#1, #2, #4, #5, #13, #15). A blank column
for Ken's calls. Stopped at GATE K: no verdicts.

### 2026-12-11 — Phase 5 run on the Windows GPU (Opus 5.5 guiding, Ken running)

Ken ran the branch app on the Windows box from the main clone (`C:\temp\Github\pikaraoke`,
`chinese_build` at `3a25e577`), on a copy of the app's data (`APPDATA=C:\temp\p5\appdata`), library
`D:\shared\pikaraoke-songs`. Evidence under `<D: library>/zh_build/phase5/`: `env.txt`,
`nvidia-smi.csv`, `app.log`, `before/` (the sixteen's bundles, `.ass` and `.srt` files as they were
before this run: 16, 16, 31), `after/` (the same after it: 16, 16, 32, #2 now has a
`.srt.generated`; bundles and `.ass` byte-identical to the library's at copy time, all sixteen
bundles with a `ctc` section). Screenshots are three PNGs directly in `zh_build/phase5/` (no `shots/` folder): `sunny day.png` (#1), `nunchucks.png` (#3), `tornado.png` (#2, a paused frame with one line, 沒有妳以後 我靈魂失控 黑雲在降落 我被它拖著走, on one row mid-sweep). Ken's note: he switched the third shot from the planned #11 to Tornado (#2) because the probe lyrics had longer lines. Ken's calls are in the table below.

**Where the run differs from "Phase 5 prepared":**

- **Route.** The sixteen were already processed on Windows (2026-11-19 to 11-26: fourteen from
  Genius, #2 from its English YouTube caption, #5 from an LRCLIB auto `.srt`), so they went in
  through the pick page, not the download dialog. A pick on a processed song runs as a lyrics
  repair on the existing stems: no stem separation ran, so invariant 6 (a CTC model resident
  through the next separation) and the model-ready wait during a separation were not exercised.
  The Genius ids recorded in the fifteen old bundles equal the sheet's picks.
- **#2 (龍捲風)** was not listed at start (English caption lyrics), and its song page shows no
  language row. Route taken: Repair lyrics with Genius 425304; the job stopped at the lyrics fetch
  with "Needs a Chinese pick" (10:37:16) and listed the song; the pick page then timed it in
  Mandarin (10:37:58).
- **`requires-python`.** `uv lock` failed: transformers 5.27 needs Python 3.11 and the project
  admitted 3.10. Fixed in `3a25e577` (`requires-python`, pyright, pylint, three workflows to 3.11).
  `uv.lock` regenerated on Windows, not committed.
- **Model download.** Fetched before launch (both `ready`). The first command called
  `chinese_models._download` directly and raised `KeyError: 'zh'` after the Mandarin download
  finished (no `_pending` entry); rerun through `request_download`. Not an app path.
- **A-Lin** (`jeRu6h4XbUU`, Phase 1's fit-reading song) was listed by the start-up Chinese check;
  not picked, files unchanged.

**Environment** (`env.txt`):

| item | Windows run | production box (Phase 1) |
|---|---|---|
| GPU | NVIDIA RTX A2000, 6138 MiB, driver 581.80, WDDM | RTX 2060, 6144 MB, driver 580.196.07 |
| torch / torchaudio | 2.6.0+cu124 / 2.6.0+cu124 (CUDA 12.4, available) | 2.11.0+cu126 |
| transformers / huggingface_hub | 5.27.0 / 2.7.0 | 5.27.0 / 2.6.0 |
| `libmpv-2.dll` | 117774336 bytes, 2026-06-24 | libmpv 0.42.0 |
| idle card before launch | 1239-1247 MiB used | |
| Sysmem Fallback Policy | set in step 5; not written into `env.txt` | n/a |

Log warnings: `expandable_segments not supported on this platform` at every model load;
`CUDAExecutionProvider not available in ONNXruntime` (audio-separator; no separation ran).

**Per song** (bundles in `alignment_debug/`, written 2026-12-11 15:39-15:47 UTC). Snapped = onset
snap, line id and seconds moved; sweeps = `ctc.long_sweeps`, 0-based line and unit (the log's
warning numbers lines from 1: "first: line 18, 19.0 s"). `unshown_lines` empty on all sixteen.
Each `.ass` has one `\kf` per unit.

| # | id | lang | Genius | units | untimed | lines | first start s | last end s | snapped | long sweeps |
|---|---|---|---|---|---|---|---|---|---|---|
| #1 | `DYptgVvkVLQ` | zh | 6347511 | 495 | 4 | 42 | 44.00 | 301.74 | 13 +1.64 | none |
| #2 | `RPWDeLqsN0g` | zh | 425304 | 255 | 2 | 26 | 28.06 | 238.36 | 2 +0.75, 7 +1.13 | line 17 unit 8 19.00 s, line 18 unit 4 8.18 s, line 19 unit 3 32.00 s, line 20 unit 0 12.18 s, line 20 unit 2 9.78 s |
| #3 | `OR-0wptI_u0` | zh | 2445894 | 616 | 3 | 60 | 30.68 | 180.30 | none | none |
| #4 | `ocDo3ySyHSI` | zh | 101238 | 396 | 5 | 28 | 26.04 | 247.52 | none | none |
| #5 | `IgvDMB5fR-8` | zh | 684979 | 193 | 0 | 26 | 12.30 | 193.68 | none | none |
| #6 | `m4nu_F_9dWU` | zh | 12381819 | 237 | 0 | 25 | 25.16 | 192.64 | none | none |
| #7 | `JM9rx_hN1Ko` | zh | 6923121 | 294 | 3 | 22 | 16.60 | 181.72 | none | none |
| #8 | `RIq7Tz9nYD8` | zh | 6989722 | 539 | 4 | 41 | 22.88 | 240.00 | none | none |
| #9 | `8NJVNkzhJM4` | yue | 5401147 | 290 | 3 | 22 | 16.56 | 181.72 | none | none |
| #10 | `7qeShSmmsNg` | yue | 6990681 | 539 | 10 | 41 | 22.11 | 239.08 | none | none |
| #11 | `qu_FSptjRic` | yue | 4642002 | 359 | 6 | 35 | 18.96 | 259.84 | none | none |
| #12 | `UmTB6E5mU5w` | yue | 9542464 | 424 | 26 | 56 | 33.35 | 301.44 | 0 +33.35, 1 +0.60, 22 +0.85, 28 +0.42, 33 +0.42, 49 +0.87 | none |
| #13 | `CvKvXNiXQZc` | yue | 13611803 | 390 | 9 | 41 | 10.68 | 196.36 | 0 +10.68 | none |
| #14 | `tDw_ULjZWA8` | yue | 11781900 | 380 | 1 | 35 | 18.84 | 235.76 | none | none |
| #15 | `U_EgeFUTbW4` | yue | 3267037 | 236 | 2 | 22 | 21.20 | 250.00 | none | none |
| #16 | `cPKfUWDmNbo` | yue | 13961721 | 335 | 5 | 25 | 22.96 | 200.60 | none | none |

The sheet expected long sweeps on #4 (12.18 s), #5 (6.18 s) and #15 (6.12 s) and none on #2; those
expectations were computed from the probe's sheet text, not the Genius text. The snapped lines are
the same line ids as the probe's snap listening entry (#12 lines 0, 1, 22, 28, 33, 49; #13 line 0;
#1 line 13) plus #2 lines 2 and 7.

**GPU room, from `app.log`** (local time). Ken picked in batches; the loop went idle between them.

| time | event |
|---|---|
| 10:30:24-10:30:35 | app start: stem worker, whisper worker, whisper model on cuda |
| 10:38:02 | #2: whisper stopped for zh; CTC worker started 10:38:03; "loaded in 4.8s (cuda, torch.float16)", ready 10:39:17 |
| 10:39:21, 10:39:28 | #2, #4 complete |
| 10:39:29-10:39:41 | idle: CTC unloaded, whisper started again |
| 10:39:57 | #1: whisper stopped; CTC loaded 3.7 s, ready 10:40:24 |
| 10:40:28-10:40:46 | #1, #3, #5, #6 complete (one model load for the four) |
| 10:40:47-10:41:11 | idle: CTC unloaded, whisper loaded in 11.5 s |
| 10:41:16 | #7: whisper stopped; CTC loaded 3.6 s, ready 10:41:43 |
| 10:41:46, 10:41:53 | #7, #8 complete |
| 10:41:53-10:42:22 | idle: CTC unloaded, whisper loaded in 10.2 s |
| 10:45:10 | #11: whisper stopped for yue; CTC worker "loaded in 7.6s (cuda, torch.float16)", ready 10:46:16 |
| 10:46:25-10:47:37 | #11, #10, #9, #14, #15, #12, #13, #16 complete (6-11 s each, one model load) |
| 10:47:38-10:48:01 | idle: CTC unloaded, whisper loaded in 10.5 s |

No error, traceback or out-of-memory line in the log.

**GPU memory** (`nvidia-smi.csv`, every 5 s, highest MiB per minute): 10:28-10:29 1247 (app
closed); 10:30 5555; 10:31-10:39 5657-5791 (peak 5791 at 10:32:37, before any Chinese job); 10:40
3757; 10:41-10:45 5725-5761. The file ends mid-line at 10:45:44, so the Cantonese jobs (10:45:10 to
10:47:37) have no memory rows.

**Build against probe** (`<D: library>/zh_build/phase5/probe_diff.txt`, script `probe_diff.py` beside
it, run on the VM): each song's `ctc.units` (raw spans, before fill and snap) matched to the probe's
`H.json`/`Hal.json` units by text (`difflib`; a same-length text swap, such as Traditional for
Simplified, is compared on timing and counted as a swap). Starts compared where both are timed.

| # | units probe / build | timed in both | start moved > 0.1 s | max move s | same-length swaps |
|---|---|---|---|---|---|
| #1 | 467 / 495 | 462 | 8 | 3.00 | 1 |
| #2 | 479 / 255 | 252 | 157 | 106.74 | 1 |
| #3 | 616 / 616 | 613 | 1 | 0.10 | 0 |
| #4 | 339 / 396 | 335 | 3 | 11.86 | 101 |
| #5 | 186 / 193 | 186 | 3 | 6.68 | 2 |
| #6 | 237 / 237 | 237 | 2 | 0.72 | 0 |
| #7 | 294 / 294 | 291 | 0 | 0.00 | 0 |
| #8 | 539 / 539 | 535 | 0 | 0.02 | 0 |
| #9 | 290 / 290 | 287 | 0 | 0.04 | 0 |
| #10 | 539 / 539 | 529 | 0 | 0.00 | 0 |
| #11 | 359 / 359 | 353 | 1 | 0.16 | 0 |
| #12 | 424 / 424 | 398 | 0 | 0.04 | 0 |
| #13 | 389 / 390 | 377 | 0 | 0.04 | 139 |
| #14 | 380 / 380 | 379 | 0 | 0.04 | 0 |
| #15 | 239 / 236 | 234 | 6 | 4.08 | 8 |
| #16 | 335 / 335 | 330 | 0 | 0.04 | 0 |

#2's matched counts are not a timing comparison: the Genius text has no second verse or second and
third choruses, so `difflib` pairs its lines with later repeats in the probe's sheet. #4 and #13's
swaps are Traditional (Genius) for Simplified (probe sheet). Onset-snap moves are not in this table
(the per-song table above has them).

**Listening plan Ken took up.** Whole song: #2. Spots: #1 (1:20-1:30, 1:38-1:42, 3:07-3:12,
3:28-3:40, 4:06-4:14, 4:40-4:55), #4 (1:44-2:05, 3:49-3:54), #5 (0:25-0:45), #6 (2:56-3:04), #12
(0:30-0:40, 2:14, 3:00, 3:15, 4:39), #13 (0:08-0:15), #15 (0:54-0:58, 1:22-1:28, 1:57-2:01,
2:52-2:56, 3:18-3:25). Skim, "as probe" if nothing is heard: #3, #7, #8, #9, #10, #11, #14, #16.
Ken listened to #1, #2, #3 and #4 in full before switching to spots.

**Ken's calls so far** (his words; scale labels are Ken's to give in the sheet):

| # | Ken | build line times at the spot, against the probe's (from the bundle and the probe JSON) |
|---|---|---|
| #2 | "desyncs after 1:43, resyncs only for a few lines at the end" | Lines 1-17 start at the probe's times. Genius lines 18-21 shown 1:41.38-2:03.30, 2:03.66-2:21.20, 2:21.20-2:59.42, 3:00.10-3:27.86; the probe's sheet has verse 2 from 1:48.10, chorus 2 from 2:00.64, chorus 3 from 2:54.72, none of them in the Genius text. From 3:28.10 Genius lines 22-26 start at the probe's times (3:28.10, 3:34.76, 3:48.08, 3:51.46, 3:54.96 against 3:28.10, 3:34.76, 3:48.08, 3:54.96) |
| #4 | "perfect, I can't speak to the correctness of the actual characters, but the bridge is correct timing wise" | |
| #1 | "extra line at 3:32 before the instrumental break, extra line at 4:08 after the break, rap line at 4:35 comes in late" | Genius line 29 (還要多久 我才能在你身邊？) at 3:29.68-3:31.06 and line 30 (等到放晴的那天 也許我會比較好一點) at 4:06.86-4:07.86; the probe's sheet has no line in either place (its next line, 從前從前, starts 4:06.86; the build's at 4:07.74). Lines 33-42 (4:20.82 to the end) start at the probe's times to 0.01 s; line 35 (颳風這天) 4:35.78 in both. Lead-in 0.8 s against the probe files' 1.5 s. Asked Ken whether the highlight or the line's appearance was late; his reply: "i can't really speak to #1 since the rap is missing from the burnt in lyrics in the video" (so he cannot say whether the highlight or the appearance was late; the 4:35 call stays as he first gave it) |
| #3 | "slight slow crawl at 2:45" | Lines 50-58 (2:33.24-2:55.82) start at the probe's times; ends 0.18 s later (writer's last-character 0.2 s against the probe file's end) |
| #5 | "good between 0:25-0:45" | Line 3 (我的情也真 我的愛也真) 24.22-29.80, as the probe. Genius line 4 (月亮代表我的心) 30.42-34.40, characters 30.42, 30.70, 31.26, 32.32, 32.74, 33.56, 34.20; the probe's sheet has no such line there, and puts the next line's 你問我 at 30.42, 30.70, 32.74. Line 5 (你問我愛你有多深) 36.98-42.12: 你問我 36.98, 37.38, 38.48 (the probe's 6.68 s, 6.56 s, 5.74 s earlier), 愛你有多深 38.92-41.92 as the probe. Line 6 (我愛你有幾分) 43.16-47.12, as the probe from 43.16. No onset snaps in the song |
| #6 | "遇見 2:56-3:04, more or less right, probably a slight rush on that one character but not glaring" | Line 23 (我看著路 夢的入口有點窄) 174.10-178.32 and line 24 (我遇見你 是最美麗的意外) 179.38-183.98 (2:56-3:04 falls across both). Line 23: 我看著路夢的入口有點 start at the probe's times to 0.02 s (174.10 ... 177.40); last character 窄 at 178.12, the probe's 177.40 (+0.72 s, the song's largest move; writer's last-character 0.2 s as in #3). Line 24: all characters at the probe's times (179.38 ... 183.78) except 的 at 182.42, the probe's 182.56 (-0.14 s). No text inserts or deletes, units 237 in both, no onset snaps in the song |
| #12 | "風繼續吹 0:30-0:40, edge snap is correct here, 2:14, 3:00, 3:15, 4:39 snaps are correct as well" | All 424 units at the probe's start times (max 0.04 s), no text inserts or deletes. Six onset snaps, one per spot Ken named plus line 1: line 1 (我勸妳早點歸去) start 0.00 -> 33.35 (+33.35; probe's 我 is 0.00, 勸 33.64); line 2 (妳說妳不想歸去, 0:30-0:40 spot) +0.60, shown from 37.00 (probe's untimed 妳 36.38, 說 37.20 in both); line 23 (妳也令我痴痴醉, 2:14) +0.855, shown from 135.67 (probe's 妳 134.82, 也 135.92); line 29 (妳說妳不想歸去, 3:00) +0.425, shown from 180.73 (probe's 妳 180.30, 說 181.12); line 34 (妳叫我怎捨得去, 3:15) +0.418, shown from 195.33 (probe's 妳 194.91, 叫 195.56); line 50 (妳也令我痴痴醉, 4:39) +0.87, shown from 279.55 (probe's 妳 278.66, 也 279.76). In lines 2, 23, 29, 34, 50 the first character 妳 is untimed in the build; the other lines' first units are timed and unsnapped |
| #13 | "少女的祈禱 0:08-0:15 snap is correct" | One onset snap in the song, line 1 (沿途與他車廂中私奔般戀愛), +10.675 s: start 0.00 -> 10.675, line 1 shown 10.68-14.20. The probe's 沿 is 0.00 (not a real time); 途 10.88 in both, 與 11.16, 他 11.36, 車 11.76, 廂 12.12 in both, 中 12.36 against the probe's 12.32. Line 2 (再擠迫都不放開) 15.12 in both. All 377 timed units at the probe's start times (max 0.04 s). Text: 139 same-length swaps are script only (the build shows Genius's Traditional characters where the probe's sheet has Simplified: 與/与, 車/车); one text replace at 1:55.12 line 22 (probe 开无论 -> build 開無論在), build has one more unit than the probe (390 against 389) |
| #15 | "男兒當自強 0:54-0:58 dropped, 1:22-1:28 slow sweep to start, syncs at the end, 1:57-2:01 dropped, 2:52-2:56 late, slow sweep, syncs at the end, 3:18-3:25 comes on on time, ha is slow, ends correct" | Units probe 239, build 236 (2 untimed: 天 in line 10, 去 in line 19); no long sweeps flagged, no onset snaps. 0:54-0:58: the probe's sheet has a 哈 at 56.24 (end of its line 5, 誓奮發自強 做好漢 (哈)); text delete in the build, which has no 哈 line. Build line 4 shown 0:49.64-0:54.24, line 5 from 0:57.20 (the probe's 做 57.20 too), nothing shown between. 1:22-1:28: build line 7 (Hoo, ha, hey) shown 1:24.28-1:32.56, the three words at 84.28, 88.24, 92.28; the probe's 哈 啊 嘿 are at 88.24, 88.56, 90.92 (build's first -3.96 s, second -0.32 s, third +1.36 s). Build line 6 ends 1:11.28, line 8 from 1:33.32. 1:57-2:01: the probe's sheet has 哈 at 119.28 and 啊 at 123.28 at the end of its line 12 (既是男兒當自強 (哈 啊)); text delete in the build. Build line 10 (又看碧空廣闊浩氣揚 既是男兒當自強) shown 1:49.28-1:57.44, line 11 from 2:07.44, nothing shown between. 2:52-2:56: build line 14 (Hoo, ha, hey) shown 2:50.40-2:54.92, the words at 170.40, 174.40, 174.72 (probe 170.40, 174.40, 174.92: hey -0.20 s); line 15 from 2:55.44. 3:18-3:25: build line 17 ends 3:19.56; line 18 (Hoo, ha) shown 3:21.40-3:25.52, the words at 201.40 and 201.64; the probe's 啊 哈 are at 205.48 and 205.56 (build -4.08 s and -3.92 s). Line 19 from 3:29.60. Same-length swaps 8 (script/text only) |
| #7 | "the rest are more or less what I remember from the probe session" (skim) | 294 units in both, 291 timed, no start moved over 0.1 s (max 0.00 s); no text inserts, deletes or swaps; no long sweeps, no onset snaps |
| #8 | "the rest are more or less what I remember from the probe session" (skim) | 539 units in both, 535 timed, none moved over 0.1 s (max 0.02 s); no text inserts, deletes or swaps; no long sweeps, no onset snaps |
| #9 | "the rest are more or less what I remember from the probe session" (skim) | 290 units in both, 287 timed, none moved over 0.1 s (max 0.04 s); no text inserts, deletes or swaps; no long sweeps, no onset snaps |
| #10 | "the rest are more or less what I remember from the probe session" (skim) | 539 units in both, 529 timed, none moved over 0.1 s (max 0.00 s); no text inserts, deletes or swaps; no long sweeps, no onset snaps |
| #11 | "the rest are more or less what I remember from the probe session" (skim) | 359 units in both, 353 timed, one start moved over 0.1 s: 2:32.40 line 23, Oh, -0.16 s; no text inserts, deletes or swaps; no long sweeps, no onset snaps |
| #14 | "the rest are more or less what I remember from the probe session" (skim) | 380 units in both, 379 timed, none moved over 0.1 s (max 0.04 s); no text inserts, deletes or swaps; no long sweeps, no onset snaps |
| #16 | "the rest are more or less what I remember from the probe session" (skim) | 335 units in both, 330 timed, none moved over 0.1 s (max 0.04 s); no text inserts, deletes or swaps; no long sweeps, no onset snaps |

Not done yet: the driver-setting line in `env.txt`. Optional, offered to Ken: #2 retimed from the probe's full sheet
(`zh_probe/sheets/RPWDeLqsN0g.txt`) through Repair lyrics with custom text, recorded apart from
#2's Genius call.

### 2026-12-11 — GATE K read (Opus 5.5)

Read against GATE K as written (Phase 5): Ken's sixteen calls against the probe's, and for each
song where his words name a fault the probe's call did not, whether the difference is the lyric
text or the timing, from the bundles. Inputs, no new runs: the entry above (its per-song table,
"Build against probe" and "Ken's calls so far"), `<D: library>/zh_build/phase5/probe_diff.txt`,
and the probe's calls in `plans/chinese-character-timing.md` on `chinese_karaoke` ("Phase 1
eyeball calls recorded" for #1, #2, #9, #11; "Phase 2 listening calls recorded" for the other
twelve; "Onset snap listening: Ken's calls").

**No scale labels yet.** The sheet's "Ken's call" column is blank (`listening-sheet.md`, saved
09:37, before the run). Ken's words are the calls; this read assigns no label and compares by what
his words name.

| # | probe call (arm), probe note | Ken on the build | against the probe | cause, from the bundles |
|---|---|---|---|---|
| #1 | as is (H); "rap comes in slightly late but catches up quickly" | extra line at 3:32 and at 4:08; rap at 4:35 late | extra lines new; late rap in the probe's note too | Extra lines: text. Genius lines 29 and 30 at 3:29.68 and 4:06.86, where the probe's sheet has none (GATE ZS flagged the pair). Late rap: the alignment is the probe's (line 35 at 4:35.78 in both, lines 33-42 within 0.01 s); the line appears 0.7 s later (lead-in 0.8 s, ruling 15, against the probe files' 1.5 s). Ken can't say whether the appearance or the highlight was late |
| #2 | as is (H) | desyncs after 1:43, resyncs for a few lines at the end | worse | Text. The Genius pick has no second verse, second or third chorus (the sheet's warning: recall 0.53); Genius lines 18-21 are spread over 1:41.38-3:27.86. Lines 1-17 and 22-26 start at the probe's times. The build flagged five long sweeps in those lines (19.00, 8.18, 32.00, 12.18, 9.78 s) |
| #3 | as is (H); "Short slow crawl at the end of the line at 2:47" | slight slow crawl at 2:45 | same note as the probe | Lines 50-58 start at the probe's times; ends 0.18 s later (writer's last-character 0.2 s) |
| #4 | as is (H); bad spot 1:43-1:47, "the extra characters are background, goes till 2:03" | perfect; bridge timing correct | better at the bridge | Text. The Genius pick has the bridge lines the probe's sheet lacked; the 12.18 s sweep the sheet expected did not occur |
| #5 | few bad (H); "missing a line around 0:29, so the next line comes on early and slow crawls" | good between 0:25 and 0:45 | better | Text. The Genius pick has 月亮代表我的心 (30.42-34.40); 你問我 moves 5.74-6.68 s later, to 36.98 |
| #6 | as is (H) | more or less right, probably a slight rush on one character, not glaring | slight, new | Timing. Same text (237 units in both). In the spot, 窄 (line 23's last character) starts 0.72 s later in the CTC spans themselves (178.12 against 177.40) and is shown for the writer's 0.2 s; 的 (line 24) starts 0.14 s earlier. Ken did not name the character; 窄 is the larger move. The bundle does not say why the span moved (card, fp16 numerics or emission windows) |
| #7, #8 | as is (H) | as remembered from the probe (skim) | same | No text change; starts within 0.02 s |
| #9, #10, #11, #14, #16 | as is (Hal) | as remembered from the probe (skim) | same | No text change; starts within 0.04 s, except #11's `Oh` 0.16 s earlier |
| #12 | as is (Hal); "first word at song start, slow crawl till line starts at 0:32" | onset snap correct at 0:30-0:40, 2:14, 3:00, 3:15, 4:39 | better | Onset snap (the probe's snap listening: "snapped better" on all eight rows). All 424 starts within 0.04 s of the probe's |
| #13 | as is (Hal); same line-0 note; "lyrics are in simplified ... should be in traditional" | onset snap correct at 0:08-0:15 | better | Onset snap; text: the Genius pick is in Traditional (139 script swaps), as Ken's probe note asked. Timed starts within 0.04 s |
| #15 | as is (Hal); the shouts use different characters from the video's "woo, ha" and "hey" | dropped at 0:54-0:58 and 1:57-2:01; slow sweep at 1:22-1:28 and 3:18-3:25; late and slow at 2:52-2:56 | worse at four spots; 2:52-2:56 as the probe | Text at four spots. The Genius pick has no shout at 56.24 or at 119.28 and 123.28 (dropped), and writes the others as Latin words (Hoo, ha, hey) where the probe's sheet had one Han character each; the model times a Latin word letter by letter. Line 7's first shout starts 3.96 s before the probe's, line 18's 4.08 s. At 2:52-2:56 the starts are within 0.20 s of the probe's (Hoo 170.40, ha 174.40 in both): the 4 s sweep is in the probe's track too, under the 5 s warning |

**Read.**

- **Worse than the probe:** #2, #15 and #1's two extra lines. Each is the lyric text, the Genius
  pick against the probe's sheet. Elsewhere in those songs the lines start at the probe's times.
- **The one timing difference Ken heard:** #6's single character, which he called not glaring.
- **Same as the probe:** #3's crawl and #1's late rap (Ken noted both in the probe), and the seven
  skims.
- **Better than the probe:** #4 and #5 (the Genius text has lines the probe's sheet lacked), #12
  and #13 (the onset snap).
- Start moves over 0.1 s that `probe_diff.txt` lists as timing, not text: #1's 沒想到 at 1:21.88
  (0.16-3.00 s earlier), #3's 想 at 0:47.46 (0.10 s), #4's 離 at 2:53.24 (+0.26 s) and 我 at
  3:51.12 (+1.06 s), #6's two, #11's `Oh`. Ken listened to #1 and #4 in full, and 1:20-1:30 (#1)
  and 3:49-3:54 (#4) were spots on his plan; he named none of them. #6's is the only timing move
  he heard. Nothing he heard points at the build's timing code.

**Not covered by this listen:**

- Ruling 21's consequence: fp16 on the RTX 2060 and the production box's fonts. The run was on
  the Windows RTX A2000 with Windows fonts. GATE F covered memory on the 2060, not a listen.
- Invariant 6 and the model-ready wait during a separation: no separation ran (the picks were
  lyrics repairs on existing stems).
- GPU memory during the Cantonese jobs: `nvidia-smi.csv` ends at 10:45:44, before them.
- Still open from the run entry: `shots/`, the driver-setting line in `env.txt`, the optional #2
  retime from the probe's sheet.

**For Ken:**

1. Scale labels for the sixteen in the sheet (Ken's to give).
2. Land, or fix first. The faults heard come from the Genius text, the source rulings 16 and 17
   chose; #2's missing repeats and #15's shouts were listed at GATE ZS. The app already repairs such
   a song through Repair lyrics with custom text. If the uncovered items above should be checked
   before landing, that is one Chinese song added through the download dialog on the production
   box (separation, then CTC align), and a listen there.
3. A candidate for `plans/open-issues.md` at landing, not decided here: Latin words inside a
   Chinese line (shouts such as Hoo, ha, hey) are timed letter by letter by the Chinese model, which
   gives #15 its two 4 s sweeps.

**Ken's labels (2026-12-11, chat):** "all singable except tornado pre custom lyrics". Read as: fifteen
singable; #2 not singable on the Genius text, singable after its retime from custom lyrics (the
optional retime was done). Ken then reverted #2 to the Genius text and reported that the song page
shows only a slight warning: "is there a way to flag those gross alignment failures? every chinese
songs has 100% timed lines because it's alignment only". Land-or-fix ruling still open.

### 2026-12-11 — Phases 6 and 7 specified (Opus 5.5)

Written from rulings 28-29, the GATE K read and Ken's labels, `onset_snap.py`
(`snap_line_ends`, `_run_last_indices`), `lyric_align.py` (`_run_chinese`, `_cjk_karaoke_text`),
`ctc_align_worker.py` (`unit_spans`), `library_status.py` (`guessed`, `poor`), `song_info.py`
(`_timed_tile`, `_alignment`, `_words_note`), and the probe's onset-snap listening entries. Ken
answered three questions in chat first; rulings 30-32 record his answers (each the recommended
option).

**End-snap sizing** (read-only, VM CPU; scratchpad script, not saved). Per song, the Phase 5
`after/` bundle rebuilt as `_run_chinese` builds it (`parse_lines`, `ctc.units`, `fill_untimed`,
`line_objects`, `snap_line_onsets` on the `vocal/` stem's envelope), then `snap_line_ends` on the
same envelope. Checks A-C of Phase 6.1 were not run here.

| # | id | sung lines | fired | extended | to bound | low ref | extension s min / median / max |
|---|---|---|---|---|---|---|---|
| #1 | `DYptgVvkVLQ` | 42 | 26 | 17 | 6 | 0 | 0.16 / 0.91 / 1.90 |
| #2 | `RPWDeLqsN0g` | 26 | 12 | 10 | 7 | 1 | 0.16 / 0.66 / 1.80 |
| #3 | `OR-0wptI_u0` | 60 | 26 | 20 | 18 | 0 | 0.16 / 0.20 / 1.08 |
| #4 | `ocDo3ySyHSI` | 28 | 27 | 25 | 7 | 0 | 0.34 / 1.14 / 4.78 |
| #5 | `IgvDMB5fR-8` | 26 | 26 | 23 | 0 | 0 | 0.15 / 1.05 / 2.44 |
| #6 | `m4nu_F_9dWU` | 25 | 24 | 23 | 0 | 0 | 0.17 / 0.48 / 1.28 |
| #7 | `JM9rx_hN1Ko` | 22 | 22 | 20 | 3 | 0 | 0.17 / 0.40 / 3.15 |
| #8 | `RIq7Tz9nYD8` | 41 | 38 | 32 | 19 | 0 | 0.17 / 0.44 / 2.36 |
| #9 | `8NJVNkzhJM4` | 22 | 22 | 22 | 10 | 0 | 0.18 / 0.65 / 2.83 |
| #10 | `7qeShSmmsNg` | 41 | 37 | 36 | 19 | 0 | 0.15 / 0.37 / 2.36 |
| #11 | `qu_FSptjRic` | 35 | 31 | 31 | 11 | 0 | 0.30 / 0.94 / 3.44 |
| #12 | `UmTB6E5mU5w` | 56 | 42 | 42 | 6 | 0 | 0.18 / 0.65 / 3.98 |
| #13 | `CvKvXNiXQZc` | 41 | 37 | 37 | 13 | 0 | 0.16 / 0.54 / 3.18 |
| #14 | `tDw_ULjZWA8` | 35 | 29 | 29 | 18 | 0 | 0.22 / 0.78 / 2.90 |
| #15 | `U_EgeFUTbW4` | 22 | 17 | 17 | 1 | 3 | 0.31 / 0.72 / 1.85 |
| #16 | `cPKfUWDmNbo` | 25 | 22 | 22 | 3 | 0 | 0.18 / 0.59 / 1.72 |
| total | | 547 | | 406 | 154 | | |

**Line indices used in the spec** (0-based, from the library bundles, 2026-12-11): #1 (Genius
6347511) line 28 is 還要多久 我才能在你身邊？, line 29 等到放晴的那天 也許我會比較好一點. #2 (Genius
425304, the library bundle captured 17:25 UTC, after Ken's revert) long sweeps at lines 17, 18,
19, 20, 20 of 26 (line 17 後知後覺 又過了一個秋, 19.00 s; line 18 後知後覺 我該好好生活, 8.18 s).

### 2026-12-12 — UI review of the download dialog, Phase 8 specified (Opus 5.5)

Branch pulled to `8393664c` first. Reviewed Phase 2's dialog change (`94cc453b`, restyled in
`1267ba93`) against the Phone UI reference canvas (`c524b8e6-c9ec-42ea-bb1d-20a7a3dd6489`):
boards `DialogP3Caption`, `DialogP3Genius`, `DialogP3Search`, `DialogP3Queue`, the `dialogNote`,
and the palette board `Main.dc.html`. The reference has no board for the language choice; the
rest of the dialog is unchanged from the reference. Not rendered; read from source.

| # | Finding | Reference rule | Triage |
|---|---|---|---|
| 1 | Picked pill is `#dbdee0` fill, `#1f2424` text (`.lang-pill.is-on`, `custom.css`) | Palette: "Blue #375a7f: chosen ... Picked toggle, letter, chip" | Easy |
| 2 | Two-way choice drawn as 999 px outline pills | Browse's By artist / By song and the Karaoke / Off switch: segmented toggle on a `#282f2f` track; grey outline = an action; dialog note: every corner 6 px | Easy |
| 3 | Disabled after Queue but white labels; no `aria-pressed` in the dialog | Palette: disabled = no fill, faded border, grey label; "a white label always means it can be tapped"; reference toggles carry `aria-pressed` | Easy |
| 4 | `role="group"` with no name (dialog, playlist rows); the label is a loose span | Reference toggles have `aria-label` | Easy |
| 5 | Label "Language of the song" in the 13 px `#b5bfc0` hint style | Field labels ("Lyrics") 15 px `#dbdee0`; hints for helper text | Worthwhile (look call) |
| 6 | `#lyrics-language { margin-top: 8px }`: 20 px above and 20 px below it | Only Queue takes the extra 8 px over the section's 12 px gap | Worthwhile (look call) |

Critical: none. From open issues: none in the reviewed files.

The same `.lang-pill` is used by `pick_pass.html` and `playlist.html`. All Mandarin / All
Cantonese on the playlist add set every row at once: actions, so grey outline per the palette.
Found while specifying: Processing's `click.processing` handler on `.sr-toggle button` outlives
an SPA visit and throws on any other page's `.sr-toggle` button (`showTab(undefined)`); fixed in
8.2 by scoping it.

Mockup: canvas `f426f30c-0cde-4c23-9c33-6d19b9768476`, five boards (today's pills; proposed
nothing picked; proposed picked, interactive; proposed after Queue; pick page and playlist add).
Pick-page track one step darker (`#1f2424`) since the picker panel is already `#282f2f`. Ken
approved the mockup ("looks good") and asked for it to be specified for the Sonnet builder:
ruling 33, Phase 8. Phase 8 waits on nothing; best before 7.5.

### 2026-12-12 — Phase 6.1 listening files, Phase 7.1-7.3 built (Sonnet 5.5)

Branch `chinese_build`, not pushed. Commits: `df9701c5` (6.1), `d4da86ad` (7.1), `52c8d930` (7.2),
`77468337` (7.3). Full suite 6119 passed after 7.2.

**Where it ran.** The D: library was not mounted (no RDP, no `/home/ken/shared-drives`). The
Phase 5 `after/` folder, `vocal/` stems, `zh_probe/sheets` and the models are all in this box's
library, `/home/ken/pikaraoke-songs`, so 6.1 ran there. The files are under
`/home/ken/pikaraoke-songs/zh_build/phase6/`; `LISTEN.txt` uses `D:\shared\pikaraoke-songs\...`
paths (`--windows-root`), so they work once the folder is copied to D:. Not copied.

**Deviation on check B (Ken's call).** Byte-identical `.ass` fails on all fifteen songs: the
bundle rounds unit times to 3 places and the writer truncates the event window to centiseconds,
so a window start or end differs by 0.01 s on 1-10 events per song (table below); every `\k`/`\kf` tag is identical. The script's B passes on exact equality or when only
those window timestamps differ, by at most 1 cs, and prints both. `original.ass` is the rebuild
(saved line endings, CRLF), so it can differ from what Ken heard by that 0.01 s window edge.
Checks A and C pass on all fifteen. #2 is left out as specified.

`summary.txt` (rows trimmed to the columns that matter; the file has the checks per song):

| # | lines | fired | extended | to bound | low ref | ext s min / median / max | B windows ±1 cs |
|---|---|---|---|---|---|---|---|
| 1 | 42 | 26 | 17 | 6 | 0 | 0.16 / 0.91 / 1.90 | 4 |
| 3 | 60 | 26 | 20 | 18 | 0 | 0.16 / 0.20 / 1.08 | 4 |
| 4 | 28 | 27 | 25 | 7 | 0 | 0.34 / 1.14 / 4.78 | 3 |
| 5 | 26 | 26 | 23 | 0 | 0 | 0.15 / 1.05 / 2.44 | 7 |
| 6 | 25 | 24 | 23 | 0 | 0 | 0.17 / 0.48 / 1.28 | 1 |
| 7 | 22 | 22 | 20 | 3 | 0 | 0.17 / 0.32 / 3.15 | 4 |
| 8 | 41 | 38 | 32 | 19 | 0 | 0.17 / 0.43 / 2.36 | 6 |
| 9 | 22 | 22 | 22 | 10 | 0 | 0.18 / 0.64 / 2.83 | 3 |
| 10 | 41 | 37 | 36 | 19 | 0 | 0.15 / 0.37 / 2.36 | 8 |
| 11 | 35 | 31 | 31 | 11 | 0 | 0.30 / 0.94 / 3.44 | 8 |
| 12 | 56 | 42 | 42 | 6 | 0 | 0.18 / 0.63 / 3.98 | 9 |
| 13 | 41 | 37 | 37 | 13 | 0 | 0.16 / 0.54 / 3.18 | 10 |
| 14 | 35 | 29 | 29 | 18 | 0 | 0.22 / 0.78 / 2.90 | 7 |
| 15 | 22 | 17 | 17 | 1 | 3 | 0.31 / 0.72 / 1.85 | 3 |
| 16 | 25 | 22 | 22 | 3 | 0 | 0.18 / 0.58 / 1.72 | 4 |

Fired, extended and to-bound match the sizing entry for every song; the medians differ from
the sizing by up to 0.08 s (#7: 0.32 here, 0.40 there), the rest by 0.01 s or less.
Onset moves (check A): #1 1, #12 6, #13 1, the rest 0, each equal to the bundle's.

**Part A** (script's rule): #4 and #8 (Mandarin), #12 and #13 (Cantonese). **Part B**: 20 rows
from the eleven others (8 largest not to the bound, 8 largest to the bound, 4 at the median; at
most 3 per song): #1 3, #3 2, #5 1, #7 2, #9 3, #10 1, #11 3, #14 3, #15 1, #16 1, #6 0.
Waiting for Ken's listen (GATE H).

**Phase 7.1-7.3.** 7.1: a Chinese line with a long sweep counts in `SongStatus.guessed`
(`unsure_lines`, distinct lines in `ctc.long_sweeps`); #2's shape (sweeps in lines 17-20 of 26)
tests as 4 unsure and poor, three lines not poor, no `ctc` section unchanged. The Alignment tab's
"Timed" segment is now `line_count - guessed` so the bar still sums to the line count. 7.2:
`unit_spans` returns `(start, end, score)`; `ctc.units` entries hold three values (an old
two-value entry reads as no score); `probe_equal.py` slices to two values. 7.3 smoke on this
box's CPU (fp32, not data), `--song-id 8NJVNkzhJM4` (#9), `runs.txt`:

```
#9  8NJVNkzhJM4  yue genius units  290  untimed   3  lines  22  sweep lines  0  unit score mean 0.7223  median 0.8885  p10 0.0803
#9  8NJVNkzhJM4  yue probe  units  290  untimed   3  lines  22  sweep lines  0  unit score mean 0.7223  median 0.8885  p10 0.0803
GPU: none (CPU)  torch 2.11.0+cu126  transformers 5.27.0  dtype float32  branch chinese_build
```

(The two texts are the same for #9, so the rows match.) Windows block for Ken, app closed:

```
git fetch vm; git checkout -B chinese_build vm/chinese_build
uv run python scripts/zh_build/confidence.py --library D:\shared\pikaraoke-songs --out D:\shared\pikaraoke-songs\zh_build\phase7
```

Next: Ken's GATE H calls (Phase 6.2 follows) and the Windows confidence run (then GATE C, 7.4).

### 2026-12-12 — Phase 7.3 confidence measurement run on the production box (Sonnet 5.5)

Run on this box's RTX 2060 (fp16), not the Windows RTX A2000 the spec named; Ken ran it here with
the library at `/home/ken/pikaraoke-songs`. Branch `chinese_build` at `4b32a618` (7.3's code is
`77468337`). 32 runs, all of the sixteen on both texts (the Genius id and origin checks passed for
all). Saved under `/home/ken/pikaraoke-songs/zh_build/phase7/`: `<id>/genius.json`,
`<id>/probe.json`, `lines.tsv` (1134 rows), `runs.txt`, `run.log`. No verdicts.

`runs.txt` raw (unit score = the CTC mean token probability per unit):

```
#1  DYptgVvkVLQ  zh  genius units  495  untimed   4  lines  42  sweep lines  0  unit score mean 0.2032  median 0.0048  p10 0.0000
#1  DYptgVvkVLQ  zh  probe  units  467  untimed   4  lines  40  sweep lines  0  unit score mean 0.2217  median 0.0085  p10 0.0000
#2  RPWDeLqsN0g  zh  genius units  255  untimed   2  lines  26  sweep lines  4  unit score mean 0.2552  median 0.0256  p10 0.0000
#2  RPWDeLqsN0g  zh  probe  units  479  untimed   4  lines  24  sweep lines  0  unit score mean 0.2398  median 0.0282  p10 0.0000
#3  OR-0wptI_u0  zh  genius units  616  untimed   3  lines  60  sweep lines  0  unit score mean 0.1216  median 0.0042  p10 0.0000
#3  OR-0wptI_u0  zh  probe  units  616  untimed   3  lines  60  sweep lines  0  unit score mean 0.1216  median 0.0042  p10 0.0000
#4  ocDo3ySyHSI  zh  genius units  396  untimed   5  lines  28  sweep lines  0  unit score mean 0.1668  median 0.0062  p10 0.0000
#4  ocDo3ySyHSI  zh  probe  units  339  untimed   4  lines  68  sweep lines  1  unit score mean 0.1902  median 0.0157  p10 0.0000
#5  IgvDMB5fR-8  zh  genius units  193  untimed   0  lines  26  sweep lines  0  unit score mean 0.1129  median 0.0065  p10 0.0002
#5  IgvDMB5fR-8  zh  probe  units  186  untimed   0  lines  25  sweep lines  1  unit score mean 0.1162  median 0.0061  p10 0.0001
#6  m4nu_F_9dWU  zh  genius units  237  untimed   0  lines  25  sweep lines  0  unit score mean 0.2446  median 0.0439  p10 0.0001
#6  m4nu_F_9dWU  zh  probe  units  237  untimed   0  lines  25  sweep lines  0  unit score mean 0.2446  median 0.0439  p10 0.0001
#7  JM9rx_hN1Ko  zh  genius units  294  untimed   3  lines  22  sweep lines  0  unit score mean 0.3804  median 0.1651  p10 0.0005
#7  JM9rx_hN1Ko  zh  probe  units  294  untimed   3  lines  22  sweep lines  0  unit score mean 0.3804  median 0.1651  p10 0.0005
#8  RIq7Tz9nYD8  zh  genius units  539  untimed   4  lines  41  sweep lines  0  unit score mean 0.3272  median 0.0850  p10 0.0005
#8  RIq7Tz9nYD8  zh  probe  units  539  untimed   4  lines  41  sweep lines  0  unit score mean 0.3272  median 0.0850  p10 0.0005
#9  8NJVNkzhJM4  yue genius units  290  untimed   3  lines  22  sweep lines  0  unit score mean 0.7222  median 0.8880  p10 0.0803
#9  8NJVNkzhJM4  yue probe  units  290  untimed   3  lines  22  sweep lines  0  unit score mean 0.7222  median 0.8880  p10 0.0803
#10 7qeShSmmsNg  yue genius units  539  untimed  10  lines  41  sweep lines  0  unit score mean 0.5571  median 0.6428  p10 0.0297
#10 7qeShSmmsNg  yue probe  units  539  untimed  10  lines  41  sweep lines  0  unit score mean 0.5571  median 0.6428  p10 0.0297
#11 qu_FSptjRic  yue genius units  359  untimed   6  lines  35  sweep lines  0  unit score mean 0.4354  median 0.3916  p10 0.0025
#11 qu_FSptjRic  yue probe  units  359  untimed   6  lines  35  sweep lines  0  unit score mean 0.4354  median 0.3916  p10 0.0025
#12 UmTB6E5mU5w  yue genius units  424  untimed  26  lines  56  sweep lines  0  unit score mean 0.4618  median 0.3644  p10 0.0075
#12 UmTB6E5mU5w  yue probe  units  424  untimed  26  lines  56  sweep lines  0  unit score mean 0.4618  median 0.3644  p10 0.0075
#13 CvKvXNiXQZc  yue genius units  390  untimed   9  lines  41  sweep lines  0  unit score mean 0.4482  median 0.4630  p10 0.0054
#13 CvKvXNiXQZc  yue probe  units  389  untimed   7  lines  41  sweep lines  0  unit score mean 0.4389  median 0.4542  p10 0.0039
#14 tDw_ULjZWA8  yue genius units  380  untimed   1  lines  35  sweep lines  0  unit score mean 0.5729  median 0.6816  p10 0.0272
#14 tDw_ULjZWA8  yue probe  units  380  untimed   1  lines  35  sweep lines  0  unit score mean 0.5729  median 0.6816  p10 0.0272
#15 U_EgeFUTbW4  yue genius units  236  untimed   2  lines  22  sweep lines  0  unit score mean 0.3291  median 0.1472  p10 0.0030
#15 U_EgeFUTbW4  yue probe  units  239  untimed   4  lines  27  sweep lines  1  unit score mean 0.3285  median 0.1470  p10 0.0033
#16 cPKfUWDmNbo  yue genius units  335  untimed   5  lines  25  sweep lines  0  unit score mean 0.5460  median 0.6129  p10 0.0189
#16 cPKfUWDmNbo  yue probe  units  335  untimed   5  lines  25  sweep lines  0  unit score mean 0.5460  median 0.6129  p10 0.0189

GPU: NVIDIA GeForce RTX 2060  torch 2.11.0+cu126  transformers 5.27.0  dtype float16
```

Where the texts differ the runs differ: #1 (467 vs 495 units), #2 (255 vs 479), #4 (339 vs 396),
#5, #13, #15; every other song's two runs are identical. Fact for the read: the Mandarin runs'
unit-score medians are 0.004-0.17 (p10 0.0000-0.0005), the Cantonese runs' 0.15-0.89 (p10
0.003-0.08); a Mandarin song Ken called singable such as #3 has median 0.0042.

**#2 Genius lines 16-21** (mean / min / p10, sweep, start-end s):

| line | mean | min | p10 | sweep | start-end | text |
|---|---|---|---|---|---|---|
| 16 | 0.1904 | 0.0000 | 0.0000 | no | 98.08-101.18 | 不知不覺 我跟了這節奏 |
| 17 | 0.3866 | 0.0000 | 0.0000 | yes | 101.38-123.30 | 後知後覺 又過了一個秋 |
| 18 | 0.0911 | 0.0000 | 0.0000 | yes | 123.66-141.20 | 後知後覺 我該好好生活 |
| 19 | 0.2977 | 0.0000 | 0.0000 | yes | 141.20-179.42 | 不知不覺，你已經離開我 |
| 20 | 0.0717 | 0.0000 | 0.0001 | yes | 180.10-207.86 | 不知不覺，我跟了這節奏 |
| 21 | 0.3082 | 0.0000 | 0.0000 | no | 208.10-212.86 | 後知後覺，又過了一個秋 |

**#1 Genius lines 27-30:**

| line | mean | min | p10 | sweep | start-end | text |
|---|---|---|---|---|---|---|
| 27 | 0.1174 | 0.0000 | 0.0000 | no | 203.34-209.66 | 但偏偏 雨漸漸 大到我看你不見 |
| 28 | 0.0000 | 0.0000 | 0.0000 | no | 209.68-211.06 | 還要多久 我才能在你身邊？ |
| 29 | 0.0002 | 0.0000 | 0.0000 | no | 246.86-247.86 | 等到放晴的那天 也許我會比較好一點 |
| 30 | 0.2575 | 0.0000 | 0.0000 | no | 247.74-251.40 | 從前從前 有個人愛你很久 |

**Five lowest-mean lines per run** (line: mean; `S` = holds a long sweep):

```
#1  genius: L4 0.0000; L5 0.0000; L28 0.0000; L29 0.0002; L34 0.0011
#1  probe:  L4 0.0000; L5 0.0000; L32 0.0011; L6 0.0037; L7 0.0241
#2  genius: L25 0.0138; L5 0.0193; L22 0.0308; L20 0.0717 S; L12 0.0757
#2  probe:  L23 0.0138; L18 0.0219; L17 0.0444; L20 0.0709; L21 0.0869
#3  both:   L21 0.0024; L47 0.0039; L55 0.0042; L56 0.0047; L48 0.0053
#4  genius: L10 0.0009; L12 0.0125; L22 0.0146; L11 0.0232; L26 0.0799
#4  probe:  L51 0.0002; L63 0.0007; L39 0.0009; L54 0.0015; L50 0.0050
#5  genius: L25 0.0072; L8 0.0120; L16 0.0121; L11 0.0135; L19 0.0254
#5  probe:  L24 0.0072; L7 0.0120; L15 0.0121; L10 0.0135; L18 0.0254
#6  both:   L14 0.0116; L1 0.0367; L6 0.0448; L3 0.0900; L4 0.1087
#7  both:   L5 0.1375; L13 0.1434; L17 0.2212; L19 0.2582; L18 0.2628
#8  both:   L7 0.1622; L29 0.1780; L11 0.1881; L21 0.1899; L27 0.1911
#9  both:   L16 0.4830; L8 0.4879; L2 0.6230; L12 0.6256; L3 0.6489
#10 both:   L21 0.3694; L37 0.3696; L5 0.3826; L29 0.3944; L2 0.3958
#11 both:   L9 0.0039; L18 0.0298; L4 0.0448; L31 0.0904; L2 0.2761
#12 both:   L46 0.1564; L34 0.1943; L19 0.2091; L30 0.2209; L7 0.2220
#13 genius: L33 0.1051; L5 0.2011; L16 0.2188; L34 0.2207; L32 0.2373
#13 probe:  L33 0.1051; L32 0.1945; L16 0.1955; L5 0.2011; L34 0.2207
#14 both:   L32 0.2720; L23 0.2935; L17 0.3735; L1 0.3882; L20 0.4145
#15 genius: L6 0.0008; L17 0.0014; L13 0.0265; L9 0.1729; L21 0.1842
#15 probe:  L16 0.0329; L7 0.0414; L26 0.0725; L10 0.1225; L20 0.1374 S
#16 both:   L9 0.3254; L10 0.3306; L22 0.3433; L23 0.3471; L20 0.3867
```

Also this session: `end_snap_listen.py` without `--windows-root` now writes VLC commands on this
box's paths (`4b32a618`); `LISTEN.txt` in `zh_build/phase6/` was regenerated that way.
Stop for GATE C's read (Opus) and Ken's GATE H listen.

### 2026-12-12 — GATE C read (Opus 5.5)

Read against GATE C as written (Phase 7), from the entry above and
`/home/ken/pikaraoke-songs/zh_build/phase7/` (`lines.tsv`, `<id>/genius.json`, `<id>/probe.json`);
no new runs. Scratchpad scripts, not saved. Rule as applied: a line is unsure if it has no timed
unit, holds a long sweep, or its aggregate is under the cutoff, each line once; a run is poor at
unsure / lines >= 0.15 (`POOR_GUESSED_SHARE`, `>=`). No line in the 32 runs has zero timed units,
so only sweep lines count before the cutoff.

**Scores at the bundle's precision.** The bundle stores each unit's score to 3 places
(`alignment_capture.py`, `ctc.units`), and 7.4 reads the status from the bundle. `lines.tsv` holds
line stats from 4-place unit scores. Every line aggregate below is recomputed from the per-run
JSON's unit scores rounded to 3 places; the differences are in the 4th place (#1 Genius line 29:
0.0002 in `lines.tsv`, 0.00025 here). p10 is `np.percentile(scores, 10)`, as the script computes it.

**The scores were measured on the production card.** The RTX 2060 at fp16, which is what ruling 21
cares about, not the Windows RTX A2000 the gate names. Chinese songs processed on the Windows box
are not measured.

**C-1, first half, holds before any cutoff.** #2 on Genius 425304 has 4 sweep lines of 26 (15.4%),
poor from 7.1 alone. Its lines 16-21 have means of 0.07-0.39, higher than most lines on the
singable Mandarin songs, so no cutoff that passes C-2 adds a line to #2. The cutoff's whole job
under C-1 is #1's Genius lines 28 and 29.

**Each aggregate's window** (C-1 floor: the cutoff must be above both #1 lines; C-2 ceiling: the
highest cutoff at which no run other than #2 Genius is poor, the run that sets it, its line count
and the unsure count that makes it poor):

| aggregate | #1 G L28 | #1 G L29 | C-2 ceiling, pooled | set by | ceiling, Mandarin | ceiling, Cantonese |
|---|---|---|---|---|---|---|
| mean | 0.00000 | 0.00025 | 0.01100 | #3 Genius and probe (60 lines, poor at 9) | 0.01100 (same runs) | 0.12243 (#15 probe, 27 lines, poor at 5, 1 sweep) |
| min | 0.00000 | 0.00000 | 0.00000 | #1 Genius (42 lines, poor at 7) | 0.00000 | 0.00000 (#11 Genius) |
| p10 | 0.00000 | 0.00000 | 0.00000 | #1 Genius | 0.00000 | 0.00000 |

Min and p10 cannot pass: #1's two lines sit at 0, and so does most of every singable Mandarin
song (min 0 on 480 of the 575 Mandarin line-runs, p10 0 on 409 under nearest rank). Mean passes
anywhere in 0.00025 < cutoff <= 0.011, pooled and on Mandarin alone (every line that binds is
Mandarin). Cantonese alone has no case to catch: none of the eight Cantonese songs failed on
either text, so C-1 gives no floor there, and C-2 allows up to 0.122.

**Every line that isn't a sweep line with mean under 0.02**, excluding #2 Genius (3-place means;
start-end s):

```
0.00000 #1 genius L4  57.94-62.36  Re-sol-sol-si-do-si-la
0.00000 #1 genius L5  62.80-64.56  Sol-la-si-si-si-si, la-si-la-sol
0.00000 #1 genius L28 209.68-211.06 還要多久 我才能在你身邊？
0.00000 #1 probe  L4  57.94-62.36  Re-sol-sol-si-do-si-la
0.00000 #1 probe  L5  62.80-64.56  Sol-la-si-si-si-si, la-si-la-sol
0.00025 #1 genius L29 246.86-247.86 等到放晴的那天 也許我會比較好一點
0.00025 #4 probe  L51 190.76-192.24 天涯之外
0.00067 #15 genius L6 84.28-92.56  Hoo, ha, hey
0.00075 #4 probe  L63 233.30-234.78 天涯之外
0.00087 #4 genius L10 107.86-111.14 聞淚聲入林 尋梨花白 只得一行青苔
0.00110 #1 genius L34 275.78-277.50 颳風這天 我試過握著你手
0.00110 #1 probe  L32 275.78-277.50 颳風這天 我試過握著你手
0.00120 #4 probe  L39 152.14-154.38 过去成空白
0.00150 #4 probe  L54 198.90-200.36 生死难猜
0.00150 #15 genius L17 201.40-205.52 Hoo, ha
0.00233 #3 both   L21 70.76-71.98  幹什麼 幹什麼
0.00375 #11 both  L9  67.00-68.20  (誰明白我)
0.00386 #3 both   L47 139.68-141.96 什麼兵器最喜歡 雙截棍柔中帶剛
0.00387 #1 both   L6  64.56-67.84  吹著前奏 望著天空
0.00414 #3 both   L55 167.48-170.06 如果我有輕功 哼
0.00455 #3 both   L56 170.02-173.24 為人耿直不屈 一身正氣 哼
0.00500 #4 probe  L50 188.48-190.20 我送你离开
0.00515 #3 both   L48 142.04-144.34 想要去河南嵩山 學少林跟武當
0.00560 #4 probe  L35 141.94-143.40 船行影犹在
0.00650 #4 probe  L53 196.88-198.32 琴声何来
0.00714 #5 genius L25 / probe L24 189.70-193.68 月亮代表我的心
0.00880 #4 probe  L33 135.86-138.08 我淋湿现在
0.00957 #3 both   L58 176.98-178.20 我用手刀防禦 哼
0.01083 #3 both   L23 73.74-74.94  幹什麼 幹什麼
0.01100 #3 both   L38 117.56-119.70 快使用雙截棍 哼哼哈兮
0.01100 #3 both   L19 68.68-69.62  幹什麼 幹什麼
0.01157 #6 both   L14 127.48-131.00 向左 向右 向前看
0.01180 #4 probe  L13 62.64-64.60  把结局打开
0.01183 #5 genius L8 / probe L7 61.12-65.20 輕輕的一個吻
0.01200 #4 probe  L1  28.06-29.46  风铃如沧海
0.01217 #5 genius L16 / probe L15 134.80-138.80 輕輕的一個吻
0.01253 #4 genius L12 115.80-119.28 聞淚聲入林 尋梨花白 只得一行青苔
0.01280 #4 probe  L44 172.16-173.88 我送你离开
0.01343 #5 genius L11 / probe L10 79.58-83.60 叫我思念到如今 / 教我思念到如今
0.01388 #2 probe  L23 234.96-238.36 後知後覺 後知後覺
0.01400 #3 both   L7  47.56-49.58  想要去河南嵩山 學少林跟武當
0.01464 #4 genius L22 188.48-194.80 我送你離開 天涯之外 你是否還在
0.01920 #4 probe  L32 133.78-135.28 诗化了悲哀
```

**Candidate mean cutoffs** (lines added by the cutoff; the run nearest poor, unsure / lines):

| mean under | added, 15 singable Genius | added, 16 probe sheets | nearest poor (Genius) | nearest poor (probe) |
|---|---|---|---|---|
| 0.0005 | 4 (#1 L4 L5 L28 L29) | 3 | #1 4/42 | #1 2/40, #5 1/25 |
| 0.001 | 6 (+#4 L10, #15 L6) | 4 | #1 4/42 | #4 3/68 |
| 0.002 | 8 (+#1 L34, #15 L17) | 7 | #1 5/42 (poor at 7); #15 2/22 (poor at 4) | #1 3/40 (poor at 6); #4 5/68 (poor at 11) |
| 0.005 | 14 (+#1 L6, #3 x4, #11 L9) | 13 | #1 6/42 | #4 5/68, #1 4/40 |
| 0.011 | 18 | 21 | #1 6/42 | #4 9/68 (poor at 11), #3 7/60 (poor at 9) |

At 0.002 the added lines are, on the Genius texts: #1 L4 L5 (solfège sung in Latin syllables,
which the Mandarin model times letter by letter), L28 L29 (the extra lines Ken heard at 3:29 and
4:06), L34 at 4:35.78 (where Ken heard the rap come in late, on the build and in the probe), #4 L10
at 1:47.86 (beside the probe's bad spot at 1:43-1:47; Ken called #4 on Genius perfect), #15 L6 at
1:24 and L17 at 3:21 (the two slow sweeps Ken heard at 1:22-1:28 and 3:18-3:25). On the probe
sheets: #1 L4 L5 L32 (the same three spots), #4 L39 L51 L54 L63 (lines of the probe's 68-line
sheet; the probe heard #4's bad spot at 1:43-2:03, and these lie at 2:32-3:55). Spots Ken named
that 0.002 does not catch: #15 L13 at 2:50 (mean 0.0265, the late, slow shout the probe also had),
#3's crawl at 2:45 (L54 0.0288, L55 0.0041), #6's one character, #15's dropped shouts (no line to
flag), #2 (sweeps).

**Margin at 0.002.** Catch side: the highest line that must be caught is #1 Genius L29 at 0.00025,
a factor of 8 under. Spare side: the ceiling is 0.011, a factor of 5.5 over; the closest lines
above 0.002 are #3 L21 at 0.00233 and #11 L9 at 0.00375, and no singable run is within two lines of
poor (#1 Genius 5/42 needs 7; #15 Genius 2/22 needs 4). On a log scale 0.002 sits near the middle
of the window (the geometric mean of its ends is 0.0017), which suits scores that spread over four
orders of magnitude.

**Read.**

- Only the mean can pass. A mean under any value in 0.00025 < cutoff <= 0.011 passes C-1 and C-2,
  pooled and on Mandarin alone.
- The score does not catch the gross failure. #2 is poor from its sweep lines alone; its
  misplaced lines score higher than the singable Mandarin songs. What the score catches is lines
  whose characters are not sung where the text puts them: extra lines, Latin syllables and shouts,
  one late entry.
- Cantonese has nothing to calibrate a value of its own against: no Cantonese run failed. The
  pooled value adds two Cantonese lines, #15's two shout lines that Ken heard sweep.
- The floor rests on one song's two lines. The Mandarin model's scores run low on singable songs
  (#3's median 0.0042), so a Mandarin song with more shouted or Latin lines than #1 could be
  marked poor at any value in the window.

**Proposal for Ken:** one value for both languages, mean under 0.002. Alternatives inside the
window: 0.001 (6 Genius lines added, drops #1's late rap and #15's second shout), up to 0.011
(18 Genius lines added; #3 and #4's probe sheet come within two lines of poor). Without a cutoff
(sweeps alone), #1's extra lines go unflagged, which fails C-1's second half.

**Ken's ruling (2026-12-12, chat):** "yes" to the mean under 0.002 for both languages: ruling 34.


### 2026-12-12 — Phase 7.4 built (Sonnet 5.5)

Commit: `feat(lyrics): a Chinese line the model is unsure of counts as unsure` (hash in git log).
Files: `chinese_timing.py` (`LOW_CONFIDENCE_MEAN = 0.002`, `low_confidence_lines`),
`library_status.py` (`_unsure_lines`: sweep lines union low-mean lines, scores read from the
bundle's `ctc.units` third value; a bundle with no scores, or a unit-count mismatch (logged),
counts sweeps only), `lyric_align.py` (warning naming the first such line, scores rounded to 3
places as the bundle stores them). Tests: `test_chinese_timing.py` (`TestLowConfidenceLines`),
`test_library_status.py` (`TestLowConfidenceLines`: union counted once, no scores, boundary,
mismatch, a 26-line song with 4 low lines is poor), `test_lyric_align.py` (the warning).
Suite 6131 passed. Song Info's wording (`routes/song_info.py`) still names sweeps only, so a song
unsure by score alone shows no explanation line; left for Phase 7.5 / Ken's call.
Stopped here: 7.5 waits for Phase 8, 6.2 for GATE H; review due per the plan.

### 2026-12-12 — 7.4 review and fixes (Opus 5.5)

`/code-review high 1c22c25c..9d17381e` (one commit, `9d17381e`; `scripts/zh_build/*` not in
the range, `confidence.py` read for comparison). Production profile as written in CLAUDE.md.
Findings, as reported (finder severity), and what happened:

| # | Finding | Severity | Outcome |
|---|---------|----------|---------|
| 1 | `_unsure_lines` reads `unit[2]` unchecked; a two-value `ctc.units` entry (bundles before `52c8d930`) raises IndexError, taking down `library_status(folder)`, Song Info and batch planning. Reproduced: `_unsure_lines({'units': [[0.0, 0.1], [0.1, 0.2]]}, ['你好'])` | important | fixed: a bundle with any two-value entry counts sweeps only |
| 2 | Cutoff calibrated on unrounded scores (`confidence.py:99` averages raw `span[2]`), applied to 3-place scores (`lyric_align.py` 529, 571); rounding moves a score up to 0.0005, a quarter of 0.002 | important | fixed: `SCORE_PLACES = 6`, `bundle_units` |
| 3 | A line with units but no timed unit is never unsure; `line_objects` gives it words, so it counts in `lines_with_words` and is skipped by `low_confidence_lines`; docstring wrong | important | fixed per Ken (ruling 35) |
| 4 | Song Info shows "N unsure" with no line for score-only unsure lines | nit | left for 7.5, as logged at 7.4 |
| 5 | Unit-count mismatch warning repeats on every library scan | nit | fixed: debug level |
| 6 | Fallback guard checks total unit count, not per-line counts | nit | dropped: needs a future parser change |
| 7 | `guessed` docstring names sweeps only; Black's wrap of the `unsure_lines` field | nit | fixed |
| 8 | Score rounded in two separate expressions (warning, bundle) | nit | fixed: `bundle_units` built once |
| 9 | Float mean of 3-place scores can land under 0.002 at an exact tie (`[0.0, 0.001, 0.009, 0.0, 0.0]`) | nit | not fixed separately: with 6-place scores an exact tie needs contrived values |
| 10 | Test named "two lowest lines" makes 4 low | nit | fixed: renamed |

From open issues: none in the reviewed files. Verified myself before triage: #2 (GATE C used
raw scores) and #3 (`line_objects` gives every line words). Commit `dae86ec6`; tests added: a
line with no timed unit (`test_chinese_timing.py`, `test_library_status.py`), a pre-score
bundle, `TestBundleUnits`, the stage bundle keeps 0.0005. Suite 6135 passed.

### 2026-12-12 — Phase 8 built (Sonnet 5.5)

Branch `chinese_build` from `9323caf3`; built straight on it (no side worktree), so there was
nothing to copy over. One code commit, `43b47422` (`style(zh_build): the language choice takes the
reference toggle`), six files: `phone-rows.css` (disabled look after the pressed rule),
`custom.css` (`.lang-pill` gone), `search.html`, `pick_pass.html`, `playlist.html`,
`processing.html` (handler scoped to `#pr-pin .sr-toggle button`). Specificity: the disabled
pressed rule is (0,3,1) against the pressed rule's (0,2,1). `grep lang-pill pikaraoke/` and
`grep "lang-pill\|is-on"` on `search.html` / `playlist.html` find nothing. Suite 6135 passed;
pre-commit clean (no Python in the commit). No catalog regen (7.5 runs once, after this); the
new `playlist.html` reference to `Language` adds a source line, so the regen covers it.

**One change beyond the spec.** The spec kept `.prop("disabled", d.sent)` in `renderLyrics` and
expected the toggle disabled after Queue. `renderLyrics` returns at its first line when
`d.sent`, so that prop could never be true and the buttons stayed enabled after Queue (a tap was
ignored by the click handler, but the look said tappable). The Queue handler now disables
`.lyrics-language-btn` with the dropdown (`#lyrics-dropdown, .lyrics-language-btn`); the failure
path's `renderLyrics` re-enables them as before. The `d.sent` prop in `renderLyrics` is still
there and still dead; left as the spec had it.

**Harness** `.claude/ui-check/lang_toggle/` (`lang_app.py`, `lang_check.py`; not in the repo),
on `processing_phone/pr_app.py`. `now_playing_remote/np_app.py` had gone stale against
`QueueManager` (the `get_available_songs` argument is gone); that line removed so all the
harnesses start again. The search card, `/caption_check`, `/lyrics_search` and the Queue answer
are stubbed; the playlist and pick fixtures carry a Chinese flag. 390 px (Pixel 7) Chromium,
13 checks PASS, no page errors: (1) empty dialog, Queue disabled, both `aria-pressed="false"`,
group named by `#lyrics-language-label`; (2) Mandarin `rgb(55, 90, 127)`, white 700 label,
Queue enabled; (3) held: both disabled, Mandarin no fill with `rgba(94, 109, 111, 0.5)` inset 1px
outline; (4) a link click through the SPA from `/processing`, then the dialog pick registers (not
re-run without the handler fix to see it fail); (5) pick page toggle, Cantonese pressed; (6)
playlist: two row toggles, both All buttons `button pr-btn is-outline`, All Cantonese presses
both rows. Screenshots, all under `.claude/ui-check/lang_toggle/out/`: `1_dialog_empty.png`,
`2_dialog_mandarin.png`, `3_dialog_held.png`, `4_dialog_after_processing.png`,
`5_pick_empty.png`, `5_pick_cantonese.png`, `6_playlist.png`, `6_playlist_picked.png`,
`6_playlist_all_cantonese.png`. Not compared pixel by pixel with the mockup boards.

**Canvas (8.1).** Four boards (empty, picked, held, other pages) copied into the Phone UI
reference as `DialogZhEmpty`, `DialogZhPicked`, `DialogZhHeld`, `ZhOtherPages`, with a `zhTitle`
and the blue `zhNote`, at x 2600-4400, y 9820, to the right of the Download dialog section (the
space under it is taken by Song Info). Ken's call: the "now" board is not carried over, and the
standalone mockup canvas `f426f30c-0cde-4c23-9c33-6d19b9768476` stays for now (deleting it was
declined). The note stays blue until landing.

Stopped here: 7.5 next; 6.2 waits for GATE H.

### 2026-12-12 — GATE H calls and read (Opus 5.5)

Ken's calls are the `note:` lines in `/home/ken/pikaraoke-songs/zh_build/phase6/LISTEN.txt`,
listened on the Linux box with `zh_build/play_stacked.py` (original and snapped stacked in one
file), not on Windows mpv as 6.1 specified. Read against GATE H from that file and the per-song
`extends.json`; no new runs.

**Part A** (snap on, against Phase 5):

| row | song | lang | extended | Ken |
|---|---|---|---|---|
| A1 | #4 ocDo3ySyHSI | Mandarin | 25 | better |
| A2 | #8 RIq7Tz9nYD8 | Mandarin | 32 | better |
| A3 | #12 UmTB6E5mU5w | Cantonese | 42 | better |
| A4 | #13 CvKvXNiXQZc | Cantonese | 37 | better |

**Part B** (snapped against original):

| row | song | line | last char | old end s | new end s | extend s | to bound | Ken |
|---|---|---|---|---|---|---|---|---|
| B1 | #11 | 34 | 我) | 259.84 | 263.27 | 3.44 | False | better |
| B2 | #7 | 21 | 流 | 181.72 | 184.88 | 3.15 | False | better |
| B3 | #7 | 11 | 友 | 94.58 | 97.62 | 3.04 | False | better |
| B4 | #11 | 13 | 我 | 91.40 | 94.35 | 2.95 | False | better |
| B5 | #9 | 19 | 見 | 164.20 | 167.03 | 2.83 | False | better |
| B6 | #14 | 32 | 吻 | 219.44 | 222.07 | 2.63 | False | better |
| B7 | #5 | 25 | 心 | 193.68 | 196.12 | 2.44 | False | better |
| B8 | #14 | 34 | 人 | 235.76 | 238.12 | 2.37 | False | better |
| B9 | #14 | 23 | 吻 | 176.04 | 178.94 | 2.90 | True | better |
| B10 | #1 | 25 | 開？ | 193.88 | 195.78 | 1.90 | True | better |
| B11 | #1 | 32 | 天 | 265.90 | 267.32 | 1.42 | True | better |
| B12 | #3 | 54 | 哼 | 166.30 | 167.38 | 1.08 | True | "same as b13" |
| B13 | #3 | 53 | 哼 | 163.94 | 165.00 | 1.06 | True | "worse, there's a constant long shout in the background, while these short shouts are on top of it" |
| B14 | #11 | 0 | 過 | 24.48 | 25.50 | 1.02 | True | better |
| B15 | #9 | 12 | 願 | 123.64 | 124.62 | 0.98 | True | better |
| B16 | #16 | 16 | 好 | 133.52 | 134.50 | 0.98 | True | better |
| B17 | #9 | 15 | 面 | 139.48 | 140.10 | 0.62 | True | better |
| B18 | #10 | 7 | 價 | 57.96 | 58.58 | 0.62 | True | better |
| B19 | #15 | 9 | 強 | 117.44 | 118.08 | 0.64 | False | better |
| B20 | #1 | 33 | 拜 | 275.08 | 275.68 | 0.60 | True | better |

"better" in Part B is Ken's word for *snapped better*; B12 and B13 read as *original better*.

**Outcome: H-2 (mixed).** Part A 4 of 4 better; Part B 18 of 20 snapped better, 2 original
better, none same or both wrong.

**What the two rows share** (the fields GATE H names):

- *To the bound:* both are, but so are 9 of the 18 better rows (B9-B11, B14-B18, B20), extending
  0.60-2.90 s. Not a separator.
- *Extension size:* 1.06 and 1.08 s sit inside the better rows' range on both sides of the bound
  (0.60-3.44 s). Not a separator.
- *Song and language:* both #3, Mandarin. Mandarin rows from #1, #5 and #7 and Part A's #4 and #8
  were better.
- *Beyond those fields:* both lines end in the interjection 哼, a short shout over a held
  background voice (Ken's note). The voice stays near the line's sung level after the shout, so the
  snap finds no fall and runs to the bound. Across every extended line in the fifteen
  `extends.json` files, three end in 哼 (#3 lines 53, 54, 56; line 56 extends 0.24 s, not to the
  bound, not in Part B) and none ends in another interjection (哈 嘿 喝 呵 啊 呀 哦 喔 嗚 吼 嘛 啦 耶
  噢 唉 searched). #3's other 17 extensions are 0.16-0.55 s, none heard.

**Options for Ken:**

1. **On everywhere**, as 6.2 specifies; an open-issues entry at landing for a short shout over a
   held backing voice running to the next line.
2. **On, skipping the end extension when a line's last character is 哼** (a keyword argument of
   `snap_line_ends`, default off, set on the Chinese route). It rests on one song and one
   character; widening the list beyond 哼 has no listening behind it.
3. **Off.** Nothing heard supports it.

**Opus's proposal: option 1.** 22 of 24 calls better, the two bad rows are one moment repeated in
one song, and option 2's character list would be fitted to that moment; GATE H allows no detector
tuning in this phase, and a character list is close to that.

**Ken's ruling (2026-12-12, chat):** option 1, on everywhere; "note the general scenario for
revisit when there are more chinese songs (it will definitely affect more than just the 哼
character)": ruling 36, open-issues entry added to Landing.

### 2026-12-12 — 6.2 end snap on for Chinese lines (Sonnet 5.5)

Commit `f80b11f3` `feat(lyrics): end snap on Chinese lines`, per ruling 36: on for every Chinese line,
no restriction, no kwarg on `snap_line_ends`.

- `_run_chinese` calls `snap_line_edges(line_objects, vocal_wav)` in place of `snap_line_onsets`:
  one envelope decode, onsets then ends; no heard words, no doubted sources. The docstring's list of
  what does not run loses the end snap.
- Bundle `ctc`: `onset_snap` now reads the result's `onset` stats (`n_snapped`, `snaps`, `bailed`);
  new `end_snap` holds `n_extended` and `extends`. A failed decode returns one flat
  `{"bailed": ...}`: it lands in `onset_snap`, and `end_snap` is `{}`. `long_sweeps` is still counted
  after the snaps.
- Tests (`tests/unit/test_lyric_align.py`): the Chinese fixture now stubs `snap_line_edges`; the
  bundle records both snaps; a held last character with a stubbed envelope (decoded once) is
  extended, `ctc.end_snap` reports it, and its `\kf` in the written `.ass` is over 1.5 s.
- Suite 6137 passed; pre-commit clean on the two files. Self-Review only.
- Existing Chinese songs get the snap on their next retime; no bulk rerun.

Stopped here: 7.5 (catalog regen) next.

### 2026-12-12 — 7.5 i18n catalogs (Sonnet 5.5)

Commit `3d8bae95` `i18n: regenerate translation catalogs for the Chinese failure flag`: the one
regen for Phases 7 and 8 (Phase 8 added no msgid). Extract, update and compile per
`_TRANSLATION.md`; pre-commit's whitespace fix ran before the compile.

- 3 msgids new: `%(n)d unsure`, `Unsure`, `The other %(guessed)s may not match the singing. Check the lyrics.` Untranslated in every locale; they read in English. The rest of the diff is line-number churn in the `#:` references.
- Review finding 4 (Song Info's "N unsure" with no line for score-only unsure lines) stays open: not a catalog matter, Ken's call.

Stopped here: Phase 7 is complete; Landing is next.

### 2026-12-12 — GPU room check on the production box (Ken running, Opus 5.5)

Phase 5 checked the model swaps on the Windows card only. Ken ran the swap procedure on the RTX
2060 with five songs not already in the library: 周杰倫 稻香, 周杰倫 七里香 (zh), Beyond
光輝歲月, 陳奕迅 浮誇 (yue), Journey Don't Stop Believin'. Steps: idle baseline; one zh; zh back
to back; yue pair; English; idle; a mixed English/zh/English queue. Ken: steps 1-7 all as
expected (swaps in order, whisper and CTC never loaded together, every song finished). Step 8
(kill the CTC subprocess mid-align) not run.

`nvidia-smi` memory every 2 s, 568 rows, no timestamps (`memory.used` only): lowest 1043 MiB
(before the app started), highest 5387 MiB of 6144. Values seen most often: 4289 (117 rows),
4673 (82), 2975 (67), 3535 (59), 4671 (58), 5387 (23). No OOM.

Ken noticed the processing terminal goes quiet at cue-align (English) and CTC align (Chinese),
then prints a burst of lines. Read of the code: the relay is immediate (`process_terminal.py`
polls the PTY every 0.1 s; `_PtyHandler` writes straight through), and neither the CTC worker
nor the whisper call logs while it runs, so the stage's after-align lines (fill, snap, writer,
bundle) all land together once the call returns.

Ken's terminal log (`~/Downloads/log.txt`, 14:16:44-14:36:27) confirms both points.

- Swaps, in order: whisper stopped for zh 14:19:39 (CTC loaded 3.5 s); 七里香 at 14:21:16
  with no reload; zh stopped, yue loaded 14:22:46-14:23:00 (9.3 s), whisper not started between;
  浮誇 with no reload; yue stopped, whisper started 14:25:42-14:25:57 (11.5 s). Mixed queue
  (Regenerate): Journey on whisper; 光輝歲月 stopped whisper, yue loaded 1.6 s; Jason Mraz
  "Lucky" stopped yue, whisper loaded 9.0 s. No error or traceback.
- The quiet stretches, and what fills them. Every line in a burst carries the same second.
  - CTC align: 3 s, 3 s, 8 s and 6 s from the model ready (or the stage start) to the burst.
  - Cue-align: the `Cue-align sections` bar ends, then about 60 s with no line (Journey: bar
    done about 14:27:31, burst 14:28:32; on Regenerate 14:33:17 to 14:34:20) and about 30 s for
    "Lucky" (14:35:57 to 14:36:27). That stretch is the cue rescue, which logs only its one
    summary line at the end.
- Two of the five picks were live recordings, not the studio track: 浮誇 is a 2025 Macau concert
  encore (`KgQx3Ob8l8A`), Journey the 1981 Houston show (`VcjzHMhBtf0`). That doesn't matter for
  the swap check.
- 光輝歲月: 9 of 45 lines unsure, one 5.2 s held character (line 41), the same on Regenerate.
  浮誇: 1 unsure line.
