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
  Triage 2026-12-18: Large, cue-align cluster (shares the survey of real final holds
  with alignment.md's "The last line's window has no hold cap").
  Ken 2026-12-22: in the cue-align plan, starting with a listen. Eight songs have an end extended
  by over 10 s in the 2026-11-20 log, which gives the song's longest extension, not always the
  last line's: Over The Moon 19.71, Paradise 18.59, We Don't Talk About Bruno 17.48, Defying
  Gravity (`AoON1CyhQAM`) 13.46, Will I 13.11, Gravity 11.85, Goodbye Until Tomorrow 11.12,
  Prince Ali 10.77. Control for a real long note: I Will Always Love You (5.82).
- **A cancel set before a job starts is lost inside the subprocess.** The main app now
  refuses to send a job whose cancel is already set (`ModelWorker._run_job`), but a cancel
  forwarded just after the job is sent can still land before the subprocess's own pre-job
  `drain_pipe(cancel_recv)` and be discarded, so the job runs to the end (whisper
  `_whisper_worker_main_inner`, CTC `_serve`, stem `_worker_main`; the same on `dev` before
  the refactor). The cause is the subprocess drain; a fix is a job-numbered cancel or draining
  only what predates the job message. Found in the worker_lifecycle review (finding 8, log on
  `archive/worker_lifecycle`).
  Triage 2026-12-18: Worthwhile, pipeline concurrency, so Large; the window needs a cancel
  within milliseconds of a job start.

## Chinese timing (on `dev`; plan on `archive/chinese_build`)

Review findings from `27a30ccd..5ca58bec` (2026-12-09) first, then what the build left
unbuilt on purpose. Record: `plans/chinese-timing-build.md` on `archive/chinese_build`.

- **The English-caption hole.** A Chinese song the language trigger misses that has a
  manual English caption is timed as English, with the translation as its lyrics (龍捲風
  was the case; the probe's GATE ZS read). The caption gate has no language check (the
  Jay Chou case, 龍捲風, from the 2026-10-20 run, is the same hole). Ruling 25.
  Triage 2026-12-18: Large, Chinese timing cluster (the fix needs a language check the
  trigger lacks: a routing design question).
- **No "Other" or Hokkien choice.** The language pick is Mandarin or Cantonese, two
  choices; a song in another Chinese language, Hokkien for one, has no honest answer.
  Ruling 14.
  Triage 2026-12-18: Large, Chinese timing cluster, parked (feature: no timing route to
  send such a song to).
- **Revisit when the Chinese library grows.** Three calls Ken put off until there are more
  Chinese songs; nothing built for any:
  - *Lyric-fit routing* (ruling 11): the trigger's miss rate (Chinese songs it misses,
    which then wait for a pick).
  - *Share of song time in long sweeps, as a failure flag* (ruling 29). The flag today is
    a held line (a long sweep) plus the CTC confidence score; revisit when more failures
    appear.
  - *The end snap can run a short shout over a held backing voice on to the next line*
    (ruling 36). The snap reads the held voice as a held note and extends the end to the
    next line's bound. 22 of 24 calls were better with it on; the two worse are #3 (Jay
    Chou) lines 53-54. Not a per-character problem (哼 is only the case heard), so no
    character list.

  Triage 2026-12-18: Chinese timing cluster, parked.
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
  Not ruled. Raised 2026-12-15.
  Triage 2026-12-18: Large, Chinese timing cluster, parked until a Chinese song's lines
  wander (no case yet).
- **Edit words takes a backing group on a Chinese song and the regen drops it silently.** A
  caption or LRCLIB sheet's page accepts a typed (group), but the Chinese route never reads
  parentheses, so it is on neither the TV nor the page after the regen. Candidate: clean it
  away on save, as for movie subtitles. Left out of `plans/backing-hand-edit.md` on
  `archive/backing_hand_edit` (Ken 2026-12-22, ruling 3).

## LRCLIB timing picked at download

- **SexyBack's repeated lines come out early and overlapping in three places.** Ken
  listened (2026-11-18): at 1:25, 2:31 and 3:20 "all the lines are there, just overlapping
  and early", the same repeated lines each time; he ruled "ship and log". The bundle marks
  lines 19-25, 45-51 and 65, 69-71, 74-75 as re-paced (timed from their cue spans, not from
  heard words; 21 of its 79 lines are re-paced), and the line before each block ends 1.05-3.18 s
  after the block's first line starts. Not the pick order (a video-matching record's fit puts
  every line at the same clip time to within about a second) and not the aligner's `NoneType`
  failure (a new bundle's `aligner_failed` stat lists those): SexyBack's one failure
  was line 78. Why these blocks were re-paced instead of placed from the singing is not shown.
  alignment.md's "A re-paced line can start before the previous line's end" was dropped
  2026-12-18 as accepted for single fill lines; these are whole blocks. Not ruled beyond
  shipping. Record: `plans/lrclib-fit-pick.md` on tag `archive/lrclib_fit_pick`, Results rows 21-24.
  Triage 2026-12-18: Large, cue-align cluster.
  Ken 2026-12-22: waits for more songs (one case: 21 of 79 lines re-paced, against at most 10 of
  119 in the 150 cue songs of the 2026-11-20 log).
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
  Triage 2026-12-18: Large, cue-rescue cluster (the transcriber hears the line earlier; the
  heard-aimed move was not kept).
  Ken 2026-12-22: parked; listen again after the cue-align plan.
