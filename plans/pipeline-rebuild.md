# Pipeline rebuild: findings

Model: Claude Opus 5.6 (findings, 2026-12-30). No builder yet.
Branch `pipeline_rebuild`, off `dev` at `92a01928`. Size if built: Large.

**Status:** findings only, a likely 2027 item (Ken, 2026-12-30). Nothing here is ruled, specified or
built, and it is not a plan: the questions at the end come first.

**The question** (Ken): knowing what all the archived explorations found, how would the karaoke
processing pipeline be built today?

**The answer:** mostly as it is. Heard words choose the lyrics, line times anchor the song, and whisper
times the words inside short windows. Four things would change, a fifth (timing a repeated recording once)
is worth a listen, and some groundwork is worth doing before any rebuild.

**How this was made:** read from the code on `dev`, the open issues, the notes and the archive tags.
For those, nothing was run and the song library was not read. The points marked "repeats probe" were added
later the same day from the hand-timing notes (`~/pikaraoke-handmade/tools/NOTES.md`) and a read-only
probe of the library: tables, limits and scripts are in `pipeline-rebuild/repeats-probe.md`. The points marked
"overnight run" were added 2027-01-01 from the run that hand-timed 72 songs on 2026-12-30 and 12-31: faults,
counts and methods are in `pipeline-rebuild/overnight-run.md`. They are measured, not heard, except Mirrors and
My Boo, which Ken passed. Each point below says whether it was measured or is a judgement. Read a record with
`git show archive/<tag>:plans/<file>.md`.

## Today's pipeline

`processing_manager.py` runs: fetch lyrics, extract audio, separate, encode the stems, measure loudness,
then `LyricAlignStage`, which transcribes the stem and takes one of three routes.

| Route | Songs (2026-12-28) | How words get their time |
|---|---|---|
| Cue align (captions, LRCLIB) | 248 | whisper aligns sections of up to 60 s around the given line times, then a rescue for bad lines |
| Chinese | 28 | a CTC model per language, over the whole song |
| Joint (Genius text, no line times) | 12 | whisper aligns the whole song; a matcher weighs that against the heard words and YouTube's captions |

Counts: `ctc_cue_align`, `ctc-cue-align-log.md`. The edge snaps then correct line starts and ends on
every route.

## The design

1. Separate, save the stem, and always give whisper the saved file.
2. Transcribe before choosing the lyrics.
3. Check every lyric source against the heard words.
4. Give every line a rough time: from the caption, from LRCLIB, or from the heard words.
5. Time the words with one engine, today's cue align. Chinese keeps its own models.
6. Set each line's start and end once, from a stem holding only the lead voice.
7. Save every model output, so any later timing change replays without the GPU.

## What changes, and the evidence

### One timing engine instead of two

The joint route would become a step that only gives lines rough times from the heard words. Cue align
would do the rest.

- **Measured:** aligning a whole song at once is where whisper loses its place. Kickapoo collapses near
  195 s in every run, and whether it recovers turns on tiny differences in the input. Rent (I'll Cover
  You) came out up to 44 s apart on the two boxes from the same file (`whisper_input_fresh_vs_regen`).
- **Size:** `joint_match`, `windowed_realign`, `evidence_veto` and `lrclib_fill` are about 1,800 lines. A
  line placer would keep part of `joint_match`.
- **Not tested:** no record of anyone feeding heard-word times to cue align.
- **Not the closed line route:** that one used other people's line times, often from a different edit.
  These would be on the song's own clock.
- **Risk:** in June, 35% of placed lines took their time from the whole-song align
  (`jointrefine`, `reduce-refine-time.md`). Lines whisper mishears would need their neighbours to hold them.
- **Risk:** cue align never drops a word. Genius sheets hold lines that are not sung, so it would need a
  way to leave a line out.
- **Payoff today is small:** 12 songs.

### The lyrics are checked before anything is timed

- **Measured, three times:** many missing lines are not in the recording, so no aligner can place them.
  Of 150 unplaced lines, 70 were found in no transcription and only 2 were clear misses
  (`edge_snap_refine`, `route-no-timing.md`, Phases 7 and 7b). A full-mix pass filled 2 real gaps out of 172
  lines it won (`full_mix_exp`). GATE P in the same `route-no-timing.md` reached the same cause.
- **Today:** an LRCLIB record must fit the heard words (`lrc_auto_pick.py`). An uploader caption only has
  to have enough words per minute (`caption_gate.py`). A Genius sheet is not checked against the singing.
