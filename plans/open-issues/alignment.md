# Open issues: Lyric alignment and timing

Part of `plans/open-issues.md`; the rules for entries are there.

## Edit words (on `dev`)

Landed 2026-11-03 as `90c37f2`..`03dff3a`. Record: `plans/edit-words.md` on tag
`archive/edit_words`, its "Later (not scheduled)" list. GATE R ruled stop (row
18): no automatic Romanize suggestion; the probe `scripts/romanize_probe.py` and
its pick, `koroman`, are there if the question comes back.

- **"Play this line" on the Edit words page**: a button per line that plays the
  song from the line's start. Ken, 2026-11-02: a later phase, not scheduled. No
  admin page plays audio today, so it needs a route that serves the song's audio.
  Triage 2026-12-18: Medium, parked (feature).

Landed 2026-12-17 from branch `edit_words_backing`: the page shows the groups the
song shows now (inline in their line, a paren-only cue as a row of its own) and a
save keeps them as typed; a group the regen could never place comes back through the
Cleaned flow. Record: `plans/edit-words-backing.md` on tag `archive/edit_words_backing`.
Since 2026-12-22 an edited sheet's regen keeps every group, heard or not:
`plans/backing-hand-edit.md` on `archive/backing_hand_edit`.

## Cue align windows (on `dev`)

Landed 2026-11-05 as `f47f879`..`2e5d389`. Record: `plans/cue-align-windows.md`
on tag `archive/cue_align_windows` (Decisions 12-18, Results log). A line the
section align left short of its words, or with zero-length words, gets a
one-line re-align whose window ends where the singing stops; words still
missing are guessed and shown, never dropped. "Row" and "finding" below point
into that plan's Results log.

Heard at GATE B, not fixed:

- **The second of a repeated word lands 0.4-0.5 s late.** Baby One More Time
  "Oh baby, baby" at 0:28, 0:38, 2:22 (0:38 also before this branch); Ken: the
  two should be about equal. The aligner's own timing (Decision 18, row 63).
  Triage 2026-12-18: Large, cue-align cluster.
  Ken 2026-12-22: in the cue-align plan. Late or off repeats are the commonest complaint in his
  10-song listen of 2026-11-26: King of Anything, Price Tag and Into the Unknown (row 7 of
  `plans/regen-lrclib-auto.md` on `archive/regen_lrclib_auto`). First suspect, the two token
  assignment rules below: cleared, see the reading.
  Ken's listen, given 2026-12-22, as written:
  - King of Anything: "0:00 the 3rd is late, it also pushes the 4th back, in the song they are one
    after another"; "2:19, 3rd is a little late but catches up"; "last 2 are fine" (1:31, 2:43)
  - Price Tag: "3:35, all 4 are early, seemed like the whole line was shifter early"; "the other
    ahhs overlap with their lines, so the way it renders now is probably about as good as it gets,
    where the main line gets priority, and the parens get the end timing right"
  - Into the Unknown: "0:25, it's late as you said"; "1:43, sounds like unknown stretched into the
    ah's and pushed them late"; "2:50, it as going OK like the last price tag timestamps until
    around 3:00 where it just loses sync altogether"; "the last 2, for overlapping lines it's ok,
    similiar to the last price tag timestamps" (2:34, 2:42)

  Read against the bundles, `.ass` files and vocal stems, 2026-12-22 (`pik-probe`, 13 cue songs of
  the 15; read-only, nothing re-aligned). Two separate faults:
  - **A. Lines made only of "oh"/"ah".** The aligner puts them on the wrong "oh"s, and the
    transcriber's check passes them, since any heard "oh" confirms any other. Line starts in
    seconds (cue = cue start + offset; stem = onset read off the vocal stem):

    | Song, line | Shown | Cue | Stem | How it got there |
    |---|---|---|---|---|
    | King of Anything 2 | 6.80 | 4.35 | 4.40 | kept as heard (`heard_kept`) |
    | King of Anything 3 | 8.17 | 6.20 | 6.42 | behind line 2 |
    | King of Anything 46 | 144.02 | 143.44 | 143.55 | re-align |
    | Into the Unknown 1 | 30.06 | 25.25 | 25.37 | section align; the repeat slack (half the 6.9 s period) let it pass |
    | Into the Unknown 24 | 107.55 | 103.12 | masked by the lead | re-align, inside its span by 0.03 s |
    | Into the Unknown 25 | 108.23 | 107.76 | 107.76 | re-align |
    | Into the Unknown 49 | 183.67 | 184.70 | 184.81 | section align, half its words zero length; over by 184.54, sung to about 188 |
    | Price Tag 71 | 214.55 | 214.55 | 215.42 | fill from the cue |

    Price Tag's cue is itself early. Its four "ahh"s start at 215.42, 218.18, 220.92, 223.63 on the
    stem, each a clear rise; the fill shows them at 214.55, 216.99, 219.43, 221.87. King of
    Anything's lines 1, 44 and 45 are even fills and Ken did not flag them. Cue times alone would
    move two lines that sit on the stem's rise today: I Will Always Love You 16 (cue 0.83 early)
    and Paradise 1 (0.63 early); neither was listened to for this.
    At 1:43 the end snap runs "unknown" to 106.57, because the echo is in the same stem.
  - **B. The second of an adjacent repeated real word.** Shown against heard, second "baby" in Baby
    One More Time: 30.14 / 29.66, 40.41 / 39.98, 143.73 / 143.32; the first agrees within 0.2 s.
    Aligner minus transcriber, median over section words: adjacent repeats +0.42 (Baby One More
    Time, n=6), +0.30 (Can't Stop the Feeling, n=24), +0.20 (Price Tag, n=17); other words in
    those songs +0.03, +0.01, 0.00. The transcriber is a second opinion, not proof.

  Ken 2026-12-22, rulings for the plan:
  1. A is placed on the lyric source's time, then moved to where the singing clearly starts in the
     vocal stem when that is close by.
  2. Inside such a line the words are spread evenly, except where the stem shows one clear start
     per word (Price Tag 71); then each word goes on its own start.
  3. A held lead stops when an echo line starts ("unknown" at 1:43), though that cuts it short if
     the lead really holds the note under the echo.
  4. B is a second phase, using the transcriber's time for the repeated word when the two clearly
     disagree. First Ken listens to "dance, dance, dance" in Can't Stop the Feeling at 1:02, 1:10
     and 2:22: is the 2nd "dance" late?

  Open for the plan: how near a stem start must be to count (Price Tag needs 0.87 s), what counts
  as a clear start, and the lines that mix "oh" with real words. No branch or plan yet.
- **Pocahontas "wind" is placed before the singer's pause.** The window holds
  the whole note, but both aligns put "wind" before the 1.2 s pause; the line
  has every word, so nothing flags it (Decision 12, rows 14, 57).
  Triage 2026-12-18: Large, cue-align cluster.
  Ken 2026-12-22: parked (the cue-align plan takes the last-line crawl and repeated words only).

Stacked lines (found in the onset snap's replay):

- **A joint song's lines can stack on one instant, zero length, when the heard
  words shift** (Results row 14). Already in pass 1, so not the onset snap's:
  `hvvjiE4AdUI` lines 41-43 all at 230.62, `1YiAzyCzZzw` lines 57-60 at 175.14,
  `pXNd2V88d60` lines 56-62 at 296.08, each on a song whose v11 bundle was a
  Windows capture. Heard in Ken's listen of the 13 songs, 2026-11-16.
  Triage 2026-12-18: Large, stacked-lines cluster. See also the two entries below and
  `archive/whisper_input_fresh_vs_regen`'s plan, "Reading (Windows arms)" and
  "Reading (box listen)".
- **Interpolated lines get one shared timestamp** (same plan, "Reading (Windows
  arms)" and "Reading (box listen)"). Lines interpolated together all take one start,
  zero length; this is the stack. Rent lines 56-62 are the case Ken heard as worse.
  Triage 2026-12-18: Large, stacked-lines cluster.
  Read in the code 2026-12-22: the stack is not what the singer sees. `_interpolate_missing` gives
  each unplaced line no words, so it is left off the screen, and every line of a run gets the
  whole gap as its span, recorded for inspection only. Rent (Linux v12) has lines 56-62 missing
  over 296.08-329.15. So the harm is missing lyrics.
  Ken 2026-12-22: waits for more songs. After the 2026-11-26 move about 22 non-Chinese songs were
  still on the joint route, up to 14 with 3 or more unplaced lines in the first pass (before the
  windowed re-align and the LRCLIB fill). Bring it forward if new downloads keep landing on
  joint, or if Dancing Through Life (`jniq78mKKcM`, 23 of 33 unplaced in the first pass) turns
  out to be missing whole verses.
- **A fresh add and a regen read different audio** (same
  plan, "Reading (Windows arms)" and "Reading (box listen)"). A fresh add gives
  whisper the separator's WAV; a regen reads the saved AAC stem. On Kickapoo and
  `1YiAzyCzZzw` only the regen stacks, on both boxes; the fresh-WAV Windows v11 has
  neither stack.
  Triage 2026-12-18: Large, stacked-lines cluster.
  Ken 2026-12-22: the lossless-stem check of 2026-12-18 is dropped. The experiment had already
  answered it: a Linux-made AAC stem does not stack Kickapoo, and the WAV run loses its place at
  the same 195 s, so the format is not the cause ("Reading", 2026-11-16, same plan).

The rescue (review findings and decisions kept as built):

- **Repeated tokens get two assignment rules** (row 44, findings 3-4). The
  in-order match puts a word on the earliest repeat of its token, the time match
  on a later one. Fix: carry each word's token index on the line object from
  `_match_words_to_tokens`, which also removes `_assign_in_order`. Same
  prerequisite as Decision 12's unruled splice (keep the section's words, take
  only the missing ones from the re-align). `backing_vocal_lines`: an echo line
  repeats its lead's words within one line ("Baby (baby)"), so the in-order
  guess can put an echo's timing on the lead's token, now a common case, not a
  rare one; watched at that plan's GATE B (B3, B4).
  Triage 2026-12-18: Large, cue-align cluster (the backing cluster's echo case needs it first).
  Ken 2026-12-22: in the cue-align plan, with the late repeated words.
  Read 2026-12-22: not the cause of the late repeats. Over the guessed lines of the 13 cue songs in
  `pik-probe` the two rules differ on three only, none in Ken's listen: Price Tag 69, Will I 14
  and 15. Whether it stays in that plan is open.
- **Duet ending** (row 44, finding 6): the song's last line is the last by
  index, not the latest-ending one, so an earlier line held past the last cue
  gets no tail window and the last line's tail runs over the other singer.
  `backing_vocal_lines`: a paren-only line after the last caption becomes the
  song's last line and takes the uncapped tail window.
  Triage 2026-12-18: Large, cue-align cluster.
  Ken 2026-12-22: parked (the cue-align plan takes the last-line crawl and repeated words only).
- **The last line's window has no hold cap** (row 44, finding 5). Uncapped on
  purpose (the final note is often the longest), but outro ad-libs widen the
  window and the span the re-align is checked against. A cap needs the length
  of real final holds across the library first (Decision 16).
  Triage 2026-12-18: Large, cue-align cluster.
  Ken 2026-12-22: parked (the cue-align plan takes the last-line crawl and repeated words only).
- **The guard does not see the previous line's held note** (row 44, finding 7).
  A re-aligned line may not start before the previous line's last word ends,
  but it can still start on that word's note past its timed end. How often is
  not measured (Decision 16).
  Triage 2026-12-18: Large, cue-align cluster.
  Ken 2026-12-22: parked (the cue-align plan takes the last-line crawl and repeated words only).

Older than this branch:

- **The `\kf10` floor's added time is never taken back.** `generate_ass` gives
  every word at least 0.1 s, so a run of floored words pushes the rest of the
  line late until its next gap: overrun of 0.3 s or more on 34 lines in 23 cue
  songs (Decision 14, row 43).
  Triage 2026-12-18: Large, cue-align cluster.
  Ken 2026-12-22: parked (the cue-align plan takes the last-line crawl and repeated words only).

## Cue rescue by the heard words (on `dev`)

Branch `cue_heard_rescue`, ruled by Ken 2026-11-15: the rescue keeps a line the
transcriber confirms (A1), a re-align it confirms is not cut to the previous
line (the guard lift), a line heard 1.5 s or more from its cue is first looked
for there (B), and a kept line's zero-length words get guessed timing. Left
out by Ken's ear: A2 (hold a confirmed line against a re-align), D (whole lines
far from where heard) and C (retry between neighbours). Record:
`plans/cue-heard-rescue.md` on tag `archive/cue_heard_rescue`, with the probe
and compare scripts (`scripts/cue_heard_probe.py`, `scripts/cue_heard_compare.py`),
which read the stats of the three cut rules and stay on the tag.

- **Reflection line 36 (3:11) is still about 5 s early.** The transcriber
  hears nothing there, and the line's cue-aimed retry timed three of five words
  before its window ended. Lines 35 to 37 are word for word the same in the old
  and new `.ass`.
  Triage 2026-12-18: Large, cue-rescue cluster.
  Ken 2026-12-22: parked; listen again after the cue-align plan.
- **Quit Playing Games line 1 is still 4 s late.** The first pass was right;
  one of its words is 1.72 s from where the transcriber heard it, so the line is
  not confirmed (A1 needs every paired word within 1.0 s) and a one-line
  re-align moves it.
  Triage 2026-12-18: Large, cue-rescue cluster.
  Ken 2026-12-22: parked; listen again after the cue-align plan.
- **Rule B aims at a stretched first word after a pause.** When the first heard
  word runs on from the line before ("lone first": it starts 2 s or more before
  the second), the heard start is not the line's start. Before You Go 27 now
  shows its first word about 2.5 s early (Ken: a little early).
  Triage 2026-12-18: Large, cue-rescue cluster.
  Ken 2026-12-22: parked; listen again after the cue-align plan.
- **Tangled line 30 stays late.** It is heard 1.47 s before its cue, 0.03 s
  under rule B's 1.5 s threshold.
  Triage 2026-12-18: Large, cue-rescue cluster.
  Ken 2026-12-22: parked; listen again after the cue-align plan.

## Backing vocal lines (on `dev`)

Landed 2026-11-16 from branch `backing_vocal_lines`: a parenthetical group in a
caption or LRCLIB sheet ("(oh, oh)") is shown when the transcriber heard it in
its cue's window. An inline group joins its line, and a cue of only a group
becomes a line of its own, timed by the rescue's one-line retry. Genius and
custom songs show their parentheses too. Record: `plans/backing-vocal-lines.md`
on tag `archive/backing_vocal_lines` (the Phase 2 run logs and the GATE B
listening sheets are in its `plans/backing-vocal-lines/probes/`).

- **An echo the aligner cannot find can cost its line a good retry.** Takedown
  2:46, `I'ma take it down (oh, da-da-da, down, ooh)`: the first pass puts the
  line 4.3 s before its cue, on `dev` as well, where the words come back clean
  and a clean line is trusted outside its cue (the transcript hears it on the
  cue, so rule B has nothing to look for). With the echo joined the line is
  squeezed and gets a retry, which finds the lead on its cue with high
  confidence and parks the echo's last word 0.2 s past the end bound, so the
  whole retry is refused and the line stays early. Ken (2026-11-16): it starts
  at 2:46 and is shown quite early; logged, nothing built. 28 retries on lines
  with a kept group ran past the end bound at that plan's GATE B; this is the
  one where the lead it found was seconds from what shipped. Two candidates,
  each a change to what the rescue keeps and needing its own replay: judge
  such a retry on the lead's words when only the echo overruns; or give a
  clean line a retry when it sits seconds off its cue and the transcript hears
  it on the cue, which fixes the line on `dev` too.
  Triage 2026-12-18: Large, backing cluster.
  Ken 2026-12-22: waits for more songs (one case).
- **An echo on its cue can show over the next line's early first word.** The
  first pass can start a line's first word at the previous line's end, well
  before its own cue, and the end snap holds it to the second word. Where an
  added line now fills that time, both are lit at once. Can't Stop The Feeling
  3:29 and 3:34: `(I can't stop the feeling)` over "Got" and over "Wanna", each
  placed about 1.5 s before its cue (on `dev` as well) and held 1.9 and 2.3 s;
  overlaps of 1.34 and 1.44 s. 5 added-line pairs overlap by over 1 s in 47
  songs at that plan's GATE B (these two; the other three not read for
  cause). No old word moves for it. Not heard by Ken as of 2026-11-16. The
  candidate: the line after an added line starts no earlier than the echo's
  end, or is a doubted start for the onset snap; either moves an old line's
  first word and needs a replay.
  Triage 2026-12-18: Large, backing cluster.
