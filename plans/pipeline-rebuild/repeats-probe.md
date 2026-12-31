# Repeats probe (2026-12-30)

Record for the "repeats probe" points in `../pipeline-rebuild.md`. Read-only, CPU only, nothing changed in the
library. Not heard by Ken.

## Method

For each app-timed song (no `.restored` pin), every line of 3 or more words and 1.2 s or more is cut from the
vocal stem (4 kHz, 120 Hz high pass, up to 8 s) and matched against the whole stem by normalised
cross-correlation. A peak of 0.6 or more, over 1 s away, counts as the same recording. When a line with the
same words starts within 4 s of the peak, the pair's difference is that line's start minus where the match
puts it.

Library code: `dev` at `dea8c7e3`. Scripts in `probes/`:

- `copies.py all`, then `copies_report.py copies_all.json`: the counts and the per-song table.
- `copies.py hand`, then `copies_truth.py`: the check against the hand timing.
- `same_words_overlap.py`: identical neighbouring lines on screen together.

## Limits

- 124 of 257 songs: the run stopped at its 150 s cap. The order was shuffled, so it is close to a fair sample,
  leaning slightly to songs that are quick to match. A rerun may stop at a different count.
- Pinned songs are left out, so all the Chinese songs are.
- A difference shows that one copy is wrong, not which. Copies wrong by the same amount do not show.
- Where the same line loops, a copy off by a whole loop can match its neighbour and look right.
- A re-sung chorus is not found, only a pasted one.

## Counts by match strength

"same text within 4s" is the share of peaks where a line with the same words is near. "blank copies" are
matches where no line is on screen.

```
0.4 n=567 same text within 4s=0.65
0.5 n=347 same text within 4s=0.74
0.6 n=279 same text within 4s=0.81
0.7 n=242 same text within 4s=0.88
0.8 n=186 same text within 4s=0.87
0.9 n=152 same text within 4s=0.98
T=0.5: 539 pairs in 54 songs; blank copies 8 in 2
   >0.2s: line start 210 pairs/42 songs; any word 370/47
   >0.3s: line start 153 pairs/37 songs; any word 280/43
   >0.5s: line start 97 pairs/31 songs; any word 169/39
   >1s: line start 31 pairs/15 songs; any word 55/19
T=0.6: 404 pairs in 43 songs; blank copies 7 in 1
   >0.2s: line start 160 pairs/36 songs; any word 273/39
   >0.3s: line start 117 pairs/30 songs; any word 208/36
   >0.5s: line start 70 pairs/24 songs; any word 123/33
   >1s: line start 22 pairs/11 songs; any word 43/16
T=0.7: 284 pairs in 31 songs; blank copies 3 in 1
   >0.2s: line start 97 pairs/20 songs; any word 184/28
   >0.3s: line start 68 pairs/15 songs; any word 138/25
   >0.5s: line start 44 pairs/12 songs; any word 81/23
   >1s: line start 18 pairs/7 songs; any word 33/8
T=0.8: 174 pairs in 25 songs; blank copies 2 in 1
   >0.2s: line start 53 pairs/15 songs; any word 105/23
   >0.3s: line start 38 pairs/12 songs; any word 80/20
   >0.5s: line start 26 pairs/9 songs; any word 52/14
   >1s: line start 11 pairs/5 songs; any word 22/5
```

## Against the hand timing

App version against the hand master. A line is wrong when its first word is over 0.25 s from the nearest line
with the same words in the master. "Flagged" is a pair over 0.3 s apart.

| Song | Lines | In a copy | Pairs flagged | of those, a side wrong | Pairs not flagged | of those, a side wrong | Wrong lines | in a copy | caught |
|---|---|---|---|---|---|---|---|---|---|
| Bloodstream | 52 | 5 | 2 | 2 | 1 | 0 | 14 | 2 | 2 |
| SexyBack | 79 | 54 | 13 | 12 | 38 | 22 | 33 | 28 | 10 |