- **Touches rulings:** the Chinese English-caption hole (`open-issues/pipeline.md`) is this same gap, but
  routing Chinese songs by lyric fit was ruled out or put off (`chinese_build`). Reopen that with Ken first.

### Line edges from a lead-only stem

- **Heard by Ken:** the snap cannot tell the lead from other voices. Bye Bye Bye 2:23 rides a backing
  "ooh"; Domino is dragged by a sung echo (`edge_snap_refine`, Phase 5 eyeball). Into the Unknown 1:43 runs
  "unknown" on into the echo (`open-issues/alignment-parked.md`).
- **Not tested:** no record of a lead/backing split being tried for timing. `stem_worker.py` still names a
  karaoke separation model as its default, but `PipelineConfig` overrides it, and why was not found.
- **Risk:** taking sound out has hurt before. Whole-song de-reverb fixed Mirrors and made 8 clean songs
  worse (`jointrefine`, `per-span-dereverb.md`). So use this stem for edges only, never for what whisper hears.
- **Risk:** duets may lose a singer. Crowd noise (Paradise, Prince Ali) is probably not fixed by it.
- **Cost:** one more separation pass per song.
- **A cheaper version to try first (overnight run; measured, not heard):** split the saved stem by stereo position.
  Where the lead is in the middle and the group is wide, what both sides share is the lead and left minus right is
  the group. The run used one or both in nine songs, two of them passed by Ken (My Boo, Mirrors). It needs no model
  and no GPU. The app mixes the stem to mono, so it never uses this today. It cannot separate two singers who are
  both in the middle, which is likely in duets.

### One decision per line edge

- **Today:** the rescue, the onset snap, its heard-word exit, the held-note move and the end snap run in
  turn, each correcting the one before and each with its own limits.
- **Judgement, not measured:** weigh the aligner, heard word, level, change of sound and line time once.
- **First words on held notes are still early after the 12-29 fix (overnight run; measured, not heard except
  Mirrors):** 23 lines in 21 songs, 1.2 to 2.7 s early. The fix left 14 of them on purpose, by Ken's rulings of
  2026-12-28 (one-word lines 9, lines after a pause 5). Seven fell outside its limits on how far the heard word may be
  from word 2, one had a guessed word 2, and one is not explained.
- **The heard word is often right where the app is wrong (overnight run; measured, not heard):** of the words the
  hand timing moved that were also heard, `transcribe_words` was within 0.3 s on 69%, and nearer than the app on 84%.
  In the six songs Ken passed: 76% and 88%.
- **But not after a long note:** there it was within 0.3 s on 54%, and in the passed songs on 3 of 19 words, mostly
  about 1 s early. So one decision per edge should trust it less after a held note, which is where it is most wanted.
- **Risk:** those limits were tuned by Ken's ear. Do not attempt this without the replay test below.

### A repeated recording is timed once

Produced songs often paste the same vocal into several choruses. Today every copy is timed from scratch.
`cue_align.py` looks for repeats in the words only (`_repeat_detection_slacks`), never in the sound. The
songs Ken had fixed by hand on 2026-12-30 used the sound: time the clearest copy, find the others by
matching the waveform, and reuse the times.

- **Measured (repeats probe):** of 124 app-timed songs, about half the library, 43 hold a sung line that is
  the same recording twice. In 30 of them (1 in 4 of the 124) the app starts two copies more than 0.3 s
  apart, so at least one is wrong.
- **Checked on SexyBack and Bloodstream:** 14 of 15 pairs flagged that way had a line the hand timing moved.
- **It misses a lot:** it caught 12 of the 30 wrong lines that had a copy. SexyBack often makes the same
  mistake in every chorus, and copies that agree on a wrong time look fine.
- **It does not say which copy is right.** Judgement, not measured: choose by the heard words and the rise
  in level, pooled over the copies. Agreement between copies told more than any one model score in the hand
  work.
- **Not heard:** Ken has not listened to any flagged spot.
- **Copies can also clean the sound (overnight run; heard only in My Boo and Mirrors):** averaging the copies, or
  keeping what they share, removes the ad-libs on top; subtracting a clean copy from a later one leaves the other
  singer nearly alone. This combines the sound, not the model's scores, so it is not the closed averaging below.
- **The probe's count is probably low (overnight run; measured, not heard):** a voice on top can pull a pasted chorus
  under its 0.6 limit. We're All In This Together matched at only 0.1-0.3, but with the same shift in every 2 s piece. My
  Boo's choruses (passed) matched at 0.9 on left minus right, against 0.5 in mono.
