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

GATE A: Ken approved plans/master-rebuild/groups.md (2026-12-23), at 09941b25.

## Phase 2, build (2026-12-23, Sonnet 5.6)

Freeze check: dev and origin/dev at 282aa740; origin/master at d164751a.

Rehearsal rerun with strip.json rebuilt: same landings, groups and trees as at GATE A.

`build.py` made `master_new` at 7d4861e5: 80 commits on e7bc348a (79 squashes and the notes
commit), author and committer kagebarton, `git diff 282aa740 master_new` empty, no empty commit.
Squashes before the notes commit keep upstream's CLAUDE.md unchanged.

Unit suite on each commit of master_new, catalogs in place (`BUILT=built.json ./testall.sh`,
browser tests left out): 80 of 80 pass. Upstream-side first squash 661 passed, tip 6661 passed.

Departures and observations for GATE B:

- Catalogs: each squash takes the newest catalog commit landed so far, not the last one inside
  it. They differ only at failed-download-rows, whose own catalog commit c67aa9c1 is older than
  df405d5b (in edit-words-backing); taking it would have left the tip different from dev.
- Messages: `messages.txt`, written from each commit's subject and the start of its body (500
  characters, 260 in squashes over 12 commits; test, chore, style, docs and refactor commits by
  subject only). Later fixes are named by hand, since many squashes were never one contiguous run.
- One approved subject is 73 characters (mpv-playback).
- Author dates go backwards in 5 places, as the date rule allows.

Next: full suite, browser tests included, on master_new's tip; then GATE B.

Full suite, browser tests included, on an export of master_new's tip (7d4861e5,
`pytest -q -p no:cacheprovider -rs`): 6693 passed, none skipped or failed, 136.61s.

Next: GATE B.

## GATE B (2026-12-23)

Ken approved with message fixes. Changed in messages.txt and subjects.tsv:

- LRCLIB lyrics (was f8c311fd): offered in the dialog when Genius has no sure match; pick page and
  Repair any time.
- Moved-in fixes now named: d6a33af6, 6315e766 (lrclib-fit-pick), cd91d431 (song-info-fold),
  3a236fe7 (transcribe-closed), 743abed8 (random-well-known), 5cfd0606 (failed-download-rows),
  a3324e32 (bilibili-download), db3ad1d0 (worker-lifecycle). ee94a397 added to chinese-karaoke
  (was 703be626).
- Bilibili (was 246150d8): one "Also here".
- mpv-playback subject: "feat(playback): play songs in a native MPV window, not the browser".
  The old one was 78 characters; the Phase 2 entry's 73 is wrong.

table.py rerun: one line of groups.md changes, the same subject.

build.py rerun: new `master_new` at ee7f44ca, 80 commits on e7bc348a. Compared with 7d4861e5 one by
one: all 80 trees, authors, author dates and committers match; 10 messages differ (commits 4, 44,
62, 65, 68, 70, 71, 73, 75, 77). Longest subject 72. `git diff 282aa740 master_new` is empty. The
unit and full suite results above are for these same trees; not rerun.

Next: Phase 3, not started.

## CI on the push, predicted (2026-12-23)

CI has not run on this code; `gh run list` on kagebarton/pikaraoke lists no runs. Actions is
enabled, master is unprotected. master_new's files are dev's, so none of this comes from the rebuild.

| Job | Expected | Evidence |
|---|---|---|
| Code Quality | fails | `pre-commit run --all-files` (4.5.1 here, CI 3.7.1) on an export of ee7f44ca: trailing-whitespace on translations/fi_FI/.../messages.po, mixed-line-ending on tests/unit/data/bar_detect/all_dark.txt; the other hooks pass |
| Smoke Test (3 OSes) | fails | waits for "Connect the player host to:", which nothing in pikaraoke/ prints; also asks for /splash |
| Docker smoketest (2) | fails | waits for the same line |
| Unit Tests | fails if the runner has no libmpv | export with libmpv hidden: conftest import raises OSError, exit 4. The job installs no libmpv; the runner image was not checked |
| Update API Documentation | fails | checks out `gh-pages`; `git ls-remote origin gh-pages` returns nothing |
| Commitlint | passes | all 80 subjects match the conventional pattern by regex; commitlint itself not run |
| release-please | does not run | manual trigger only |

