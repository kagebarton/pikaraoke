# Edit words keeps backing lines

Model: Claude Sonnet 5.5 builds; Claude Opus 5.5 reviews. Size: Medium.

Branch `edit_words_backing` from `dev` d8fad277. Open issue: `plans/open-issues/alignment.md`,
"Edit words drops a song's backing lines on save" (choice 3 of `plans/backing-vocal-lines.md`
on tag `archive/backing_vocal_lines`).

**Problem.** Edit words opens `cue_spans_from_srt`'s cleaned lines, which hold no paren group,
and `edited_srt` saves them as typed. The edited sheet replaces the source's, so the next regen
finds no group and a song that showed backing lines loses them.

## Rulings (Ken, 2026-12-17)

1. **The page shows the groups the song shows now.** An inline kept group sits in its line's box
   at its place, in parentheses, editable or clearable. A kept paren-only cue gets a row of its
   own at its cue's time. Groups the song does not show (stage directions, not heard, unplaced,
   overlap) are not shown and are not in the saved sheet.
2. **The next regen judges the saved groups again** with today's rule (`backing_vocals.judge`),
   as for any caption or LRCLIB sheet. No new pipeline path.
3. **Typing a new group is allowed.** Parentheses become legal on the page; brackets and singer
   names are still cleaned. The tip text says so.
4. **A group the regen could never place is refused** on save (glued to a word, `love(oh)you`;
   after text with no letter), through the existing Cleaned flow, with a note to put spaces
   around the parentheses.
5. **Gate:** one song, one word fix (below).

## Assumptions (Ken may overrule)

- Kept groups come from the bundle's `joint_stats.backing.groups` (`verdict` in
  `KEPT_VERDICTS`), placed with `sheet_parens` of the sheet the page reads. If the bundle has no
  backing record, or does not match that sheet (its `lyrics.lines` differ from the sheet's lines
  with those groups in), the page shows no group, as today, and logs why.
- A song whose origin is not in `backing_vocals.ORIGINS` (movie subtitles) keeps today's rule:
  parentheses are cleaned away on save, since its regen never reads them.
- A box that holds only groups saves as a paren-only cue; a paren-only row typed with bare words
  becomes an ordinary line at that cue's time.
- The stale check and "Apply to identical lines" work on the lines as the page shows them,
  groups included.

## Commits

1. **`feat(edit-words): open and save a song's kept backing groups`.** `word_edit.py`,
   `library_tools.word_sheet`/`edit_words`: the sheet's rows carry kept groups (inline in their
   line, paren-only as rows in sheet order with their spans); `edited_srt` checks each box with
   its groups removed against the cleaning, refuses an unplaceable group as cleaned, and writes
   the text as typed. Tests: open/save round-trip keeps inline and paren-only groups and the
   saved sheet's `sheet_parens` places them; dropped groups gone; typed group saved; glued group
   refused; bundle with no backing record or mismatched gives today's lines; movie origin cleans
   parens.
2. **`feat(edit-words): page text for parentheses`.** `song_edit_words.html`: tip and cleaned
   note say parentheses are kept for backing vocals. ui-check run on a fake song with an inline
   and a paren-only kept group: opens with them, saves them.

Catalog regen after landing is a Haiku chore.

## Review

`/code-review medium d8fad277..HEAD` in a fresh Opus session, files `word_edit.py`,
`library_tools.py`, `song_edit_words.html` and their tests, with the production profile.

**Critical (fixed).** `word_edit.sheet_rows` handed the bundle's kept groups to `with_backing`
before the line-mismatch check. A recorded kept group the current sheet cannot place (`at` is
None, e.g. the new SRT's cue 0 is "love(oh)you") reached `_add_line` (`backing_vocals.py:248`,
None + int), so Edit words answered 500 from `word_sheet`. Fix: drop any recorded kept
(cue, group) that is not a placeable group of the current `sheet_parens` before `with_backing`;
the mismatch check then returns the plain lines and logs. Test:
`TestOpeningRows.test_a_kept_group_the_sheet_can_no_longer_place_adds_no_group`.

## GATE (Ken)

On Can't Stop The Feeling, open Edit words: the `(I can't stop the feeling)` rows show in
parentheses. Fix one word, save. After the regen, the same backing lines show on the TV.
