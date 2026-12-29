# Onset snap rebuild: first words on the previous line's held note

Model: Claude Sonnet builds and lands. Claude Opus reviews and reads GATE N.
Size: Large. Branch `onset_snap_rebuild`, off `dev` at `9ba403cd`. Log: `onset-snap-rebuild-log.md`.

**Goal.** A line that starts on the previous line's held note lights up early. Move its first word to
where it is sung, and let the previous line's last word sweep for as long as the note is held.

**Status:** Phase 1 built and reviewed 2026-12-29 (`b47e3dbd`, `f83aa568`; fixes `9b0830a2`, `18ca914a`),
replay check in log sections 10 and 11. GATE N read 2026-12-29 (log section 13): main 5 worse of 20, so
nothing lands as built. Phase 2b built 2026-12-29 (`dce5d697`, log section 15). **GATE P passed 2026-12-29**
(log section 16): 1 worse of 16, 14 better, 1 same. The rule lands as built at `dce5d697`, guess included.
Phase 3 steps 2 and 3 done (log section 17): landed on `dev`,
not pushed. Step 4 done 2026-12-29 (log section 18): 237 songs re-timed. Step 5 done 2026-12-29 (log section 20):
the other 19 regenerated. Next: step 6, retire the branch (Sonnet).

## The fault

The snap takes a line whose claimed start is loud as on time. Often the loud voice is the previous
line's held note. Its one way out needs whisper's word and a 10 dB rise to agree, and many true
starts have no such rise.

## Rulings (Ken, 2026-12-28)

1. **No new model.** CTC may check results offline on this box; it does not ship.
2. **Lines after a pause keep today's start** (GATE M: the rule lost 7 of 10, at every pause length).
3. **Reach: only what he heard.** Word 2 at least 0.8 s after the start, and a move of at least 0.5 s.
4. **Lines whisper does not hear are moved too**, with extra spots in the final listen; dropped as a
   group if they come out late.
