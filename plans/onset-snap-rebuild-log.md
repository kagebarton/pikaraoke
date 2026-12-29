# Onset snap rebuild: results log

Append-only. Lyric text stays out; spots are song, time and `.ass` line.

## 1. Library scan (2026-12-28)

288 songs, 16301 shown lines, all schema-12 bundles. The shipped `.ass` was read for times. 28 songs
timed by the `ctc` route have no whisper words and got the stem check only.

Checks: the stem envelope, whisper's `transcribe_words` matched in song order, and MMS_FA forced
alignment on short windows (2005 windows, 119 s). A spot needs two of three.

| Early by at least | Spots | Songs |
|---|---|---|
| 0.4 s | 905 | 236 |
| 0.7 s | 547 | 206 |
| 1.0 s | 294 | 154 |
| 1.5 s | 118 | 88 |
| 2.0 s | 51 | 47 |

- Kinds, of 905: held note 658, silence 121, whisper unheard 110, whole line 16. 95% of held-note spots
  start within 0.15 s of the previous line's end. 40% of the 905 have a 10 dB rise near the estimate.
- CTC puts the first word 0.5 s or more late on 10% of 398 control lines (whisper within 0.2 s).
- Held-note flags from whisper alone: 779, of which CTC calls 82 on time (first word under 0.4 s late).
- Whisper-unheard candidates: 571, of which CTC and the stem confirm 110 after the 0.4 s floor.
- Known early spots the scan missed: Into the Unknown 0:25, Takedown 2:46, SexyBack 1:25 and 2:31,
  Can't Stop The Feeling 3:29.

## 2. Round 1 listen (Ken, 2026-12-28)

20 spots drawn at random (seed 20) from the 294. Now against a suggested fix, labelled. The suggestion
was the earlier of whisper and CTC, moved to a stem rise where one was close. Seconds are after the
line's claimed start; CTC times have 0.12 s taken off for its measured lag.

| # | Song, time, `.ass` line | Suggested | Whisper | CTC | Word 2 | Verdict |
|---|---|---|---|---|---|---|
| 1 | Almost Is Never Enough 1:57, 33 | 1.14 | 1.39 | 1.14 | 1.63 | fixed |
| 2 | Be Our Guest 2:05, 70 | 1.12 | 1.12 | 1.85 | 2.08 | better, still early |
| 3 | Just The Way You Are 1:09, 27 | 1.10 | 1.10 | 2.06 | 2.44 | better, still early |
| 4 | Just The Way You Are 1:22, 30 | 1.08 | 1.08 | 2.63 | 2.76 | better, still early |
| 5 | It's On 2:07, 53 | 1.50 | - | 1.48 | 1.76 | slightly late now |
| 6 | I'm Alive 1:50, 32 | 1.06 | 1.20 | 1.06 | 1.34 | fixed |
| 7 | Thinking Out Loud 3:00, 49 | 2.20 | - | 2.31 | 2.30 | fixed |
| 8 | For the First Time in Forever 0:40, 25 | 1.08 | 0.77 | 0.98 | 1.30 | fixed |
| 9 | Let It Go 3:22, 59 | 2.54 | - | 2.65 | 2.96 | fixed |
| 10 | Rock Your Body 4:47, 119 | 2.06 | 2.15 | 2.04 | 2.32 | fixed |
| 11 | How Far I'll Go 0:56, 30 | 1.86 | 1.86 | 2.23 | 2.44 | fixed |
| 12 | Where You Are 1:44, 54 | 6.65 | 6.73 | 6.76 | 6.67 | fixed |
| 13 | Bye Bye Bye 3:40, 86 | 1.15 | 1.15 | 3.65 | 1.48 | fixed |
| 14 | Girlfriend 1:09, 36 | 1.30 | 1.03 | 1.05 | 1.28 | fixed |
| 15 | Gone 2:53, 55 (one word) | 1.06 | - | 1.06 | 2.64 | fixed |
| 16 | Another Day 0:52, 29 | 1.07 | 1.07 | 2.17 | 2.81 | better, still early |
| 17 | Another Day 3:52, 78 | 1.30 | 1.43 | 1.30 | 1.56 | fixed |
| 18 | Gravity 2:25, 36 | 1.69 | 1.69 | 2.32 | 2.48 | fixed |
| 19 | This Is Me 1:53, 44 | 1.41 | 1.41 | 1.96 | 2.22 | better, still early |
| 20 | A Whole New World (ZAYN) 0:53, 23 | 1.01 | 1.01 | 1.95 | 2.00 | fixed |

## 3. Estimates without CTC (2026-12-28)

`noctc.py`. Target: the suggested start where Ken said fixed or slightly late, CTC's time where he said
still early. Row 15 has no word 2. Counts are estimates within 0.3 s of the target.

| Estimate | Fixed / late rows | Still-early rows |
|---|---|---|
| word 2 minus 0.35 s | 10 of 14 | 5 of 5 |
| stem attack near word 2 minus 0.35 s | 9 of 14 | 5 of 5 |
| whisper | 10 of 11 heard | 0 of 5 |
| whisper within 0.8 s of word 2, else stem attack | 9 of 11 heard | 5 of 5 |

The rule is the last row, plus the stem attack on the 3 unheard rows (5, 7, 9), all within 0.3 s:
12 of 14 and 5 of 5. Misses: row 8 (0.31 s early), row 20 (0.80 s late). The 0.35 and 0.8 were chosen
after looking at these 20 spots.

Against CTC's time on the flagged spots with two or more words and word 2 over 0.6 s away:

| Lines | n | Within 0.3 s | Early | Late |
|---|---|---|---|---|
| whisper and CTC within 0.2 s | 325 | 94% | 0% | 6% |
| CTC over 0.5 s later than whisper | 140 | 71% | 15% | 14% |
| whisper unheard (stem attack) | 93 | 75% | 6% | 18% |

## 4. What the rule would touch outside the list (2026-12-28)

`round2.py`. Lines of two or more words not on the 905 list, word 2 at least 0.8 s after the start:

| Group | Lines | Rule moves 0.5 s or more | Of those, starting at the previous line's end |
|---|---|---|---|
| whisper on time (within 0.25 s) | 764 | 564 | 354 |
| whisper late, CTC on time | 57 | 53 | 45 |
| whisper unheard, stem break, CTC on time | 46 | 40 | 19 |

Round 2 draws 8, 4 and 3 from the last column (seed 202), one spot a song, songs from round 1 left out.

**Guessed:** the round 2 group sizes; shuffling A/B, since round 1 was labelled; the 0.5 s least move.

## 5. Round 2 listen, GATE L (Ken, 2026-12-28)

Verdicts from `round2/LISTEN.md`, all 20 in before `KEY.json` was opened. Spot 1 came last: its line
repeats inside the clip, so Ken was told which copy to judge (the second), not which letter was which.
Each spot's files were checked against the key: one line differs, and the rule's file starts later.

"Move" is how far the rule moves the start; whisper, CTC and word 2 are seconds after today's start.
"By" is the branch that set the time: whisper's word, or the stem's change of sound.

