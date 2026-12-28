# Chinese line windows

Model: Claude Sonnet (builds every phase); Claude Opus reads the gates and reviews.
Size: Large. Branch `chinese_second_pass`, off `dev` at `9ba403cd`. Log: `chinese-line-windows-log.md`.

**Goal.** A Chinese song's lines sit where they are sung. Line times come from LRCLIB, as cue align
takes them from captions; a model times the characters inside each line's window. Today the whole
sheet is aligned to the whole song at once, so a silent intro, film dialogue, an ad-lib or a repeat
missing from the sheet pulls lines away: 5 of 28 songs.

**Status:** specified 2026-12-27, nothing built. Next: Phase 0.

## Rulings (Ken, 2026-12-27)

1. **Windows on every Chinese song** with a fitting LRCLIB record, not only when the sweep warning
   fires. Downloads and regens.
2. **The Chinese CTC model times the characters inside the windows**, unless Phase 0 overturns it.
3. **Phase 0 comes first:** a few songs through whisper cue align in the same windows, to see whether
   a song with a fitting record can skip the model change.
4. **The app edits the lyrics by itself:** adds repeats of lines the sheet already has, drops lines
   that are not sung, and lists both on the song page. **Never on a custom sheet:** there it only
   lists them.
5. **Leftovers:** any song that still has a long sweep is on the "looks poor" list, however few its
   bad lines. No whisper pass for songs with no record.
6. **The silence rule is dropped** (keeping characters out of silent stretches): only songs with no
   record would need it, and none of those breaks on silence. To open issues.
7. **Offline first.** Ken listens to every line with a character that moved over 0.3 s, and every
   added or dropped line, biggest first, neighbours grouped.
8. **Pass bar:** DYptgVvkVLQ, m78lJuzftcc, RPWDeLqsN0g and jeRu6h4XbUU match the answer key, and Ken
   hears nothing worse anywhere else. A place he calls worse is fixed before the build.
   TCtLOvA6oww (live) has no fitting record and is only flagged.
9. **The answer key is right by ear** (`~/pikaraoke-handmade/tools/chinese/retime.txt`).

Assumed, not objected to:

- No fitting record, or LRCLIB down: the song is timed as today.
- A record line that repeats nothing in the sheet is listed, not added.
- mIF-nn_y2_8 (吻別) is Mandarin but was timed as Cantonese: every test runs it as `zh`.
- "Use no LRCLIB match", chosen on the song page (`lrclib_skipped`), turns the windows off for that
  song. The offline test ignores it (RPWDeLqsN0g carries it).
- `SCHEMA_VERSION` is not raised: that would mark every English song behind.

## Fixed facts

- **Never written to:** the library's `karaoke/*.ass` (handmade, pinned) and
  `~/pikaraoke-handmade/`, except its `zh-windows/` folder, which holds this plan's data and outputs.
- The app's original timing: `~/pikaraoke-handmade/app-versions/*.ass`, and `ctc.units` in each bundle.
- Whisper and a CTC model are never loaded together; `GpuRoom` alone starts and stops them. Close the
  app before a GPU run; leave 15 minutes between long ones.
- LRCLIB throttles: one query at a time, a pause between, every answer saved to
  `zh-windows/records/<id>.json` and read from there afterwards.

## The method

Pure code in a new `pikaraoke/lib/chinese_windows.py`: no torch, no network. The offline scripts and
the align stage run this one module.

1. **First pass:** today's whole-song CTC align. It is right for most lines of every song but
   TCtLOvA6oww, and that is what finds the record's shift.
2. **Fit each synced record to it.** Compare characters, folded to Simplified and lower case, with
   punctuation dropped. For each sheet line whose first character matches the first character of a
   record line, the offset is first-pass start minus stamp. A **run** is 3 or more matched lines in
   song order with offsets within 0.75 s of the run's median, stepping over at most 2 strays. Runs
   may differ (DYptgVvkVLQ: +14.8, then +36.0).
