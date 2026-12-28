# Chinese line windows: results log

Append-only. Raw tables and provenance, no verdicts.

## 2026-12-27: evidence taken before the spec (Opus 5.6)

Scripts and data: `~/pikaraoke-handmade/zh-windows/probe/` and `records-five-songs.json` (LRCLIB
answers for the five broken songs). Read-only on the library; no GPU, no model run.

### Long sweeps today

From `ctc.long_sweeps` in the 28 Chinese bundles, as (line, unit, seconds): DYptgVvkVLQ (3, 4, 35.0)
(29, 6, 36.3); m78lJuzftcc (1, 0, 18.1) (1, 1, 30.7); RPWDeLqsN0g (18, 8, 19.0) (19, 4, 8.2)
(20, 3, 32.0) (21, 0, 12.2) (21, 2, 9.8); TCtLOvA6oww (26, 7, 21.7); jeRu6h4XbUU (15, 12, 14.2);
PrGsAMbgUh4 (41, 6, 5.2), the false alarm. The other 22: none.

### Records against the answer key (`fit.py`)

Offset = key line start minus record stamp, over lines whose first characters match. "Within" is
within 0.75 s of the most common offset.

| song | record | text recall / precision | offset | within |
|---|---|---|---|---|
| DYptgVvkVLQ | 23660653 | 0.96 / 0.89 | +14.74, then about +35.9 from 4:07 | 27/39 on the first |
| m78lJuzftcc | 16576521 | 1.00 / 1.00 | +26.3 | 39/39 |
| RPWDeLqsN0g | 30592801 | 0.99 / 1.00 | +0.96 | 47/47 |
| TCtLOvA6oww | 28877945 | 1.00 / 1.00 | +1.41 | 8/26 |
| jeRu6h4XbUU | 32365516 | 0.99 / 0.99 | -0.07 | 29/29 |

DYptgVvkVLQ, second shift: 11 lines from 4:07 on, offsets 35.69 to 36.15. One line (3:16) sits at
12.95.

### Records against the key, all 28 (`all.py`, `disk.py`)

24 of 28 have a record that agrees on a steady shift. None: TCtLOvA6oww, UmTB6E5mU5w (text 0.48).
zeTCbv2TbRc: one synced record found, no fit. BV1Jj411c7zG: not fetched (LRCLIB throttled that run).
For the 23 songs outside the answer key, the "key" is the app's own timing.

### Records against the app's own first pass (`first.py`)

The shift as the app would have to find it, from `ctc.units`. Records on hand only: the five songs'
search results, else the `.lrc` on disk, so PrGsAMbgUh4's 0.16 is a poor record on disk, not the best
one LRCLIB has (0.95 / 0.98 in `all.py`). Runs are (from s, to s, lines, shift).