| # | Song, time, `.ass` line | Group | Move | Whisper | CTC | Word 2 | By | Today | Rule | Better |
|---|---|---|---|---|---|---|---|---|---|---|
| 4 | Be Our Guest 2:05, 70 | was still early | 1.83 | 1.12 | 1.97 | 2.08 | stem | early | on time | rule |
| 9 | Just The Way You Are 1:09, 27 | was still early | 2.19 | 1.10 | 2.18 | 2.44 | stem | early | on time | rule |
| 11 | Another Day 0:52, 29 | was still early | 2.22 | 1.07 | 2.29 | 2.81 | stem | early | on time | rule |
| 14 | This Is Me 1:53, 44 | was still early | 2.01 | 1.41 | 2.08 | 2.22 | stem | early | on time | rule |
| 20 | Just The Way You Are 1:22, 30 | was still early | 2.51 | 1.08 | 2.75 | 2.76 | stem | early | on time | rule |
| 3 | Shape Of My Heart 1:06, 29 | whisper on time | 0.68 | -0.04 | - | 0.98 | stem | just slightly early | on time | rule |
| 6 | Wouldn't Change a Thing 1:29, 36 | whisper on time | 0.95 | -0.04 | - | 1.28 | stem | early | on time | rule |
| 7 | Along The Way 1:36, 48 | whisper on time | 2.67 | 0.10 | - | 2.84 | stem | early | on time | rule |
| 10 | Bowie 1:12, 31 | whisper on time | 0.70 | 0.02 | - | 0.86 | stem | early | on time | rule |
| 13 | Hakuna Matata 0:56, 35 | whisper on time | 0.79 | 0.09 | - | 0.94 | stem | slightly early | on time | rule |
| 15 | A Miracle Would Happen 5:57, 104 | whisper on time | 0.53 | 0.00 | - | 0.84 | stem | slightly early | on time | rule |
| 16 | Can You Feel The Love Tonight 0:38, 31 | whisper on time | 1.70 | -0.11 | - | 1.86 | stem | early | on time | rule |
| 17 | Moving Too Fast 1:18, 37 | whisper on time | 0.98 | -0.10 | 0.98 | 1.26 | stem | early | on time | rule |
| 1 | Takedown 2:47, 64 | whisper late, CTC on time | 2.51 | 1.98 | -0.29 | 2.87 | stem | early | on time | rule |
| 2 | Pop 2:34, 82 | whisper late, CTC on time | 1.78 | 1.78 | -0.05 | 1.91 | whisper | early | on time | rule |
| 8 | All I Have To Give 1:58, 46 | whisper late, CTC on time | 0.81 | 0.81 | -0.04 | 0.98 | whisper | early | on time | rule |
| 12 | I Want You Back 0:46, 24 | whisper late, CTC on time | 1.83 | 0.90 | -0.18 | 2.00 | stem | early | on time | rule |
| 5 | Inner City Pressure 1:21, 48 | unheard, CTC on time | 1.30 | - | 0.01 | 1.54 | stem | early | on time | rule |
| 18 | The Most Beautiful Girl 2:18, 62 | unheard, CTC on time | 1.69 | - | -0.19 | 1.96 | stem | slightly early | on time | rule |
| 19 | I'm On A Boat 2:53, 64 | unheard, CTC on time | 1.33 | - | 0.07 | 1.62 | stem | on time | early | today |

| Group | Spots | Rule better | Today better |
|---|---|---|---|
| was still early (the rule was tuned on these) | 5 | 5 | 0 |
| whisper on time | 8 | 8 | 0 |
| whisper late, CTC on time | 4 | 4 | 0 |
| unheard, stem break, CTC on time | 3 | 2 | 1 |

- Spot 19's verdict contradicts itself: the rule's file starts 1.33 s later than today's, yet today's is
  marked on time and the rule's early. Either the letters were swapped or "early" was meant as late.
  Counted as written.
- Every spot starts within 0.15 s of the previous line's end, has word 2 at least 0.8 s in and was moved
  0.5 s or more, apart from the 5, which were not filtered that way. Lines outside that are unheard by Ken.

Reach: the rule run over every line of two or more words with word 2 at least 0.5 s in, on songs not
timed by the `ctc` route. "Touching" is a start within 0.15 s of the previous line's end; "whisper
earlier" is a first word heard over 0.25 s before the line's start. Each cell is lines the rule moves
0.5 s or more, of all lines in the cell.

| Whisper's first word | Touching, word 2 at 0.8 s+ | Touching, 0.5-0.8 s | Gap before, 0.8 s+ | Gap before, 0.5-0.8 s |
|---|---|---|---|---|
| on time (within 0.25 s) | 367 of 478 | 8 of 707 | 214 of 304 | 11 of 635 |
| later | 743 of 878 | 128 of 418 | 64 of 82 | 8 of 67 |
| unheard | 426 of 480 | 28 of 347 | 144 of 172 | 14 of 173 |
| earlier | 88 of 102 | 14 of 99 | 109 of 146 | 24 of 249 |

All touching lines moved 0.5 s or more: 1802, in 251 songs, median 6 a song. The new start sits a median
0.30 s before word 2 (5th to 95th percentile 0.08 to 0.64).

**Guessed:** the 0.15 s that counts as touching, from section 4; reach counted at a 0.5 s least move.

## 6. Rulings after GATE L, and round 3 built (2026-12-28)

- Spot 19: Ken meant A, the rule's file, starts **late**; today's start is on time. The "early" in
  section 5's row is a slip.
- Correction to section 5's reach: "touching" was a start no more than 0.15 s after the previous line's
  end, so it also holds lines that start before that end. With word 2 at 0.8 s or more, 174 of the 1938
  start over 0.15 s before it (110 songs); the rule moves 153 of them 0.5 s or more. Of round 2, only
  spot 20 is one (0.27 s before the end).

`round3.py`: lines of two or more words that start over 0.15 s after the previous line's end, word 2 at
0.8 s or more, not timed by the `ctc` route. 704 lines, of which the rule moves 527 by 0.5 s or more:

| Pause before the line | Moved lines | Whisper on time | Later | Earlier | Unheard | Drawn |
|---|---|---|---|---|---|---|
| 0.15-0.5 s | 162 | 85 | 33 | 14 | 30 | 4 |
| 0.5-2 s | 253 | 94 | 21 | 65 | 73 | 3 |
| over 2 s | 112 | 35 | 6 | 30 | 41 | 3 |

Drawn with seed 303, one spot a song, songs from rounds 1 and 2 left out, A/B shuffled.

**Guessed:** grouping by pause length, its cut points and the 4/3/3 split.

## 7. Round 3 listen, GATE M (Ken, 2026-12-28)

Verdicts from `round3/LISTEN.md`, all 10 in before `KEY.json` was opened. Each pair of files was
compared: one line differs, and the rule's file starts later in all 10. Every verdict fits that
direction, except that on spot 10 both starts are marked on time and the rule's first word "rushed".

Columns as in section 5; "Pause" is seconds from the previous line's end to today's start.

| # | Song, time, `.ass` line | Pause | Move | Whisper | CTC | Word 2 | By | Today | Rule | Better |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | We're All In This Together 0:12, 18 | 0.16 | 0.86 | 0.86 | 0.77 | 1.10 | whisper | early | on time | rule |
| 6 | Bloodstream 2:44, 52 | 0.33 | 0.73 | - | - | 0.99 | stem | on time | late | today |
| 2 | Realize 2:54, 54 | 0.34 | 0.75 | - | - | 0.91 | stem | on time | slightly late | today |
| 10 | Reflection 1:56, 41 | 0.43 | 0.62 | 0.62 | 0.02 | 0.85 | whisper | on time | on time, rushed | today |
| 3 | Don't Stop Believin' (Live) 1:19, 26 | 0.70 | 0.74 | -0.21 | - | 1.20 | stem | on time | late | today |
| 7 | Castle On The Hill 2:38, 45 | 0.95 | 1.00 | 0.43 | - | 1.25 | stem | slightly early | on time | rule |
| 5 | Nobody Needs to Know 1:13, 27 | 0.97 | 1.08 | - | 0.08 | 1.54 | stem | on time | late | today |
| 8 | Foux du Fafa 2:20, 76 | 2.11 | 1.14 | -2.33 | - | 1.44 | stem | on time | slightly late | today |
| 9 | I'm So Humble 2:27, 61 | 2.63 | 0.71 | -5.77 | - | 1.10 | stem | early | very slightly early | rule |
| 4 | Drowning 1:32, 35 | 3.53 | 0.65 | 0.09 | - | 1.03 | stem | on time | late | today |

