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

## Self-Review

Before calling a change done, review your own diff:

- **Correctness** — does it do what it intended?
- **Simplicity** — simplest thing that works; no dead code, duplicate logic, speculative abstraction, unrequested scope, or handling for impossible states; reuse helpers; single source of truth
- **Robustness** — catch specific exceptions (never bare `except:`), log rather than swallow; context managers for resources; no races/TOCTOU; safe edge/metachar inputs; no hardcoded paths; temp files via `get_temp_directory()` (`get_platform.py`), never `tempfile.gettempdir()`

## Design Proposals

For a larger feature from Ken (one that would get a plan or span several commits), ask before planning or coding: scope, success criteria, unweighed tradeoffs, and anything in the code that contradicts it. Push back when it looks wrong. If nothing is open, say so in one line and list your assumptions.

## Checkpoints

At a commit with its plan-log row written, or a phase/GATE boundary (never mid-commit), say which apply, each with a ready-to-paste prompt (≤10 lines, paths and hashes, not prose):

- **`/clear` or `/compact`** — `/clear` if a cold session can resume from the plan, its log, and git. Offer `/compact` only when context would be lost (open decisions and their options, approaches ruled out), as one line in a fenced block: `/compact Keep: ...` with branch + HEAD, next step, and the lost context. Nothing else in the block, or it pastes as a message.
- **Review due** — for commits that add or rewrite complex logic (multi-file, new algorithm, core pipeline/concurrency; for a simple one, say Self-Review covers it): the exact `/code-review` line with commit range, files, and 3 finder angles, one per Self-Review axis. Run it only when asked; `/code-review ultra` is Ken's to launch, never yours.
- **Model handoff** (Sonnet to Opus for a GATE, Opus to Fable) — branch + HEAD, plan file and section, what's done (not to redo), next step, where to stop.

## Review Triage

**Production profile:** one admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a drive root. Write it into every `/code-review` prompt. A finding whose scenario needs anything else (a network, removable or mounted drive, a second admin, two requests in the same second) is dropped in one line: not fixed, not logged.

End every code review by sorting surviving findings, each with a one-line recommendation (fix now, fold into the next commit, or log in `plans/open-issues.md`):

- **Critical** — wrong output, data loss, crash, or race; fix before anything else lands.
- **Easy** — a few-line fix, no design question; fix now.
- **Worthwhile** — larger or touches a design decision; say the cost and whether now or later.
- **From open issues** — `plans/open-issues.md` entries in the reviewed files that are now Easy (skip ruled, out-of-scope, recorded-not-fixed), by heading; "none" if none.

For the rest, propose an open-issues entry for any real one not worth fixing now; drop the others in one line saying how many and why.

## Communication

- Plain language. Lead with the consequence: what is decided, blocked, or Ken's call. Keep a number only when it *is* the finding; describe mechanisms by what they do.
- Plan vocabulary (gate letters, phase numbers) is shared language. Code-level detail (arithmetic, per-song tables, constant names, metric breakdowns) stays in the plan's Results log until Ken asks.
- Simplify the relay, never the record: plan entries keep raw tables, full provenance, and no verdicts.

## Commits

- Group by feature, not file—each commit coherent and self-contained. Tests ride with the code they exercise.
- Before committing: compile/import-smoke the changed code, strip debug prints, and read `git diff --cached` against what you intended.

## Branches and Archive Tags

- Features run on their own branch. Land by copying the code commits onto `dev` one by one, in order, with their messages: no merges, no squash, no plan-only commits, `plans/<feature>.md` edits stripped from mixed commits. Of the plans, `dev` carries only `plans/open-issues.md`.
- Retire a finished branch (landed or not) as an annotated tag, since it is the only home of its plan docs: `git tag -a archive/<branch> <branch> -m "Archived <date>: <why>"`, push it, check `git ls-remote origin 'refs/tags/archive/*^{}'` matches, then delete the branch locally and on origin. Repoint live references in `plans/open-issues.md`; an old `on <branch>` means `archive/<branch>`.
- Read old plans with `git show archive/<branch>:plans/<file>.md`; search them with `git grep <term> $(git tag -l 'archive/*') -- plans/`.

## Environment

Conda env `pik` (not uv). Run tests: `/home/ken/miniconda3/envs/pik/bin/python -m pytest`. Run pre-commit on the files you changed: `pre-commit run --config code_quality/.pre-commit-config.yaml --files <files>` (`--all-files` rewrites untouched upstream Python via pycln/isort). Tools: Black (100 char), isort, pycln, pylint, mdformat.

## Plans

Store in `plans/` with descriptive kebab-case names (e.g., `subtitle-delay-cleanup.md`). Name the executing model at top, e.g. `Model: Claude Sonnet 5.5`.
