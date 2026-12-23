"""Collection for plans/genius-preselect-guard.md, step 1.

usage: collect.py            (from anywhere; run in env `pik`)

Runs the searches in `searches.tsv`, keeps up to four fresh videos per search, reads each video
through `find_song` as the search dialog does, and writes:

    youtube.json   every search's rows (without descriptions) and the kept video IDs
    genius.json    Genius's answer per query; a rerun makes no Genius call for a query it has
    sheet.md       one block per preselected video, then which guard fires on which

Counts and judges nothing. A rerun resumes from the caches. The description snippets (a lyric
video's opens with its lyrics) stay in RAW_YOUTUBE, never committed.
"""

import configparser
import csv
import json
import logging
import re
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))  # this worktree's pikaraoke, not an editable install's

from pikaraoke.lib import genius_query as gq  # noqa: E402
from pikaraoke.lib.chinese_text import has_han  # noqa: E402
from pikaraoke.lib.genius import (  # noqa: E402
    HITS_PER_QUERY,
    GeniusClient,
    GeniusHit,
    GeniusUnavailable,
)
from pikaraoke.lib.metadata_parser import extract_youtube_id  # noqa: E402
from pikaraoke.lib.official_rank import FIRST_PAGE  # noqa: E402
from pikaraoke.lib.youtube_dl import get_search_results  # noqa: E402

FIXTURES = REPO / "tests" / "unit" / "data" / "genius_search"
SEARCHES_TSV = HERE / "searches.tsv"
YOUTUBE_JSON = HERE / "youtube.json"
GENIUS_JSON = HERE / "genius.json"
SHEET = HERE / "sheet.md"
RAW_YOUTUBE = Path.home() / "probes" / "genius_preselect_guard" / "youtube.json"
LIBRARY = Path.home() / "pikaraoke-songs"
DATABASE = Path.home() / ".pikaraoke" / "pikaraoke.db"

PER_SEARCH = 4  # videos kept per search
YOUTUBE_AT_ONCE = 3
RERUNS = 3  # a search whose rows all lack a channel is run again, at most this often
ATTEMPTS = 4  # tries for a Genius query, or for a yt-dlp run that errors
# Genius answers HTTP 429 after about 90 unpaced calls; pace every call, back off after a failure.
PACE_S = 1.5
BACKOFF_S = 60
GUARDS = ("N", "M")


def stop(message: str) -> None:
    raise SystemExit(f"STOP: {message}")


def git(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(REPO), *args], text=True).strip()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    partial.replace(path)


def read_searches() -> list[tuple[int, str, str, str]]:
    """(number, half, search, the video's title must carry), in the file's order."""
    with SEARCHES_TSV.open(encoding="utf-8", newline="") as f:
        rows = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        return [(n, r["half"], r["search"], r["title_must_carry"]) for n, r in enumerate(rows, 1)]


# --- The guards, as the plan words them -------------------------------------------------------


def named_version(video_title: str, hit: GeniusHit) -> bool:
    """N: a 'reprise' or 'remix' bracket in the hit's title, not all of its words in the video's."""
    words = set(gq._fold(video_title).split())
    for m in gq.BRACKET.finditer(hit.title):
        inner = m.group(1) or m.group(2) or ""
        if re.search(r"reprise|remix", inner, re.I) and not set(gq._fold(inner).split()) <= words:
            return True
    return False


def middle_part(video_title: str, hit: GeniusHit, film: str) -> bool:
    """M: three or more dash parts, and a middle one (junk words aside) that neither the hit's
    title, its artist line nor the film holds.

    The parts are cut as the code that counted the frozen titles cut them: brackets resolved,
    before the first pipe, without a featuring tail; a title with a quoted song name has none.
    """
    draft = gq._Draft()
    t = gq._prepare(video_title, draft)
    t = gq._open_brackets(gq.CJK_QUOTE.sub(" | ", t), draft)
    if gq.QUOTED.search(t):
        return False
    head = (gq._segments(t) or [""])[0]
    parts = [
        gq._clean(gq.strip_junk_tail(gq._tidy(x))) for x in gq.DASH.split(gq.FEAT.sub("", head))
    ]
    parts = [
        x for x in parts if x and x.lower() != "cast" and gq._clean(gq.JUNK.sub(" ", gq._bare(x)))
    ]
    known = gq._squash(" ".join([hit.title, hit.artist, film]))
    return any(gq._squash(gq._bare(x)) not in known for x in parts[1:-1])