| Pause before the line | Spots | Rule better | Today better |
|---|---|---|---|
| 0.15-0.5 s | 4 | 1 | 3 |
| 0.5-2 s | 3 | 1 | 2 |
| over 2 s | 3 | 1 | 2 |

| Whisper's first word | Spots | Rule better | Today better |
|---|---|---|---|
| on time | 2 | 0 | 2 |
| later | 3 | 2 | 1 |
| unheard | 3 | 0 | 3 |
| earlier | 2 | 1 | 1 |

**Guessed:** nothing beyond section 6; the whisper table was added after the key was opened.

## 8. Before the spec: open kinds, order of the steps, replay (2026-12-28)

"Core" is a line of two or more words, not timed by the `ctc` route, starting no more than 0.15 s after the
previous line's end, word 2 at 0.8 s or more, moved at least 0.5 s and to no later than 0.1 s before word 2.
1578 lines, 247 songs. This is below section 5's sum because of the upper limit on the move.

| Core by group (overlap first, then whisper) | Lines | On the cue route | Songs not judged yet |
|---|---|---|---|
| none of the below | 970 | 927 | 177 |
| whisper unheard | 382 | 375 | 130 |
| starts over 0.15 s before the previous end | 142 | 136 | 81 |
| whisper over 0.25 s earlier | 84 | 83 | 51 |

By whisper alone: later 698, unheard 426, on time 366, earlier 88.

| Left out of the core, touching | Lines | Songs |
|---|---|---|
| word 2 at 0.5-0.8 s, moved 0.5 s or more | 120 | 93 |
| word 2 at 0.8 s or more, moved 0.3-0.5 s | 221 | 133 |
| one word | 286 | 109 |
| one word and on the 905 list | 68 | 44 |

**Previous end before the end snap** (the shipped end less the bundle's recorded stretch), core lines: gap
0.15 s or less 1250, 0.15-0.5 s 93, 0.5-2 s 202, over 2 s 33. All 328 of the last three are stretches to the
bound. Of round 2, spots 1 (raw gap 2.36 s) and 13 (0.56 s) are such lines.

**Onset step first, then one end snap** (`order.py`): lines rebuilt with raw ends, "touching" decided from
the raw gap or from the end snap's trace reaching its bound, the moves applied, then `snap_line_ends` once.
1575 of the 1578 are picked. The previous line's last word against its shipped end: longer by 0.1 s or
more 1258 (median 0.72 s, 5th to 95th percentile 0.24 to 2.08), within 0.1 s 290, shorter 30.
`order.py` had moves only for lines touching by the shipped ends, so it cannot show lines that only the
new trigger would pick.

**Replay** (`replay.py`): cue-route bundles through `repace_bad_lines`, `snap_line_edges`, `show_parens` and
`generate_ass` on the CPU, about 2 s for the library with cached envelopes. 293 songs in the library now
(5 more than section 1).

| Route | Pinned | `.ass` identical | Songs |
|---|---|---|---|
| cue_align | no | yes | 237 |
| cue_align | no | no | 10 |
| cue_align | yes | no (translation styles added by hand) | 1 |
| joint | no | not replayed | 9 |
| joint | yes | not replayed | 8 |
| ctc | yes | not replayed | 28 |

5 of the 237 miss one stored re-align answer and still give an identical file.

Regen time: median 161 s between 169 back-to-back bundles.

**Guessed:** the four groups' order of precedence; counting "same" as not worse at GATE N.

## 9. Phase 1 build and replay check (2026-12-29)

Commits: `b47e3dbd` (refactor), `f83aa568` (feature, schema 13). Full suite: 6755 passed.

Scripts in `work/`, run against this worktree, every stem decoded afresh (not from `work/env`):
`replay_build.py off|on`, `compare.py` (writes to stdout; last run in `compare.txt`), `explain.py`,
`stats.py`. `replay_build.py on` writes `build.json`: per song the lines with the rule off and on, the
onset stats, and both `.ass` texts (`off_ass`, `on_ass`). The library was read only.

**Rule off** (no samples passed), at `b47e3dbd` and again at `f83aa568`:

| Route | Pinned | `.ass` identical to shipped | Songs |
|---|---|---|---|
| cue_align | no | yes | 237 |
| cue_align | no | no | 10 |
| cue_align | yes | no | 1 |

**Rule on**, the 237 identical songs:

| | |
|---|---|
| Moves | 1456 |
| Songs with a move | 228 of 237 |
| Moves per song, median / max | 6 / 19 |
| By whisper's time / change of sound | 402 / 1054 |
| Shift, 5th / 25th / 50th / 75th / 95th (s) | 0.56 / 0.71 / 0.97 / 1.45 / 2.50 |
| Also moved by today's snap | 44 |
| Raw gap over 0.15 s, picked by the voice running on | 303 |
| Lines changed against rule off | 2447 |
| of them only the line before a move | 991 |
| changed lines that are neither | 0 |

Last word of the line before each move, end against rule off: longer by 0.1 s or more 1162 (5th to 95th
percentile of that 0.23 / 0.52 / 0.73 / 1.09 / 2.12), within 0.1 s 264, shorter 30.

**Against `rule()` in `round2.py`** (`mv.json`, `rows2.json`; "tested" is its moves under the core test of
section 8 on the shipped `.ass`). One song line, The Last Five Years "Climbing Uphill" 75, has no row.

| Tested | Built | Both | Starts within 0.03 s | Farther apart (median / max) |
|---|---|---|---|---|
| 1464 | 1456 | 1445 | 1406 | 39 (0.21 / 0.54 s) |

| Outside | Cause | Lines |
|---|---|---|
| starts differ | the rounded `.ass` times of line and word 2, fed to the build, give the tested answer | 38 |
| starts differ | de-reverbed stem: the build reads it, the tests read the plain one (Girl in the Bubble, line 1) | 1 |
| tested only | rounded `.ass` times give the tested answer (8 whisper, 3 sound) | 11 |
| tested only | 0.15 s "touching" read on the rounded `.ass` as inside it, raw gap 0.152-0.162 | 6 |
| tested only | the 0.5 s least move: tested rounded the move to 2 decimals | 2 |
| built only | rounded `.ass` times give the tested answer (1 whisper, 9 sound) | 10 |
| built only | shipped gap 0.1500000000000341 left out of `mv.json` (All I Have To Give, line 44) | 1 |

- The whole-song word match in the build gives the same heard time as `flag.py` on all 14149 lines compared.
- Of the 1054 moves set by the change of sound, shifting both the line's start and word 2 by 10 ms (either
  way) changes the answer by over 0.05 s on 99.
- First run, before `f83aa568` was committed: "runs on" had no least room, so a previous line ending
  0.15-0.25 s before the start and still sounding counted. Built 1510, built only 60. The end snap never
  stretches such a word (under `MIN_SHIFT_S` of room), so the test now asks for that room.

**Guessed:**
- "Runs on" needs the end snap's `MIN_SHIFT_S` of room, as above.
- The rule runs when the caller passes the stem's samples; there is no separate switch.
- The choice (`sung_start`, the word match) is in `held_note_onsets.py`; the two triggers stay in
  `onset_snap.py`, which has the envelope helpers.
- Times are used unrounded, and the move is not rounded before the 0.5 s test.
- No sung-level floor on the line being moved, as tested; only the previous line's voice is checked.
- `held_moves[].by` is `heard` or `sound`; `shift_s` is measured from where the other onset moves left
  the line.
