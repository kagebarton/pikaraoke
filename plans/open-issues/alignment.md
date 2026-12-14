# Open issues: Lyric alignment and timing

Part of `plans/open-issues.md`; the rules for entries are there.

## Edit words (on `dev`)

Landed 2026-11-03 as `90c37f2`..`03dff3a`. Record: `plans/edit-words.md` on tag
`archive/edit_words`, its "Later (not scheduled)" list. GATE R ruled stop (row
18): no automatic Romanize suggestion; the probe `scripts/romanize_probe.py` and
its pick, `koroman`, are there if the question comes back.

- **The Repair page's Movie subtitles box is empty after a word edit.** The box
  is filled from the song's saved movie sheet (`custom_start`), and saving an
  edit removes that sheet, so a song with an edited movie sheet opens Repair with
  the box empty while its card says "current (edited)". Found by the Phase 4
  review (finding 5), not taken for 4.1. Needs a ruling on which sheet fills the
  box.
- **"Play this line" on the Edit words page**: a button per line that plays the
  song from the line's start. Ken, 2026-11-02: a later phase, not scheduled. No
  admin page plays audio today, so it needs a route that serves the song's audio.

## Cue align windows (on `dev`)

Landed 2026-11-05 as `f47f879`..`2e5d389`. Record: `plans/cue-align-windows.md`
on tag `archive/cue_align_windows` (Decisions 12-18, Results log). A line the
section align left short of its words, or with zero-length words, gets a
one-line re-align whose window ends where the singing stops; words still
missing are guessed and shown, never dropped. "Row" and "finding" below point
into that plan's Results log.

Library state:

- **Library regenerated at `7bb144d`** (Windows GPU, backup
  `regen_backups/20261105T201224Z`): the 10 test songs and the 15 others that
  showed "Missing from the screen". No song shows it now. Row 64's
  ten edges reproduce exactly on All of Me, Someone Like You and Baby One More
  Time; Miss Independent was regenerated from Ken's `caption-edited.srt`, where
  line 2 is no longer re-aligned, so its pair sits at its pre-branch times
  (1 ends 8.92, 2 starts 9.02). Ken listened 2026-11-06: most moves are too
  short to hear; the longer ones (Baby One More Time, All of Me) are good.
- **The other 65 caption-timed songs regenerated 2026-11-06** (Windows GPU,
  backup `regen_backups/20261106T170716Z`, checked by Ken). The first regen
  missed them because zero-length words don't show as "Missing from the
  screen" (they show only as runs of `\kf10` in the `.ass`). The library was
  mass-renamed afterwards, so stems in older lists may not match; select by
  YouTube ID.
- **Guessed words, library-wide on 2026-11-09** (`library_status._cue_fields`
  over all 114 cue bundles; none in the old format, none with missing words;
  words shown, timing guessed, lines in brackets where more than one): Rent
  Will I 12 (4), Rent What You Own 8 (3), Miss Independent 4 (3), Stronger 3,
  Climbing Uphill 3, Rent I Should Tell You 3, Inconsolable 2, One In A
  Million 2, Tornado 2, Best Part Of Me 2, Tribute 2, You Don't Love Me (Like
  You Used To Do) 2 (2), A Little More Time On You 1, Never Had A Dream Come
  True 1.

Heard at GATE B, not fixed:

- **The second of a repeated word lands 0.4-0.5 s late.** Baby One More Time
  "Oh baby, baby" at 0:28, 0:38, 2:22 (0:38 also before this branch); Ken: the
  two should be about equal. The aligner's own timing (Decision 18, row 63).
- **Miss Independent's captions do not match the video.** "God damn" is not
  sung (likely censored); "Ooh yeah" lines are sung "yeah yeah", and the
  transcriber finds no words on most of them. The fix is the song's caption
  text via Edit words (Decisions 12, 18; rows 33, 63).
- **Pocahontas "wind" is placed before the singer's pause.** The window holds
  the whole note, but both aligns put "wind" before the 1.2 s pause; the line
  has every word, so nothing flags it (Decision 12, rows 14, 57).
Onset snap:

- **The repeated-first-word guard needs both copies heard** (Results row 13).
  A line that starts with an echo of its own next word keeps its start only when
  the transcriber heard both copies; with only the second heard it still moves
  to a sliver before word 2. The two lines of that shape in the replay are among
  the four held, so none of the 589 moves is one. Said in `snap_line_onsets`'s
  docstring.