## Identical neighbours on screen together

414 in 110 of 257 app-timed songs: all of them, not the half above. The library's 10 leftover `.onsetfix.ass`
files are not counted.

## Songs with a copy, match 0.6 or more

Difference in the start of the line's first word. 404 pairs, 117 over 0.3 s, 43 songs, 30 with a pair over
0.3 s. Times are where the two copies should start.

| Song | Pairs | over 0.3 s | over 0.5 s | over 1 s | Widest pair |
|---|---|---|---|---|---|
| Justin Timberlake - Rock Your Body---TSVHoHyErBQ | 49 | 20 | 15 | 6 | 1.74 s, 0:09 and 4:21 |
| Britney Spears - I'm A Slave 4 U---Mzybwwf2HoQ | 34 | 19 | 14 | 7 | 3.08 s, 0:37 and 2:56 |
| Christina Aguilera - Genie In A Bottle---kIDWgqDBNXA | 20 | 9 | 2 | 0 | 0.71 s, 0:47 and 2:47 |
| Ne-Yo - One In A Million---6tpl9LtkRRw | 13 | 9 | 5 | 0 | 0.82 s, 2:45 and 3:33 |
| Backstreet Boys - Get Down (You're The One For Me)---0LSYuZRSGcY | 47 | 8 | 4 | 0 | 0.87 s, 3:39 and 3:43 |
| Britney Spears - Toxic---LOZuxwVk7TU | 23 | 5 | 3 | 0 | 0.86 s, 3:05 and 3:12 |
| Usher - Burn (Official Video)---t5XNWFw5HVw | 13 | 5 | 4 | 1 | 1.07 s, 3:00 and 3:16 |
| Usher - Confessions, Pt. II---5Sy19X0xxrM | 17 | 5 | 2 | 0 | 0.57 s, 1:58 and 4:38 |
| Bruno Mars - The Lazy Song---fLexgOxsZu0 | 15 | 4 | 3 | 1 | 1.45 s, 3:02 and 3:08 |
| Ed Sheeran - Castle On The Hill---K0ibBPhiaG0 | 7 | 4 | 2 | 1 | 1.43 s, 2:58 and 4:17 |
| Bruno Mars - Just The Way You Are---LjhCEhWiKXk | 6 | 3 | 1 | 1 | 2.44 s, 1:24 and 2:35 |
| NSYNC - Gone---IbRwSI8yi1o | 6 | 3 | 1 | 0 | 0.71 s, 1:34 and 3:00 |
| NSYNC - I Want You Back---n-2C2wOFavc | 8 | 3 | 2 | 0 | 0.65 s, 3:02 and 3:14 |
| Backstreet Boys - As Long As You Love Me---0Gl2QnHNpkA | 4 | 2 | 2 | 1 | 1.16 s, 0:14 and 3:02 |
| NSYNC - Thinking Of You (I Drive Myself Crazy)---PodgxWsZw9s | 2 | 2 | 0 | 0 | 0.46 s, 1:10 and 2:11 |
| Reneé Dominique - Could I Love You Any More (feat. Jason Mraz)---6oQ5AXLCk-U | 3 | 2 | 1 | 1 | 2.33 s, 1:43 and 2:42 |
| Backstreet Boys - All I Have To Give---pj6FCKm8dhM | 5 | 1 | 1 | 0 | 0.67 s, 0:49 and 2:31 |
| Backstreet Boys - I Want It That Way---4fndeDfaWCg | 2 | 1 | 0 | 0 | 0.36 s, 0:55 and 1:34 |
| Backstreet Boys - Inconsolable---qGDF_QcsKVI | 4 | 1 | 1 | 1 | 1.14 s, 2:47 and 3:08 |
| Backstreet Boys - More Than That---1OwfYjemrYw | 4 | 1 | 0 | 0 | 0.44 s, 1:25 and 2:22 |
| Bruno Mars - When I Was Your Man---ekzHIouo8Q4 | 7 | 1 | 0 | 0 | 0.35 s, 1:08 and 2:17 |
| Camp Rock 3 (2026) - Play My Music---jQ-Pqxl1BlI | 1 | 1 | 1 | 0 | 0.80 s, 0:43 and 1:40 |
| Colbie Caillat - Fallin' For You---GPCRbuL4Oh8 | 8 | 1 | 0 | 0 | 0.31 s, 1:18 and 2:15 |
| John Legend - All of Me---450p7goxZqg | 8 | 1 | 1 | 1 | 1.13 s, 1:05 and 2:37 |
| John Legend - Love Me Now---NmCFY1oYDeM | 5 | 1 | 1 | 0 | 1.00 s, 1:30 and 2:32 |
| Ne-Yo - Closer---z_aC5xPQ2f4 | 9 | 1 | 1 | 1 | 1.14 s, 2:01 and 3:32 |
| Ne-Yo - Miss Independent---k6M5C-oKw9k | 1 | 1 | 0 | 0 | 0.32 s, 0:41 and 1:59 |
| S Club 7 - Natural---A4Kba6v5fdg | 1 | 1 | 1 | 0 | 0.67 s, 1:02 and 1:46 |
| S Club 7 - Never Had A Dream Come True---WB9_sf6oV1o | 2 | 1 | 1 | 0 | 0.68 s, 1:02 and 2:14 |
| Usher - U Remind Me (Official Video)---Bxau9B3jOHM | 1 | 1 | 1 | 0 | 0.65 s, 1:49 and 3:13 |
| Backstreet Boys - Drowning---GZXHBgjQjNM | 1 | 0 | 0 | 0 | 0.29 s, 1:23 and 2:35 |
| Backstreet Boys - Larger Than Life---MEb2CecR11I | 1 | 0 | 0 | 0 | 0.20 s, 3:59 and 4:35 |
| Bruno Mars - I Just Might---luotSpkyCVU | 1 | 0 | 0 | 0 | 0.21 s, 0:05 and 1:10 |
| Bruno Mars - Locked Out Of Heaven---e-fA-gBCkj0 | 6 | 0 | 0 | 0 | 0.27 s, 1:31 and 3:42 |
| Camp Rock 2 The Final Jam (2010) - It's On (Sing-Along)---fO4BmrVjqjM | 1 | 0 | 0 | 0 | 0.15 s, 1:06 and 2:44 |
| Ed Sheeran - Shape of You---JGwWNGJdvx8 | 42 | 0 | 0 | 0 | 0.25 s, 2:56 and 3:06 |
| Eminem - Without Me---YVkUvmDQ3HY | 20 | 0 | 0 | 0 | 0.25 s, 2:39 and 3:48 |
| KPop Demon Hunters (2025) - Soda Pop---983bBbJx0Mk | 1 | 0 | 0 | 0 | 0.02 s, 1:14 and 1:22 |
| NSYNC - It's Gonna Be Me---GQMlWwIXg3M | 1 | 0 | 0 | 0 | 0.04 s, 0:47 and 3:01 |
| SZA & Justin Timberlake - The Other Side (Trolls World Tour, 2020)---C5RrNaCfUXE | 1 | 0 | 0 | 0 | 0.00 s, 1:03 and 2:06 |
| Silk Sonic (Bruno Mars & Anderson .Paak) - After Last Night (feat. Thundercat & Bootsy Collins)----cy_tDQPXHk | 1 | 0 | 0 | 0 | 0.00 s, 1:42 and 2:54 |
| Silk Sonic (Bruno Mars & Anderson .Paak) - Smokin Out The Window---GG7fLOmlhYg | 2 | 0 | 0 | 0 | 0.03 s, 0:05 and 1:50 |
| The Lonely Island - Jose & Mark---68LBPvFhMx0 | 1 | 0 | 0 | 0 | 0.06 s, 0:14 and 1:01 |