- **No new model:** it is a waveform match on the CPU, about 2 s a song, so the 2026-12-28 ruling stands.
- **Touches parked issues:** late repeats and SexyBack's blocks (`open-issues/alignment-parked.md`). This is
  new evidence for both.

### Rows for repeated and overlapping lines

Neither needs new timing, so both can be done without a rebuild. They live in `generate_ass`
(`lyric_align.py`).

- **Same words back to back.** Every line comes up 0.8 s early, so a repeat shows as two identical rows.
  Counted: 414 times in 110 of 257 app-timed songs. The hand-timed SexyBack gives a repeat no early start and
  ends the one before exactly where it begins, so one row refills in place. Ken passed that song.
- **Two singers at once.** Every line is written with no fixed row, and the player can reorder rows after a
  seek. The hand-timed Bloodstream and For Good give each part its own row (the event's MarginV).

### Other information the hand timing used

| Source | Used by hand for | Use in the pipeline (judgement) |
|---|---|---|
| Beat or bar spacing | one line per bar in SexyBack, crowd chants on a grid in KICK BACK | a check on repeated lines |
| Pitch | telling an echo from a new line, splitting the two For Good singers | crowd noise against a held note (measured in `alignment-parked.md`, the last-line crawl) |
| Another upload of the song | studio audio for 4am, the music video's captions for KICK BACK | case by case |
| Singing with no lyric line | Bloodstream's extra line, the missing bridge and choruses of 龍捲風 | belongs to the lyrics check above; a copy with no line showed in 1 of the 124 songs, but Chinese songs were not in the probe |
| A second alignment model (MMS_FA) | windows of 2-3 s, trusted when several passes agreed | none: closed by ear, see below |

### Smaller changes

- **One input for whisper.** A fresh add hears the separator's WAV and a regen hears the saved AAC, and the
  results differ. Neither was shown to be more accurate, so this buys repeatability only. On today's joint
  route it would bring the Kickapoo stack to fresh adds too.
- **Refine last.** Refine is about 80% of align time (78-157 s a song on the cue route). Its work is thrown
  away on every line the rescue replaces. Aligning and rescuing first would save that, but the rescue
  judges refined times today, so the output would move (`refine_ablation`).
- **Save every output.** The cue route already does most of this: 237 of 248 songs replay exactly from
  their bundles (`onset_snap_rebuild`, log section 8). The section align's refined words are saved, but not
  the words before refine.

## Closed: do not try again without new evidence

| Idea | Why it closed | Record |
|---|---|---|
| CTC for English word timing | seconds instead of minutes, but lost by ear; it cannot skip unsung words | `ctc_cue_align`; `edge_snap_refine` GATE J1 |
| Whisper on the full mix | wins came from outbidding good lines, not filling gaps | `full_mix_exp` |
| De-reverb per section | recovered no lines; one line worse overall | `jointrefine` |
| Musixmatch and NetEase times | no test tells a wrong edit from a right one | `edge_snap_refine` |
| Dropping refine | Ken heard refine as tighter on 3 of 4 songs, 1 tie | `refine_ablation` |
| Coarser refine | the typical word kept none of refine's correction | `refine_ablation` |
| Tuning the joint matcher's weights | 7 lines moved over the whole grid | `edge_snap_refine` GATE T |
| Loudness for word times inside a line | no pause for it to see | `edge_snap_refine` Phase 6 |
| MMS_FA on the full mix, or its scores averaged over the copies | full mix scored near zero; averaging placed some words, no better than short windows | `~/pikaraoke-handmade/tools/NOTES.md` |
| Two GPU jobs at once | 3 to 11 times slower | note `concurrent-gpu-inference-rejected` |

Whisper large-v3 was abandoned, not answered. Its align kept 3 of 470 words on Defying Gravity; the
matcher still placed the song from its other sources (`large_v3_study`).

## Groundwork worth doing first

### 1. A replay test built from Ken's past listens (Medium)

**Why:** the transcriber, CTC and LRCLIB times each failed as a judge of line starts, and only Ken's ear
worked. A change today needs a new listen because his old verdicts are not in a form code can check.

**What:** one file of judged spots (video id, line, what he said, which timing he preferred), and a script
that replays saved bundles through the current code and lists every judged spot that moved.

**Limits:** it shows that a judged line moved, not that a new time is right. Lines nobody has judged stay
unknown. Bundles from before a code change may not replay.

**Where the verdicts are:**

| Subject | Tag | Where |
|---|---|---|
| Early starts on held notes, blind A/B | `onset_snap_rebuild` | log sections 2, 5, 7, 13, 16 |
| Whisper against CTC, blind | `ctc_cue_align` | log, the two 2026-12-28 listens |
| Late repeats, last-line crawls | (on `dev`) | `open-issues/alignment-parked.md` |
| Refine on and off, blind | `refine_ablation` | "Listen verdicts" |
| Edge snap | `edge_snap_refine` | `edge-snap-coverage-accuracy.md`, the eyeball sessions for Phases 4, 5, 7a |
| Loud starts | `onset_loud_start` | GATE S |
| Rescue by heard words | `cue_heard_rescue` | GATE H |
| Rescue windows | `cue_align_windows` | GATE B |
| Backing vocals | `backing_vocal_lines` | GATE B |
| LRCLIB picks | `lrclib_fit_pick`, `regen_lrclib_auto` | shift-check "Set E verdicts"; Results rows 7-8 |
| Chinese | `chinese_build` | GATE K, GATE H |

**Hand-timed songs are a stronger check.** Bloodstream, SexyBack and For Good were timed by hand and passed
by Ken on 2026-12-30. For those the test can say a new time is right, not only that it moved. The masters are
in `~/pikaraoke-handmade/`, and what the app made is in its `app-versions/`.

**Before and after timings (overnight run):** Mirrors and My Boo, passed 2026-12-31, and Will I, passed 2026-12-30 in
another session, join those three. The six hold 473 words the hand timing moved by 0.3 s or more, each with the
app's time and the passed one. Use only these. The run's other 70 songs are not heard, and a song joins when Ken
passes it. Leave out the spots the worklist lists as unsure. In git, keep line and word numbers with times, not
the `.ass` files or the words.

The listening files and keys were in `~/pikaraoke-handmade/` on the Linux box, outside git, and were not
checked for this record. So were notes on re-timing from saved data without the GPU:
`early-lines/work/cpu_retime_notes.md`. Copy what matters into git before that folder is cleaned.

### 2. A lead-only stem trial (Large: judged by ear)

About six songs, with the new stem used for line edges only, against today's output, blind:

- **Should improve:** Bye Bye Bye (2:23), Into the Unknown (1:43), Domino.
- **Should not get worse:** one duet and two songs that are fine today.

**Try the stereo split first (overnight run; measured, not heard).** It costs no separation pass, so it can run on the
same six songs before a new model does. Bye Bye Bye and Domino have a clear wide signal (within 10 dB of the middle in
43% and 50% of sung half-seconds). Into the Unknown has little (9%), so it probably needs the model.

If both versions fail, the lead-only idea joins the closed table. It touches issues Ken parked on 2026-12-23, so it
starts only when he reopens them. It is also new evidence for the end-snap entries parked there.

### 3. A listen on the copy check (Small, no code in the app)

About 10 spots where two copies of a recording are timed over 0.5 s apart, starting with Rock Your Body and
I'm A Slave 4 U. For each, Ken says which copy is on time. If the flags hold up, and the better copy can be
picked without his ear, "time one copy, reuse it" gets a plan (Large). If not, it joins the closed table.

## Suggested order

1. The replay test. Everything after it is cheaper and safer with it.
2. The lead-only trial, which decides whether step 6 of the design is real.
3. The lyrics check on captions and Genius sheets. It is useful on today's pipeline without a rebuild.
4. The single engine, if enough songs are still landing on the joint route to pay for it.
5. One decision per edge, last, and only with the replay test in place.

Steps 1 to 3 stand alone, so stopping after any of them leaves nothing half built.

The copy listen (groundwork 3) and the row changes depend on none of these and can go first. Building the
copy timing should wait for the replay test.

## Questions for Ken before any plan

1. What is the rebuild for: better timing, less code to look after, or faster processing? The order
   above assumes better timing.
2. How many new songs land on the joint route now? That decides whether step 4 is worth it.
3. When a caption or Genius sheet does not match the singing, should the song wait for a pick, or be
   timed with the unsung lines hidden?
4. May existing songs change, or does a rebuild apply to new downloads only?
5. Do the alignment issues parked on 2026-12-23 reopen for this?
6. May the row changes go ahead on their own, before any rebuild? They are in the alignment stage, so they
   count as Large unless Ken waives it.
7. Should Ken get the 10-spot listen on the copy check now?

## Check again before using this

The song counts, the closed table and the code named here are as of 2026-12-30. Better separation or
alignment models may exist by the time this is picked up, and that would be the new evidence the closed
table asks for.
