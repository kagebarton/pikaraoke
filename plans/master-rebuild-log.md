# Master rebuild log

## Phase 1, grouping (2026-12-23, Opus 5.6)

Range e7bc348a..282aa740: 1009 commits, 0 merges. 811 carry code, 198 touch only plans, CLAUDE.md or .claude.

| Rehearsal | Groups | Landed late | Never landed | Difference from dev | Unit suite |
|---|---|---|---|---|---|
| 1 | 83 | 32 | 0 | none | sampled: upstream, old master, 2 squashes pass; singer-defaults fails |
| 2 | 79 | 32 | 0 | none | joint-three-source, chinese-karaoke, auto-crop-bars and most from similar-song on fail |
| 3 | 79 | 30 | 0 | none | 78 pass; joint-three-source 9 failed |
| 4 | 79 | 30 | 0 | none | 79 pass (trees unchanged since rehearsal 3 reused its result) |

"Landed late" is a commit that conflicted in its listed group and applied in a later one. The
difference check leaves out plans, CLAUDE.md, .claude and the translation catalogs. The unit suite ran on
those same trees, so no squash has been tested with its catalogs yet. Browser tests ran on dev's
files only: 32 passed. Upstream e7bc348a: 661 passed. Old master d164751a: 1204 passed.

Commits moved by hand after a test failure:

| Commit | From | To | Needs |
|---|---|---|---|
| a3324e32 | add-songs-cli | bilibili-download | video_id_suffix |
| 4977afc0 | playlist-add | bilibili-download | video_id_from_url |
| 4d3e77fd | bulk-regen | genius-search | is_whole_number |
| 28be9503 | joint-three-source | cue-align | match_words_to_tokens |
| 988725ce | cue-align | joint-three-source | its tests call the signature the group changes |

Replaced work: timing_fetch.py is added and removed inside squash 15, so it never appears.
srt_prior.py is added in squash 6 and removed in squash 12, so it still appears.
loudnorm_analyze.py (removed November) and backfill_artifacts.py (removed December) also appear.

**Guessed:** which feature each December one-off fix belongs to, judged from its subject and files;
all 79 subjects; the assumptions listed in the spec.

Next: GATE A.
