# Open issues: Pipeline and lyric sources

Part of `plans/open-issues.md`; the rules for entries are there.

## Pipeline and Chinese lyrics (pre-existing on `Dev2027`)

From the `library_tools` real-world run, 2026-10-20. Record: `library-tools.md`.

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

## Film subtitles (on `Dev2027`)

- **A film cue with both singers on the same words shows the phrase twice.** Film subtitles write
  "- X / - X" when two singers share a line. `srt_cues._clean_cue` strips the dashes and joins the two
  lines, so the phrase is timed twice; when it is sung once, the second copy is squeezed or stretched
  and pushes the words after it late (up to 4.9 s in Without You). Found in the overnight run of
  2026-12-30; measured, not heard.
  Counted 2027-01-01 over `~/pikaraoke-songs/subtitles`: 91 such cues in 10 songs. 81 are in the four
  Rent songs below; by the hand timing 75 are sung once and 6 are sung twice, one singer after the
  other, so always dropping a copy would be wrong. The other 10 cues, in six songs, are not checked.
  Candidate: when both dashed lines have the same words, keep one copy unless the transcriber hears
  the phrase twice in the cue's window. In I'll Cover You it heard each phrase once, to about 0.1 s;
  in I Should Tell You it was no help on the long notes.
  The four songs are fixed by hand and pinned, so the fault returns only on a regen or a new film song.
  Not ruled. In the lyric pipeline, so Large unless Ken waives it. Record:
  `plans/pipeline-rebuild/overnight-run.md` on `pipeline_rebuild`.
  Seen in: Rent - I Should Tell You (27 cues), I'll Cover You (23), What You Own (22), Without You (9);
  Take Me Or Leave Me (10 lines in an already cleaned sheet; 3:19-3:37 still shows it).
  Not checked: Hurt Feelings (3), Foux du Fafa (2), Santa Fe (2), Hiphopopotamus (1), How It's Done (1),
  Goodbye Until Tomorrow (1, at 6:47; probably the two goodbyes Ken heard on 2026-12-22 as sung at once).

## Chinese timing (on `Dev2027`; plan on `archive/chinese_build`)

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