- A search that falls past the stem's end moves nothing.

## 10. Review fixes and second replay (2026-12-29)

Opus reviewed `4f6bedc2..f83aa568`; Ken's rulings are 10-14 in the spec. Commit `9b0830a2`. Full suite:
6762 passed.

Scripts in `work/`, against this worktree at `9b0830a2`: `replay_build.py off`, `replay_build.py on`,
`compare.py` (in `compare.txt`), `stats.py`, `diff_builds.py` (against `build_f83aa568.json`),
`groups.py`. The library was read only. `explain.py` was not rerun: it calls `_starts_on_previous`, whose
arguments changed.

**Rule off:** 237 identical, 10 not identical, 1 pinned not identical, as at section 9. No `.ass` with the
rule off differs from the f83aa568 build's.

**Rule on, against the f83aa568 build:**

| | |
|---|---|
| Moves | 1456 to 1397 |
| Gone: the line is a fill | 18 |
| Gone: word 2 guessed | 41 |
| Gone: other | 0 |
| Moves added / changed in size or estimate | 0 / 0 |
| Songs whose `.ass` differs | 45 |
| Lines changed: its move went | 59 |
| Lines changed: only the line before a gone move | 46 |
| Lines changed: neither | 0 |
| `heard_snaps` lines still moved | 21 |

On the replayed songs no move followed a line without words, so ruling 11 changes none of them. Over The
Moon (joint route) is not replayed; from its bundle, line 29 ends at 160.49 before the end snap, lines 30
and 31 have no words, and line 32 starts at 167.51.

| Rule on, 237 songs | |
|---|---|
| Songs with a move | 227 |
| Moves per song, median / max | 5 / 19 |
| By whisper's time / change of sound | 393 / 1004 |
| Shift, 5th / 25th / 50th / 75th / 95th (s) | 0.56 / 0.72 / 0.98 / 1.49 / 2.52 |
| Also moved by today's snap | 42 |
| Raw gap over 0.15 s, picked by the voice running on | 288 |
| Lines changed against rule off | 2353 |
| of them only the line before a move | 956 |
| changed lines that are neither | 0 |

Last word of the line before each move, end against rule off: longer by 0.1 s or more 1115 (5th to 95th
percentile of that 0.23 / 0.52 / 0.74 / 1.10 / 2.13), within 0.1 s 252, shorter 30.

**Against `rule()` in `round2.py`:**

| Tested | Built | Both | Starts within 0.03 s | Farther apart | Tested only | Built only |
|---|---|---|---|---|---|---|
| 1464 | 1397 | 1389 | 1351 | 38 | 75 | 8 |

Of the 59 gone moves, 56 were in both and 3 built only.

**GATE N's groups** (judged songs: 43):

| Group, first match wins | Moves | Songs | Not judged yet |
|---|---|---|---|
| moved by today's snap on a heard word | 21 | 18 | 17 |
| starts over 0.15 s before the previous end | 113 | 83 | 69 |
| whisper unheard | 333 | 146 | 120 |
| whisper over 0.25 s earlier | 75 | 59 | 48 |
| main | 855 | 208 | 170 |

"Previous end" is the shipped one (rule off); whisper's time is against the line's start before the rule.

**Guessed:**
- A word is marked `guessed` when its start is not the aligner's: a word it never timed, and a timed word
  moved to make room for guessed neighbours. A timed word that keeps its start is not marked.
- Fills mark every word in `_repace_line`, so the one check on word 2 covers both halves of ruling 10.
- "After a line without words" means any such line between the previous worded line and this one.
- **Not covered by ruling 10:** the joint route's own paced words (`lrclib_fill` lines, and unmatched runs
  interpolated in `candidate_match`) carry no mark, so the rule still moves those lines. None of the 237
  is on that route. The library has 17 joint bundles.

## 11. Joint route's paced words (2026-12-29)

Ken ruled yes: ruling 10 covers the joint route's made-up times. Commit `18ca914a`: `guessed` on the words
of `candidate_match._fill_unmatched_runs` (the transcribe, ytasr and align sources) and of
`lrclib_fill._fill_line`. Full suite: 6762 passed.

`replay_build.py on` at `18ca914a` against the `9b0830a2` build: 237 songs, 1397 moves, no `.ass` differs
with the rule off or on. The joint route is not replayed, so how many of its moves this removes is not
measured.

**Guessed:** a ytasr word's start counts as heard.

## 12. GATE N built (2026-12-29)

`work/gate_n.py` (seed 404) with the page template `work/gate_sheet.html`; `work/groups.py` now also
lists each move with its group. Source: `build.json` as at `18ca914a`. Recounted before the draw: 237
songs, `off_ass` equal to the shipped `.ass` on all of them, none pinned, group counts as in the spec.

Written to `final/`: `01/` to `36/` (`A.ass`, `B.ass`), `KEY.json`, `sheet.html`. One side is the shipped
file byte for byte, the other the build's text with the same line endings.

| Group | Spots |
|---|---|
| 1 moved by today's snap on a heard word | 4 |
| 2 starts over 0.15 s before the previous end | 4 |
| 3 whisper unheard | 4 |
| 4 whisper over 0.25 s earlier | 4 |
| 5 main | 20 |

36 songs, none judged in rounds 1 to 3. All 72 commands parse in bash to an existing subtitle and video;
every A/B pair differs.

**Sheet:** private artifact "Early lines final listen",
<https://claude.ai/artifact/RxUbeTKooNbWZj7mifTwBs> (slug `ca1a3e1e-a657-4ca4-b65f-fa618cf6271e`), read
and write by the owner only. Answers: collection `answers`, one document per spot, `spot-01` to
`spot-36`, fields `A_start`, `B_start` (early / on time / late), `A_end`, `B_end` (too soon / right / too
late), `better` (A / B / same). `KEY.json` field `build` says which letter is the build.

**Guessed:**
- A clip starts 3 s before the earlier line's last word and stops 1.5 s after the later of the two ends of
  the judged line, the same for A and B.
- "One spot a song" is filled group by group, 1 to 5, so the small groups draw first.
- A or B is drawn per spot, not balanced over the 36.
- The commands use `"$HOME"`, so the page holds no user name.
- The sheet has no free-text note field.


**2026-12-29, at Ken's ask:** each card now has one copy button whose command plays A, then B. Spots, files, key and
database fields are unchanged.

## 13. GATE N listen (Ken, 2026-12-29)

All 36 answered on the sheet. Before the key was used to score, Opus checked each spot's answers against each
other and against the two files' times, and told Ken only which spots clashed and how far apart the times were.
Changed after that, still blind:

- Spot 7: better A, then B.
- Spot 13: both starts on time and "same", then A early, B on time, better B.
- Spot 20: "same", then A. Ken also said both starts are wrong but the lyric advance covers both; the sheet
  still has A's start on time.

Kept, with Ken's reasons: spot 8 (the advance already shows the word, and that side fixes the held note), spot
26 (the words overlap). When both starts are wrong Ken prefers the early one.

"By" is what set the time: whisper's word (heard) or the stem's change of sound (sound). Whisper and word 2 are
seconds after the start the rule saw.

