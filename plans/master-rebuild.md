# Master rebuild

Size: Large. Model: Opus 5.6 for the grouping and gate reads; Claude Sonnet 5.6 builds and pushes.
Branch `master_rebuild`, worktree `~/projects/pikaraoke-rebuild`. Tools and table in `plans/master-rebuild/`.

## Goal

Rebuild `master` on upstream's last commit (e7bc348a) as one squashed commit per feature, ending
with exactly the files of `dev` at 282aa740. Upstream's commits and authors are untouched.

## Ken's rulings (2026-12-23)

1. **Start:** upstream's last commit, so the 60 June commits are regrouped too.
2. **Grouping:** by topic across the whole history. A later fix goes back into the feature it fixes.
3. **Stuck fixes:** a fix that depends on a later feature joins the newest feature it depends on.
   No code is written to make one fit: every line comes from a real commit.
4. **Size:** one squash per feature. A feature that was built and later redone keeps each stage.
5. **Superseded work:** disappears only where it was fully removed or replaced before October.
6. **Notes:** guides, script notes and docstrings go with their feature. `plans/`, `CLAUDE.md` and
   `.claude/` go in one final commit, in today's form.
7. **Check:** the full test suite passes at every squash.
8. **Next year:** today's `dev` is kept as Dev2026. Work moves to `Dev2027`, cut from the new master,
   and is squashed onto master at year end (not per landing).
9. **Feature line:** every commit on Dev2027 ends with `Feature: <name>`; a later fix names the
   feature it fixes.
10. **Gates:** Ken approves the grouping table, then the finished log before the push.
11. **`dev` stays until the new year** (2026-12-23), in case more features land. It is not tagged
    or deleted, and `Dev2027` and the rule changes wait with it.

## Assumptions (Ken can overrule)

- Dev2026 is the annotated tag `archive/dev2026`, not a branch, so nothing can be committed to it.
  Today's master is `archive/master-2026-06`. Hashes quoted in the open issues resolve through these.
- Translation catalogs follow their squash: each takes the catalogs of the last real commit in it
  that touched them, never a merged or regenerated file.
- Author is Ken; author date is that of the last commit from the squash's own run (moved-in fixes
  do not shift it). Co-author lines are kept, each once per squash.
- A message is: subject from `subjects.tsv`, two to five lines on what changed for the user and why,
  any fix moved in from elsewhere, and `Plan: archive/<name>` where a tag holds one.
- The probe scripts in `scripts/` stay, since the files must match `dev`.
- The detached Kilo worktree at d164751a is left alone.

## How it works

`sim.py` replays each commit onto the new history in memory (`git merge-tree`), in the order of
`groups.txt`. A commit that conflicts waits for the next squash and is tried again there. It writes
no branch and leaves the working tree alone. `testall.sh` runs the unit suite on each squash's
files. `table.py` writes `groups.md`, the table Ken reads. Change `groups.txt` or `subjects.tsv`,
then rerun all three. `strip.json` and `result.json` are caches and are not committed.

The notes and the catalogs are left out of the rehearsal and added in Phase 2.

## Phases

**Phase 1, grouping (Opus).** Table, subjects, and a clean rehearsal: every commit lands, no
difference from `dev`, unit suite green at every squash.
**GATE A (Ken):** approves `plans/master-rebuild/groups.md`.

**Phase 2, build (Sonnet).** On local branch `master_new`:

1. Freeze: check `dev` is still 282aa740. If it has moved, add the new commits to `groups.txt`,
   rerun Phase 1's checks, and tell Ken what was added.
2. `build.py` turns the rehearsed files into real commits, adding the catalogs per squash and the
   notes commit last. Messages are written from the real commits' messages, not from subjects alone.
3. Check: `git diff 282aa740 master_new` is empty; every squash passes the unit suite with its
   catalogs in place; the tip passes the whole suite, browser tests included.

**GATE B (Ken):** reads `git log e7bc348a..master_new`.

**Phase 3, switch (Sonnet, only after Ken's yes at GATE B).**

1. Done 2026-12-23: tag `archive/master-2026-06` (d164751a), push, confirm on origin.
2. Done 2026-12-23: force-push `master_new` (dd711757: the 80 commits approved at GATE B plus the
   new README) to `master`; move local `master`.

**Phase 4, at the new year (Sonnet).** `dev` is the working branch until then.

1. Add what landed on `dev` after 469722aa to `master`, one squash per feature, on top (no second
   force-push). A late fix to an older feature is its own commit naming that feature. Check
   `git diff dev master` is empty.
2. Tag `archive/dev2026` at `dev`'s final tip, push, and confirm with
   `git ls-remote origin 'refs/tags/archive/*^{}'`.
3. Create and push `Dev2027` from `master`.
4. Delete `dev` locally and on origin only once the tag is confirmed there.
5. First commit on Dev2027: `CLAUDE.md`, the `feature-process` skill and `plans/open-issues.md` say
   `Dev2027` for `dev`, and gain the `Feature:` rule and the year-end squash.
6. Retire `master_rebuild` as an archive tag; update the memory notes that name `dev`.

The push runs CI on master, its first look at this code. A CI failure is reported to Ken and fixed
on Dev2027; it does not undo the switch.

**Undo:** force-push `archive/master-2026-06` back to `master`; after Phase 4, also recreate `dev`
from `archive/dev2026`.
