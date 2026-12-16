# Open issues: Pipeline and lyric sources

Part of `plans/open-issues.md`; the rules for entries are there.

## Pipeline and Chinese lyrics (pre-existing on `dev`)

From the `library_tools` real-world run, 2026-10-20. Record: `library-tools.md`.

- **The end snap can stretch a song's last line into the outro.** NSYNC -
  Paradise on its LRCLIB sheet (2026-10-30): a one-word last line with a 1.77 s
  cue is extended 18.59 s, to 1 s before the video ends (Ken: "slow crawl on
  the last line"). Nothing after the last line bounds the extension. Likely
  the end-side blind spot (extension onto another voice) recorded on
  `archive/edge_snap_refine`. Record: `lyric-source-lists.md` Results row 21.
  Triage 2026-12-15: timing cluster (with edge snap).

## Chinese timing (on `dev`; plan on `archive/chinese_build`)

Review findings from `27a30ccd..5ca58bec` (2026-12-09) first, then what the build left
unbuilt on purpose. Record: `plans/chinese-timing-build.md` on `archive/chinese_build`.

- **Three copies of the model-worker lifecycle.** `CtcAlignWorker`'s start,
  stop, kill, job loop and pipe handling repeat `WhisperWorker`'s and
  `StemWorker`'s almost line for line; only the PTY redirect is shared
  (`_ipc`). CLAUDE.md asks for one at the third copy; the plan left it. Fix: a
  base worker handle in `_ipc`, each worker keeping only its job messages.
  Touches the whisper and stem workers, whose tests have three known failures
  on the Windows box (Test suite, below); its own commit.
  Triage 2026-12-15: Large (concurrency), with the late-cancel hang below.
- **A late cancel can hang the queue (CTC and whisper workers).** After a job
  the parent (the `finally` of `CtcAlignWorker.align` and
  `WhisperWorker._run_job`) and the child (its `_serve` loop's `finally`) both
  drain the same cancel pipe. When both `poll(0)` see the one pending byte, one
  `recv()` takes it and the other blocks forever, so the job thread never
  returns. Needs a cancel landing after the child's last window check. Fix:
  drop the parent's post-job drain (its pre-job drain is safe: the child is
  idle then). With the lifecycle refactor above, or alone in both workers.
  Triage 2026-12-15: Large by rule (concurrency), Small-shaped: Ken may waive. First among the Large ones: a hang stops the whole queue.
- **The English-caption hole.** A Chinese song the language trigger misses that has a
  manual English caption is timed as English, with the translation as its lyrics (龍捲風
  was the case; the probe's GATE ZS read). The caption gate has no language check (the
  Jay Chou case, 龍捲風, from the 2026-10-20 run, is the same hole). Ruling 25.
  Triage 2026-12-15: parked (Ruling 25).
- **No "Other" or Hokkien choice.** The language pick is Mandarin or Cantonese, two
  choices; a song in another Chinese language, Hokkien for one, has no honest answer.
  Ruling 14.
  Triage 2026-12-15: parked (Ruling 14).
- **Lyric-fit routing as the Chinese set grows.** Ken: revisit the miss rate (Chinese
  songs the trigger misses, which then wait for a pick) once the Chinese library is
  larger. Nothing built. Ruling 11.
  Triage 2026-12-15: parked (Ruling 11).
- **Share of song time in long sweeps, as a failure flag.** The flag today is a held line
  (a long sweep) plus the CTC confidence score. The share of a song's time spent in long
  sweeps is not built; revisit it when more failures appear. Ruling 29.
  Triage 2026-12-15: parked (Ruling 29).
- **The end snap can run a short shout over a held backing voice on to the next line.**
  The snap reads the held voice as a held note and extends the end to the next line's
  bound. 22 of 24 calls were better with it on; the two worse are #3 (Jay Chou) lines
  53-54. Not a per-character problem (哼 is only the case heard), so no character list.
  Revisit with more Chinese songs. Ruling 36.
  Triage 2026-12-15: parked (Ruling 36).
- **No LRCLIB timing route for Chinese songs.** The English route (`archive/lrclib_fit_pick`,
  reviving `archive/lrclib_auto_timing`) fits LRCLIB records to the transcriber's heard words
  and times the song by cue align from the passing record. It was never tried on a Chinese
  song, and it can't run on one as built: (1) Chinese songs skip whisper, so there are no heard
  words; (2) the fit tokenises on spaces with exact equality (`_tokenise_lines` makes a Chinese
  line one or two whole-phrase tokens), so whisper's 1-3 character pieces never match; (3) cue
  align times words with whisper, while Chinese lines are timed by H/Hal over 30 s windows.
  A port needs heard text (a whisper transcribe in the picked language, or H/Hal's own greedy
  decode), a per-character fit folded to Simplified with OpenCC, its own pass bar (GATE Q's
  was frozen on English), and a cue-align driver that runs H/Hal inside each line window.
  Evidence so far: Phase 0b of `plans/chinese-character-timing.md` (`archive/chinese_karaoke`)
  found 0.84-0.91 character recall of whisper transcripts against LRCLIB records on four songs
  (homophones; Mandarin spellings on Cantonese), enough to anchor a fit but untested for timing;
  Phase 4 fetched LRCLIB records for all 16 probe songs (`zh_probe/` on `D:` only). What it
  would buy: guaranteed line placement where the whole-song alignment wanders, a failure no
  Chinese song has shown yet. A record picked as text on `archive/lrclib_lyrics` already has its line
  stamps, so only the clock-fit check would be needed there. First step if pursued: an offline
  per-character fit of those LRCLIB records on the 16 songs (offset and speed found or not).
  Large (alignment pipeline). Not ruled. Raised 2026-12-15.

## LRCLIB timing picked at download

- **SexyBack's repeated lines come out early and overlapping in three places.** Ken
  listened (2026-11-18): at 1:25, 2:31 and 3:20 "all the lines are there, just overlapping
  and early", the same repeated lines each time; he ruled "ship and log". The bundle marks
  lines 19-25, 45-51 and 65, 69-71, 74-75 as re-paced (timed from their cue spans, not from
  heard words; 21 of its 79 lines are re-paced), and the line before each block ends 1.05-3.18 s
  after the block's first line starts. Not the pick order (a video-matching record's fit puts
  every line at the same clip time to within about a second) and not the aligner's `NoneType`
  failure (a new bundle's `aligner_failed` stat lists those): SexyBack's one failure
  was line 78. Why these blocks were re-paced instead of placed from the singing is not shown;
  same family as "A re-paced line can start before the previous line's end". Not ruled beyond
  shipping. Record: `plans/lrclib-fit-pick.md` on tag `archive/lrclib_fit_pick`, Results rows 21-24.
  Triage 2026-12-15: timing cluster.
- **A line the record stamps late stays late (Who You Are 1:49, Here We Go 0:03).** Ken (2026-11-18): "1:48
  late line, otherwise good". Line 21 ("'Cause everything inside me screams") is shown at
  109.6 s, the record's own stamp (01:49.54); the transcriber hears its first word at 106.1 s
  and its last at 109.7 s. The pick passes: the fit calls a line mistimed only past 5 s, and
  this is one line, under the shift run's limit of two. Cue align tried to aim the line from the
  heard words (`heard_aimed_line_ids` holds 21) and did not keep the move
  (`heard_aimed_kept_line_ids` is empty); why is not read. One of the song's two re-paced
  lines (21 and 38). Not ruled. Record: Results row 24.
  Second case, NSYNC - Here We Go (`zqVejtQ2qCk`, record 19116608), moved onto the pick by
  `--lrclib-auto` on 2026-11-26. Ken: "opening line is late, otherwise good". The record stamps
  the opening line at 3.2 s (clip time, after the fit's shift), after the transcriber hears its
  three words (1.6-2.9 s), and the karaoke shows it later still, at 5.4 s, on top of the second
  line, so both are lit at once. No rescue step touched it (it is in none of the bundle's repace
  id lists). Record: `plans/regen-lrclib-auto.md` on tag `archive/regen_lrclib_auto`, Results rows
  7 and 9.
  Triage 2026-12-15: timing cluster.
- **Echo lines beside the lead overlap it on screen (Rolling in the Deep).** Ken
  (2026-11-18): the echoes overlap the main lines and are "more or less correct"; he asks
  whether the aligner handles overlapping lines badly. Its bundle: 45 backing groups, 32 kept,
  of those 20 by consistency alone (timed from where the same text was heard earlier), 9 heard
  and 3 vocable. An echo sung over the lead is mostly not among the transcriber's words, so its
  time is inferred, not heard; that is the likely reason, not measured. It is the keep rule as
  ruled (Decision 36 shows an automatic pick's backing vocals like a manual pick's), not new to
  the automatic pick. A pair that overlaps on screen is also listed under "Backing vocal lines"
  ("An echo on its cue can show over the next line's early first word"). Not ruled; no echo
  seen placed wrong. Record: Results row 24 and row 23's disk read.
  Triage 2026-12-15: backing cluster.

