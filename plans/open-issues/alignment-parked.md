# Open issues: Alignment issues, parked

Part of `plans/open-issues.md`; the rules for entries are there.

Parked by Ken 2026-12-23. Everything here waits until many more songs show these glitches; it reopens only when Ken says so, with no threshold. Every entry here is Large. A new sighting (song, timestamp, what was heard) goes on the matching entry's `Seen in:` line.

Kept as one file past 20 KB on purpose (Ken 2026-12-23).

## Records

**Cue align windows.** Landed 2026-11-05 as `f47f879`..`2e5d389`. Record: `plans/cue-align-windows.md`
on tag `archive/cue_align_windows` (Decisions 12-18, Results log). A line the
section align left short of its words, or with zero-length words, gets a
one-line re-align whose window ends where the singing stops; words still
missing are guessed and shown, never dropped. "Row", "finding" and "Decision" point
into that plan in these entries: the second of a repeated word, repeated tokens,
Pocahontas "wind", duet ending, the hold cap, the guard, and the `\kf10` floor.

**Cue rescue by the heard words.** Branch `cue_heard_rescue`, ruled by Ken 2026-11-15: the rescue keeps a line the
transcriber confirms (A1), a re-align it confirms is not cut to the previous
line (the guard lift), a line heard 1.5 s or more from its cue is first looked
for there (B), and a kept line's zero-length words get guessed timing. Left
out by Ken's ear: A2 (hold a confirmed line against a re-align), D (whole lines
far from where heard) and C (retry between neighbours). Record:
`plans/cue-heard-rescue.md` on tag `archive/cue_heard_rescue`, with the probe
and compare scripts (`scripts/cue_heard_probe.py`, `scripts/cue_heard_compare.py`),
which read the stats of the three cut rules and stay on the tag.

**Backing vocal lines.** Landed 2026-11-16 from branch `backing_vocal_lines`: a parenthetical group in a
caption or LRCLIB sheet ("(oh, oh)") is shown when the transcriber heard it in
its cue's window. An inline group joins its line, and a cue of only a group
becomes a line of its own, timed by the rescue's one-line retry. Genius and
custom songs show their parentheses too. Record: `plans/backing-vocal-lines.md`
on tag `archive/backing_vocal_lines` (the Phase 2 run logs and the GATE B
listening sheets are in its `plans/backing-vocal-lines/probes/`).

## Late repeats

Heard at GATE B, not fixed:

- **The second of a repeated word lands 0.4-0.5 s late.** Baby One More Time
  "Oh baby, baby" at 0:28, 0:38, 2:22 (0:38 also before this branch); Ken: the
  two should be about equal. The aligner's own timing (Decision 18, row 63).
  Late or off repeats are the commonest complaint in his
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
     disagree. The "dance, dance, dance" listen in Can't Stop the Feeling at 1:02, 1:10 and 2:22 (is the 2nd "dance" late?) is no longer pending: it is B's first step if it reopens.

  Open for the plan: how near a stem start must be to count (Price Tag needs 0.87 s), what counts
  as a clear start, and the lines that mix "oh" with real words. No branch or plan yet.
  Replay 2026-12-29 (held-note move): Price Tag and the timestamps above are unchanged. Into
  the Unknown lines 44 and 45 ("Ah-ah", 2:50 and 2:54) start 0.83 and 1.46 s later, both
  guesses, not heard.
  Seen in (A): King of Anything (0:00, 2:19); Into the Unknown (0:25, 1:43, about 3:00);
  Price Tag (3:35).
  Seen in (B): Baby One More Time (0:28, 0:38, 2:22); Can't Stop the Feeling (measured; 1:02,
  1:10, 2:22 not yet listened to); Price Tag (measured, no time named).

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
  Read 2026-12-22: not the cause of the late repeats. Over the guessed lines of the 13 cue songs in
  `pik-probe` the two rules differ on three only, none in Ken's listen: Price Tag 69, Will I 14
  and 15. Whether it belongs in the plan, if it reopens, is open.
  Seen in: Price Tag (line 69); Will I (lines 14 and 15).