- **A joint song's lines can stack on one instant, zero length, when the heard
  words shift** (Results row 14). Already in pass 1, so not the onset snap's:
  `hvvjiE4AdUI` lines 41-43 all at 230.62, `1YiAzyCzZzw` lines 57-60 at 175.14,
  `pXNd2V88d60` lines 56-62 at 296.08, each on a song whose v11 bundle was a
  Windows capture. Heard in Ken's listen of the 13 songs, 2026-11-16.
- **Windows and Linux whisper give different words for the same song** (Results
  row 14). 11 of the 13 regenerated songs had Windows v11 bundles; their heard
  words differ from this box's by 5 to 88 of 340 to 777, with the config equal
  but the model path, and a second run here repeats the first exactly. So a regen
  on one box moves lines on songs last captured on the other, apart from any rule
  change. Ken, 2026-11-16: does not gate the onset snap. The cause is not settled
  in this file.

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
- **Duet ending** (row 44, finding 6): the song's last line is the last by
  index, not the latest-ending one, so an earlier line held past the last cue
  gets no tail window and the last line's tail runs over the other singer.
  `backing_vocal_lines`: a paren-only line after the last caption becomes the
  song's last line and takes the uncapped tail window.
- **The last line's window has no hold cap** (row 44, finding 5). Uncapped on
  purpose (the final note is often the longest), but outro ad-libs widen the
  window and the span the re-align is checked against. A cap needs the length
  of real final holds across the library first (Decision 16).
- **The guard does not see the previous line's held note** (row 44, finding 7).
  A re-aligned line may not start before the previous line's last word ends,
  but it can still start on that word's note past its timed end. How often is
  not measured (Decision 16).
- **The guard looks only backward** (row 51, finding 6): a rescued line's last
  word is never checked against the next line's first. The heard-aimed retry
  (rule B of `cue_heard_rescue`) moves a line's window 1.5 s or more, so it has
  the same gap, and a next line placed with every word is then kept as it is
  (`plans/cue-heard-rescue.md` on tag `archive/cue_heard_rescue`, Results log
  row 15, review finding 3). Measured on the 24-song copy: none of the 10 kept
  rule B lines ends after the next line's first word starts (row 17). Rule D,
  which had three such lines (Smokin Out The Window 45, Closer 45, Takedown 49),
  was left out. A bound would let a neighbour placed by its cue overrule a line
  the transcriber confirmed.
- **A re-paced line can start before the previous line's end** (row 51,
  finding 3). Not built: the 3 cases on the test songs (Miss Independent 5, 7,
  37) are fills placed right, with the previous line overrunning into them;
  starting them later would put line 7's six words in 0.62 s (row 65).
- **One zero-length word makes a line crammed** (Decision 15, kept as built).
  Costs 75 more one-line aligns on the 10 test songs (209 against 134, row 45);
  every partial line takes its own slice align too (row 24, finding 10).
  Options (b) two or more words, (c) a bound on how far timed words may move.
- **`align_song` deep-copies sections and re-align words with debug capture
  off** (row 51, finding 10).

Older than this branch:

- **The `\kf10` floor's added time is never taken back.** `generate_ass` gives
  every word at least 0.1 s, so a run of floored words pushes the rest of the
  line late until its next gap: overrun of 0.3 s or more on 34 lines in 23 cue
  songs (Decision 14, row 43).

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

- **Library songs change only when regenerated.** They wait for one full regen
  from `dev` now that `onset_loud_start` has landed (2026-11-16, after this
  branch and `backing_vocal_lines`); its schema bump makes every bundle stale
  anyway. Ken, 2026-11-15: no `--song` batch for this branch alone.
- **Reflection line 36 (3:11) is still about 5 s early.** The transcriber
  hears nothing there, and the line's cue-aimed retry timed three of five words
  before its window ended. Lines 35 to 37 are word for word the same in the old
  and new `.ass`.
- **Quit Playing Games line 1 is still 4 s late.** The first pass was right;
  one of its words is 1.72 s from where the transcriber heard it, so the line is
  not confirmed (A1 needs every paired word within 1.0 s) and a one-line
  re-align moves it.
- **Rule B aims at a stretched first word after a pause.** When the first heard
  word runs on from the line before ("lone first": it starts 2 s or more before
  the second), the heard start is not the line's start. Before You Go 27 now
  shows its first word about 2.5 s early (Ken: a little early).
- **Tangled line 30 stays late.** It is heard 1.47 s before its cue, 0.03 s
  under rule B's 1.5 s threshold.
- **A failed re-align cannot be told from a refused one.** The 24-song regen
  logged 18 aligner failures in 6 songs (`'NoneType' object has no attribute
  'language'` from `stable_whisper`'s `align`; 15 one-line re-aligns, 3 section
  aligns, all of those in Will I). The stats record a re-align that was not
  kept the same whether the aligner failed or a check refused it; only the log
  tells (Results log row 16).
