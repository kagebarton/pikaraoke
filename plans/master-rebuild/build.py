"""Turn the rehearsed trees into real commits on the local branch master_new.

Reads result.json (sim.py), subjects.tsv and messages.txt; writes built.json for testall.sh.
"""

import json
import os
import re

import sim

W = sim.W
NOTES_PATHS = ["plans", "CLAUDE.md", ".claude"]
CAT_PATHS = ["pikaraoke/translations", "pikaraoke/messages.pot"]
NOTES_SUBJECT = "docs: open issues, CLAUDE.md and the feature process"

result = json.load(open(W + "/result.json"))
meta = {}
for line in open(W + "/subjects.tsv"):
    name, subject, tag = line.rstrip("\n").split("\t")
    meta[name] = (subject, None if tag == "-" else tag)
bodies = {}
for block in re.split(r"^== ", open(W + "/messages.txt").read(), flags=re.M)[1:]:
    name, text = block.split("\n", 1)
    bodies[name] = text.strip()
assert set(bodies) == set(meta) | {"notes"}, set(bodies) ^ (set(meta) | {"notes"})

segment, current = {}, None
for h in sim.H:
    current = sim.starts.get(h, current)
    segment[h] = current

catalog_commits = sim.g(
    "log", "--reverse", "--format=%H", f"{sim.BASE}..dev", "--", *CAT_PATHS
).stdout.split()


def entries(commit: str, paths: list[str]) -> str:
    return sim.g("ls-tree", "-r", "--full-tree", commit, "--", *paths).stdout


def tree_with(tree_of: str, overlays: list[tuple[str, list[str]]]) -> str:
    """The tree of `tree_of`, with each (commit, paths) pair's files replacing its own."""
    env = {"GIT_INDEX_FILE": f"{W}/ix-build"}
    sim.g("read-tree", tree_of, env=env)
    for commit, paths in overlays:
        sim.g("rm", "-r", "-f", "-q", "--cached", "--ignore-unmatch", *paths, env=env)
        sim.g("update-index", "--index-info", env=env, inp=entries(commit, paths))
    tree = sim.g("write-tree", env=env).stdout.strip()
    os.remove(env["GIT_INDEX_FILE"])
    return tree


def coauthors(commits: list[str]) -> list[str]:
    seen = {}
    for h in commits:
        for line in sim.g("log", "-1", "--format=%B", h).stdout.splitlines():
            if line.lower().startswith("co-authored-by:"):
                seen.setdefault(line.strip().lower(), line.strip())
    return list(seen.values())


def commit(tree: str, parent: str, message: str, date_of: str) -> str:
    date = sim.g("log", "-1", "--format=%aI", date_of).stdout.strip()
    env = {"GIT_AUTHOR_DATE": date}
    return sim.g("commit-tree", tree, "-p", parent, env=env, inp=message).stdout.strip()


def message(subject: str, body: str, tag: str | None, commits: list[str]) -> str:
    parts = [subject, body]
    trailers = coauthors(commits)
    if tag:
        parts.append(f"Plan: archive/{tag}")
    if trailers:
        parts.append("\n".join(trailers))
    return "\n\n".join(parts) + "\n"


base = sim.g("rev-parse", sim.BASE).stdout.strip()
parent, catalogs, done, built = base, base, set(), []
for name, rehearsed in result["final"]:
    commits = [h for h in sim.H if result["landed"].get(h) == name]
    done.update(commits)
    # The newest catalog commit so far, not just this squash's: a later squash can hold an
    # older one, which would roll the catalogs back.
    catalogs = next((h for h in reversed(catalog_commits) if h in done), base)
    own = [h for h in commits if segment[h] == name] or commits
    subject, tag = meta[name]
    tree = tree_with(rehearsed, [(base, NOTES_PATHS), (catalogs, CAT_PATHS)])
    parent = commit(tree, parent, message(subject, bodies[name], tag, commits), own[-1])
    built.append((name, parent))

notes = [h for h in sim.H if h not in result["landed"]]
tree = tree_with(parent, [("dev", NOTES_PATHS)])
parent = commit(tree, parent, message(NOTES_SUBJECT, bodies["notes"], None, notes), notes[-1])
built.append(("notes", parent))

sim.g("branch", "-f", "master_new", parent)
json.dump({"final": built}, open(W + "/built.json", "w"))
print("commits", len(built), "tip", parent[:8])
print("diff vs dev:", sim.g("diff", "--stat", "dev", "master_new").stdout or "none")
