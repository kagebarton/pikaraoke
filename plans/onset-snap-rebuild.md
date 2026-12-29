# Onset snap rebuild: first look

Model: Claude Opus reads the listen, then questions Ken and writes the spec.
Size: Large. Branch `onset_snap_rebuild`, off `dev` at `9ba403cd`. Log: `onset-snap-rebuild-log.md`.

**Goal.** Lines still light up early after the onset snap. Find a rule for the first word's start that
fixes them without making good lines late. This plan covers one listen (GATE L) and stops there;
the build is specified only if the listen passes.

**Status:** GATE L passed 2026-12-28 (log section 5): the rule was better on 19 of 20, late on spot 19.
GATE M read 2026-12-28 (log section 7): better on 3 of 10, worse on 7, and no pause length where it
wins. Lines after a pause stay with today's snap. Next: question Ken, then the spec. No code yet.

## The fault

The snap takes a line whose claimed start is loud as on time. Often the loud voice is the previous
line's held note. Its one way out needs whisper's word and a 10 dB rise to agree, and many true
starts have no such rise.

## Rulings (Ken, 2026-12-28)

1. **No new model.** CTC may check results offline on this box; it does not ship. (The same day he
   had dropped onset-only CTC, `archive/ctc_cue_align`.)
2. **Listen before any spec.**
3. **Lines after a pause:** listen to them first (GATE M); the spec waits for it.
4. **Lines whisper does not hear: move them too.** The final listen gets extra spots from this group; it
   is dropped if they come out late.
5. **Done means** a blind A/B of 20 fresh spots from the real build's output, none from songs already
   judged, with at most 1 worse than today.

Assumed, not yet put to Ken:

- The line-end snap stays as it is.
- Whole lines shifted early (SexyBack, Takedown) are a different fault and out of scope.

## The rule under test

For a line of two or more words, looking only between the claimed start and word 2:

1. Whisper heard the first word within 0.8 s of word 2: use whisper's time.
2. Otherwise: the strongest change of sound in the vocal stem (spectral, not only volume), favouring
   0.35 s before word 2.

Which lines the rule may touch (the trigger): GATE L supports **a first word of 0.8 s or more that
starts where the previous line ends, whatever whisper or CTC says about it**, heard or not (ruling 4).
Lines after a pause are out (GATE M). Not played in GATE L and still open: word 2 under 0.8 s, one-word
lines, moves under 0.5 s, whisper hearing the word before the line's start, and lines that start before
the previous one ends (one spot only).

Known risk: a first word that really is held long comes out late (spot 19).

## GATE L: round 2 listen (Ken)

`~/pikaraoke-handmade/early-lines/round2/LISTEN.md`: 20 spots, shuffled A/B, today's karaoke against
the rule on that one line. Groups, not marked in the listening file:

- 5 spots that were "better but still early" in round 1.
- 8 long first words whisper hears on time.
- 4 whisper hears late and CTC calls on time.
- 3 whisper does not hear, with a break in the stem, that CTC calls on time.

`KEY.json` beside it says which letter is the rule and each spot's group. Open it only once every
verdict is in.

**How to read it** (proposed, Ken can change it):

- The 5 show whether the estimate is right.
- The other 15 set the trigger, group by group. A group where the rule makes lines late is left out of
  the trigger; one where today's start is early goes in.
- If the rule is late on the 5 as well, the estimate is wrong: stop and rethink.

## GATE M: round 3 listen (Ken)

`~/pikaraoke-handmade/early-lines/round3/LISTEN.md`: 10 spots after a pause, shuffled A/B as before: 4
after 0.15-0.5 s, 3 after 0.5-2 s, 3 after more than 2 s. Open `KEY.json` only once every verdict is in.
Read it by pause length: a length where today's start is right stays with today's snap.

## Next

After GATE M, question Ken on the rest (the kinds still open above; whether a full regen follows), then
write the spec with the replay check over the whole library.

Neither whisper nor CTC can judge that replay on these lines: Ken heard today's start as early on all 8
that whisper called on time and on 6 of the 7 that CTC did. The replay can count and list moves; whether
they are right takes a listen.

## Fixed facts

- **Read-only on `~/pikaraoke-songs`.** Outputs go to `~/pikaraoke-handmade/early-lines/`.
- `work/` there holds the scratch scripts and their data (lyric text, never committed). Run them from
  inside `work/` with the `pik` env. Order: `feat.py`, `flag.py`, `ctc.py` (GPU, 2 min), `final.py`,
  `sheet.py`, `listen.py`, `noctc.py`, `round2.py`, `round3.py`. `listen.py` and `sheet.py` overwrite their outputs,
  and Ken's round 1 verdicts are in `listen.py`'s: do not rerun it.
- The rule's code is `rule()` in `round2.py` and `one()` in `noctc.py`.