| # | Group | Song | Line | Move | By | Build is | Today start / end | Build start / end | Better |
|---|---|---|---|---|---|---|---|---|---|
| 2 | 1 | Ne-Yo - Closer---z_aC5xPQ2f4 | 40 | 0.57 | sound | B | early / right | on time / right | build |
| 3 | 1 | Matchbox Twenty - Push---HAkHqYlqops | 34 | 0.74 | sound | A | on time / right | late / too late | today |
| 18 | 1 | Queen - Bohemian Rhapsody---fJ9rUzIMcZQ | 21 | 1.00 | sound | B | on time / right | late / right | today |
| 20 | 1 | Santana - Smooth (feat. Rob Thomas)---6Whgn_iE5uc | 17 | 0.50 | sound | A | early / right | on time / too late | build |
| 13 | 2 | Ed Sheeran - Happier---iWZmdoY1aTE | 7 | 0.80 | heard | B | early / right | on time / right | build |
| 24 | 2 | John Legend - Love Me Now---NmCFY1oYDeM | 49 | 0.67 | heard | A | early / right | on time / right | build |
| 26 | 2 | Ne-Yo - So Sick---IxszlJppRQI | 16 | 0.63 | heard | A | early / too soon | on time / too soon | build |
| 35 | 2 | Backstreet Boys - Don't Go Breaking My Heart---6SuMbFuKDf8 | 25 | 0.99 | heard | A | early / right | on time / right | build |
| 4 | 3 | ZAYN - Dusk Till Dawn (feat. Sia)---tt2k8PGm-TI | 18 | 1.69 | sound | A | early / too soon | on time / right | build |
| 8 | 3 | Mulan (1998) - I'll Make a Man Out of You---vGfJeW_CcFY | 12 | 1.55 | sound | B | early / too soon | late / right | build |
| 10 | 3 | Ne-Yo - Miss Independent---k6M5C-oKw9k | 54 | 1.69 | sound | A | early / right | late / right | today |
| 17 | 3 | Backstreet Boys - Inconsolable---qGDF_QcsKVI | 14 | 0.93 | sound | A | early / right | on time / right | build |
| 7 | 4 | Frozen 2 (2019) - Some Things Never Change (Sing-Along)---nVW9QOIeqQg | 24 | 1.77 | sound | A | early / right | late / too late | today |
| 9 | 4 | Whitney Houston - I Will Always Love You (The Bodyguard, 1992)---3JWTaaS7LdU | 29 | 2.42 | sound | B | early / too soon | late / right | today |
| 25 | 4 | Camp Rock 3 (2026) - Play My Music---jQ-Pqxl1BlI | 15 | 0.58 | sound | B | early / right | on time / right | build |
| 31 | 4 | Blue Swede & Björn Skifs - Hooked On A Feeling---l6DepmNwbn8 | 34 | 1.39 | sound | A | on time / too late | late / too late | today |
| 1 | 5 | Backstreet Boys - The Call---wMOkm57vu0k | 42 | 0.58 | heard | B | early / right | on time / right | build |
| 5 | 5 | Adele - Send My Love (To Your New Lover)---fk4BbF7B29w | 17 | 0.72 | sound | B | early / right | on time / right | build |
| 6 | 5 | Michelle Branch - Are You Happy Now---Uxb6RFh3BCw | 2 | 0.75 | heard | B | early / right | on time / right | build |
| 11 | 5 | Frozen (2013) - Fixer Upper (Sing-Along)---IyO-vdsgq1s | 43 | 0.63 | sound | B | on time / right | late / too late | today |
| 12 | 5 | Adele - Someone Like You---hLQl3WQQoQ0 | 3 | 1.11 | sound | A | early / too soon | on time / right | build |
| 14 | 5 | The Killers - Mr. Brightside---gGdGFtwCNBE | 42 | 1.03 | sound | A | early / right | late / too late | today |
| 15 | 5 | Jason Mraz - Lucky (feat. Colbie Caillat)---acvIVA9-FMQ | 23 | 1.30 | sound | A | early / too soon | on time / right | build |
| 16 | 5 | KPop Demon Hunters (2025) - Your Idol---fGyTN5UjnL4 | 26 | 0.87 | heard | A | early / too soon | on time / right | build |
| 19 | 5 | Westlife - My Love---ulOb9gIGGd0 | 62 | 0.62 | heard | B | early / right | on time / right | build |
| 21 | 5 | Frozen 2 (2019) - Lost in the Woods (Sing-Along)---_8jNbZIsBQU | 31 | 2.34 | heard | A | early / too soon | on time / right | build |
| 22 | 5 | The Lonely Island - Threw It On The Ground---gAYL5H46QnQ | 15 | 0.95 | sound | A | early / right | on time / right | build |
| 23 | 5 | Silk Sonic (Bruno Mars & Anderson .Paak) - Leave the Door Open---wIyNAsmGrl0 | 9 | 0.69 | heard | B | early / too soon | on time / right | build |
| 27 | 5 | The Philosopher Kings - Cry---EUW0eDhKoxw | 28 | 0.56 | heard | A | early / right | on time / right | build |
| 28 | 5 | The Lonely Island - YOLO (feat. Adam Levine & Kendrick Lamar)---z5Otla5157c | 70 | 0.87 | sound | A | on time / right | late / right | today |
| 29 | 5 | NSYNC - It's Gonna Be Me---GQMlWwIXg3M | 34 | 0.93 | sound | B | early / right | on time / right | build |
| 30 | 5 | Backstreet Boys - Show Me The Meaning Of Being Lonely---aBt8fN7mJNg | 37 | 0.97 | sound | A | on time / right | late / too late | today |
| 32 | 5 | Britney Spears - I'm A Slave 4 U---Mzybwwf2HoQ | 53 | 0.87 | sound | B | early / right | on time / too late | build |
| 33 | 5 | Camp Rock 3 (2026) - One Beat Away---tESZ92ugf7g | 28 | 0.56 | sound | B | on time / right | late / too late | today |
| 34 | 5 | The Last Five Years (2014) - I'm a Part of That | 38 | 1.53 | sound | B | early / too soon | on time / right | build |
| 36 | 5 | Bruno Mars - The Lazy Song---fLexgOxsZu0 | 29 | 1.10 | sound | A | early / too soon | on time / right | build |

| Group | Spots | Build better | Today better |
|---|---|---|---|
| 1 moved by today's snap on a heard word | 4 | 2 | 2 |
| 2 starts over 0.15 s before the previous end | 4 | 4 | 0 |
| 3 whisper unheard | 4 | 3 | 1 |
| 4 whisper over 0.25 s earlier | 4 | 1 | 3 |
| 5 main | 20 | 15 | 5 |

In all 11 spots where today is better, the build's start is marked late. On the answers as first given: group 1
was 1 build, 2 today, 1 same; group 2 was 3 build, 1 same; group 4 was 2 and 2; groups 3 and 5 the same as above.

By what set the time (looked at after the key was opened):

| By | Main | Group 1 | Group 2 | Group 3 | Group 4 | Build better | Today better |
|---|---|---|---|---|---|---|---|
| heard | 7 of 7 | - | 4 of 4 | - | - | 11 | 0 |
| sound | 8 of 13 | 2 of 4 | - | 3 of 4 | 1 of 4 | 14 | 11 |

Round 2 (all touching lines) by the same split: heard 2 of 2, sound 17 of 18.

Moves in `build.json`: heard 393 in 162 songs (334 main, 59 group 2); sound 1004 in 218 songs (521 main, 21
group 1, 54 group 2, 333 group 3, 75 group 4).

Per spot, by, group, whisper, move, word 2, new start to word 2, verdict on the build, spot:

```
heard 2 0.63 0.634 1.11 0.48 better 26
heard 2 0.67 0.67 0.91 0.24 better 24
heard 2 0.8 0.796 1.2 0.4 better 13
heard 2 0.99 0.988 1.12 0.14 better 35
heard 5 0.56 0.562 1.18 0.62 better 27
heard 5 0.58 0.578 0.98 0.4 better 1
heard 5 0.62 0.618 0.92 0.3 better 19
heard 5 0.69 0.685 0.8 0.12 better 23
heard 5 0.75 0.75 1.08 0.33 better 6
heard 5 0.87 0.87 1.1 0.23 better 16
heard 5 2.34 2.339 3.08 0.74 better 21
sound 1 0.04 0.74 1.08 0.34 WORSE 3
sound 1 0.1 1.0 1.36 0.36 WORSE 18
sound 1 -0.04 0.57 0.81 0.24 better 2
sound 1 0.09 0.5 1.06 0.56 better 20
sound 3 None 1.69 1.99 0.3 WORSE 10
sound 3 None 1.69 1.94 0.25 better 4
sound 3 None 1.55 2.18 0.63 better 8
sound 3 None 0.93 1.24 0.31 better 17
sound 4 -1.72 1.39 1.87 0.48 WORSE 31
sound 4 -0.85 2.42 2.54 0.12 WORSE 9
sound 4 -0.4 1.77 2.16 0.39 WORSE 7
sound 4 -0.45 0.58 1.11 0.53 better 25
sound 5 -0.0 0.63 0.88 0.25 WORSE 11
sound 5 0.05 1.03 1.29 0.26 WORSE 14
sound 5 0.06 0.97 1.26 0.29 WORSE 30
sound 5 0.11 0.56 0.92 0.36 WORSE 33
sound 5 0.58 0.87 1.46 0.59 WORSE 28
sound 5 -0.02 1.1 1.56 0.46 better 36
sound 5 -0.01 0.93 1.28 0.35 better 29
sound 5 0.01 0.95 1.19 0.24 better 22
sound 5 0.14 0.87 1.1 0.23 better 32
sound 5 0.42 0.72 1.25 0.53 better 5
sound 5 0.54 1.11 1.53 0.42 better 12
sound 5 0.55 1.3 1.43 0.13 better 15
sound 5 1.02 1.53 1.92 0.39 better 34
```

## 14. What each part covers, and how late the guess lands (2026-12-29)

Asked by Ken after GATE N. `work/cover.py` and `work/cal.py`, on the build at `18ca914a` (237 songs).

Moves by size of the move, in seconds. For guesses the size is itself the guess.

| Group | By | 0.5+ | 0.7+ | 1.0+ | 1.5+ | 2.0+ |
|---|---|---|---|---|---|---|
| all | heard | 393 | 269 | 128 | 54 | 23 |
| all | sound | 1004 | 814 | 548 | 292 | 163 |
| 1 | sound | 21 | 10 | 4 | 0 | 0 |
| 2 | heard | 59 | 34 | 8 | 2 | 1 |
| 2 | sound | 54 | 42 | 25 | 16 | 9 |
| 3 | sound | 333 | 262 | 169 | 94 | 51 |
| 4 | sound | 75 | 55 | 36 | 16 | 8 |
| 5 | heard | 334 | 235 | 120 | 52 | 22 |
| 5 | sound | 521 | 445 | 314 | 166 | 95 |

The section 1 scan's 905 spots by what the build does with them, by the scan's own size:

| Build | 0.4+ | 0.7+ | 1.0+ | 1.5+ | 2.0+ |
|---|---|---|---|---|---|
| moved, heard | 321 | 221 | 111 | 43 | 23 |
| moved, sound | 214 | 142 | 89 | 41 | 18 |
| not moved: one word | 86 | 55 | 34 | 12 | 3 |
| not moved: guessed word 2 | 45 | 32 | 21 | 5 | 1 |
| not moved: after a pause | 58 | 27 | 12 | 4 | 1 |
| not moved: word 2 under 0.8 s | 98 | 16 | 3 | 1 | 0 |
| not moved: other | 35 | 22 | 9 | 5 | 3 |
| song not in the 237 | 48 | 32 | 15 | 7 | 2 |
| total | 905 | 547 | 294 | 118 | 51 |

790 of the 1004 guessed moves and 72 of the 393 heard ones are not on the scan's list.

GATE N spots whose move was 1.0 s or more, build better of played: heard 1 of 1; guessed main 4 of 5, unheard
2 of 3, group 4 0 of 3, group 1 0 of 1, group 2 none played.

**How late the guess lands.** The guess run on the heard moves, against whisper's time. Moves of 1.0 s or more,
n = 128; median +0.05 s, 5th to 95th percentile -0.26 to +0.52.

| Placed before the guess by | Late over 0.15 s | Late over 0.3 s | Within 0.3 s | Early over 0.3 s | Early over 0.5 s |
|---|---|---|---|---|---|
| 0 | 38% | 28% | 67% | 5% | 0% |
| 0.10 | 34% | 16% | 76% | 8% | 1% |
| 0.15 | 28% | 11% | 76% | 13% | 1% |
| 0.20 | 23% | 9% | 74% | 17% | 5% |
| 0.25 | 16% | 3% | 76% | 21% | 6% |
| 0.30 | 11% | 2% | 61% | 37% | 8% |
| 0.40 | 3% | 0% | 44% | 56% | 17% |

These lines all have whisper's first word within 0.8 s of word 2, which the guessed lines do not, so a guessed
line whose first word is held longer can land later than this shows.

Guessed moves of 1.0 s or more in groups 3 and 5: 483, in 178 songs, 113 of them not judged in any round.

**Guessed:** 0.25 s, read off the table; 1.0 s as "gross"; 10 main and 6 unheard spots, by their share of moves.

## 15. Phase 2b: narrower guess built, GATE P built (2026-12-29)

**Code** `dce5d697` (`held_note_onsets.sung_start` takes `may_guess`; `_move_off_held_notes` takes the
`heard_snaps` line ids; schema 13 header entry rewritten). Tests per condition on both sides of its limit and
the 0.25 s placement; full suite 6771 passed.

**Replay**, `replay_build.py on` at `dce5d697`: 293 bundles, 248 cue route, 237 identical to the shipped `.ass`
with the rule off (the same 237 as before), 11 not (10 free, 1 pinned), 0 errors. `build.json` was checked equal
to `build_18ca914a.json` before being overwritten.

Against `build_18ca914a.json` (`work/diff_narrow.py`, `work/own_ends.py`):

| | Count |
|---|---|
| moves now | 876 in 216 songs |
| whisper-timed, unchanged | 393 |
| guessed, kept, 0.25 s earlier: main | 314 |
| guessed, kept, 0.25 s earlier: unheard | 169 |
| guess dropped: under 1.0 s | 371 |
| guess dropped: heard over 0.25 s early | 75 |
| guess dropped: overlap | 54 |
| guess dropped: moved by today's snap | 21 |
| moves added, or changed any other way | 0 |
| `heard_snaps` or rule-off `.ass` differing | 0 |

Smallest guessed move now 0.75 s. No line's word starts differ other than the first word of a changed move.

Word ends that differ: 581 last words of the line before a changed move (the room it opened moved or closed).
On changed-move lines themselves, later word ends differ on 199 lines, 102 of them with the next line's move
unchanged: 104 words, median 0.025 s, 16 over 0.3 s, 4 over 1 s. The end snap takes a line's sung level over
all its words, word 1 included, so word 1's start changes it.

| 104 word ends | new end = rule off | old end = rule off | neither |
|---|---|---|---|
| move dropped | 61 | 1 | 2 |
| move 0.25 s earlier | 13 | 8 | 19 |

Largest: Flashlight line 55 +4.25 s, Prince Ali line 54 +3.06 s, After Last Night line 2 +1.33 s (all dropped
moves, new end = rule off); Almost Is Never Enough line 9 +1.01 s (0.25 s earlier, old end = rule off).

