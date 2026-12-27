"""A song's lines over time, and which words of each have guessed timing.

Song Info's alignment timeline is built on this. It reads the bundle alone.
"""

from __future__ import annotations

from dataclasses import dataclass

from pikaraoke.lib.cue_align import _timed_slots
from pikaraoke.lib.joint_match import _tokenise_lines
from pikaraoke.lib.library_status import unsure_line_ids, words_lacking
from pikaraoke.lib.token_align import _normalize_token

GUESSED = "guessed"
REALIGNED = "realigned"
TIMED = "timed"


@dataclass(frozen=True)
class Word:
    text: str
    guessed: bool


@dataclass(frozen=True)
class TimelineLine:
    start: float
    end: float
    kind: str  # GUESSED (any word, even one that can't be named) | REALIGNED | TIMED
    words: tuple[Word, ...]


def line_timeline(bundle: dict) -> list[TimelineLine]:
    """The bundle's lines in time order; empty when it records no line timings.

    A line the model could not show at all has no time, so it is not listed.
    """
    lyrics = bundle.get("lyrics") or {}
    display = lyrics.get("lines") or []
    align = lyrics.get("align_lines") or []
    repace = (bundle.get("joint_stats") or {}).get("repace") or {}
    method = (bundle.get("pipeline_decisions") or {}).get("method_used")

    whole = set(repace.get("repaced_line_ids") or ())
    if method == "ctc":
        whole |= unsure_line_ids(bundle.get("ctc") or {}, display)
    realigned = set(repace.get("realigned_line_ids") or ())
    partial: set[int] = set()
    if method == "cue_align":
        # A bundle from before the guessed-words fix can only say which lines lost words.
        ids = repace.get("guessed_word_line_ids")
        partial = set(words_lacking(bundle) if ids is None else ids)
    aligned = _aligned_words(bundle.get("cue_inputs") or {}, repace)

    lines = []
    for timing in bundle.get("output_line_timings") or ():
        lid, start, end = timing["line_id"], timing["start"], timing["end"]
        if start is None or end is None:
            continue
        texts = display[lid].split() if lid < len(display) else []
        flagged: set[int] = set()
        if lid in whole or not timing["n_words"]:
            kind = GUESSED
            flagged = set(range(len(texts)))
        elif lid in partial:
            kind = GUESSED
            if lid < len(align):
                flagged = _guessed_positions(texts, align[lid], aligned.get(lid))
        else:
            kind = REALIGNED if lid in realigned else TIMED
        words = tuple(Word(text, i in flagged) for i, text in enumerate(texts))
        lines.append(TimelineLine(start, end, kind, words))
    return sorted(lines, key=lambda line: line.start)


def _aligned_words(cue_inputs: dict, repace: dict) -> dict[int, list[dict]]:
    """Each cue-align line's words as the aligner returned them, before any were guessed.

    A re-aligned line's come from its one-line re-align: the first, when the line was kept
    where the transcriber heard it, else the last.
    """
    words = {obj["line_id"]: obj["words"] for obj in cue_inputs.get("sections") or ()}
    calls: dict[int, list] = {}
    for call in cue_inputs.get("realigns") or ():
        calls.setdefault(call["line_id"], []).append(call["words"])
    first = set(repace.get("heard_aimed_kept_line_ids") or ())
    for lid in repace.get("realigned_line_ids") or ():
        if lid in calls:
            words[lid] = calls[lid][0 if lid in first else -1]
    return words


def _guessed_positions(texts: list[str], align_line: str, words: list[dict] | None) -> set[int]:
    """The places among a line's displayed words that the aligner gave no timing.

    Empty when they can't be told apart: no words on record, none or all of them untimed,
    or a displayed line that does not pair word for word with the aligned one.
    """
    raw = align_line.split()
    if not words or len(raw) != len(texts):
        return set()
    slots = _timed_slots(words, _tokenise_lines([align_line])[0])
    missing = slots.count(None)
    if missing in (0, len(slots)):
        return set()
    # The k-th token is the k-th word that isn't lone punctuation.
    places = [i for i, word in enumerate(raw) if _normalize_token(word)]
    return {place for place, slot in zip(places, slots) if slot is None}
