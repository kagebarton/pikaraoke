# CTC inside cue align: results log

Append-only. Raw tables and provenance, no verdicts.

## 2026-12-28: evidence taken before the spec (Opus 5.6)

Read from the library's bundles (captured 2026-11-20 and 2026-11-26); no GPU, no model run.
Library: 248 cue-route songs, 28 CTC (Chinese), 12 joint.

### The six songs

| song | sheet | lines | overlapping caption pairs | one-line re-aligns |
|---|---|---|---|---|
| Mirrors | uploader SRT | 120 | 0 | 47 |
| ZAYN, A Whole New World | uploader SRT | 60 | 6 (2.83 to 4.70 s) | 10 |
| Will I | movie SRT | 30 | 0 | 22 |
| Baby One More Time | uploader SRT | 46 | 0 | 15 |
| Into the Unknown | LRCLIB auto | 54 | 0 | 22 |
| King of Anything | LRCLIB auto | 59 | 0 | 23 |

### What sends a line to the rescue today

Lines the rescue re-aligned or filled, and how many of those came from the section align with no
words, a word under 0.05 s, or the `crammed` mark:

| song | acted on | with that sign |
|---|---|---|
| Mirrors | 39 | 35 |
| ZAYN | 9 | 8 |
| Will I | 17 | 16 |

### ZAYN's six pairs as shipped

Each pair shares one caption span.

| lines | shown | overlap | rescue |
|---|---|---|---|
| 24, 25 | 106.92-108.82, 108.82-111.88 | 0.00 | neither |
| 26, 27 | 111.88-113.36, 113.36-114.79 | 0.00 | 26 crammed, not replaced |
| 28, 29 | 114.89-116.01, 116.01-119.00 | 0.00 | neither |
| 32, 33 | 124.42-126.49, 124.28-128.87 | 2.21 | 33 re-aligned |
| 43, 44 | 176.69-178.11, 178.28-180.43 | none | neither |
| 45, 46 | 180.43-183.85, 180.43-185.39 | 3.42 | both re-aligned |

Not checked by ear: whether the pairs shown one after the other are sung together or in turn.

### The CTC model

`MMS_FA` in torchaudio 2.11.0+cu126, `~/.cache/torch/hub/checkpoints/model.pt` (1,262,047,414 bytes,
2026-07-18). 16 kHz; dictionary a-z, `'`, blank `-` = 0, star `*` = 28. No digits.

## 2026-12-28: Phase 1 built and run (Sonnet 5.6)

Commits `c9635b1e` (the rescue change), `02393599` (`scripts/ctc_cue/first_look.py`). Full suite
before each: 6725, then 6731 passed. Linux box, RTX 2060 6 GB, env `pik`, app not running.

Outputs in `~/pikaraoke-handmade/ctc-cue/`: `work/<song>/` (gated stem, transcript, the three arms
as JSON), `first-look/` (`LISTEN.md`, `KEY.txt`, `.ass` files), `report.md`, `whisper.log`,
`ctc.log`. The library's 7593 files have the same sizes and modification times after as before.

Runs:

- CPU dry run of `ctc` and `sheet` into scratch first (bundle transcripts, a stand-in for W). After
  it, two things changed: how the fault table matches a line, and no spot replays what another
  already plays. Neither touches an arm's timing, the cutoff or the margin.
- `whisper`, 11:06: stopped saving the first song's W (a numpy bool in the JSON). Fixed, folded into
  `02393599`.
- `whisper`, 11:13 to 11:33, restarted without a cooldown (card at 52 C).
- `ctc`, 11:48.
- No song's de-reverb gate fired.
- Stop conditions: no CTC section failed (0 of 39 per arm), C differs from P, no song has a tenth of
  its lines over 1 s from the library.
- Words not sent to CTC: none on any song.

W against the library, the two lines over 1 s: `a-whole-new-world` line 21, today's section align
starts its first word at 94.95 s (bundle 97.14), shown 95.50 after the onset snap; no rescue in
either run. `king-of-anything` line 2, the library kept it as heard, today's transcript does not
confirm it and it was re-aligned.

Sheet: 36 spots. `will-i`, `into-the-unknown` and `king-of-anything` have two files (two arms
identical), the other three songs have three.

Columns: "kept" is the unsure lines that stayed as they were; "lead" is the display lead the rescue
used; CTC emission includes decoding the stem.