- **If rule D or C is ever revisited.** D's three wrong moves were two lines moved
  before the previous line's start (Takedown 33, Bring It All Back 52) and one
  twin's audio in a run the transcriber only seemed to hear in full (Closer 45).
  C gave no audible gain in eight listens, and for 22 of its 96 tries on the
  library the stretch ended at a twin the cue test rejects (row 15, finding 4).
- **Rule B measures the singing end against the next line's unmoved cue.** A
  line heard early can have its window and aimed span stretch back over its own
  cue position; one heard late past the next cue's start gets no singing end at
  all. Confirmation still refuses a result on the cue position, so the cost is a
  rule B miss, not a wrong line. Fixing it reopens the ruled "the next line's
  cue stays where it is" (review of the landed set, Results log row 22,
  finding 5).
- **The heard match splits duet lines by order, not by voice.** `heard_lines`
  matches the whole song in line order, so where two cues overlap and share
  words, one line can take the other singer's words, and rule B could then move
  a right line. Needs a match that knows lines overlap; wait for a duet that
  shows it (row 22, finding 9).

## Backing vocal lines (on `dev`)

Landed 2026-11-16 from branch `backing_vocal_lines`: a parenthetical group in a
caption or LRCLIB sheet ("(oh, oh)") is shown when the transcriber heard it in
its cue's window. An inline group joins its line, and a cue of only a group
becomes a line of its own, timed by the rescue's one-line retry. Genius and
custom songs show their parentheses too. Record: `plans/backing-vocal-lines.md`
on tag `archive/backing_vocal_lines` (the Phase 2 run logs and the GATE B
listening sheets are in its `plans/backing-vocal-lines/probes/`).

- **Edit words drops a song's backing lines on save.** The page opens the
  sheet's cleaned lines, which hold no parenthetical group, and saves them as
  typed, so a song that shows backing lines loses them the next time its words
  are edited. Keeping them needs the page to show the bundle's kept groups and
  an edited sheet that keeps them as typed: a step of its own (plan, Design
  choice 3).
- **Song Info counts an added line like any other.** `library_status._cue_fields`
  counts it among the re-aligned or paced lines, and a paced one toward the 15%
  guessed-lines share (`POOR_GUESSED_SHARE`), so a song can read as poor from
  new lines alone.
- **Re-aligning a section for an echo can cost another line its held last
  word.** A section goes back to the aligner when one of its lines gains a kept
  group, and its other lines are re-made with it. Where the aligner returns a
  line's last word shorter or later than before, the end snap that used to
  stretch it to the note's release may not fire, so the word ends seconds early
  with no echo near it. 4 old lines in 34 songs at that plan's GATE B (NSYNC -
  Thinking Of You 3:54, 5.7 s; three of about 1.1 s). Accepted (Ken,
  2026-11-15): the same re-align fixed two lines that were 6 s off. The fix, if
  wanted, is to keep every non-gaining line's first-pass words when its section
  is re-aligned, which gives those two back.
- **A group kept only because it repeats elsewhere can lead a line it was not
  sung in.** Leave the Door Open 3:46: `(Tell me that you're coming through)
  for you`, kept on a repeat elsewhere (nothing heard in its own cue), is placed
  first and "for you" lands 1.6 s later than before. Ken (2026-11-15): "for
  you" is roughly right, but he would rather the group were not in that line.
  Not ruled as a change. The candidate: do not keep a group on consistency
  alone when it leads its line (13 inline groups are kept on consistency; this
  is the one found worse).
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
- **The stage reads the sheet twice.** `srt_cues.sheet_parens` parses and
  cleans the sheet again after `cue_spans_from_srt` has, and works out again
  which cues are lines. Both use the same cleaning helpers, so their line ids
  agree today; a change to which cues count as lines in one and not the other
  would put inline groups into the wrong line with no error. Fix: one function
  that returns the lines, spans and groups from a single parse (stage 2
  review, finding 8).
- **The LRCLIB origin names are spelled twice.** `backing_vocals.ORIGINS` writes
  out `"lrclib_srt"` and, since `lrclib_fit_pick` (4d2), `"lrclib_auto_srt"`,
  because the align stage cannot import `library_regen`, where `LRC_ORIGIN` and
  `LRC_AUTO_ORIGIN` live with the other origin names; a test keeps them equal.
  Moving only these to `lrclib` would split the list, so the fix is a small
  module the stage can import that holds every origin name (stage 2 review,
  finding 11; the second name from the review of `2fd9c4f9~1..313384ea`).
