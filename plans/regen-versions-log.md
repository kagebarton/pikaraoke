# Regen versions: Results log

Append-only. Raw tables and provenance, no verdicts. A cold resume reads the last entry.

## 1. 2026-12-18: stack probe over the library (Opus 5.5)

Read-only, scratch Python over `~/pikaraoke-songs/`. Stacked = adjacent lines sharing a
start (pass 1: exact equality on `joint_stats.pass1_line_timings`; output: within 0.05 s
on `output_line_timings`). Worktree `.claude/worktrees/regen_versions` at 7f1042ea.

**The three songs** (path, schema, captured_at, method, lyrics origin, pass-1 stacked,
output stacked, `interpolated_line_ids`):

| song | where | v | captured_at | method | origin | p1 stack | out stack | interp |
|---|---|---|---|---|---|---|---|---|
| Kickapoo `hvvjiE4AdUI` | `regen_backups/20261119T204255Z` | 11 | 11-12 15:25 | joint | genius | none | none | none |
| | `regen_backups/20261126T144615Z` | 12 | 11-20 06:36 | joint | genius | 41-43 | 41-43 | 41-43 |
| | live | 12 | 11-26 16:34 | cue_align | lrclib_auto_srt | no p1 | none | no field |
| Savages `1YiAzyCzZzw` | `20261119T204255Z` | 11 | 11-12 15:11 | joint | genius | 36,37 | 36,37 | 2,32,34,36,37,40,43,54,56,60,66,68,70,72 |
| | `20261126T192829Z` | 12 | 11-20 05:01 | joint | genius | 36,37,56-60,62,63 | same | v11's + 57-59,62,63 |
| | live | 12 | 11-26 19:45 | cue_align | movie_srt | no p1 | none | no field |
| Rent `pXNd2V88d60` | `20261119T204255Z` | 11 | 11-12 15:21 | joint | genius | 14-22,27,28,30,31,68-70 | p1's + 64,65 | 9,12,14-22,27,28,30,31,66,68-70 |
| | `20261208T175738Z` | 12 | 11-20 05:54 | joint | genius | same as v11 | same | same |
| | live | 12 | 11-20 05:54 | joint | genius | same as v11 | same | same |

The 11-16 Linux v12 Rent bundle (56-62 stacked, the one in the 11-23 listen) is in no
backup; `regen_backups/20261116T160237Z/` is gone.

**Live bundles by method:** cue_align 228, ctc 25, joint 10 (263). `cue_align` and `ctc`
bundles carry neither `pass1_line_timings` nor `interpolated_line_ids`.

**Live bundles with output-stacked lines:** 15 (cue_align 11, joint 4). Top: Defying
Gravity (Rachel Tucker & Aaron Tveit) 36 joint; Rent Over The Moon 18 joint; Can't Stop
the Feeling 4 cue_align; Camp Rock 3 Play My Music 4 cue_align; Rent Take Me Or Leave Me
3 joint; Soda Pop 3 joint; nine more cue_align with 2. Three read: Jack Sparrow L20 "Rollin'
up!" 43.13 / L21 "Blow through the doors..." 43.10; This I Promise You L25 "Close your
eyes" 141.755 / L26 "Each loving day" 141.785; Can't Stop the Feeling L0 "Ah" 0.86 / L1
"yeah," 0.85 and L71 "Oh" 173.981 / L72 "Yeah" 173.971.

**Across History** (live + every `regen_backups/*/alignment_debug/` bundle, distinct by
captured_at, method, stacked set and line count; consecutive pairs by captured_at): 273
songs, 628 pairs, 17 where the newer version stacks output lines the older did not at the
same line count:

| song | older | newer | new stacked lines |
|---|---|---|---|
| Jay Chou - 龍捲風 | 10-20 cue_align | 10-29 cue_align | 46,47 |
| Jay Chou - 晴天 | 10-20 joint | 10-29 joint | 22-24 |
| Wicked (2024) - Dancing Through Life | 11-12 joint | 11-20 joint | 1,2,18 |
| Wicked (2003) - Defying Gravity | 07-06 joint | 07-16 joint | 45,46 |
| ZAYN & Zhavia Ward - A Whole New World | 10-29 cue_align | 11-05 cue_align | 45,46 |
| NSYNC - Paradise | 07-06 joint | 07-16 joint | 63,64 |
| The Next Ten Minutes | 07-06 joint | 07-16 joint | 63 |
| Frozen 2 - Some Things Never Change | 11-12 joint | 11-20 joint | 45,46 |
| Pocahontas - Savages | 11-12 joint | 11-20 joint | 56-60,62,63 |
| Can't Stop the Feeling | 11-20 cue_align | 12-17 cue_align | 91,92 |
| Tenacious D - Kickapoo | 11-12 joint | 11-20 joint | 41-43 |
| Backstreet Boys - Get Down | 11-06 cue_align | 11-19 cue_align | 71,72 |
| Wicked (2003) - What Is This Feeling | 11-12 joint | 11-20 joint | 16,17 |
| S Club 7 - Natural | 11-12 joint | 11-20 joint | 39,40,46,47 |
| KPop Demon Hunters - Soda Pop | 10-29 joint | 11-20 joint | 44 |
| A-Lin - 幸福在歌唱 | 11-08 joint | 11-19 joint | 27,28 |
| Bruno Mars - Locked Out Of Heaven | 11-10 joint | 11-19 joint | 55 |

**Other facts read:** lyric choice lives only in files (`lyrics/`, bundle `lyrics`, the
LRCLIB skip marker `.lrc`); the DB `songs` table holds `language` and nothing else about
lyrics. `SCHEMA_VERSION` = 12 (`alignment_capture.py`). Backups: 145 folders, 115 MB.
Kickapoo's 11-12 backup holds `.json`, `.ass`, `.lrc`, `.srt`, `.srt.generated`; live has
those plus `lyrics/...lrclib-auto.srt`.