Cutoff (arm C `min_score`): 0.0539, the 10th percentile of 218 confirmed arm P lines. Margin 0.05.

| song | arm | sections | lead | lines | filled | re-aligned | crammed | unsure/kept | guessed | not-sent | failed | worst-overlap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mirrors | W | 11 | -0.16 | 120 | 8 | 31 | 20 | - | 32 | - | 0 | 0.65 |
| mirrors | P | 11 | +0.14 | 120 | 19 | 10 | 25 | - | 28 | 0 | 0 | 0.50 |
| mirrors | C | 11 | +0.14 | 120 | 19 | 11 | 25 | 6 / 5 | 28 | 0 | 0 | 1.97 |
| a-whole-new-world | W | 6 | +0.53 | 60 | 0 | 10 | 7 | - | 3 | - | 0 | 3.42 |
| a-whole-new-world | P | 6 (moved) | +0.03 | 60 | 0 | 2 | 6 | - | 4 | 0 | 0 | 2.46 |
| a-whole-new-world | C | 6 (moved) | +0.03 | 60 | 0 | 4 | 6 | 7 / 5 | 4 | 0 | 0 | 3.40 |
| will-i | W | 5 (moved) | -0.37 | 30 | 8 | 9 | 3 | - | 29 | - | 6 | 1.91 |
| will-i | P | 5 (moved) | +0.00 | 30 | 1 | 4 | 12 | - | 12 | 0 | 0 | 0.56 |
| will-i | C | 5 (moved) | +0.00 | 30 | 1 | 4 | 12 | 8 / 8 | 12 | 0 | 0 | 0.56 |
| baby-one-more-time | W | 8 | -0.12 | 46 | 0 | 7 | 12 | - | 11 | - | 0 | 0 |
| baby-one-more-time | P | 8 | +0.34 | 46 | 1 | 1 | 3 | - | 2 | 0 | 0 | 2.40 |
| baby-one-more-time | C | 8 | +0.34 | 46 | 1 | 2 | 3 | 5 / 4 | 2 | 0 | 0 | 2.40 |
| into-the-unknown | W | 5 | +0.09 | 54 | 3 | 12 | 10 | - | 8 | - | 0 | 0.67 |
| into-the-unknown | P | 5 | +0.13 | 54 | 8 | 5 | 0 | - | 0 | 0 | 0 | 0.50 |
| into-the-unknown | C | 5 | +0.13 | 54 | 8 | 5 | 0 | 5 / 5 | 0 | 0 | 0 | 0.50 |
| king-of-anything | W | 4 | -0.06 | 59 | 3 | 11 | 16 | - | 10 | - | 1 | 0.74 |
| king-of-anything | P | 4 | +0.18 | 59 | 6 | 2 | 2 | - | 4 | 0 | 0 | 0.97 |
| king-of-anything | C | 4 | +0.18 | 59 | 6 | 2 | 2 | 0 / 0 | 4 | 0 | 0 | 0.97 |

Arm P, lines the rescue acted on and what the section align gave them:

| song | acted on | missing words | short words | a gap | out of span | none |
|---|---|---|---|---|---|---|
| mirrors | 49 | 0 | 37 | 5 | 31 | 0 |
| a-whole-new-world | 6 | 0 | 6 | 0 | 1 | 0 |
| will-i | 14 | 0 | 13 | 1 | 8 | 0 |
| baby-one-more-time | 4 | 0 | 4 | 0 | 1 | 0 |
| into-the-unknown | 13 | 4 | 0 | 2 | 9 | 0 |
| king-of-anything | 10 | 0 | 9 | 0 | 6 | 0 |

Line starts at the logged faults (s):

| song, line | shown | cue | stem | W | P | C |
|---|---|---|---|---|---|---|
| into-the-unknown 1 | 30.06 | 25.25 | 25.37 | 30.07 | 25.28 | 25.28 |
| into-the-unknown 24 | 107.55 | 103.12 | masked | 107.55 | 102.68 | 102.68 |
| into-the-unknown 25 | 108.23 | 107.76 | 107.76 | 108.23 | 107.80 | 107.80 |
| into-the-unknown 49 | 183.67 | 184.70 | 184.81 | 183.68 | 192.48 | 192.48 |
| king-of-anything 2 | 6.80 | 4.35 | 4.40 | 3.85 | 4.80 | 4.80 |
| king-of-anything 3 | 8.17 | 6.20 | 6.42 | 8.18 | 6.78 | 6.78 |
| king-of-anything 46 | 144.02 | 143.44 | 143.55 | 144.03 | 143.68 | 143.68 |