```
PrGsAMbgUh4 yue lines 45 matched 6 on a shift 67% text 0.16/0.17 rec disk runs(from,to,n,shift) [(116, 287, 4, 33.16)]
qu_FSptjRic yue lines 35 matched 27 on a shift 74% text 0.99/0.96 rec disk runs(from,to,n,shift) [(38, 251, 20, 0.1)]
cPKfUWDmNbo yue lines 25 matched 23 on a shift 100% text 0.99/1.00 rec disk runs(from,to,n,shift) [(23, 193, 23, 9.94)]
EhhfPMORrVo yue lines 34 NO RECORD ON HAND
Bbp9ZaJD_eA zh lines 32 matched 32 on a shift 100% text 0.99/0.96 rec disk runs(from,to,n,shift) [(30, 266, 32, 2.67)]
ocDo3ySyHSI zh lines 28 matched 27 on a shift 85% text 0.99/1.00 rec disk runs(from,to,n,shift) [(34, 197, 23, 1.57)]
DYptgVvkVLQ zh lines 42 matched 42 on a shift 67% text 0.96/0.97 rec 7976416 runs(from,to,n,shift) [(71, 203, 20, 14.78), (267, 299, 8, 35.96)]
sHD_z90ZKV0 zh lines 37 matched 36 on a shift 100% text 0.97/0.94 rec disk runs(from,to,n,shift) [(27, 185, 36, -4.21)]
OR-0wptI_u0 zh lines 60 matched 50 on a shift 100% text 0.99/0.95 rec disk runs(from,to,n,shift) [(31, 179, 50, 1.07)]
RPWDeLqsN0g zh lines 26 matched 22 on a shift 77% text 0.88/0.34 rec 13989371 runs(from,to,n,shift) [(28, 101, 17, 8.1)]
m4nu_F_9dWU zh lines 25 matched 25 on a shift 100% text 1.00/1.00 rec disk runs(from,to,n,shift) [(25, 187, 25, 0.15)]
TCtLOvA6oww zh lines 26 matched 26 on a shift 31% text 1.00/1.00 rec 28877945 runs(from,to,n,shift) [(42, 93, 4, 1.2), (123, 157, 4, 4.29)]
UmTB6E5mU5w yue lines 56 matched 22 on a shift 68% text 0.49/0.49 rec disk runs(from,to,n,shift) [(48, 97, 8, 6.07), (111, 148, 7, -137.56)]
mIF-nn_y2_8 yue lines 36 NO RECORD ON HAND
qf09H2xFq2s zh lines 42 matched 38 on a shift 100% text 1.00/1.00 rec disk runs(from,to,n,shift) [(30, 296, 38, 4.25)]
U_EgeFUTbW4 yue lines 22 matched 15 on a shift 100% text 0.92/0.95 rec disk runs(from,to,n,shift) [(21, 237, 15, 5.05)]
CvKvXNiXQZc yue lines 41 matched 40 on a shift 92% text 0.98/0.99 rec disk runs(from,to,n,shift) [(23, 191, 37, 2.72)]
tDw_ULjZWA8 yue lines 35 matched 26 on a shift 100% text 1.00/1.00 rec disk runs(from,to,n,shift) [(19, 230, 26, 0.25)]
m78lJuzftcc zh lines 39 matched 39 on a shift 92% text 1.00/1.00 rec 16576521 runs(from,to,n,shift) [(89, 310, 36, 26.37)]
zeTCbv2TbRc yue lines 19 NO RECORD ON HAND
IgvDMB5fR-8 zh lines 18 matched 18 on a shift 100% text 1.00/1.00 rec disk runs(from,to,n,shift) [(12, 190, 18, -0.31)]
BV1Jj411c7zG yue lines 24 NO RECORD ON HAND
JM9rx_hN1Ko zh lines 22 matched 22 on a shift 100% text 1.00/1.00 rec disk runs(from,to,n,shift) [(17, 176, 22, 1.25)]
7qeShSmmsNg yue lines 41 matched 41 on a shift 100% text 1.00/1.00 rec disk runs(from,to,n,shift) [(22, 232, 41, 0.06)]
RIq7Tz9nYD8 zh lines 41 matched 41 on a shift 95% text 1.00/1.00 rec disk runs(from,to,n,shift) [(23, 233, 39, 0.12)]
8NJVNkzhJM4 yue lines 22 matched 22 on a shift 100% text 1.00/1.00 rec disk runs(from,to,n,shift) [(17, 177, 22, 0.93)]
KgQx3Ob8l8A yue lines 44 matched 41 on a shift 100% text 0.97/0.99 rec disk runs(from,to,n,shift) [(30, 265, 41, 0.91)]
jeRu6h4XbUU zh lines 29 matched 29 on a shift 93% text 0.99/0.99 rec 32365516 runs(from,to,n,shift) [(23, 250, 27, 0.09)]
```

RPWDeLqsN0g: this script's pick is by share on runs, not the spec's pick order, hence precision 0.34.

### Silence in the stems (`rms.py`)

Stretches of 3 s or more over 30 dB under the stem's 90th percentile, beside the failures:
DYptgVvkVLQ 0-44.0 and 210.9-246.4; m78lJuzftcc 16.6-22.6, 26.3-33.2, 37.8-60.4 (dialogue between
them); RPWDeLqsN0g 150.4-174.2, with none inside the stretched lines at 104-136 and 180-206;
TCtLOvA6oww 257.1-260.9; jeRu6h4XbUU 143.4-147.3 and 153.0-157.9 (ad-lib before them).

### Lyric origins (`orig.py`)

Genius 23, custom 4 (EhhfPMORrVo, mIF-nn_y2_8, zeTCbv2TbRc, BV1Jj411c7zG), LRCLIB auto sheet 1
(IgvDMB5fR-8). Uploader captions: 0.

### Answer key

Ken, 2026-12-27, by ear: "times in key are all timed correctly".

**Guessed:** the method's numbers (0.75 s, 3 lines, 60%, 80%, 8 lines, 1.5 s, 30 dB, 0.85) come from
the tables above or from `cue_align`'s constants; none was tuned on a listen.
