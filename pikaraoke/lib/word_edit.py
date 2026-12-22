"""Editing the words of a cue-timed song, line by line, keeping each line's time.

The cue route times a song from an SRT whose cues are its lyric lines. An edit
rewrites those lines and writes the SRT again at the same spans, so only the words
change. A save is checked against the sheet as the server reads it now, because the
admin's page may be stale. It is also checked against the route's own cleaning, which
runs on every line the route loads: a line the cleaning would change is refused with
its cleaned text, never saved as typed and shown differently.

The cleaning deletes parenthetical groups, but a caption or LRCLIB sheet's regen reads them
again (:mod:`pikaraoke.lib.backing_vocals`) and keeps the ones the singer sang as backing
lines. So the page shows the groups the song shows now, in parentheses, and a save keeps
every group the regen can place; the regen of an edited sheet shows every one of them.
"""

import logging
from dataclasses import dataclass

from pikaraoke.lib.backing_vocals import ORIGINS, Verdict, parenthesised, with_backing
from pikaraoke.lib.library_regen import RegenError
from pikaraoke.lib.srt_cues import (
    ParenGroup,
    clean_cue_texts,
    cue_spans_from_srt,
    cues_to_srt,
    sheet_parens,
)

logger = logging.getLogger(__name__)

# The longest line a save takes. Sung lines are a few dozen characters.
EDIT_LINE_MAX_CHARS = 300

STALE_MESSAGE = "This song's lyrics changed since the page opened. Reload the page."


@dataclass(frozen=True)
class WordSheet:
    """A cue sheet's lines as the page shows them, with where each one is sung."""

    kind: str  # the edited sheet kind a save writes
    lines: list[str]  # cleaned, with the song's kept backing groups in parentheses
    spans: list[tuple[float, float]]  # each line's (start, end), clip seconds
    edited: bool  # the sheet read is already an edit, not the source's own
    keeps_groups: bool = False  # the regen reads parentheses, so a save keeps them


class WordsCleaned(RegenError):
    """A save the cleaning would change.

    ``cleaned`` maps the index (in the page's numbering, counting cleared lines) of
    each such line to its cleaned text, ``""`` when the cleaning drops it.
    """

    def __init__(self, cleaned: dict[int, str]):
        super().__init__("The lyric cleaning would change some lines. Check them and save again.")
        self.cleaned = cleaned


def sheet_rows(
    srt_text: str, origin: str | None, bundle: dict | None
) -> tuple[list[str], list[tuple[float, float]]]:
    """The lines the page opens with, and their spans.

    The cue route's cleaned lines, and for a sheet whose regen judges parentheses
    (``origin`` in :data:`~pikaraoke.lib.backing_vocals.ORIGINS`) the groups the bundle
    records as kept: inline in their line at their place, a paren-only cue as a line of its
    own. They are placed as the regen placed them, so the rows are the song's own lines. A
    bundle with no backing record, or whose lines are not these (the sheet changed since the
    run, so a recorded group may no longer be placeable), adds no group; that is logged.
    """
    lines, spans = cue_spans_from_srt(srt_text)
    parens = sheet_parens(srt_text) if origin in ORIGINS else []
    if not parens:
        return lines, spans
    verdicts = _recorded_verdicts(bundle)
    if not any(v.kept for v in verdicts):
        logger.info("Edit words: no kept backing group recorded for this sheet; none shown")
        return lines, spans
    placeable = {
        (cue.index, g)
        for cue in parens
        for g, group in enumerate(cue.groups)
        if group.at is not None
    }
    verdicts = [v for v in verdicts if (v.cue, v.group) in placeable]
    backed = with_backing(lines, lines, spans, parens, verdicts)
    if backed.display_lines != ((bundle or {}).get("lyrics") or {}).get("lines"):
        logger.warning(
            "Edit words: the bundle's lines are not this sheet's; no backing group shown"
        )
        return lines, spans
    return backed.display_lines, backed.spans


def _recorded_verdicts(bundle: dict | None) -> list[Verdict]:
    """The verdict the bundle recorded for each group of its sheet, empty when it has none."""
    backing = ((bundle or {}).get("joint_stats") or {}).get("backing") or {}
    try:
        return [
            Verdict(g["cue"], g["group"], g["kind"], g["verdict"], g["share"])
            for g in backing.get("groups") or ()
        ]
    except (KeyError, TypeError) as e:
        logger.warning("Edit words: the bundle's backing record is unreadable: %r", e)
        return []


def edited_srt(sheet: WordSheet, original: object, lines: object) -> str:
    """The SRT of ``sheet`` with its words replaced by ``lines``, every kept line at its span.

    ``original`` is the lines the admin's page opened with, ``lines`` the page's boxes,
    one per original line; a cleared box (empty) drops its line. Raises
    :class:`~pikaraoke.lib.library_regen.RegenError`, with a message for the admin, for a
    stale page, a malformed save, a line too long, nothing changed or every line
    cleared, and :class:`WordsCleaned` for lines the cleaning would change, or, on a sheet
    that keeps groups, for a group the regen could not place (glued to a word, or after text
    with no letter), which comes back dropped. "Line N" messages count from 1;
    ``WordsCleaned`` indexes from 0.
    """
    if not (
        isinstance(original, list)
        and original == sheet.lines
        and isinstance(lines, list)
        and len(lines) == len(sheet.lines)
        and all(isinstance(line, str) for line in lines)
    ):
        raise RegenError(STALE_MESSAGE)
    lines = [" ".join(line.split()) for line in lines]
    for number, line in enumerate(lines, start=1):
        if len(line) > EDIT_LINE_MAX_CHARS:
            raise RegenError(f"Line {number} is too long.")
    if lines == sheet.lines:
        raise RegenError("No line was changed.")
    kept = [index for index, line in enumerate(lines) if line]
    if not kept:
        raise RegenError("Every line is cleared. To replace the lyrics, use Repair lyrics.")
    kept_lines = [lines[index] for index in kept]
    kept_spans = [sheet.spans[index] for index in kept]
    cleaned = {
        index: text
        for index, line, text in zip(
            kept, kept_lines, _as_regen_reads(sheet, kept_lines, kept_spans)
        )
        if text != line
    }
    if cleaned:
        raise WordsCleaned(cleaned)
    return cues_to_srt(kept_lines, kept_spans)


def _as_regen_reads(
    sheet: WordSheet, lines: list[str], spans: list[tuple[float, float]]
) -> list[str]:
    """Each line as the regen would show it: cleaned, and on a sheet that keeps groups, with
    the groups it can place put back in the cleaned words. A group it cannot place is gone."""
    cleaned = clean_cue_texts(lines)
    if not sheet.keeps_groups:
        return cleaned
    groups = {cue.index: cue.groups for cue in sheet_parens(cues_to_srt(lines, spans))}
    return [_with_groups(text, groups.get(i, ())) for i, text in enumerate(cleaned)]


def _with_groups(text: str, groups: tuple[ParenGroup, ...]) -> str:
    """``text`` with each placeable group in parentheses at its place, as the song shows it."""
    tokens = text.split()
    added = 0
    for group in groups:
        if group.at is None:
            continue
        words = group.text.split()
        tokens[group.at + added : group.at + added] = parenthesised(words)
        added += len(words)
    return " ".join(tokens)
