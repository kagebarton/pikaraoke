"""Phase 4: what text would the app's own lyric path hand a Chinese alignment step?

For each corpus song this fetches, the way the shipped download dialog and align stage do, the
Genius hits for the YouTube title (arm A), the library's YouTube caption (arm B) and LRCLIB's
records for the Genius title (arm C), picks among A and C by the Phase 0b rule (arm D), and
measures each text against the song's singable sheet in zh_probe/sheets/: Han f1 and line
by line, as the align stage would read the lines. Raw numbers only; GATE ZS is read elsewhere.

Fetch and parse code only: nothing here aligns. Writes only under <PROBE_ROOT>/phase4/.

The app modules come from a `dev` checkout on PYTHONPATH (the chinese_karaoke branch carries an
older pikaraoke/). Run on the VM (conda env pik), from the repo root:
  PYTHONPATH=<dev checkout>:<dir holding opencc-python-reimplemented> \
  ZH_PROBE_LIBRARY=<library> python -P scripts/zh_probe/phase4_lyrics.py [--songs 1,9]
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from corpus import (  # noqa: E402
    HAN_RE,
    LIBRARY,
    PILOT,
    PROBE_ROOT,
    REST,
    Song,
    find_in_library,
)
from fetch_sheets import genius_token  # noqa: E402
from phase0b_score import lcs_pairs, simplified, transcript_chars  # noqa: E402
from phase0b_worksheet import clean_lyrics  # noqa: E402
from sheet import load_sheet  # noqa: E402

from pikaraoke.lib import lrclib  # noqa: E402
from pikaraoke.lib.genius import (  # noqa: E402
    HITS_PER_QUERY,
    GeniusClient,
    GeniusUnavailable,
)
from pikaraoke.lib.genius_lyrics import parse_lyric_lines  # noqa: E402
from pikaraoke.lib.genius_query import SEARCH_PAGE_CALLS, find_song  # noqa: E402
from pikaraoke.lib.srt_cues import cue_spans_from_srt  # noqa: E402
from pikaraoke.pipeline.stages.lyrics_fetch import LyricsFetchStage  # noqa: E402

logger = logging.getLogger("zh_probe.phase4")

OUT_DIR = PROBE_ROOT / "phase4"
TRANSCRIPT_DIR = PROBE_ROOT / "phase0" / "transcripts"
SONGS = sorted(PILOT + REST, key=lambda s: s.num)
SAME_LINE_RATIO = 0.8  # two lines are the same line at or above this SequenceMatcher ratio
LRCLIB_ATTEMPTS = 5  # as Phase 0b: an empty answer is retried, sleeping 2, 4, ... 10 s
FETCH_PAUSE_S = 0.5
VIDEO_SUFFIXES = (".mp4", ".webm", ".mkv")
LATIN = "abcdefghijklmnopqrstuvwxyz"


# --- Measures ---------------------------------------------------------------------------------


def norm_line(line: str) -> str:
    """Han characters folded Simplified plus lower-cased Latin letters; nothing else."""
    return "".join(
        simplified(ch) if HAN_RE.match(ch) else ch.lower()
        for ch in line
        if HAN_RE.match(ch) or ch.lower() in LATIN
    )


def han_scores(ref_han: str, arm_han: str) -> dict:
    """Recall over the reference's Han characters, precision over the arm's, as Phase 2b."""
    common = len(lcs_pairs(ref_han, arm_han))
    recall = common / len(ref_han) if ref_han else 0.0
    precision = common / len(arm_han) if arm_han else 0.0
    f1 = 2 * recall * precision / (recall + precision) if common else 0.0
    return {
        "n_han": len(arm_han),
        "lcs": common,
        "recall": round(recall, 4),
        "precision": round(precision, 4),
        "f1": round(f1, 4),
    }


def fuzzy_pairs(ref: list[str], arm: list[str]) -> list[tuple[int, int]]:
    """In-order pairs between two short line lists, most pairs first; a pair is two lines whose
    ratio reaches SAME_LINE_RATIO."""
    ok = [
        [SequenceMatcher(None, r, a, autojunk=False).ratio() >= SAME_LINE_RATIO for a in arm]
        for r in ref
    ]
    table = [[0] * (len(arm) + 1) for _ in range(len(ref) + 1)]
    for i in range(len(ref)):
        for j in range(len(arm)):
            table[i + 1][j + 1] = (
                table[i][j] + 1 if ok[i][j] else max(table[i][j + 1], table[i + 1][j])
            )
    pairs, i, j = [], len(ref), len(arm)
    while i and j:
        if ok[i - 1][j - 1] and table[i][j] == table[i - 1][j - 1] + 1:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif table[i - 1][j] >= table[i][j - 1]:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def pair_lines(ref: list[str], arm: list[str]) -> list[tuple[int, int]]:
    """Pair two lists of normalised lines in order: SequenceMatcher over the lists for identical
    lines, then, inside each stretch it could not pair, lines that are the same at SAME_LINE_RATIO.
    """
    pairs: list[tuple[int, int]] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, ref, arm, autojunk=False).get_opcodes():
        if tag == "equal":
            pairs += zip(range(i1, i2), range(j1, j2))
        elif tag == "replace":
            pairs += [(i1 + i, j1 + j) for i, j in fuzzy_pairs(ref[i1:i2], arm[j1:j2])]
    return pairs


def non_lyric_kinds(song: Song, line: str) -> list[str]:
    """Why a line is not sung lyric: no Han character, or what clean_lyrics drops it as."""
    kinds = [] if HAN_RE.search(line) else ["no_han"]
    _, dropped = clean_lyrics(song, line, netease=False)
    return kinds + [k for k in dropped if k != "singer_label_stripped"]


def measure(song: Song, ref_lines: list[str], arm_lines: list[str]) -> dict:
    """Han scores and the line match of one text (as lines) against the reference lines."""
    ref = [(n, norm_line(t)) for n, t in enumerate(ref_lines)]
    arm = [(n, norm_line(t)) for n, t in enumerate(arm_lines)]
    ref, arm = [r for r in ref if r[1]], [a for a in arm if a[1]]
    pairs = pair_lines([r[1] for r in ref], [a[1] for a in arm])
    paired_ref = {i for i, _ in pairs}
    paired_arm = {j for _, j in pairs}
    missing = [
        {"line": ref[i][0], "text": ref_lines[ref[i][0]]}
        for i in range(len(ref))
        if i not in paired_ref
    ]
    extra = []
    for j in range(len(arm)):
        if j not in paired_arm:
            text = arm_lines[arm[j][0]]
            extra.append({"line": arm[j][0], "text": text, "kinds": non_lyric_kinds(song, text)})
    kinds = Counter(k for e in extra for k in e["kinds"])
    return {
        **han_scores(simplified("\n".join(ref_lines)), simplified("\n".join(arm_lines))),
        "ref_lines": len(ref),
        "arm_lines": len(arm),
        "paired": len(pairs),
        "missing": missing,
        "extra": extra,
        "extra_non_lyric": dict(kinds),
    }


def brief(m: dict | None) -> dict | None:
    """A measure without its line listings, for the tables."""
    return (
        None
        if m is None
        else {k: v for k, v in m.items() if k not in ("missing", "extra")}
        | {
            "n_missing": len(m["missing"]),
            "n_extra": len(m["extra"]),
        }
    )


# --- Arms -------------------------------------------------------------------------------------


def write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def fetch_meta(song: Song, out: Path) -> dict:
    """The video's metadata as the download dialog has it (title, channel); saved as meta.json."""
    cmd = [sys.executable, "-m", "yt_dlp", "--dump-single-json", "--skip-download", "--no-warnings"]
    proc = subprocess.run(
        cmd + [f"https://www.youtube.com/watch?v={song.video_id}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=180,
    )
    meta = json.loads(proc.stdout)
    write(out / "meta.json", json.dumps(meta, ensure_ascii=False, indent=1))
    return meta


def arm_a(song: Song, out: Path, meta: dict, client: GeniusClient, ref_lines: list[str]) -> dict:
    """Genius as the dialog asks it: ``routes/search.py`` ``lyrics_search`` with a channel."""
    asked: list[dict] = []

    def search(query: str):
        hits = client.search(query, limit=HITS_PER_QUERY)
        asked.append({"query": query, "n_hits": len(hits)})
        return hits

    channel = meta.get("channel") or meta.get("uploader") or ""
    found = find_song(search, meta["title"], channel=channel, max_calls=SEARCH_PAGE_CALLS)
    rows = []
    for rank, hit in enumerate(found.hits, 1):
        row = {"rank": rank, "id": hit.id, "title": hit.title, "artist": hit.artist}
        try:
            fetched = client.fetch_song(hit.id)
        except GeniusUnavailable as e:
            row["error"] = str(e)
        else:
            row |= {"canonical_title": fetched.title, "canonical_artist": fetched.artist}
            row["file"] = f"A_{hit.id}.txt"
            write(out / row["file"], fetched.text)
            lines = [line["text"] for line in parse_lyric_lines(fetched.text)]
            row["measure"] = measure(song, ref_lines, lines)
            row["_text"] = fetched.text
        rows.append(row)
        time.sleep(FETCH_PAUSE_S)
    scored = [r for r in rows if "measure" in r]
    best = max(scored, key=lambda r: (r["measure"]["f1"], -r["rank"]), default=None)
    return {
        "title": meta["title"],
        "channel": channel,
        "queries": asked,
        "preselect": found.preselect,
        "hits": rows,
        "pre": next((r for r in rows if r["id"] == found.preselect), None),
        "best": best,
    }


def arm_b(song: Song, out: Path, ref_lines: list[str]) -> dict:
    """The caption file ``LyricsFetchStage._find_srt`` would return for the library song."""
    videos = [p for p in find_in_library(song.video_id) if p.suffix in VIDEO_SUFFIXES]
    if not videos:
        return {"present": False, "reason": "no video file in the library"}
    subs = videos[0].parent / "subtitles"
    skipped = sorted(p.name for p in subs.glob(f"{videos[0].stem}*.srt.generated"))
    srt_path = LyricsFetchStage._find_srt(videos[0])
    if srt_path is None:
        return {"present": False, "reason": "no uploader caption", "generated_markers": skipped}
    cues, _ = cue_spans_from_srt(srt_path.read_text(encoding="utf-8"))
    write(out / "B_caption.txt", "\n".join(cues))
    han = sum(len(HAN_RE.findall(c)) for c in cues)
    latin = sum(ch in LATIN for c in cues for ch in c.lower())
    return {
        "present": True,
        "file": srt_path.name,
        "n_cues": len(cues),
        "han": han,
        "latin": latin,
        "han_share": round(han / (han + latin), 4) if han + latin else 0.0,
        "measure": measure(song, ref_lines, cues),
    }


def lrclib_search(query: str, log: list[dict]) -> list[dict]:
    """``search_query`` with Phase 0b's retry: an empty answer or a failure is tried again,
    sleeping 2, 4, 6, 8 s between attempts. Every attempt is logged."""
    for attempt in range(1, LRCLIB_ATTEMPTS + 1):
        try:
            records = lrclib.search_query(query)
            error = None
        except lrclib.LrclibUnavailable as e:
            records, error = [], str(e)
        log.append({"query": query, "attempt": attempt, "n_records": len(records), "error": error})
        if records:
            return records
        if attempt < LRCLIB_ATTEMPTS:
            time.sleep(2 * attempt)
    return []


def arm_c(song: Song, out: Path, a: dict, ref_lines: list[str]) -> dict:
    """LRCLIB as ``lrc_auto_timing.check`` searches it: the Genius title and artist."""
    keys = []
    for row in (a["best"], a["pre"]):
        if row is not None and "measure" in row:
            key = (row["canonical_title"], row["canonical_artist"])
            if key not in keys:
                keys.append(key)
    if not keys:
        return {"queries": [], "attempts": [], "records": [], "reason": "no Genius text fetched"}
    attempts: list[dict] = []
    seen: dict[int, dict] = {}
    for title, artist in keys:
        query = lrclib.query_text(title, artist)
        for record in lrclib_search(query, attempts):
            seen.setdefault(record["id"], record | {"_query": query})
    rows = []
    for record in seen.values():
        row = {**lrclib.record_meta(record), "query": record["_query"]}
        plain = record.get("plainLyrics")
        if plain:
            row["file"] = f"C_{record['id']}.txt"
            write(out / row["file"], plain)
            lines = [line["text"] for line in parse_lyric_lines(plain)]
            row["measure"] = measure(song, ref_lines, lines)
            row["_text"] = plain
        rows.append(row)
    scored = [r for r in rows if "measure" in r]
    best = max(scored, key=lambda r: r["measure"]["f1"], default=None)
    return {
        "queries": [
            {"title": t, "artist": a_, "query": lrclib.query_text(t, a_)} for t, a_ in keys
        ],
        "attempts": attempts,
        "records": rows,
        "n_with_plain": len(scored),
        "best": best,
        "fit_to_whisper": "not run: needs English-style spaced words (plan, Phase 4 design)",
    }


def arm_d(song: Song, out: Path, a: dict, c: dict, ref_lines: list[str]) -> dict:
    """The Phase 0b rule on the app's sources: the A or C text, cleaned, with the best Han f1
    against the saved whisper transcript. Measured on the cleaned text."""
    path = TRANSCRIPT_DIR / f"{song.video_id}.json"
    heard, _ = transcript_chars(json.loads(path.read_text(encoding="utf-8"))["segments"])
    candidates = [("A", r) for r in a["hits"] if "_text" in r] + [
        ("C", r) for r in c["records"] if "_text" in r
    ]
    table = []
    for arm, row in candidates:
        cleaned, dropped = clean_lyrics(song, row["_text"], netease=False)
        scores = han_scores(heard, simplified(cleaned))
        table.append(
            {
                "arm": arm,
                "file": row["file"],
                "dropped": dict(dropped),
                "vs_transcript": scores,
                "_cleaned": cleaned,
            }
        )
    if not table:
        return {"heard_han": len(heard), "candidates": [], "picked": None}
    picked = max(table, key=lambda r: r["vs_transcript"]["f1"])  # first of equals
    lines = [line["text"] for line in parse_lyric_lines(picked["_cleaned"])]
    write(out / f"D_{picked['file']}", picked["_cleaned"])
    return {
        "heard_han": len(heard),
        "candidates": [{k: v for k, v in r.items() if k != "_cleaned"} for r in table],
        "picked": picked["file"],
        "measure": measure(song, ref_lines, lines),
    }


# --- Output -----------------------------------------------------------------------------------


def strip_text(node):
    """The JSON copy of a result: the raw texts live in their own files."""
    if isinstance(node, dict):
        return {k: strip_text(v) for k, v in node.items() if not k.startswith("_")}
    if isinstance(node, list):
        return [strip_text(v) for v in node]
    return node


def app_text(a: dict, b: dict) -> dict:
    """Today's path for the song (ZS-1's text): the preselected Genius hit, else the caption."""
    if a["pre"] is not None and "measure" in a["pre"]:
        return {"source": "A-pre", "measure": brief(a["pre"]["measure"])}
    if b["present"]:
        return {"source": "B", "measure": brief(b["measure"])}
    return {"source": None}


def f(m: dict | None, key: str = "f1") -> str:
    return "-" if m is None else f"{m[key]:.3f}"


def n(m: dict | None, key: str) -> str:
    return "-" if m is None else str(len(m[key]))


def summary_row(song: Song, a: dict, b: dict, c: dict, d: dict) -> str:
    pre = a["pre"]["measure"] if a["pre"] and "measure" in a["pre"] else None
    best = a["best"]
    bm = best["measure"] if best else None
    cm = c["best"]["measure"] if c.get("best") else None
    dm = d.get("measure")
    cols = [
        f"#{song.num}",
        song.video_id,
        f"{f(pre)} {n(pre, 'missing')} {n(pre, 'extra')}",
        f"{best['rank'] if best else '-'} {f(bm)} {n(bm, 'missing')} {n(bm, 'extra')}",
        (f"yes {b['han_share']:.3f} {f(b['measure'])}" if b["present"] else "no - -"),
        f"{len(c['records'])}/{c.get('n_with_plain', 0)} {f(cm)}",
        f"{d.get('picked') or '-'} {f(dm)} {n(dm, 'missing')} {n(dm, 'extra')}",
    ]
    return " | ".join(cols)


def run_song(song: Song, client: GeniusClient) -> tuple[str, dict]:
    out = OUT_DIR / song.video_id
    out.mkdir(parents=True, exist_ok=True)
    ref_lines = list(load_sheet(song.video_id).lines)
    meta = fetch_meta(song, out)
    a = arm_a(song, out, meta, client, ref_lines)
    b = arm_b(song, out, ref_lines)
    c = arm_c(song, out, a, ref_lines)
    d = arm_d(song, out, a, c, ref_lines)
    result = {
        "num": song.num,
        "video_id": song.video_id,
        "lang": song.lang,
        "ref_lines": len(ref_lines),
        "A": a,
        "B": b,
        "C": c,
        "D": d,
        "app_text": app_text(a, b),
    }
    write(
        out.parent / f"{song.video_id}.json",
        json.dumps(strip_text(result), ensure_ascii=False, indent=1),
    )
    return summary_row(song, a, b, c, d), result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--songs", help="comma-separated corpus numbers; default all")
    args = parser.parse_args()
    wanted = {int(s) for s in args.songs.split(",")} if args.songs else None
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    token = genius_token()
    if not token:
        raise SystemExit("no genius_token in the app config")
    client = GeniusClient(token)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for song in SONGS:
        if wanted is not None and song.num not in wanted:
            continue
        logger.info("#%d %s", song.num, song.video_id)
        row, _ = run_song(song, client)
        rows.append(row)
        print(row, flush=True)
    header = (
        "# | video id | A-pre f1 miss extra | A-best rank f1 miss extra | "
        "B present han-share f1 | C records/with-plain best-f1 | D source f1 miss extra"
    )
    notes = [
        f"library: {LIBRARY}",
        "f1, miss and extra are against zh_probe/sheets/<video id>.txt; '-' is not applicable.",
        "C fit to whisper's heard words: not run (needs English-style spaced words).",
    ]
    write(OUT_DIR / "summary.txt", "\n".join([header, *rows, "", *notes]) + "\n")


if __name__ == "__main__":
    main()