5. **Overlapping lines** (start before the previous line's end) are moved too, on the same terms.
6. **One-word lines are left alone** and logged in open issues.
7. **Onset step first, then the end snap, once each.** The previous line's last word then follows the
   held note into the room the move opened.
8. **Done means** GATE N, before landing: a blind A/B of 20 fresh spots from the real build's output,
   none from songs already judged, at most 1 worse than today; plus 4 spots for each doubtful group. A
   group with 2 or more worse is dropped and the rest ships.
9. **The library is re-timed once, by hand, from saved data**, with a schema bump. No new regen mode.

## Rulings (Ken, 2026-12-29, after the Opus review)

10. **Guessed times are not moved from.** A filled line (`cue_align_fill`), or a line whose word 2 was
    guessed, is left alone (18 and 41 moves). This covers the joint route's made-up times too: LRCLIB
    fill lines and words the matcher interpolated.
11. **After a line without words, only the touching test counts**, not "voice runs on" (Over The Moon
    line 32: the voice "ran on" 7 s across two unplaced lines).
12. **Lines today's snap moved on a heard word (`heard_snaps`) are not skipped.** Their 21 moves stay and
    are a fourth doubtful group in GATE N, 4 spots (36 in all), taken out of main and ahead of the other
    groups. 2 or more worse drops it.
13. **No sung-level floor** on the line being moved: it would undo round 2 spot 13.
14. **GATE N's listen sheet is a private artifact, not a `LISTEN.md`** (Phase 2).

## Rulings (Ken, 2026-12-29, after GATE N)

All 11 losses were guessed moves that came out late; the 11 whisper-timed moves all won.

15. **Whisper-timed moves stay as built**, and land whatever GATE P says.
16. **Guessed moves are kept only where they are big**: the guess is 1 s or more after the start, and the word
    is placed 0.25 s before the guess (log section 14). None on the kinds of line that failed GATE N or were
    never heard with a guess: moved by today's snap on a heard word, overlapping, or heard by whisper over
    0.25 s early. Narrows rulings 3, 4, 5 and 12 for guesses only.
17. **GATE P**: 16 new spots, all guessed moves, blind. At most 3 worse than today passes. 4 or more: the
    guess is deleted and the whisper-timed moves land alone. No third try without Ken.
18. **When both starts are wrong, the early one is better.**

Assumed; Ken can overrule:

- The end snap's own code does not change what it does; it only has more room.
- Whole lines shifted early (SexyBack, Takedown's block) are a different fault, out of scope.
- The Chinese route does not get the rule. It has no whisper words and was never listened to.
- "Lines whisper heard before the line starts" are the third doubtful group (none played yet).
- The rule reads the stem the snap reads. The tests always read the plain vocal stem; this differs only
  on the 5 songs timed from a de-reverbed one.
- A song Ken pinned (`alignment_debug/<stem>.restored`) is not re-timed.

## The rule

It runs inside the onset step, line by line in order, on each line's start **after** today's snap has
had its say. The previous line is the last one before it that has words, already final.

**Which lines.** All of:

- two or more words, and a previous line exists;
- word 2 starts at least 0.8 s after the line's start;
- word 2's time is not a guess (2026-12-29). Both routes mark `guessed` on every word whose start was
  made up: filled lines, words the aligner dropped or the matcher missed;
- the line starts where the previous one ends: no more than 0.15 s after its end (before its end
  counts), **or** the previous line's voice runs on to this start. "Runs on" is the end snap's own test
  for a last word stretched to its bound (still near sung level at its claimed end, no release before
  `NEXT_LINE_GAP_S` short of this start, and at least `MIN_SHIFT_S` of room, without which the end snap
  stretches nothing). Share that code; do not copy it. When lines without words lie between the two,
  "runs on" is not tried (2026-12-29): only the 0.15 s test.

The second half matters: about 1 in 5 of the lines touch only because the end snap later stretches the
previous one, GATE L spots 1 and 13 among them.

**Where to.** Seconds after the line's start; D is word 2's.

1. Whisper's time for the first word, if whisper heard it and D minus that time is at most 0.8.
2. Otherwise the guess: the strongest change of sound between max(0.15, D - 1.0) and D - 0.1, weighted by a
   bell curve centred on D - 0.35 with a 0.25 s width. Phase 2b adds: only on the lines ruling 16 allows,
   only if it is at least 1.0, and the word goes 0.25 s before it.

**Move only if** whisper's time is at least 0.5, or the guess at least 1.0, and either is at most D - 0.1. Anything else leaves the line as today's
snap had it. Word 1's end follows `_moved_line`.

**Whisper's time** comes from matching the whole song's shown words to the heard words in order, penalised
by distance in time: `match()` in `work/flag.py`. It is not `_heard_near`, which looks at one word alone.

**Change of sound** is `flux()` in `work/noctc.py`: 16 kHz mono, 512-sample windows every 10 ms, 32 log
bands from 100 to 7500 Hz in dB, floored 60 dB under the loudest band in the excerpt; at each point the mean
absolute difference between the 6 frames before and the 6 after. The excerpt runs from 0.5 s before the
start to 0.6 s after word 2, and the floor depends on it, so keep it.

Known risk: a first word that really is held long comes out late (GATE L spot 19).

## Phase 1: build (Sonnet)

1. **Refactor**, no change in output: the stem is decoded once and gives both samples and envelope; the
   end snap's "voice runs to the bound" test becomes a helper both steps call.
2. **Feature**, with its tests and the bundle change:
   - The rule in its own module beside `onset_snap.py` (that file is long already), called from
     `snap_line_onsets`. It runs only when the caller asks for it, so the Chinese route does not, and
     so the replay can turn it off.
   - Bundle stats: a list of the rule's moves (`line_id`, `shift_s`, and which of the two estimates set
     it), apart from `snaps` and `heard_snaps`, whose invariants still hold.
   - `SCHEMA_VERSION` 13, with a header entry saying which lines move and that ends stretch after them.
   - `onset_snap.py`'s docstrings, which say a loud start is on time unless whisper agrees with a rise.

Tests: each trigger condition on both sides of its limit; the runs-on case; both estimates; each reason
not to move; an unheard first word; a repeated first word; the first line; a previous line without words;
the previous last word stretching into the room; the Chinese route unchanged; a stem that will not decode.

**Replay check**, scripts in `work/`, not committed. Log section 8 has the replay that works: with the rule
off, 237 of 248 caption-timed songs give exactly today's `.ass`. On those 237:

- With the rule off the refactor still gives the same 237 files.
- With it on, the only changed lines are the rule's moves and lines just before one. List anything else.
- Compare the moves with `rule()` in `round2.py`: expect the same lines (log section 8 lost 3 of 1578 to
  the order) and starts within 0.03 s. Explain every line outside that before going on.

Neither whisper nor CTC can judge these lines: both called starts on time that Ken heard as early. The
replay counts moves; only a listen says whether they are right.

**Review**, a fresh Opus session, before GATE N is built:
`/code-review high <Phase 1 range>` naming the onset modules, "The rule" above, the log's Guessed lines,
the production profile, and 3 finder angles (correctness, simplicity, robustness). Fix, then rerun the
replay check.

## Phase 2: GATE N, the final listen

Sonnet builds the files in `~/pikaraoke-handmade/early-lines/final/` (the `.ass` pairs and `KEY.json`) and
the listen sheet: 36 spots, shuffled A/B, one spot a song. Songs from rounds 1 to 3 are out (43; the seeds
and keys are in `round2.py` and `round3.py`). Draw only from the 237 songs.

A move counts in the first group it matches, top down (2026-12-29; `work/groups.py` counts them):

| Group | Spots | Moves | Songs not judged yet |
|---|---|---|---|
| today's snap moved the line on a heard word (`heard_snaps`) | 4 | 21 | 17 |
| starts over 0.15 s before the previous line's end | 4 | 113 | 69 |
| whisper does not hear the first word | 4 | 333 | 120 |
| whisper hears the first word over 0.25 s before the line's start | 4 | 75 | 48 |
| main: none of these | 20 | 855 | 170 |

- A and B are whole files: today's `.ass`, and the build's from the replay. Both changes play together.
- Quote the line and the one before it. Start the clip 3 s before the earlier line's last word.

**The sheet** (ruling 14) is a private artifact:

- A card per spot, with copy buttons for the A and the B VLC command.
- Answer buttons, saved in the artifact's database. For each letter: how the first word starts (early, on
  time, late) and whether the word held before it ends too soon, right or too late. Then "Better": A, B or
  same.