3. **The bar:** at least 60% of matched lines are on runs, at least 80% of the sheet's characters are
   in the record, at least 8 lines match, and the runs' shifted record times never go backwards. From
   the first-pass table in the log: the four songs to fix score 67-93%, TCtLOvA6oww 31%, and
   UmTB6E5mU5w passes on runs by chance (68%) but holds 49% of the text.
4. **The pick among passing records:** most lines on runs; then fewest record characters that match
   nothing in the sheet and repeat nothing in it; then the timing most records carry; then lowest id.
   A record the admin picked on the song page wins if it passes.
5. **Line spans.** Record cues come from `lrc_to_srt` (a blank stamp ends a line). Each takes the shift
   of its run; between two runs with one shift, that shift; between two different ones, see 6. A sheet
   line's span covers the record cues its characters match. Lines sharing a cue share its span. A
   sheet line the record lacks goes in the window between its neighbours.
6. **Edits.**
   - *Drop* a sheet line lying between runs of different shifts when its window is silent under both
     shifts (80% or more of it more than 30 dB under the stem's 90th percentile level).
   - *Add* record lines that match no sheet line but do match another sheet line's text (0.85 or more
     alike), when their window is not silent. The added line shows its twin's text as the sheet has it.
   - Custom sheet: neither is applied, both are listed. A line that would be dropped keeps its
     first-pass time.
7. **Windowed pass.** `cue_align.segment_by_gaps` on the spans gives the sections; each section's units
   are aligned to its own frames only. A line that then starts over 1.5 s from its span's start is
   aligned once more alone, from 0.75 s before its span to 0.75 s after. Still off, or a section too
   short for its characters: keep the result nearer the span and record the line.
8. Then as today: `fill_untimed`, `line_objects`, the edge snaps, `long_sweeps`.

The numbers in 2, 3, 6 and 7 are starting values. Phase 1 may move them, for all songs at once, with
the before and after in the log. Never per song.

## Phases

| Phase | What | Reads / rules |
|---|---|---|
| 0 | whisper against CTC in the same windows, 4 songs | **GATE W**: Ken's blind listen |
| 1 | the method offline on all 28 songs | **GATE L**: Ken's listen to the major changes |
| 2 | the build: worker, stage, bundle | review |
| 3 | the song page and "looks poor" | **GATE A**: Ken sings new songs |
| 4 | open issues, landing, retiring | |

### Phase 0: can whisper do it? (`scripts/zh_windows/phase0.py`)

**Songs:** DYptgVvkVLQ and RPWDeLqsN0g (`zh`), qu_FSptjRic and 8NJVNkzhJM4 (`yue`): the four Ken
judged whisper on over whole songs (2026-10-30, ruling 7 on `archive/chinese_karaoke`).

**Same for both arms:** the sheet lines, the spans, the sections, the edge snaps, the `.ass` writer.
Lines and spans come from the answer key here (its line starts for the shift, its added and dropped
lines), so neither the fit nor the edits can blur the comparison. Only the character timing differs.

- **C:** CTC on each section's frames (method 7).
- **S:** whisper through `cue_align.align_song`, with a space between characters so each is a word;
  production align and refine settings, `language` `zh` or `yue`. stable-ts splits by character for
  `zh` but not `yue`: use the probe's fix (a `yue` tokenizer with `language_code` set to `zh`;
  "stable-ts and Cantonese" in `archive/chinese_karaoke:plans/chinese-character-timing.md`).

**Time per song, on this box:** C is whisper stop, model load, first pass, windowed pass, model stop,
whisper start. S is the de-reverb gate's transcribe, then the section aligns with refine. Report S
without refine too, as a time only.

**Shift check for S:** run method 2-4 with whisper's transcript in place of the first pass. Does it
give the same runs, within 0.75 s? Whisper repeats and invents text, so match characters by order and
time, not text alone.

**Listen:** `zh-windows/phase0/`, two `.ass` per song named `A` and `B`, order random per song, the
answer in `KEY.txt`, not in the sheet. `LISTEN.md` gives the video and both `.ass` paths, then up to
8 places per song where the arms differ most.

