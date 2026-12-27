# Song Info alignment timeline

Model: Claude Sonnet. Size: Medium. Branch `song_info_timeline`, from `dev` `469722aa`.

Replaces the horizontal bar and legend on the Alignment tab. Boards: `SongInfoTimeline.dc.html` and
`SongInfoTimelineBusy.dc.html` on the UI reference (slug `c524b8e6-c9ec-42ea-bb1d-20a7a3dd6489`, last
section); sizes, colours and behaviour are theirs. No pipeline change, no regen.

## Rulings (Ken, 2026-12-27)

- Vertical real-time bar, same height for every song, sticky, beside a list of the doubtful lines only:
  start time and lyric, guessed words amber. Rows under 4 s apart (end to next start) group.
- Tap the bar: go to the nearest listed line. Tap a row: outline it on the bar. No TV seek, no audio.
- "Guessed N" and "Re-aligned N" toggle independently and filter list and bar together. Opens on Guessed,
  not remembered; no guessed lines: on Re-aligned; neither: grey bar only.
- A line that is both counts once, as Guessed. Amber width = share of the line's words guessed.
- Headline "X of N lines have every word timed" (X = N - Guessed). Timed tile, "Looks poor", History: unchanged.

Assumed, not objected to: Chinese "unsure" lines are amber whole lines; joint songs drop their split by
source (timed = grey, unplaced = guessed).

Settled in this plan; Ken can overrule:

- **Added backing lines** get no mark of their own. All 111 in the library (31 songs) were re-aligned or
  paced, so they show as Re-aligned or Guessed. The Timed tile still leaves them out.
- A button with a count of 0 is not shown. On Chinese songs the button says "Unsure N", as the tile does, and
  the headline says "every character timed".
- Row times round down, so going to the time shown never lands after the line starts.
- "The other N are spaced..." and "Guessed timing: ..." go. The warnings (missing from the screen, not shown,
  long sweeps), LRCLIB fit and Route stay.

## Which lines, which words

- **Guessed, whole line:** cue-align `repaced_line_ids`; joint, lines with `n_words` 0; Chinese, `_unsure_lines`
  plus lines with `n_words` 0.
- **Guessed, some words:** `guessed_word_line_ids`. Run `_timed_slots` on the line's words; empty slots are the
  guessed ones. Words come from `cue_inputs.sections`, or for a re-aligned line from `cue_inputs.realigns`:
  the line's first entry if it is in `heard_aimed_kept_line_ids`, else its last.
- **Fallback:** when no slot or every slot is empty (2 of 1,659 lines: `line_id` 6 of "You're Welcome", 19 of
  "Paradise"), or an old version put back has no `cue_inputs` or `guessed_word_line_ids` (use the lines
  `_missing_words` counts): still Guessed and listed, no word amber, bar at its minimum width.
- **Re-aligned:** `realigned_line_ids` not already Guessed.
- **Token to displayed word:** `lines[i].split()` and `align_lines[i].split()` have equal length on all 14,273
  cue-align lines. Token k is the k-th align word that `_tokenise_lines` keeps (it drops lone punctuation); colour
  the displayed word at that position. Lengths differ: fallback.
- Times: `output_line_timings`, sorted by start; length: `media_duration_s`. Grey joins lines under 1.5 s
  apart. A bundle without line timings shows the headline and no bar.

## Commits

1. **Timeline data.** New `pikaraoke/lib/line_timeline.py`: bundle in, lines out (start, end, kind, words with a
   guessed flag). `LibraryTools.timeline(song)`, called by the Song Info route only, so library scans don't pay
   for it. Unit tests: each rule above, both realign picks, an added line, lone punctuation, both fallbacks.
2. **The tab.** `_alignment`, `#tab-alignment`, its styles, a static script, and a `tests/browser/` test (filters,
   opening state, bar tap, row tap, bar still on screen after a scroll).
   - Sticky: `.si-card` takes `overflow: clip` for `hidden` (checked in headless Chromium; Info shares the
     rule). Stick below the nav bar, as `.pin-top` does.
   - Rows-on-screen marker: IntersectionObserver, so nothing is left listening after an SPA page change.
   - Delete what this supersedes, with its tests: `Segment`, the segment colours, `timed_by`, `_timed_by`,
     `words_guessed_lines`, and all of `cue_lines` but the paced count that `guessed` needs.
3. **Translation catalogs** (Haiku, after the gate).

Before the gate, check with `ui-check` at 390 px: both gate songs, "Rolling in the Deep" (9 added lines), a
Chinese song, a joint song.

## Gate (Ken, on his phone)

Open "Flight of the Conchords (2007) - Inner City Pressure" and "Rent (2005) - What You Own". Go to three
marked spots in each and check time and lyric against what you hear.

Then Opus, in a fresh session: `/code-review medium 469722aa..HEAD`, with CLAUDE.md's production profile.

## Status

2026-12-27: plan written.

2026-12-27: commits 1 (`cd036336`) and 2 (`432d87b8`) built, full suite 6718 passed. **At the Gate.**
Commit 3 (catalogs, Haiku) and the review come after it.

- Read against all 285 bundles: line counts match `line_count`; guessed words match
  `n_guessed_words` in 242 of 243 cue-align songs, the two fallback lines aside. "Will I" line 22 is one
  word short: its re-align's first word was cut at the previous line's end to under the instant-word
  floor, which the raw words don't show, so it is listed with one amber word fewer.
- `ui-check` at 390 px (both gate songs, "Rolling in the Deep", 晴天, "Defying Gravity"): no console
  errors, no sideways scroll, counts match both boards.

**Guessed** (the plan was silent):

- A line with no words is Guessed on every route. A Chinese line never on screen has no time: not
  listed, and in neither the headline's X nor the button's count (the "not shown" warning covers it).
- No line timings: the headline takes the Timed tile's numbers; no bar, no buttons.
- With one button only, the both-off message names it ("Pick Unsure to list those lines.").
- Amber width is the share of 16 px, at least 5; re-aligned marks are full width. A minute label within
  20 px of the end label is left out. The bar runs to the later of the video's end and the last line's.
- The rows-on-screen marker shows from the start; the board first shows it after a scroll.
- The warnings sit under the headline, above the buttons.
- With no doubtful line the bar can't be tapped.

2026-12-27: commit 3 (catalogs, `96f33441`, Haiku): messages.pot and all 15 locales regenerated and compiled.
Full suite 6718 passed. Gate still open with Ken; the review comes after it.

2026-12-27: `/code-review medium 469722aa..HEAD` done, one finding, fixed: a tap low on a long mark
selected the next line, as the bar picked the closest start. It now picks the closest span (0 on the
mark, else the gap to the nearer edge), the closer start on a tie. Browser test failed before the fix;
full suite 6719 passed. Gate still open with Ken; not landed.

2026-12-27: Gate passed (Ken, on his phone). Code commits landed on `dev`; branch retired as tag
`archive/song_info_timeline`.
