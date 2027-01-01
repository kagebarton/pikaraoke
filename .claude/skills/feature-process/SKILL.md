---
name: feature-process
description: PiKaraoke's process for a Medium or Large feature (per CLAUDE.md Work Sizes) - questioning Ken before planning, the spec/log plan layout, review lines, landing on Dev2027 and retiring the branch as an archive tag. Load it before the first question or plan line of such a feature, when resuming one from its plan, and before any landing or retiring.
---

# Feature process (Medium and Large)

## 1. Question Ken before planning

Ken wants to be pushed for his input; a plan built on guesses costs more than the questions.

- Read the code first, so every question is specific; never ask what the code answers.
- Ask only what changes what gets built. Anything else becomes a stated assumption Ken can overrule.
- Ask in rounds with AskUserQuestion (up to 4 a round, your recommendation first). Write no plan while a question that matters is open. "Your call" is a ruling: record your recommendation as decided and move on.
- After about three rounds, ask Ken whether to keep going or plan with what is settled.
- Cover: the problem behind the request (is this the right feature?), scope and what is out, how Ken will judge it done (that becomes the gate), the edge cases the code will meet, tradeoffs he hasn't weighed, and anything in the code that contradicts the request.
- Challenge: say when it looks wrong, offer a smaller or different version, and include "don't build it" when that is a real option. Don't accept a vague answer; ask again with concrete options.
- Record every answer in the plan as a dated ruling.

During a build, a spec gap that changes what Ken sees or hears is a question for Ken, not a guess. Only internal gaps go on the Guessed line.

## 2. Plan files

On the feature branch, in `plans/`, kebab-case names (e.g. `subtitle-delay-cleanup.md`). Name the executing model at the top, e.g. `Model: Claude Sonnet 5.5`.

- **Medium:** one file, a page or less: rulings, commits, how Ken will check it.
- **Large:** two files, so a cold session reads little:
  - `plans/<feature>.md`, the spec: goal, Ken's rulings, phases, gates, commits. Edited in place as rulings change; keep it under ~15 KB.
  - `plans/<feature>-log.md`, the Results log: append-only, raw tables and full provenance, no verdicts. A cold resume reads only its last entry; read more when a decision needs it.

A gate is a check only Ken can make: a listen, a look at a screen, a ruling. Passing tests is a commit condition, not a gate.

The builder ends each phase's log entry with a **Guessed** line: where the spec was silent and what it chose. Reviewers start there.

## 3. Review lines

Always include the production profile from CLAUDE.md Review Triage in the prompt.

- **Medium:** one `/code-review medium <base>..<head>` over the branch, run by Opus in a fresh session.
- **Large**, for commits that add or rewrite complex logic (multi-file, new algorithm, core pipeline/concurrency): `/code-review high <range>` naming the files, the spec section the commits build, the log's Guessed lines, and 3 finder angles, one per Self-Review axis. A simple commit: say Self-Review covers it.

## 4. Landing on Dev2027

Sonnet's job, never Haiku's. Copy the code commits onto `Dev2027` one by one, in order, with their messages (each already ending with its `Feature:` line, CLAUDE.md Commits): no merges, no squash, no plan-only commits. Strip `plans/<feature>*` edits from mixed commits. Of the plans, `Dev2027` carries only open issues (`plans/open-issues.md` and `plans/open-issues/`).

Recipe that works: `git cherry-pick --no-commit <sha>`, `git rm --cached -f plans/<feature>*` and delete those files, check for unmerged paths, `git commit -C <sha>`. Check after every commit; don't loop blind. For a long branch, rehearse on a throwaway worktree of `Dev2027` first.

Landing does not touch `master`: `Dev2027` is squashed onto it once, at year end, by `Feature:` line.

## 5. Retiring the branch

Retire a finished branch (landed or not) as an annotated tag, since it is the only home of its plan docs:

1. `git tag -a archive/<branch> <branch> -m "Archived <date>: <why>"`, push it.
2. Check `git ls-remote origin 'refs/tags/archive/*^{}'` matches.
3. Delete the branch locally and on origin, and its worktree.
4. Repoint live references in the open-issues files; an old `on <branch>` means `archive/<branch>`.

Read old plans with `git show archive/<branch>:plans/<file>.md`; search them with `git grep <term> $(git tag -l 'archive/*') -- plans/`.