- **No key, group or A/B hint anywhere in the page or its data.** The `.ass` files and `KEY.json` stay on
  disk.

**Reading it** (Opus, once all 36 are answered; "same" is not worse):

- Main: at most 1 worse passes. 2 or more: stop and take it to Ken; nothing lands.
- Each group of 4: 2 or more worse drops that group from the rule.
- If first words are right but held words run too long, that is ruling 7 failing, not the rule: ask Ken.

## Phase 2b: the narrower guess, and GATE P (Sonnet)

1. **Code**, one commit with its tests, in `held_note_onsets.py` and `_move_off_held_notes`. The guess is
   tried only when all hold; otherwise the line stays as today's snap had it:
   - the line is not in `heard_snaps`;
   - it starts no more than 0.15 s before the previous line's end;
   - whisper did not hear its first word more than 0.25 s before the start (unheard is fine);
   - the raw guess is at least 1.0 s after the start. The 0.25 s comes off after this test.

   Whisper-timed moves do not change. `by` and `shift_s` keep their meaning; `shift_s` is the real move, so a
   guessed one is at least 0.75. Update the schema 13 header entry; 13 has not shipped, so no new number.
   Tests: each condition on both sides of its limit, and the 0.25 s placement.
2. **Replay**: `replay_build.py on` overwrites `build.json`; the GATE N build is kept as
   `build_18ca914a.json`. Expect the same 237 songs with the rule off, 393 whisper-timed moves with unchanged
   times, and about 483 guessed ones (314 main, 169 unheard), each 0.25 s earlier than in the old build.
   Explain every line outside that; a dropped move can change the line after it.
