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