**GATE P**: `work/gate_p.py` (seed 505) with page template `work/gate_p_sheet.html`. 113 songs qualify; 16
spots in 16 songs, 10 main and 6 unheard, all guessed. Written to `final2/`: `01/` to `16/`, `KEY.json`,
`sheet.html`. `final/` not written to.

Checked: all 32 commands parse in bash and name an existing subtitle and video; every A/B pair differs, one side
the shipped file byte for byte; no song from GATE N; no home path in the page. Driven in headless Chromium at
390 px with a stand-in database: answers and note save, survive a reload, no page errors. Not checked: saving on
claude.ai itself.

**Sheet:** private artifact "Early lines second listen", <https://claude.ai/artifact/83vL3ahpV5zedtayhovYi9>
(slug `391852ab-3e39-42d0-a0b6-45f3a5039456`), `answers` read and write by the owner only; empty when built.
Documents `spot-01` to `spot-16`, fields as GATE N's plus `note`. The GATE N sheet was not touched.

**Guessed:**
- Overlap is measured against the previous line's end as it stands before the end snap.
- "Over 0.25 s before the start" and "at least 1.0 s after" use the start as today's snap left it; the raw guess
  is compared before the 0.25 s comes off.
- The separate "at most D - 0.1" test on a guess is gone: the search window already stops there.
- Main spots draw before unheard under "one a song".
- The note saves 0.8 s after typing stops or on leaving the box, and does not count towards "answered".
- The page is titled "Early lines second listen".

## 16. GATE P listen (Ken, 2026-12-29)

All 16 answered on the sheet; read from its `answers` collection the same day. Checked before scoring: in every
spot the build's marks sit no earlier than today's, as the two files' times do, and no pick goes against its own
marks. Nothing was sent back to Ken to redo.

Before he answered spot 16, Ken asked whether its first line was LRCLIB-filled. He was told that it is
(`cue_align_fill`, all ten words guessed), where whisper heard its last words, and that its words start at the
same times in A and B. He was not told which side is the build.

All moves are `by` sound. Group 3 is unheard, 5 main.

| # | Group | Song | Line | Move | Build is | Today start / end | Build start / end | Better |
|---|---|---|---|---|---|---|---|---|
| 1 | 3 | Silk Sonic (Bruno Mars & Anderson .Paak) - Smokin Out The Window---GG7fLOmlhYg | 45 | 2.79 | A | early / too soon | on time / right | build |
| 2 | 5 | The Last Five Years (2014) - The Next Ten Minutes | 42 | 2.47 | B | early / too soon | on time / right | build |
| 3 | 5 | NSYNC - This I Promise You---6thmPrTxBtI | 7 | 2.05 | B | early / too soon | on time / right | build |
| 4 | 5 | The Last Five Years (2014) - I Can Do Better Than That | 45 | 1.02 | B | early / right | on time / too late | build |
| 5 | 5 | Michelle Branch - All You Wanted---Cbo2n2MzxxE | 1 | 1.52 | B | early / too soon | late / right | build |
| 6 | 5 | NSYNC - Thinking Of You (I Drive Myself Crazy)---PodgxWsZw9s | 40 | 0.87 | B | on time / right | late / too late | today |
| 7 | 5 | Britney Spears - (You Drive Me) Crazy---Q4VK9_CfOLQ | 20 | 1.08 | A | early / too soon | on time / right | build |
| 8 | 5 | NSYNC - Tearin' Up My Heart---_ZcmuKsyvzg | 22 | 1.20 | B | early / right | on time / too late | build |
| 9 | 5 | NSYNC - (God Must Have Spent) A Little More Time On You----fxh7jAJR8U | 55 | 1.41 | A | early / too soon | on time / right | build |
| 10 | 3 | Tangled (2010) - I've Got a Dream (Sing-Along)---zi5Z6rNU9Hw | 25 | 1.51 | B | early / too soon | on time / right | build |
| 11 | 5 | Céline Dion - That's The Way It Is---T6wbugWrfLU | 25 | 1.60 | B | early / too soon | on time / right | build |
| 12 | 3 | The Last Five Years (2014) - A Summer in Ohio | 5 | 1.98 | A | early / too soon | on time / right | build |
| 13 | 3 | Britney Spears - Stronger---AJWtLf4-WWs | 20 | 1.77 | B | early / right | on time / too late | build |
| 14 | 5 | Flight of the Conchords (2007) - Ladies of the World | 32 | 1.62 | A | early / too soon | on time / right | build |
| 15 | 3 | Vulfpeck - Wait for the Moment (feat. Antwaun Stanley)---r4G0nbpLySI | 22 | 1.77 | A | early / too soon | late / too soon | build |
| 16 | 3 | Silk Sonic (Bruno Mars & Anderson .Paak) - After Last Night (feat. Thundercat & Bootsy Collins)----cy_tDQPXHk | 52 | 1.23 | B | late / right | late / too late | same |

| Group | Spots | Build better | Same | Today better |
|---|---|---|---|---|
| 3 whisper unheard | 6 | 5 | 1 | 0 |
| 5 main | 10 | 9 | 0 | 1 |

| Marks | Early | On time | Late | Too soon | Right | Too late |
|---|---|---|---|---|---|---|
| today | 14 | 1 | 1 | 11 | 5 | 0 |
| build | 0 | 12 | 4 | 1 | 10 | 5 |