3. **GATE P files**: a new `work/gate_p.py` from `gate_n.py`, writing to `final2/`. Never write to `final/`.
   Draw 10 main and 6 unheard spots, all `by` sound, one a song, none from songs judged in rounds 1 to 3 or
   GATE N (`final/KEY.json`). About 113 songs qualify. A and B as before.
4. **Sheet**: a new private artifact from `gate_sheet.html`, same answers, plus an optional note per spot. No
   key, group or hint in it. Leave the GATE N sheet alone.
5. Log it with the Guessed line, commit, stop. Self-Review covers the code commit.

**Reading it** (Opus, all 16 answered). First, without telling Ken which side is the build, list the spots
whose answers clash with each other or with the two files' times, and let him redo them. Then score by
ruling 17; "same" is not worse.

## Phase 3: land, then re-time the library

1. If GATE P failed, delete the guess: the change of sound, its constants and tests, `by`, and the `samples`
   plumbing if nothing else uses it. Rerun the replay check: only the 393 whisper-timed moves remain.
2. Open issues, `alignment.md`: one-word lines that start on the previous line's end (286 in 109 songs, 68
   in 44 songs called early by the scan; no word 2 to measure from). Add the early lines the final rule leaves, with
   counts from `work/cover.py`. Check the early-line entries in
   `alignment-parked.md` against the replay and note the ones fixed.
3. Land on `dev` per `feature-process`.
4. **Re-time once, on Ken's go**, with nothing processing. A script in `work/`, not committed, dry run first:
   - Skip every pinned song. **`write_bundle` deletes the pin, and these `.ass` files hold hand-made
     translations** (37 songs: all 28 Chinese ones and 9 others).
   - Re-time a song only if its replay with the rule off equals its `.ass` exactly (237 songs).
   - Back those songs up first with `library_regen.backup_text_folders`, so Restore can undo it.
   - Write the `.ass`, and the bundle with schema 13, a new `captured_at`, line times, edge-snap stats and
     output summary. Leave everything else in the bundle as it was.
   - Check after: every pin and pinned `.ass` byte-identical to before, 237 bundles at 13.
5. The other 19 songs (10 caption-timed that do not replay exactly, 9 timed by the joint route) show as
   behind. They need the normal regen, about 50 min of GPU, on Ken's go.
6. Retire the branch.

## Fixed facts

- **Read-only on `~/pikaraoke-songs`** until Phase 3 step 4. Outputs go to `~/pikaraoke-handmade/early-lines/`.
- `work/` there holds the scratch scripts and their data (lyric text, never committed). Run them from
  inside `work/` with the `pik` env. Do not rerun `listen.py`, `sheet.py`, `gate_n.py` or `gate_p.py`: they make or overwrite a gate's
  outputs, and Ken's round 1 verdicts are in `listen.py`'s.
- The rule as tested is `rule()` in `round2.py`, which calls `one()` in `noctc.py`. `replay.py` was the
  spec's replay; `replay_build.py` is the build's, and writes `build.json` with both `.ass` texts for a listen.
  `build.json` is now Phase 2b's; `build_18ca914a.json` is what GATE N played.
  The build before the review's fixes is kept as `build_f83aa568.json`; `diff_builds.py` compares the two.
- Counts are from 2026-12-28 and the library grows: recount, don't trust them.
