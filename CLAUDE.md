# CLAUDE.md

PiKaraoke: karaoke server with YouTube search, queuing, pitch shifting, and automatic karaoke creation (stem separation + Whisper lyric alignment, CUDA GPU expected). Forked from vicwomg/pikaraoke (last sync 2026-03-22), never merging from it again: edit any file when that's the clean change.

**Architecture:** songs play in a native libmpv window on the host (`lib/mpv_controller.py`, overlays in `lib/overlay_manager.py`). The Flask + Socket.IO pages are only the phone remote and admin UI. Upstream's browser player, splash page, HLS streaming, and gevent server were removed; don't restore or design around them. "Splash" now means the MPV idle screen.

## Code Style

- Code clarity over docs; concise docstrings on public APIs that explain "why", not "how"
- Type hints in modern syntax (`str | None`, Python 3.10+); Black and pylint enforce the rest of PEP 8
- No emoji

## Refactoring

Refactor only code you're touching, when it's hard to follow, does too much (a class per responsibility, a function past ~50 lines), or a pattern reaches its third copy. Delete what the change supersedes, old methods and their tests included; never comment code out.

## Filenames

Video IDs: YouTube's, exactly 11 chars (`Title---dQw4w9WgXcQ.mp4` or `Title [dQw4w9WgXcQ].mp4`),
or Bilibili's, `BV` + 10 chars with `_pN` for part N > 1 (`Title---BV1Jj411c7zG.mp4`,
`Title---BV1Jj411c7zG_p2.mp4`).

## Testing

pytest with mocked external I/O/subprocess. Test business logic and integration, skip trivial getters/setters. Use real `EventSystem` and `PreferenceManager` instances.

While building, run only the tests for the files you change, with `-x`. Before each commit and at a gate run the full suite as `pytest -q` (no `-x`, so every failure shows) and show only its tail.

## Self-Review

Before calling a change done, review your own diff:

- **Correctness** — does it do what it intended?
- **Simplicity** — simplest thing that works; no dead code, duplicate logic, speculative abstraction, unrequested scope, or handling for impossible states; reuse helpers; single source of truth
- **Robustness** — catch specific exceptions (never bare `except:`), log rather than swallow; context managers for resources; no races/TOCTOU; safe edge/metachar inputs; no hardcoded paths; temp files via `get_temp_directory()` (`get_platform.py`), never `tempfile.gettempdir()`

## Work Sizes

Size every change before starting and say which size you picked; Ken can overrule. Anything touching the alignment pipeline or concurrency is Large unless Ken says otherwise.

- **Small** (1-2 commits, no design question: a UI tweak, an open-issues fix): **Sonnet**, on `Dev2027` or a short branch, Self-Review only. No plan, no gate, no archive tag.
- **Medium** (a few commits in one area: a new phone page, a search tweak): **Opus** questions Ken and writes a plan of a page or less; **Sonnet** builds; **Opus**, in a fresh session, runs one `/code-review medium`.
- **Large** (multi-phase; core pipeline or concurrency; research judged by ear or eye): **Opus** questions Ken, specs, reads gates, reviews; **Sonnet** builds, fixes findings, lands and retires; **Fable** gives a second read only when Ken asks.
- **Chores** (catalog regen, moving or rewording open-issues entries): **Haiku**. Tagging, landing and retiring push and delete on origin: Sonnet, never Haiku.

For Medium and Large, load the `feature-process` skill before the first question or plan line, and when resuming one.

**Tell Ken to switch.** You can't change your own model. When the next piece of work belongs to a different model than the one you are (after sizing, at a phase boundary, a gate, a review or a chore), stop before starting it and give, in one fenced block: `/clear`, `/model <name>`, then the cold-resume prompt (branch + HEAD, plan file and section, what's done, next step, where to stop). Don't do the other model's work because you happen to be here.

## Checkpoints

At a commit, or a phase/GATE boundary (never mid-commit), say which apply, each with a ready-to-paste prompt (≤10 lines, paths and hashes, not prose):

- **`/clear` or `/compact`** — `/clear` if a cold session can resume from the plan, its log, and git. Offer `/compact` only when context would be lost (open decisions and their options, approaches ruled out), as one line in a fenced block: `/compact Keep: ...` with branch + HEAD, next step, and the lost context. Nothing else in the block, or it pastes as a message.
- **Review due** — per Work Sizes; the exact line is in `feature-process`. Small: say Self-Review covers it. Run a review only when asked; `/code-review ultra` is Ken's to launch, never yours.
- **Model switch** — per Work Sizes.

## Review Triage

**Production profile:** one admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a drive root. Write it into every `/code-review` prompt. A finding whose scenario needs anything else (a network, removable or mounted drive, a second admin, two requests in the same second) is dropped in one line: not fixed, not logged.

End every code review by sorting surviving findings, each with a one-line recommendation (fix now, fold into the next commit, or log in the open-issues area file):

- **Critical** — wrong output, data loss, crash, or race; fix before anything else lands.
- **Easy** — a few-line fix, no design question; fix now.
- **Worthwhile** — larger or touches a design decision; say the cost and whether now or later.
- **From open issues** — entries in the `plans/open-issues/` area files for the reviewed code that are now Easy (skip ruled, out-of-scope, recorded-not-fixed), by heading; "none" if none.

For the rest, propose an open-issues entry for any real one not worth fixing now; drop the others in one line saying how many and why.

## Communication

- Plain language. Lead with the consequence: what is decided, blocked, or Ken's call. Keep a number only when it *is* the finding; describe mechanisms by what they do.
- Plan vocabulary (gate letters, phase numbers) is shared language. Code-level detail (arithmetic, per-song tables, constant names, metric breakdowns) stays in the plan's Results log until Ken asks.
- Simplify the relay, never the record: plan entries keep raw tables, full provenance, and no verdicts.

## Commits

- Work lands on `Dev2027`, cut from `master`. `master` changes at year end, when `Dev2027` is squashed onto it, one commit per feature; never per landing.
- Every commit on `Dev2027` ends with `Feature: <name>`, below any co-author lines; a later fix names the feature it fixes, and commits touching only `plans/`, `CLAUDE.md` or `.claude/` are `notes`. Reuse a name: `git log --format='%(trailers:key=Feature,valueonly)'`, or for features from before 2027 `git show archive/master_rebuild:plans/master-rebuild/subjects.tsv`.
- Group by feature, not file—each commit coherent and self-contained. Tests ride with the code they exercise.
- Before committing: compile/import-smoke the changed code, strip debug prints, and read `git diff --cached` against what you intended.

## Environment

Conda env `pik` (not uv). Run tests: `/home/ken/miniconda3/envs/pik/bin/python -m pytest`. Run pre-commit on the files you changed: `pre-commit run --config code_quality/.pre-commit-config.yaml --files <files>` (`--all-files` rewrites untouched upstream Python via pycln/isort). Tools: Black (100 char), isort, pycln, pylint, mdformat.

## Plans and Open Issues

Plans live in `plans/` on their feature branch; layout and landing are in `feature-process`. `Dev2027` carries only open issues: `plans/open-issues.md` is the index (area files, ruled items, out of scope, open branches) and entries live in `plans/open-issues/<area>.md`. Read only the area files for the code at hand. When an area file passes ~20 KB, split it and update the index.
