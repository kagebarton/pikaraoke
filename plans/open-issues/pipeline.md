# Open issues: Pipeline, lyric sources and loudness

Part of `plans/open-issues.md`; the rules for entries are there.

## Pipeline and Chinese lyrics (pre-existing on `dev`)

From the `library_tools` real-world run, 2026-10-20. Record: `library-tools.md`.

- **Library songs may lack their word-timed caption because of the bug above.**
  2026-10-26 count in `d:/shared/pikaraoke-songs`: 34 of 48 video songs have no
  `subtitles/<stem>.en.asr.json3`. The cause per song is not known: no ASR on
  YouTube, downloaded before the fetch existed (`0c5de67`, 2026-07-03), or lost
  to the 429. `dev` has no tool to re-fetch it; a fetched caption only takes
  effect at the song's next regen. Not ruled.
  Probed 2026-10-26 with the fixed request (`en,en-orig`, json3, 5 s apart; output in
  the session scratchpad, not the library), plus `--list-subs` on the empty ones:
  - 2 have a word-timed ASR track now: `TZ0pXUb5jVU` (#OutOfOz For Good, file
    date 2026-06-23, before the fetch existed; 280 words, frac 0.773) and
    `6q0JnftlH-I` (Standing Next to You, 2026-09-28; 223 words, 0.805). Only the
    second one could have been lost to the bug. Both bundles are `origin: srt`
    (caption route), and `_resolve_ytasr` runs on the Genius route only, so a
    regen with the track on disk would not use it; not copied in, not regenerated.
    The bug has cost the library nothing that the pipeline uses today.
  - 17 have no `en`/`en-orig` auto track (several list only machine
    translations of the manual caption into other languages).
  - 13 list an `en` auto track that is vtt-only and is the manual caption
    mirrored back (line-level, `♪` marks; checked on `WVe80iZtlYU`), so nothing
    json3 arrives: `WVe80iZtlYU 1OwfYjemrYw iWZmdoY1aTE 450p7goxZqg FQ3slUz7Jo8
    uuZE_IRwLNI TSVHoHyErBQ je0roKRn3nY zABLecsR5UE Eo-KmOd3i7s fJ9rUzIMcZQ
    3JWTaaS7LdU RPWDeLqsN0g`.
  - `8NJVNkzhJM4` (Eason Chan): YouTube's only original auto track is `th-orig`
    (Thai, misdetected); its `en` is a translation of that and drew HTTP 429.
  - `NSYNC - Paradise` has no video id in its name.
- **The auto-caption fetch leaves a stray `<stem>.en.vtt` in `subtitles/`** when
  the `en` auto entry is vtt-only (yt-dlp falls back from json3 to vtt;
  `_select_asr_track` only looks at `.json3`). Reproduced with the fixed
  request on `WVe80iZtlYU`. All five `.en.vtt` files in
  `d:/shared/pikaraoke-songs/subtitles` belong to songs in the 13 above, so this
  is likely where they come from (the Reset `.vtt` entry above may be the same
  file). Not ruled.
- A manual English caption that is a translation (Jay Chou, 龍捲風) passes the
  caption gate: no language check, and no way to send it to Genius instead.
- Mandarin on the joint route breaks (晴天: 24 of 42 lines absent, transcribe
  adds nothing, the LRCLIB fill finds no mapping). GATE L (`archive/edge_snap_refine`) closed
  2026-12-09; fixed by the Chinese character timing build (`archive/chinese_build`,
  `plans/chinese-timing-build.md`, landed on `dev` 2026-12-12): a song with a picked
  Chinese language is timed character by character by CTC, not by whisper. See "Chinese
  timing" below.
- The default Genius query strips all CJK characters (`EMOJI_PATTERN`'s range
  `U+24C2-U+1F251`).
- `stable_whisper.align` raises on its own failed-alignment `None`; the stage
  recovers but logs a traceback.