**GATE W.** Whisper takes over songs with a fitting record only if all three hold: Ken calls it at
least as good on all four songs; its transcript finds the right shift on all four; it takes no longer
per song than C. Otherwise ruling 2 stands. If whisper wins, stop: Opus respecifies 1 and 2, because
the first pass goes and songs with no record still need the CTC route.

### Phase 1: the method on 28 songs (`scripts/zh_windows/phase1.py`)

1. Fetch and save the records for all 28 (query as `lrclib.query_text`, then the title alone).
2. Build `chinese_windows.py` with its unit tests. Run the method on every song with both CTC models,
   sheet from the bundle's `lyrics.lines`, custom sheets as custom.
3. Log per song: record, runs, bar numbers, lines added, dropped and listed, long sweeps before and
   after, lines re-aligned alone, characters moved over 0.3 s and the largest move. For added lines,
   the mean CTC score beside their twin's.
4. The four broken songs against the key: each line start and character start, share within 0.2 s and
   0.5 s, every miss over 0.5 s listed.
5. `zh-windows/phase1/`: old and new `.ass` per song, and `LISTEN.md` under ruling 7 with m:ss.

**Stop before Ken listens if** one of the four songs fails the bar, a song that works today loses a
line, or the key comparison shows a miss over 0.5 s that the log can't explain. Opus reads it first.

**GATE L** is ruling 8.

### Phase 2: the build

- **Worker.** `CtcAlignWorker.align_windows(windows)`, each window `(t0, t1, units)`, on the emission
  kept from the `align` just before it, so the model runs once per song. The worker drops the emission
  after it, on the next `align` and on a cancel. A window with too few frames answers None for that
  window, not an error for the song. Cancel lands between windows.
- **Stage.** `_run_chinese` splits into: first pass, record search and fit, windowed pass, outputs. It
  is past 50 lines already. The search is a sibling of `lrc_auto_timing.check` and like it never
  raises. Search failed, no record or none passing: today's path, unchanged to the byte.
- **Bundle.** `lyrics.lines` holds the lines as shown, so `ctc.units` still matches them
  (`unsure_line_ids`). New `ctc.windows`: outcome, record id, runs, bar numbers, `added`, `dropped`,
  `listed`, lines re-aligned alone. A regen that starts from edited lines changes nothing further.
- **Record on disk.** The `.lrc` the fill already keeps is replaced only by a record that passed, and
  never over one the admin picked or skipped.
- **Tests:** the bar on the shapes of the five songs (two shifts, missing repeats, a live tempo, a
  different lyric); custom sheets untouched; search failure equals today; `align_windows` with a fake
  model, its cancel and short window; edited lines through a second run.

Commits: (1) `chinese_windows.py`; (2) the worker's windows; (3) the stage and bundle.

### Phase 3: the song page

- The Alignment tab says which record placed the lines, or that none fitted, and lists the lines added,
  dropped, and (custom sheet) only suspected, with times.
- `SongStatus.poor` is also true when `long_sweeps` is above 0. PrGsAMbgUh4 may stay a false alarm.
- Catalogs regenerated in their own commit (Haiku).

**GATE A.** Ken adds three new Chinese songs in the app, at least one Cantonese, and sings them.

### Phase 4: open issues and landing

- Delete "No LRCLIB timing route for Chinese songs" from `plans/open-issues/pipeline.md`.
- Add: the silence rule (ruling 6); caption times as windows for a Chinese song with a `.srt` sheet (0
  of 28 songs, 2026-12-27, parked until one shows it); songs with no fitting record (2 of 28 measured,
  2 not settled).
- Land and retire per `feature-process`.

## Reviews

After Phase 2, Opus in a fresh session: `/code-review high <first>..<last>` naming
`chinese_windows.py`, `ctc_align_worker.py`, `lyric_align.py`, "The method" and "Phase 2" here, the
log's Guessed lines, three finder angles (correctness, simplicity, robustness), and the profile: one
admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a drive root.
Phase 3: Self-Review covers it.