- **An edited sheet's row over its lead cuts the lead's held last word short.** A
  group-only row kept only as `edited` may sit over its lead's cue time, which drops
  any other row (`overlap`). The end snap stops a line's last word at the next line's
  start (`onset_snap.snap_line_ends`, `line_bound`), so the lead's held note is not
  run out past the echo's start. The library had 2 overlapping caption cues and
  LRCLIB none (review of branch `archive/backing_hand_edit`, 2026-12-22); not seen on screen.
  Candidate: skip such rows when taking the bound.
- **A group after a dialogue dash or song star is dropped as unplaced.**
  `srt_cues._group_at` gives up on a group when the text before it has no
  letter, which also catches a mark the cleaner removes ("- (hey) go",
  "* (oh) go"), where the group's place is the line's start. A group glued to
  the word before it ("Hello(oh), there") is dropped the same way, and a glued
  label is misread: in "OK:(oh)go", "OK:" cut off at the group reads as a
  speaker label, so the group lands before it. The letter check is a second,
  looser copy of the cleaner's own rule. None of the library's 261 kept groups
  is unplaced, and a dropped group leaves its line as it is today. Fix: place
  the group from the cleaner's own output, not a check before it (stage 2
  review, findings 4 and 9).
  Triage 2026-12-18: Medium, one refactor with the next entry (Ken 2026-12-18: waived from the
  pipeline rule; a library replay must show no output change).
- **The stage reads the sheet twice.** `srt_cues.sheet_parens` parses and
  cleans the sheet again after `cue_spans_from_srt` has, and works out again
  which cues are lines. Both use the same cleaning helpers, so their line ids
  agree today; a change to which cues count as lines in one and not the other
  would put inline groups into the wrong line with no error. Fix: one function
  that returns the lines, spans and groups from a single parse (stage 2
  review, finding 8).
  Triage 2026-12-18: Medium, with the entry above.