def fired(video_title: str, channel: str, hit: GeniusHit) -> list[str]:
    film = gq.parse(video_title, channel).film
    verdicts = (named_version(video_title, hit), middle_part(video_title, hit, film))
    return [name for name, fires in zip(GUARDS, verdicts) if fires]


def check_guards_on_frozen() -> None:
    """The plan counts 342 preselects on the frozen titles, N withholding 4 and M 1."""
    answers: dict[str, list[GeniusHit]] = {}
    for name in ("answers.json", "gate_g_answers.json"):
        raw = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        answers.update({q: [GeniusHit(**h) for h in hits] for q, hits in raw.items()})
    preselects = 0
    counts = dict.fromkeys(GUARDS, 0)
    for name, run in (
        ("library", "with_channel"),
        ("unseen", "with_channel"),
        ("gate_g", "search_page"),
    ):
        for line in (FIXTURES / f"{name}.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            preselect = row[run]["preselect"]
            if preselect is None:
                continue
            preselects += 1
            hit = next(h for q in row[run]["queries"] for h in answers[q] if h.id == preselect)
            for guard in fired(row["yt_title"], row["channel"], hit):
                counts[guard] += 1
                print(f"  frozen {guard}: {row['yt_title']!r} -> {hit.title} / {hit.artist}")
    print(f"frozen titles: {preselects} preselects, withheld {counts}")
    if (preselects, counts) != (342, {"N": 4, "M": 1}):
        stop("the guards do not give the plan's counts on the frozen titles")


# --- YouTube ------------------------------------------------------------------------------------


def run_search(term: str) -> dict:
    """One search's first page. Run again only when every row came back without a channel; a
    yt-dlp run that errors gives no answer and is retried apart."""
    attempts: list[dict] = []
    rows: list = []
    errors = 0
    while len(attempts) - errors <= RERUNS:
        try:
            rows = get_search_results(term, FIRST_PAGE)
        except subprocess.CalledProcessError as e:
            errors += 1
            attempts.append({"error": f"yt-dlp exit {e.returncode}"})
            if errors >= ATTEMPTS:
                stop(f"yt-dlp failed {errors} times for {term!r}")
            time.sleep(5 * errors)
            continue
        with_channel = sum(1 for r in rows if r.channel)
        attempts.append({"rows": len(rows), "with_channel": with_channel})
        if with_channel:
            break
    return {"attempts": attempts, "rows": [asdict(r) for r in rows if r.is_video]}


def load_youtube(searches: list) -> dict:
    """Every search's rows, running whatever the cache lacks."""
    source = next((p for p in (RAW_YOUTUBE, YOUTUBE_JSON) if p.exists()), None)
    if source:
        cache = json.loads(source.read_text(encoding="utf-8"))
    else:
        if git("status", "--porcelain", "--", "pikaraoke", "tests"):
            stop("pikaraoke/ or tests/ differ from HEAD: the code is not frozen")
        cache = {"head": git("rev-parse", "HEAD"), "date": date.today().isoformat(), "searches": {}}
    wanted = [term for _n, _half, term, _c in searches if term not in cache["searches"]]
    with ThreadPoolExecutor(YOUTUBE_AT_ONCE) as pool:
        futures = {pool.submit(run_search, term): term for term in wanted}
        for done, future in enumerate(as_completed(futures), 1):
            cache["searches"][futures[future]] = future.result()
            write_json(RAW_YOUTUBE, cache)
            print(f"YouTube {done}/{len(wanted)}: {futures[future]!r}", flush=True)
    return cache


def known_ids() -> set[str]:
    """The videos already spent as fixtures, and the library's."""
    ids: set[str] = set()
    for name in ("library.jsonl", "unseen.jsonl", "gate_g.jsonl"):
        for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines():
            ids.add(json.loads(line)["id"])
    db = sqlite3.connect(f"file:{DATABASE}?mode=ro", uri=True)
    try:
        ids.update(r[0] for r in db.execute("SELECT youtube_id FROM songs") if r[0])
    finally:
        db.close()
    ids.update(filter(None, (extract_youtube_id(str(p)) for p in LIBRARY.rglob("*"))))
    return ids


def select(cache: dict, searches: list) -> dict[str, list[str]]:
    """Per search, the first four rows in YouTube's order whose folded title holds the carried
    title's, not known and not kept by an earlier search. Never topped up. Selected once and
    pinned in the cache, so a library that changes later does not move the sample."""
    if "kept" not in cache:
        taken = known_ids()
        kept: dict[str, list[str]] = {}
        for _number, _half, term, carries in searches:
            want = gq._squash(carries)
            kept[term] = []
            for row in cache["searches"][term]["rows"]:
                if len(kept[term]) == PER_SEARCH:
                    break
                if row["id"] not in taken and want in gq._squash(row["title"]):
                    kept[term].append(row["id"])
                    taken.add(row["id"])
        cache["kept"] = kept
        write_json(RAW_YOUTUBE, cache)
    return cache["kept"]


def committed(cache: dict) -> dict:
    """The cache without descriptions."""
    searches = {
        term: {**s, "rows": [{k: v for k, v in r.items() if k != "description"} for r in s["rows"]]}
        for term, s in cache["searches"].items()
    }
    return {**cache, "searches": searches}


# --- Genius -------------------------------------------------------------------------------------


class CachedGenius:
    """`GeniusClient.search` behind a cache by query. A failed call is retried and never cached."""

    def __init__(self) -> None:
        data = {"calls": 0, "failed_calls": [], "answers": {}}
        if GENIUS_JSON.exists():
            data = json.loads(GENIUS_JSON.read_text(encoding="utf-8"))
        self.calls: int = data["calls"]
        self.failed_calls: list[str] = data["failed_calls"]
        self.answers: dict[str, list[dict]] = data["answers"]
        cfg = configparser.ConfigParser()
        cfg.read(Path.home() / ".pikaraoke" / "config.ini")
        token = next(
            (cfg[s]["genius_token"] for s in cfg.sections() if cfg[s].get("genius_token")), ""
        )
        if not token:
            stop("no genius_token in ~/.pikaraoke/config.ini")
        self._client = GeniusClient(api_token=token, timeout=15.0)

    def save(self) -> None:
        write_json(
            GENIUS_JSON,
            {"calls": self.calls, "failed_calls": self.failed_calls, "answers": self.answers},
        )

    def search(self, query: str) -> list[GeniusHit]:
        if query not in self.answers:
            for attempt in range(1, ATTEMPTS + 1):
                time.sleep(PACE_S)
                self.calls += 1
                try:
                    hits = self._client.search(query, limit=HITS_PER_QUERY)
                    break
                except GeniusUnavailable:
                    self.failed_calls.append(query)
                    self.save()
                    if attempt == ATTEMPTS:
                        stop(f"Genius failed {ATTEMPTS} times for {query!r}")
                    time.sleep(BACKOFF_S * attempt)
            self.answers[query] = [asdict(h) for h in hits]
            if len(self.answers) % 10 == 0:
                self.save()
        return [GeniusHit(**h) for h in self.answers[query]]


def read_video(genius: CachedGenius, row: dict, term: str) -> tuple[list[GeniusHit], int | None]:
    """The dialog's hits and preselect, with `/lyrics_search`'s filter for a Han title."""
    found = gq.find_song(
        genius.search,
        row["title"],
        channel=row["channel"],
        typed=term,
        max_calls=gq.SEARCH_PAGE_CALLS,
    )
    hits, preselect = found.hits, found.preselect
    if has_han(row["title"]):
        hits = [h for h in hits if gq.title_in_video(h.title, row["title"])]
        if preselect not in {h.id for h in hits}:
            preselect = None
    return hits, preselect


# --- The sheet ----------------------------------------------------------------------------------


def block(number: str, term: str, row: dict, hits: list[GeniusHit], preselect: int) -> list[str]:
    lines = [
        f"### {number}",
        "",
        f"- YouTube title: {row['title']}",
        f"- Channel: {row['channel'] or '(none)'}",
        f"- ID: {row['id']}   Length: {row['duration'] or '(none)'}",
        f"- Search: `{term}`",
        "- Hits:",
    ]
    for place, hit in enumerate(hits, 1):
        mark = "   <- PRESELECT" if hit.id == preselect else ""
        year = hit.year or "no year"
        lines.append(f"  {place}. {hit.title} — {hit.artist} ({year}, {hit.views:,} views){mark}")
    return lines + [""]


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
    check_guards_on_frozen()
    searches = read_searches()
    cache = load_youtube(searches)
    kept = select(cache, searches)
    write_json(YOUTUBE_JSON, committed(cache))

    genius = CachedGenius()
    halves = list(dict.fromkeys(half for _n, half, _t, _c in searches))
    videos = dict.fromkeys(halves, 0)
    preselects = dict.fromkeys(halves, 0)
    blocks: dict[str, list[str]] = {half: [] for half in halves}
    guard_rows: list[str] = []
    table = ["| # | Half | Search | Videos | Kept | Preselected |", "|---|---|---|---|---|---|"]
    try:
        for number, half, term, _carries in searches:
            rows = {r["id"]: r for r in cache["searches"][term]["rows"]}
            count = 0
            for place, video_id in enumerate(kept[term], 1):
                row = rows[video_id]
                hits, preselect = read_video(genius, row, term)
                if preselect is None:
                    continue
                count += 1
                blocks[half] += block(f"{number}.{place}", term, row, hits, preselect)
                hit = next(h for h in hits if h.id == preselect)
                for guard in fired(row["title"], row["channel"], hit):
                    guard_rows.append(f"| {number}.{place} | {half} | {guard} |")
            videos[half] += len(kept[term])
            preselects[half] += count
            table.append(
                f"| {number} | {half} | {term} | {len(rows)} | {len(kept[term])} | {count} |"
            )
            print(f"Genius {number}/{len(searches)}: {term!r}", flush=True)
    finally:
        genius.save()

    short = [term for _n, _h, term, _c in searches if len(kept[term]) < PER_SEARCH]
    head = [
        "# Genius preselect guard: sheet",
        "",
        f"Collected {cache['date']} at HEAD `{cache['head']}` by `collect.py`. Only preselected",
        "videos have a block; its number is `search.place`. Hit form:",
        "`Title — artist line (year, views)`. Which guard fires is in the last section, to be read",
        "after the verdicts.",
        "",
        *(f"- {h}: {videos[h]} videos kept, {preselects[h]} preselected" for h in halves),
        f"- Searches short of {PER_SEARCH}: {len(short)}",
        f"- Genius: {genius.calls} calls, {len(genius.failed_calls)} failed, "
        f"{len(genius.answers)} distinct queries",
        "",
        "## Searches",
        "",
        *table,
        "",
    ]
    body = [line for half in halves for line in (f"## Preselected, {half}", "", *blocks[half])]
    tail = [
        "## Guards",
        "",
        "Every preselected video not listed has no guard firing.",
        "",
        "| # | Half | Guard |",
        "|---|---|---|",
        *guard_rows,
    ]
    SHEET.write_text("\n".join(head + body + tail) + "\n", encoding="utf-8")
    print(f"videos kept {videos}; preselects {preselects}")
    print(f"searches short of {PER_SEARCH}: {len(short)} {short}")
    print(f"Genius calls {genius.calls}, failed {len(genius.failed_calls)}; DONE")


if __name__ == "__main__":
    main()