Baby One More Time, the second "baby" (s):

| line | shown | heard | W | P | C |
|---|---|---|---|---|---|
| 2 | 30.14 | 29.66 | 30.14 | 29.40 | 29.40 |
| 4 | 40.41 | 39.98 | 40.41 | 40.34 | 40.34 |
| 28 | 143.73 | 143.32 | 143.73 | 143.60 | 143.60 |

Arm W against the library's `.ass`, line starts:

| song | W | library | paired | > 0.3 s | > 1 s |
|---|---|---|---|---|---|
| mirrors | 120 | 120 | 120 | 0 | 0 |
| a-whole-new-world | 60 | 60 | 60 | 4 | 1 |
| will-i | 30 | 30 | 30 | 0 | 0 |
| baby-one-more-time | 46 | 46 | 46 | 0 | 0 |
| into-the-unknown | 54 | 54 | 54 | 0 | 0 |
| king-of-anything | 59 | 59 | 59 | 1 | 1 |

Seconds (calls):

| song | transcribe | W aligns | CTC emission | P aligns | C aligns |
|---|---|---|---|---|---|
| mirrors | 30.14 | 339.14 (58) | 8.72 | 0.1 (60) | 0.11 (66) |
| a-whole-new-world | 13.14 | 100.06 (17) | 4.19 | 0.05 (18) | 0.05 (25) |
| will-i | 6.17 | 147.05 (32) | 2.88 | 0.05 (24) | 0.05 (32) |
| baby-one-more-time | 13.35 | 146.66 (23) | 4.09 | 0.03 (12) | 0.03 (17) |
| into-the-unknown | 10.57 | 155.51 (28) | 3.65 | 0.03 (19) | 0.03 (24) |
| king-of-anything | 12.4 | 184.35 (30) | 3.45 | 0.05 (16) | 0.06 (16) |

Whisper worker start 11.26 s, stop 0.87 s. MMS_FA load 6.0 s (in this process, torch already imported), unload 0.06 s.

**mirrors** (de-reverb: not run)

- W overlaps over 0.5 s (lines, s): 71/72 0.65
- P overlaps over 0.5 s (lines, s): none
- C overlaps over 0.5 s (lines, s): 36/39 1.97

**a-whole-new-world** (de-reverb: not run)

- W overlaps over 0.5 s (lines, s): 45/46 3.42, 32/33 2.08, 49/50 0.92, 18/19 0.57
- P overlaps over 0.5 s (lines, s): 32/33 2.46
- C overlaps over 0.5 s (lines, s): 45/46 3.40, 32/33 2.46, 28/29 2.06, 27/29 0.70
- W against the library, over 1 s (library start s, W minus it): 96.34 (-1.64)

**will-i** (de-reverb: not run)

- W overlaps over 0.5 s (lines, s): 19/20 1.91, 24/26 1.77, 15/16 0.67, 12/13 0.51
- W aligner failures: section lines 0-0, section lines 28-29, section lines 28-29, line 24, line 28, line 29
- P overlaps over 0.5 s (lines, s): 28/29 0.56
- C overlaps over 0.5 s (lines, s): 28/29 0.56

**baby-one-more-time** (de-reverb: not run)

- W overlaps over 0.5 s (lines, s): none
- P overlaps over 0.5 s (lines, s): 38/39 2.40
- C overlaps over 0.5 s (lines, s): 38/39 2.40, 41/42 1.50

**into-the-unknown** (de-reverb: not run)

- W overlaps over 0.5 s (lines, s): 48/49 0.67
- P overlaps over 0.5 s (lines, s): none
- C overlaps over 0.5 s (lines, s): none

**king-of-anything** (de-reverb: not run)

- W overlaps over 0.5 s (lines, s): 43/44 0.74
- W aligner failures: line 45
- P overlaps over 0.5 s (lines, s): 43/44 0.97
- C overlaps over 0.5 s (lines, s): 43/44 0.97
- W against the library, over 1 s (library start s, W minus it): 6.0 (-2.96)

**Guessed** (where the spec was silent):