Picks where ruling 18 (both wrong, early is better) would point the other way: 5 and 15 (build late, today
early, build picked) and 16 (both late, "same"; today's is the earlier).

Ken's notes (letters as on the sheet):

- 1: "there's a long held background note between the 2 lines"
- 4: "held word in B only slightly long, B is much better than A overall"
- 5: "B is slightly late, but advance covers it"
- 8: "b stretches mind over the adlibs between the 2 lines, preferable to the early start"
- 13: "there's an echo on stronger so technically B can be correct as well"
- 15: "A was only slightly for both words"
- 16: "i think the first line is guessed timing anyways, and it overlaps with the next line as well. No preference
  here"

## 17. Phase 3 steps 2 and 3: open issues and landing (2026-12-29)

Step 1 skipped (GATE P passed).

**Counts.** `work/cover.py` and `work/groups.py` rerun on `build.json` (`dce5d697`, 237 songs). `cover.py`, scan
spots by what the build does with them:

| Build | 0.4+ | 0.7+ | 1.0+ | 1.5+ | 2.0+ |
|---|---|---|---|---|---|
| moved, heard | 321 | 221 | 111 | 43 | 23 |
| moved, sound | 171 | 121 | 82 | 40 | 17 |
| not moved: one word | 86 | 55 | 34 | 12 | 3 |
| not moved: guessed word 2 | 45 | 32 | 21 | 5 | 1 |
| not moved: after a pause | 58 | 27 | 12 | 4 | 1 |
| not moved: word 2 under 0.8 s | 98 | 16 | 3 | 1 | 0 |
| not moved: other | 78 | 43 | 16 | 6 | 4 |
| song not in the 237 | 48 | 32 | 15 | 7 | 2 |
| total | 905 | 547 | 294 | 118 | 51 |

`groups.py`: group 2 59 moves in 48 songs, group 3 169 in 100, main 648 in 192.

**Parked early-line entries against the replay** (`build.json` `off` against `on`):

| Entry | Sighting | Today | Build |
|---|---|---|---|
| Reflection line 36 | 3:11 | no move between 173.36 and the end | unchanged |
| Before You Go line 27 | 132.42 | 132.42 | unchanged |
| SexyBack blocks | 1:25, 2:31, 3:20 | - | unchanged (4 moves at 52.7-127.0) |
| Takedown echo | 2:46, line 49 at 162.01-167.14 | 162.01 | 162.01-169.39; line 50 167.24 to 169.49 (sound) |
| Can't Stop the Feeling | 3:29, 3:34 | - | unchanged |
| Price Tag | 3:35 | - | no moves in the song |
| Into the Unknown | about 3:00 | 170.05, 174.25 | 170.88, 175.71 (sound), lines 44 and 45 |

**Landed on `dev`:** `182dbdee`, `b42fdcb4`, `600c41d5`, `911f3c7f`, `86d58dda` (copies of `b47e3dbd`, `f83aa568`,
`9b0830a2`, `18ca914a`, `dce5d697`). `git diff dev onset_snap_rebuild -- . ':!plans'` empty. Full suite on `dev`:
6771 passed. Open issues committed on `dev` after them. Nothing pushed.

**Stopped before step 4** (library re-time): needs Ken's go. Steps 5 and 6 after it.

**Guessed:** the new open-issues entries went under `alignment.md` as the spec says, with no size or triage line;
the parked late entries got one shared note, since the move only goes later.

## 18. Phase 3 step 4: library re-time (2026-12-29)

Script `work/retime.py` (`python retime.py` dry, `python retime.py run`), code from `dev` at `aee4b643`. Outputs:
`work/retime_dry.txt`, `work/retime_run.txt`. No app or regen process running.

**First dry run stopped:** 20 to re-time, 227 "differs". The script compared bytes; 217 of the 237 `.ass` are CRLF
(written on Windows) and otherwise equal to the rule-off replay, 20 are LF. Changed to compare text, as
`replay_build.py` does; the `.ass` is rewritten only when its text changes.

**Dry run and run, same counts:**

| | |
|---|---|
| bundles | 293, all schema 12 |
| re-timed | 237 |
| `.ass` text changes | 216 (199 of them were CRLF, now LF) |
| moves | 876: 393 heard, 483 sound, in 216 songs |
| line starts / ends changed | 876 / 832 |
| skipped: pinned | 37 (28 ctc, 8 joint, 1 cue) |
| skipped: joint route | 9 |
| skipped: replay differs from `.ass` | 10 |
| `.ass` identical to `build.json` (GATE P's) | 237 of 237 |

Rule-off replay against the bundle's recorded `output_line_timings` and `output_summary`: 234 equal, 3 differ on the
last line by under 1 ms (S Club 7 Natural; The Last Five Years, A Miracle Would Happen and Climbing Uphill), `.ass`
equal. Every bundle round-trips byte for byte through `json` as text.

**Checks after the run:** backup `regen_backups/20261229T200630Z` (39 MB, verified equal before writing).
`captured_at` `2026-12-29T20:06:30+00:00`. Pin, `.ass` and bundle of the 37 pinned songs byte-identical. 237
bundles at 13. Files changed under `karaoke`, `alignment_debug`, `subtitles`, `lyrics`: 453, exactly the 237
bundles and 216 `.ass`. Bundle fields changed: only `schema_version`, `captured_at`, `joint_stats.edge_snap`,
`output_line_timings`, `output_summary`. `library_regen.scan_folder` afterwards: 19 behind (10 cue, 9 joint),
293 videos, 37 pinned. Full suite: 6771 passed.

**10 that do not replay:** High School Musical 2 Gotta Go My Own Way; High School Musical 3 Can I Have This Dance;
Jessie J Who You Are; Matchbox Twenty 3AM; Rent Today 4 U; Rent Will I; TLC Waterfalls; The Greatest Showman
Rewrite the Stars; The Last Five Years Moving Too Fast; Whitney Houston I Wanna Dance with Somebody.

**Guessed:** 92 of the 237 have a pipeline-written `subtitles/<stem>.srt` (the player's second subtitle mode). The
spec lists only `.ass` and bundle, so they keep the old line times; a normal regen would rewrite them.

**Stopped before step 5** (GPU regen of the 19) and step 6. `nvidia-smi` reports a driver/library version mismatch
(NVML 580.196) on this box today.

## 19. Generated `.srt` of the re-timed songs (Ken's go, 2026-12-29)

Not in the spec; Ken asked for it after section 18. Script `work/retime_srt.py`, outputs `work/retime_srt_dry.txt`
and `work/retime_srt_run.txt`. No app running.

| | |
|---|---|
| pipeline-written `.srt` among the 237 | 92 |
| equal to the rule-off replay's `.srt` (as text) | 92 |
| text changes, rewritten | 83 (72 were CRLF, now LF) |
| no change | 9 |

Before writing, each of the 92 was byte-identical to its copy in `regen_backups/20261229T200630Z` (no second backup).
After: 83 files changed under `karaoke`, `alignment_debug`, `subtitles`, `lyrics`, exactly the 83 planned, contents
as planned.

## 20. Phase 3 step 5: GPU regen of the 19 (Ken's go, 2026-12-29)

Script `work/regen19.py` (`python regen19.py` dry, `python regen19.py run`): `scripts/regen_alignment_bundles.py`'s
own scan, plans, backup and run, code from `dev` at `aee4b643`. Output `work/regen19_run.txt`. `nvidia-smi` works
again. No app running.

**One difference from the plain script:** 3 bundles (Rachel Tucker & Aaron Tveit, Defying Gravity; Rent, Over The
Moon; Rent, Take Me Or Leave Me) record `lyrics.ytasr.asr_file` under the name the song had before a rename, so the
script planned them two-source. The wrapper gave them the file under the new name (word counts equal to the recorded
254, 389, 279). No other bundle in the library has a stale `asr_file`.

| | |
|---|---|
| succeeded / failed / skipped | 19 / 0 / 0 |
| behind after (`scan_folder`) | 0 of 293 videos |
| bundles at 13 / at 12 | 256 / 37 (the 37 pinned) |
| pin, `.ass` and bundle of the 37 pinned | unchanged (hashes in `work/regen19_before.json`) |
| files changed under `karaoke`, `alignment_debug`, `subtitles`, `lyrics` | 61, all the 19's own; none added or removed |
| held-note moves in the 19 | 55: 19 heard, 36 sound, in 16 songs |

Backup: `regen_backups/20261229T202704Z` (whole folders).

The run output holds 13 "slice-align failed, degrading" warnings.

Line starts against the backup's bundle (same line count in all 19):

| Song | route | lines | moved over 0.5 s | over 2 s |
|---|---|---|---|---|
| Bloodstream | joint | 58 | 4 | 2 |
| Gotta Go My Own Way | cue | 65 | 4 | 1 |
| Can I Have This Dance | cue | 49 | 7 | 0 |
| Who You Are | cue | 50 | 11 | 1 |
| Soda Pop | joint | 64 | 2 | 0 |
| 3AM | cue | 32 | 4 | 2 |
| Defying Gravity (Rachel Tucker) | joint | 86 | 8 | 3 |
| Over The Moon | joint | 71 | 10 | 6 |
| Take Me Or Leave Me | joint | 65 | 2 | 2 |
| Today 4 U | cue | 41 | 0 | 0 |
| Will I | cue | 30 | 1 | 1 |
| Waterfalls | cue | 74 | 0 | 0 |
| I See the Light | joint | 33 | 4 | 0 |
| Rewrite the Stars | cue | 36 | 2 | 1 |
| Moving Too Fast | cue | 90 | 4 | 1 |
| Here I Go | joint | 70 | 3 | 0 |
| I Wanna Dance with Somebody | cue | 82 | 5 | 1 |
| Defying Gravity (Wicked) | joint | 45 | 7 | 1 |
| Popular | joint | 55 | 8 | 3 |

Not listened to. A separate question Ken raised (re-timing on CPU from saved data) has its notes in
`work/cpu_retime_notes.md`, for an Opus session.

**Guessed:** giving the 3 renamed captions to the run; the spec says "the normal regen".

**Stopped before step 6** (retiring the branch).
