# An edited sheet's backing groups always stay

Model: Claude Sonnet 5.6 builds; Claude Opus 5.6 reviews. Size: Medium (Ken waived the pipeline rule).

Branch `backing_hand_edit` from `dev` 743abed8, worktree `/home/ken/pikaraoke-backing`. Open issue:
`plans/open-issues/alignment.md`, "Editing a word inside a group kept only by consistency drops it".

**Problem.** Can't Stop The Feeling: Ken changed two `(I can't stop the feeling)` rows to
`(I can't stop the feelin')` on Edit words. The regen judged the new text, heard nothing in those
windows, matched no repeat, and dropped both from the TV and from the page.

## Rulings (Ken, 2026-12-22)

1. **Every group in an edited sheet stays**, on this regen and every later one, whether or not it was
   the one he changed. A save writes only groups the TV was showing plus what he typed, so there is
   nothing in the sheet he has not seen. No per-group mark. This replaces "unedited groups are still
   judged" (same day) and ruling 2 of `plans/edit-words-backing.md` on `archive/edit_words_backing`.
   To remove a group, clear it on the page.
2. **Always includes the other two drops:** a group that opens with a quote mark (`quote`), and a
   group-only row over another line's time (`overlap`), even though both lines can then be lit at once.
3. **Captions and LRCLIB timing only.** Movie subtitles still clean parentheses away on save. Chinese
   songs are unchanged; their silent drop is logged as an open issue.
4. **Check:** the regen plus one inline test (GATE below).

## Assumptions (Ken may overrule)

- Unedited sheets (captions, `.lrclib.srt`, `.lrclib-auto.srt`) are judged exactly as today.
- A group with no word in it, `(...)`, is still dropped: there is nothing to time.
- No schema bump: no song becomes "behind". An edited song changes only when it is regenerated.
- An unheard group inside a line is aligned with its line, like any kept group. If it pulls the lead
  words off, that is a finding for the gate, not something to build around now.
- A group-only row kept only as `edited` (nothing heard for it) is shown on its cue and never
  looked for elsewhere. The rescue also leaves it out of the heard match and the runs of
  identical lines, so a row repeating its lead cannot take the lead's heard words or split a
  run: the other lines are matched as without it. A row with a group kept on evidence, and a
  group inside a line, behave as before.

## Commits

1. **`feat(cue-align): keep every backing group of an edited sheet`**
   - `backing_vocals.judge(..., keep_all: bool = False)`: judge as today, then turn each `quote`,
     `not_heard` or `overlap` verdict into a new kept verdict, `edited`, when the group has a word
     (`_tokens`) and a place (`at is not None`). Groups that pass on evidence keep their own verdict,
     so the bundle still says which were heard. Add `edited` to `KEPT_VERDICTS`; Edit words then
     shows these groups with no change of its own.
   - `cue_align.align_song(..., keep_all_parens: bool = False)` passes it on. `lyric_align.py` sets it
     from `library_regen.is_edited(lyrics_path)`, imported inside the function (`library_regen`
     imports this stage; `lyrics_fetch.py` does the same).
   - Docs that go stale: `judge`, `align_song`, the `KEPT_VERDICTS` comment, `word_edit.py`'s module
     docstring ("the regen judges them afresh"), the verdict list in `alignment_capture.py`.
   - Tests: with `keep_all`, unheard, quoted and overlapping groups come back `edited`, a heard one
     stays `heard`, `(...)` and an unplaced group stay dropped; without it, today's verdicts. Stage:
     the same sheet as `.caption-edited.srt` keeps an unheard group and as a plain caption drops it.
     Edit words: a bundle with an `edited` verdict opens with that group shown.
2. **`feat(edit-words): say that parentheses always show`**
   - `song_edit_words.html` tip (the `keeps_groups` branch) says "the song shows it only where it is
     sung", now false. New text: parentheses are kept for backing vocals and always shown; clear them
     to remove them.
   - `plans/open-issues/alignment.md`: delete the entry, correct the "for the next regen to judge
     again" line above it. `plans/open-issues.md`: mark Next work item 3 done. `pipeline.md`, Chinese
     timing: log that Edit words accepts a typed group on a Chinese song's caption or LRCLIB sheet
     and the regen drops it silently (candidate: clean it away on save, as for movies).

Run tests from the worktree with `python -m pytest`, so it imports this copy. The changed tip text
needs a catalog regen after landing (Haiku chore).

## Review

`/code-review medium 743abed8..HEAD` in a fresh Opus session, with the production profile.

## GATE (Ken, on the GPU box)

1. Can't Stop The Feeling: Regenerate, no edit first. Both `(I can't stop the feelin')` rows show on
   the TV and on Edit words. If they do not, the sheet was saved again after they vanished: Repair
   from the caption, make the edit again, and look again.
2. Any caption or LRCLIB song with a group inside a line: change the group to words that are not
   sung, save. The group shows, and the rest of that line still lands on the singing.

## Gate result (Ken, 2026-12-22, GPU box)

Passed. The edits show on the TV and on Edit words. The Price Tag line with made-up words lands on
time; the made-up words rush.
