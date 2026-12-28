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