Not run here: docstring coverage (fail_under is 0), install scripts, Docker builds.

## README on top (2026-12-23, Opus 5.6)

Ken's ruling: a new README goes in as an 81st commit, not folded into the notes commit. `master_new`
moved from ee7f44ca to dd711757; the 80 commits below keep their hashes. It differs from 282aa740
only in docs/README.md, docs/banner.png (removed) and docs/images/ (5 files, new). Docs only; the
test suite was not rerun. `dev` does not have the new README, nor will `archive/dev2026`.

Next: Phase 3, not started.

## README on dev too (2026-12-23, Opus 5.6)

Ken's ruling: `dev` gets the README as well. Cherry-picked dd711757 onto local `dev` as 469722aa;
`git diff 469722aa master_new` is empty. This replaces the entry above where it says `dev` and
`archive/dev2026` go without it. origin/dev is still 282aa740; not pushed.

Next: Phase 3, not started.

## Phase 3, master switched (2026-12-23, Sonnet 5.6)

Ken's ruling: `dev` is not retired yet; steps 1 and 2 only, the rest at the new year (spec, Phase 4).

Before: origin/master d164751a, master_new dd711757 (81 commits on e7bc348a), no diff from 469722aa.
Tag `archive/master-2026-06` pushed; origin lists it at d164751a. All `Plan:` tags named on
master_new are on origin. `git push --force-with-lease=master:d164751a origin master_new:master`:
d164751a...dd711757. Local master moved to dd711757. origin/dev still 282aa740; local dev 469722aa
(the README) is not pushed.

Next: Phase 4, at the new year.

The push started no workflow run: `gh api .../actions/runs` total_count 0, checked after the push.
The CI table above is untested. Cause not confirmed (the repo is a fork).

## Phase 4 step 1, built (2027-01-01, Sonnet 5.6)

`dev` e96644b6, origin/master dd711757. 19 commits in 469722aa..dev. Each squash takes the files of
its last dev commit, with plans, CLAUDE.md and .claude held at dd711757 until the notes commit.
Full suite, browser tests included, on an export of each commit (`pytest -q -p no:cacheprovider
-rs`):

| Commit | From dev | Suite |
|---|---|---|
| 5e8f52f8 song-info timeline | e91a2f13 a2085121 9336f8a3 9ba403cd | 6719 passed |
| c8a0f5ed held-note onsets | 182dbdee b42fdcb4 600c41d5 911f3c7f 86d58dda 3b799963 | 6776 passed |
| d73f95ba renamed song's caption | fa3c7ef9 | 6777 passed |
| b70ffdc8 pitch shift R3 | 92a01928 | 6777 passed |
| 0b25e770 renamed song's rows | dea8c7e3 | 6783 passed |
| c0fb91e4 notes | aee4b643 db51df01 3e06cbbe c8eb8a32 b38adada e96644b6 | 6783 passed |

Local `master` moved to c0fb91e4; `git diff dev master` empty. Nothing pushed.

**Guessed:** the caption fix is named as a fix to regen jobs, the rows fix as a fix to the
processing job queue; all six subjects and bodies.

Next: Ken's yes on the log, then push master (fast-forward), steps 2-6, and moving
chinese_second_pass, pipeline_rebuild and app_redesign onto Dev2027.

## Phase 4 done (2027-01-01, Sonnet 5.6)

Ken approved the log and the listed steps ("yes").

| Step | Result |
|---|---|
| Push master | dd711757..c0fb91e4, fast-forward |
| `archive/dev2026` | e96644b6, confirmed by ls-remote |
| `Dev2027` | from c0fb91e4; first commit 330886ae (rules) |
| chinese_second_pass | 6dda3aa8 -> 879bb693, first push |
| pipeline_rebuild | 2dddaf7f -> 0ffd22fe, force-with-lease |
| app_redesign | 4103f292 -> b545a440, force-with-lease |
| `dev` | deleted locally and on origin |

Each moved branch's diff against its base equals its diff against Dev2027. `subjects.tsv` gains
rows for the three features new since GATE A, as the name list the `Feature:` rule points at.
Next: tag this branch `archive/master_rebuild`, delete it and local `master_new`.