- **The end snap can stretch a song's last line into the outro.** NSYNC -
  Paradise on its LRCLIB sheet (2026-10-30): a one-word last line with a 1.77 s
  cue is extended 18.59 s, to 1 s before the video ends (Ken: "slow crawl on
  the last line"). Nothing after the last line bounds the extension. Likely
  the end-side blind spot (extension onto another voice) recorded on
  `archive/edge_snap_refine`. Record: `lyric-source-lists.md` Results row 21.
- **Whisper's refine pass may not earn its cost.** Settled; nothing to change.
  Refine is about 80% of every align+refine call: 78-157 s per cue song and
  36-59 s per joint song in a 14-song probe (2026-11-11). On the joint route it
  barely moves the output
  (most lines take transcribe timings, and edge snap owns line starts). On the
  cue route it moves many words about 0.4 s later, the direction of whisper's
  early-onset bias, but no reference on hand can say whether that is right.
  Ruled (Ken): cue refine stays on after the blind listen (2026-11-14, on
  tighter on 3 of 4 songs); joint refine-off closed no-go, untested
  (2026-11-16). A coarser `precision` was tested on 14 songs (2026-11-28) and
  closed no-go by the rule Ken set: 0.2 and 0.4 cut refine time 23% and 40%, but
  the median word keeps none of refine's correction, because the search stops
  before it reaches a move of about 0.4 s. Record: `plans/refine-ablation.md` on
  `archive/refine_ablation` (probe, report script and raw results under
  `scripts/`).
- **A caption that can't be read is still handed on as lyrics.** If
  `subtitles/<stem>.srt` isn't UTF-8 or has a broken timestamp, `lyrics_fetch`'s
  caption branch logs "Cannot read SRT", the length gate passes it as unmeasurable,
  and the job fails later in align (`read_text(encoding="utf-8")`), after
  extraction and stem separation. This happens on the plain caption path and on the
  Genius-down fallback (`d2579d75`, review 2026-12-14). The fix belongs in the
  branch, for both paths: reject an unreadable caption up front. Still open: what
  the admin is told. Only a hand-placed caption can hit this, since yt-dlp writes
  UTF-8. Not ruled.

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
- **A late cancel can hang the queue (CTC and whisper workers).** After a job
  the parent (the `finally` of `CtcAlignWorker.align` and
  `WhisperWorker._run_job`) and the child (its `_serve` loop's `finally`) both
  drain the same cancel pipe. When both `poll(0)` see the one pending byte, one
  `recv()` takes it and the other blocks forever, so the job thread never
  returns. Needs a cancel landing after the child's last window check. Fix:
  drop the parent's post-job drain (its pre-job drain is safe: the child is
  idle then). With the lifecycle refactor above, or alone in both workers.
- **The English-caption hole.** A Chinese song the language trigger misses that has a
  manual English caption is timed as English, with the translation as its lyrics (龍捲風
  was the case; the probe's GATE ZS read). The caption gate has no language check (the
  Jay Chou bullet under "Pipeline and Chinese lyrics" is the same hole). Ruling 25.
- **No "Other" or Hokkien choice.** The language pick is Mandarin or Cantonese, two
  choices; a song in another Chinese language, Hokkien for one, has no honest answer.
  Ruling 14.
- **Lyric-fit routing as the Chinese set grows.** Ken: revisit the miss rate (Chinese
  songs the trigger misses, which then wait for a pick) once the Chinese library is
  larger. Nothing built. Ruling 11.
- **Share of song time in long sweeps, as a failure flag.** The flag today is a held line
  (a long sweep) plus the CTC confidence score. The share of a song's time spent in long
  sweeps is not built; revisit it when more failures appear. Ruling 29.
- **The end snap can run a short shout over a held backing voice on to the next line.**
  The snap reads the held voice as a held note and extends the end to the next line's
  bound. 22 of 24 calls were better with it on; the two worse are #3 (Jay Chou) lines
  53-54. Not a per-character problem (哼 is only the case heard), so no character list.
  Revisit with more Chinese songs. Ruling 36.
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
  Chinese song has shown yet. A record picked as text on `lrclib_lyrics` already has its line
  stamps, so only the clock-fit check would be needed there. First step if pursued: an offline
  per-character fit of those LRCLIB records on the 16 songs (offset and speed found or not).
  Large (alignment pipeline). Not ruled. Raised 2026-12-15.

## LRCLIB timing picked at download

- **A pick does not look at what is already in `lyrics/`.** The align stage
  moves the picked sheet in and writes the record's `.lrc` without checking for
  another sheet or for the admin's choice. A download over a song already in the
  library (same file name) would leave the auto sheet beside an older custom,
  movie or LRCLIB sheet, and the next regen replays the older one, which comes
  first in `SHEETS`; a skip marker or a hand-placed `.lrc`, which the joint fill
  treats as the admin's choice, is overwritten. Needs a re-download over a
  library song; not seen. Record: review of `2fd9c4f9~1..313384ea`, finding 5.
- **Song Info's download-check note can sit under an LRCLIB match the joint fill
  used.** The note goes by the download's check alone (`_download_check_note`): a
  Genius song whose check returned no pick, while the joint fill used the `.lrc`
  on disk, shows the match on its LRCLIB row and "Checked at download: no LRCLIB
  record passed the timing check." right under it. A wording question; not ruled.
  Record: review of `bac42182~1..0bde9554`, finding 7.
- **History names a version by its Genius identity before its origin.**
  `song_info._versions` tests `entry.genius` ahead of the custom, movie and
  caption origins (both LRCLIB origins now come first, `17c0a6bc`). A later origin
  whose bundle also keeps `lyrics.genius` would read "Genius · <artist>". Going by
  origin first changes what a custom version that keeps a Genius identity reads,
  so not done blind. Record: review of `bac42182~1..0bde9554`, finding 10.
- **SexyBack's repeated lines come out early and overlapping in three places.** Ken
  listened (2026-11-18): at 1:25, 2:31 and 3:20 "all the lines are there, just overlapping
  and early", the same repeated lines each time; he ruled "ship and log". The bundle marks
  lines 19-25, 45-51 and 65, 69-71, 74-75 as re-paced (timed from their cue spans, not from
  heard words; 21 of its 79 lines are re-paced), and the line before each block ends 1.05-3.18 s
  after the block's first line starts. Not the pick order (a video-matching record's fit puts
  every line at the same clip time to within about a second) and not the aligner's `NoneType`
  failure (see "A failed re-align cannot be told from a refused one"): SexyBack's one failure
  was line 78. Why these blocks were re-paced instead of placed from the singing is not shown;
  same family as "A re-paced line can start before the previous line's end". Not ruled beyond
  shipping. Record: `plans/lrclib-fit-pick.md` on tag `archive/lrclib_fit_pick`, Results rows 21-24.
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

## Backing loudness (on `dev`)

Landed on `dev` 2026-11-30 (`37b6ce8f`..`88cf0176`); retired as `archive/backing_loudness`.

- **A loudness-target change as a song starts can leave the old level playing.**
  `PlaybackController.refresh_normalization` reads the playing song and calls
  `set_normalization` outside `_playback_lock`, while `play_file` works out the gain before
  taking the lock and `mpv.play` stores it later. A change that lands in between is
  overwritten by the old gain until the setting is touched again; one that lands before
  `now_playing_filename` moves applies the previous song's gain. Fix shape: compute and
  apply under `_playback_lock`, or have `play_file` read the target under it. Found in the
  `/code-review` of `e5bbe368^..66ffb706`, 2026-11-30 (finding 7); record: Results log in
  `plans/backing-loudness.md` on the branch. Not ruled.