- The cutoff's "arm P's lines" are P's lines after the rescue, before the edge snaps; a line's score
  is the mean over its words that have one, and a line with none (a fill) is left out.
- `unsure_kept_line_ids` are the unsure lines left as they were, not the retries kept.
- "Acted on" is a line that got a one-line re-align or a fill; its reasons can be several.
- A short CTC word's "next word" is the next one sent in the same window; the last word gets 0.1 s
  even past the window. A window with no word to send answers an empty list.
- Spots: a named fault takes the sheet lines whose cues start in a hand-picked range; the rest are
  single lines where two arms' start or end differ most (0.3 s at least), skipped when an earlier
  spot already plays them. Each plays 3 s before to 2 s after the cues and every arm's times. Lines
  added for a backing vocal are never a spot of their own.
- Letter order is seeded by song, so rebuilding the sheet keeps the key. VLC commands carry
  `--no-sub-autodetect-file`, or it loads the library's `subtitles/` file too.
- The stem worker starts only if the de-reverb gate asks for it.

## 2026-12-28: GATE F, Ken's listen, two of six songs (read by Opus 5.6)

Ken stopped after Mirrors and part of ZAYN and asked whether to go on. `KEY.txt` was read for those
two songs only; the other four are unopened and unheard.

Key: mirrors A = C, B = P, C = W. a-whole-new-world A = W, B = C, C = P.

As written:

- Mirrors: "spot 1, C, by some margin, but A and B the line is very late"; "spot 2, C, same as spot
  1"; "spot 3, C, same as 1 and 2"; "spot 4, C, me is a slow crawl over the subsequent adlibs in A
  and B"; "spot 5, C is the only one that gets the last repeat correct"; "spot 6, same as 5"
- ZAYN: "spot 1, C, a hundred thousand things to see if sped up in all of them, but C gets the rest of
  the lines right"; "spot 4, all of them are wrong in different ways, B and C are better than A"
- Not given: ZAYN spots 2, 3, 5, 6; the overall rankings; Will I, Baby One More Time, Into the
  Unknown, King of Anything.
- "I am mainly exploring this to see if I can correct line onsets, which CTC tends to be better at."

Line starts at the Mirrors spots, from the `.ass` files (event start plus the 0.80 s lead-in):

| spot | line | W | P | C |
|---|---|---|---|---|
| 1 | I can tell you there's no place | 57.24 | 60.62 | 60.62 |
| 2 | I can tell you there's no place | 144.51 | 151.24 | 151.24 |
| 3 | 'Cause I don't wanna lose you now | 152.39 | 156.59 | 156.59 |
| 5 | You are, you are (2nd) | 357.31 | 360.36 | 360.36 |
| 6 | You are, you are (2nd) | 460.38 | 463.02 | 463.02 |

Spot 4: the last "me" is 0.11 s long in W and 5.97 s in P and C.

ZAYN spot 1, "It gets better": W 114.88, P 115.12, C 116.81 (C re-aligned it).

## 2026-12-28: onset listen after GATE F, eight spots (read by Opus 5.6)

Asked for after the gate was decided, to see whether CTC wins line starts on the repeat songs. Still
blind when heard; the whole `KEY.txt` was opened afterwards.

Key: baby-one-more-time A = W, B = C, C = P. into-the-unknown and king-of-anything A = W, B = P and C.

As written:

- King of Anything: "spot 1, A"; "spot 6, A"
- Into the Unknown: "1, A's first line is late but catches up, B is on time but rushes and ends very
  early"; "2, A runs into the chant, B ends the last unknown properly but the chant is a slow crawl";
  "5, both rush the last repeat, B slightly better"
- Baby One More Time: "1, C was sightly better, but onset about the same"; "2, about the same"; "5,
  A's the only one that doesn't have residual lines from prior"

From the `.ass` files:

- Baby One More Time spot 1: P and C are identical there, so C over B is not a difference in timing.
- Baby One More Time spot 5: in P and C the "Oh baby, baby" before the line runs 131.99 to 140.65, and
  a short "Oh baby, baby" is shown 141.45 to 143.09, overlapping the line. In W neither happens.
- King of Anything spots 1 and 6: Ken prefers W, though the stem column of the fault table above is
  nearer P and C on lines 3 and 46.
- Not heard: Will I; ZAYN spots 2, 3, 5, 6; the other spots of these three songs.
