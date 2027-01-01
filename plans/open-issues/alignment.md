# Open issues: Lyric alignment and timing

Part of `plans/open-issues.md`; the rules for entries are there.

## Edit words (on `Dev2027`)

Landed 2026-11-03 as `90c37f2`..`03dff3a`. Record: `plans/edit-words.md` on tag
`archive/edit_words`, its "Later (not scheduled)" list. GATE R ruled stop (row
18): no automatic Romanize suggestion; the probe `scripts/romanize_probe.py` and
its pick, `koroman`, are there if the question comes back.

- **"Play this line" on the Edit words page**: a button per line that plays the
  song from the line's start. Ken, 2026-11-02: a later phase, not scheduled. No
  admin page plays audio today, so it needs a route that serves the song's audio.
  Triage 2026-12-18: Medium, parked (feature).

Landed 2026-12-17 from branch `edit_words_backing`: the page shows the groups the
song shows now (inline in their line, a paren-only cue as a row of its own) and a
save keeps them as typed; a group the regen could never place comes back through the
Cleaned flow. Record: `plans/edit-words-backing.md` on tag `archive/edit_words_backing`.
Since 2026-12-22 an edited sheet's regen keeps every group, heard or not:
`plans/backing-hand-edit.md` on `archive/backing_hand_edit`.

## Backing vocal lines (on `Dev2027`)

Landed 2026-11-16 from branch `backing_vocal_lines`: a parenthetical group in a
caption or LRCLIB sheet ("(oh, oh)") is shown when the transcriber heard it in
its cue's window. An inline group joins its line, and a cue of only a group
becomes a line of its own, timed by the rescue's one-line retry. Genius and
custom songs show their parentheses too. Record: `plans/backing-vocal-lines.md`
on tag `archive/backing_vocal_lines` (the Phase 2 run logs and the GATE B
listening sheets are in its `plans/backing-vocal-lines/probes/`).

- **A group after a dialogue dash or song star is dropped as unplaced.**
  `srt_cues._group_at` gives up on a group when the text before it has no
  letter, which also catches a mark the cleaner removes ("- (hey) go",
  "* (oh) go"), where the group's place is the line's start. A group glued to
  the word before it ("Hello(oh), there") is dropped the same way, and a glued
  label is misread: in "OK:(oh)go", "OK:" cut off at the group reads as a
  speaker label, so the group lands before it. The letter check is a second,
  looser copy of the cleaner's own rule. None of the library's 261 kept groups
  is unplaced, and a dropped group leaves its line as it is today. Fix: place
  the group from the cleaner's own output, not a check before it (stage 2
  review, findings 4 and 9).
  Parked 2026-12-23 (Ken) until a later review shows a song with this glitch; then Medium,
  one refactor with the next entry (Ken 2026-12-18: waived from the pipeline rule; a library
  replay must show no output change, and one that does stops for Ken).
  Counted 2026-12-23 over 733 distinct sheets in `~/pikaraoke-songs`, old versions included:
  17 unplaced groups, all stage directions after a dash (13 in the Mulan movie subtitles, 3 in
  `regen_backups`, 1 in a custom sheet); no group glued to a word on both sides. If built,
  such a group ("love(oh)you", "OK:(oh)go") is dropped (Ken 2026-12-23).
- **The stage reads the sheet twice.** `srt_cues.sheet_parens` parses and
  cleans the sheet again after `cue_spans_from_srt` has, and works out again
  which cues are lines. Both use the same cleaning helpers, so their line ids
  agree today; a change to which cues count as lines in one and not the other
  would put inline groups into the wrong line with no error. Fix: one function
  that returns the lines, spans and groups from a single parse (stage 2
  review, finding 8).
  Parked 2026-12-23 with the entry above.

## First words on a held note (on `Dev2027`)

Landed 2026-12-29 (schema 13): a line that starts on the previous line's held note has
its first word moved to where it is sung. Record: `plans/onset-snap-rebuild.md` and its
`-log.md` on `archive/onset_snap_rebuild`.

- **A one-word line that starts on the previous line's end is left alone** (Ken
  2026-12-28). The rule places a first word from word 2, and there is none. 286 such
  lines in 109 songs; the library scan calls 68 of them, in 44 songs, early (counted
  2026-12-28, `~/pikaraoke-handmade/early-lines/work/`).
  Seen in: none named by ear.

- **Lines the rule leaves early.** The library scan (an automatic check, not Ken's ear)
  calls 857 lines early by 0.4 s or more in the 237 songs the build was replayed on. It
  moves 492 of them (321 timed by whisper, 171 guessed). Of the 365 left (counted
  2026-12-29 with `work/cover.py` on the build at `dce5d697`):

  | Left because | 0.4 s or more early | 1.0 s or more early |
  |---|---|---|
  | the line follows a pause (ruled: keeps today's start) | 58 | 12 |
  | word 2's time is itself a guess (ruled: not moved from) | 45 | 21 |
  | one word (entry above) | 86 | 34 |
  | word 2 starts within 0.8 s (ruled reach) | 98 | 3 |
  | other: no estimate the rule accepts | 78 | 16 |

  48 more of the scan's lines are in songs the replay could not reproduce. A guessed move
  can also land a little late (4 of 16 at GATE P).
  Seen in: none named by ear.
