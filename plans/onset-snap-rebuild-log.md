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