## Words before a pause

- **Pocahontas "wind" is placed before the singer's pause.** The window holds
  the whole note, but both aligns put "wind" before the 1.2 s pause; the line
  has every word, so nothing flags it (Decision 12, rows 14, 57).
  Seen in: Pocahontas (the word "wind"; no time named); I Will Always Love You (Whitney
  Houston, the last "you", 256.58-258.08; read in the end-snap entry below).

## Last line and endings

- **The end snap can stretch a song's last line into the outro.** NSYNC -
  Paradise on its LRCLIB sheet (2026-10-30): a one-word last line with a 1.77 s
  cue is extended 18.59 s, to 1 s before the video ends (Ken: "slow crawl on
  the last line"). Nothing after the last line bounds the extension. Likely
  the end-side blind spot (extension onto another voice) recorded on
  `archive/edge_snap_refine`. Record: `lyric-source-lists.md` Results row 21.
  Eight songs have an end extended by over 10 s in the 2026-11-20 log, which gives the song's longest extension, not always the
  last line's: Over The Moon 19.71, Paradise 18.59, We Don't Talk About Bruno 17.48, Defying
  Gravity (`AoON1CyhQAM`) 13.46, Will I 13.11, Gravity 11.85, Goodbye Until Tomorrow 11.12,
  Prince Ali 10.77. Control for a real long note: I Will Always Love You (5.82).
  Ken's listen of those eight, given 2026-12-22, as written:
  - Over The Moon, lyrics don't match the mostly dialog at the end
  - Paradise, slow crawl, somes in early and last a long time since there's a lot of applause and
    screaming at the end
  - We Don't Talk About Bruno, the very last line is dialog from the movie that isn't in this music
    video, the last sung line was fine timing wise
  - Defying Gravity (the AoON1CyhQAM one), the lyrics doesn't have the adlibs at the end, so the
    last "down" is stretched over the whole section
  - Will I, alignment loses sync on overlapping lines in the final section
  - Gravity, last line is fine
  - Goodbye Until Tomorrow, the 2 goodbyes at the end are actually sung at the same time, the 2nd
    of which is timed correctly
  - Prince Ali, Ali stretches over the crowd noise at the end, it ends around 3:48

  The control, I Will Always Love You (Whitney Houston), as written: "whitney actually doesn't
  have a slow crawl at the end, even though it should".

  Read against the songs' bundles and stems, 2026-12-22 (Ken's 15-song copy `pik-probe` on the
  Windows D: share; the main library was not connected, so no library-wide count):
  - The crawl proper is three songs: Paradise (285.36-304.05), Prince Ali (221.76-235.45) and
    Defying Gravity (202.72-222.23, joint route, no captions). `snap_line_ends` stops only at a
    fall in level, and crowd or ad-libs hold the level up.
  - Not this fault: Gravity's and Goodbye Until Tomorrow's long extensions are real notes inside
    the song (lines 29 and 33). Bruno moved to movie subtitles on 2026-11-26 and no longer
    crawls. Over The Moon and Will I have wrong lyrics or lost sync at the end.
  - Extension length does not separate them (Gravity's real note 12.03 s, Defying Gravity's false
    one 13.46). Distance past the caption's end (cue end + offset) nearly does: Paradise 16.47,
    Prince Ali 10.73, Will I line 27 9.27; Gravity 4.06, Goodbye 3.79, Into the Unknown 3.46;
    Whitney line 12 5.04, stopped by the next line. Real final notes can pass any such cap:
    Whitney about 11 s, Pocahontas 11.5 s (row 14 of `cue-align-windows.md`).
  - Pitch separates the crowd from a note (pYIN, share of voiced frames per second): Gravity's
    and Whitney's held notes 1.00 on a steady note, Prince Ali 0.00 throughout, Paradise 0.00
    from 290 s but for one second at 302, Defying Gravity 0.00-0.60 over 209-222. This is new
    evidence since the 2026-09-21 ruling against a voicing rule (`archive/edge_snap_refine`, 7a).
  - Whitney is a different fault: the last "you" is timed 256.58-258.08, before a breath
    (257.4-258.4), and the note Ken hears as "you" runs about 258.4-269.5. Same kind as Pocahontas
    "wind" (see Words before a pause, above).

  Ken 2026-12-22, after that reading: build nothing, for the crawls or for Whitney. Parked until
  more songs show it. If it comes back, the design he was shown: the last line's end stops 4 s
  past its caption (without captions, past the aligned word's end) unless a steady note is still
  held; and a last word before a breath moves onto a steady note that starts within about 1 s.
  Estimated ends: Paradise 291.6, Prince Ali 228.7 (Ken: about 3:48), Defying Gravity 212.8.
  Seen in: Paradise (285.36-304.05), Prince Ali (221.76-235.45), Defying Gravity (AoON1CyhQAM, 202.72-222.23).

- **Duet ending** (row 44, finding 6): the song's last line is the last by
  index, not the latest-ending one, so an earlier line held past the last cue
  gets no tail window and the last line's tail runs over the other singer.
  `backing_vocal_lines`: a paren-only line after the last caption becomes the
  song's last line and takes the uncapped tail window.
  Seen in: none named.

- **The last line's window has no hold cap** (row 44, finding 5). Uncapped on
  purpose (the final note is often the longest), but outro ad-libs widen the
  window and the span the re-align is checked against. A cap needs the length
  of real final holds across the library first (Decision 16).
  Seen in: none named.

## Missing or stacked lines

Stacked lines (found in the onset snap's replay):

- **A joint song's lines can stack on one instant, zero length, when the heard
  words shift** (Results row 14). Already in pass 1, so not the onset snap's:
  `hvvjiE4AdUI` lines 41-43 all at 230.62, `1YiAzyCzZzw` lines 57-60 at 175.14,
  `pXNd2V88d60` lines 56-62 at 296.08, each on a song whose v11 bundle was a
  Windows capture. Heard in Ken's listen of the 13 songs, 2026-11-16.
  See also the two entries below and `archive/whisper_input_fresh_vs_regen`'s plan,
  "Reading (Windows arms)" and "Reading (box listen)".
  Seen in: hvvjiE4AdUI (lines 41-43, at 230.62); 1YiAzyCzZzw (lines 57-60, at 175.14); pXNd2V88d60 (lines 56-62, at 296.08).

- **Interpolated lines get one shared timestamp** (same plan, "Reading (Windows
  arms)" and "Reading (box listen)"). Lines interpolated together all take one start,
  zero length; this is the stack. Rent lines 56-62 are the case Ken heard as worse.
  Read in the code 2026-12-22: the stack is not what the singer sees. `_interpolate_missing` gives
  each unplaced line no words, so it is left off the screen, and every line of a run gets the
  whole gap as its span, recorded for inspection only. Rent (Linux v12) has lines 56-62 missing
  over 296.08-329.15. So the harm is missing lyrics.
  After the 2026-11-26 move about 22 non-Chinese songs were
  still on the joint route, up to 14 with 3 or more unplaced lines in the first pass (before the
  windowed re-align and the LRCLIB fill). Bring it forward if new downloads keep landing on
  joint, or if Dancing Through Life (`jniq78mKKcM`, 23 of 33 unplaced in the first pass) turns
  out to be missing whole verses.
  Seen in: Rent (lines 56-62, 296.08-329.15); Dancing Through Life (jniq78mKKcM, 23 of 33 unplaced in the first pass).

- **A fresh add and a regen read different audio** (same
  plan, "Reading (Windows arms)" and "Reading (box listen)"). A fresh add gives
  whisper the separator's WAV; a regen reads the saved AAC stem. On Kickapoo and
  `1YiAzyCzZzw` only the regen stacks, on both boxes; the fresh-WAV Windows v11 has
  neither stack.
  Ken 2026-12-22: the lossless-stem check of 2026-12-18 is dropped. The experiment had already
  answered it: a Linux-made AAC stem does not stack Kickapoo, and the WAV run loses its place at
  the same 195 s, so the format is not the cause ("Reading", 2026-11-16, same plan).
  Seen in: Kickapoo (regen stacks; the WAV run loses its place at 195 s); 1YiAzyCzZzw (regen stacks).

## Lines early, late or re-paced

The held-note move (landed 2026-12-29, schema 13) only moves a start later, so it helps
none of the late entries here. "Replay" below is that build run over saved data on
2026-12-29, not heard by Ken; the library is not re-timed yet.

- **The guard does not see the previous line's held note** (row 44, finding 7).
  A re-aligned line may not start before the previous line's last word ends,
  but it can still start on that word's note past its timed end. How often is
  not measured (Decision 16).
  Partly fixed 2026-12-29: the held-note move takes such a line's first word off the note
  when word 2 starts 0.8 s or more after it and is not a guess. The rest: alignment.md,
  "First words on a held note".
  Seen in: none named.

- **The `\kf10` floor's added time is never taken back.** `generate_ass` gives
  every word at least 0.1 s, so a run of floored words pushes the rest of the
  line late until its next gap: overrun of 0.3 s or more on 34 lines in 23 cue
  songs (Decision 14, row 43). Older than the cue align windows branch.
  Seen in: no song named; 34 lines in 23 cue songs (Decision 14, row 43).

- **Reflection line 36 (3:11) is still about 5 s early.** The transcriber
  hears nothing there, and the line's cue-aimed retry timed three of five words
  before its window ended. Lines 35 to 37 are word for word the same in the old
  and new `.ass`.
  Replay 2026-12-29: not fixed, no move near 3:11.
  Seen in: Reflection (line 36, 3:11).

- **Quit Playing Games line 1 is still 4 s late.** The first pass was right;
  one of its words is 1.72 s from where the transcriber heard it, so the line is
  not confirmed (A1 needs every paired word within 1.0 s) and a one-line
  re-align moves it.
  Seen in: Quit Playing Games (line 1).

- **Rule B aims at a stretched first word after a pause.** When the first heard
  word runs on from the line before ("lone first": it starts 2 s or more before
  the second), the heard start is not the line's start. Before You Go 27 now
  shows its first word about 2.5 s early (Ken: a little early).
  Replay 2026-12-29: not fixed, line 27 keeps its start (132.42 s).
  Seen in: Before You Go (line 27).

- **Tangled line 30 stays late.** It is heard 1.47 s before its cue, 0.03 s
  under rule B's 1.5 s threshold.
  Seen in: Tangled (line 30).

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
  Replay 2026-12-29: not fixed, the three blocks keep their starts (the song's four moves
  are elsewhere).
  One case: 21 of 79 lines re-paced, against at most 10 of
  119 in the 150 cue songs of the 2026-11-20 log.
  Seen in: SexyBack (1:25, 2:31, 3:20).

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
  Seen in: Who You Are (1:49, line 21); NSYNC - Here We Go (0:03, opening line).

## Echoes

"That plan" in these entries is `plans/backing-vocal-lines.md` (see Records).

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
  it on the cue, which fixes the line on `Dev2027` too.
  Replay 2026-12-29: not fixed, the line keeps its start (162.01 s). The next line moves
  from 167.24 to 169.49 s (a guess), so this line's last word now runs on to 169.39 s.
  Not heard.
  Seen in: Takedown (2:46).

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
  Replay 2026-12-29: not fixed, both pairs unchanged.
  Seen in: Can't Stop The Feeling (3:29, 3:34).

- **An edited sheet's row over its lead cuts the lead's held last word short.** A
  group-only row kept only as `edited` may sit over its lead's cue time, which drops
  any other row (`overlap`). The end snap stops a line's last word at the next line's
  start (`onset_snap.snap_line_ends`, `line_bound`), so the lead's held note is not
  run out past the echo's start. The library had 2 overlapping caption cues and
  LRCLIB none (review of branch `archive/backing_hand_edit`, 2026-12-22); not seen on screen.
  Candidate: skip such rows when taking the bound.
  Seen in: none named.
