# Onset snap rebuild: first look

Model: Claude Opus reads the listen, then questions Ken and writes the spec.
Size: Large. Branch `onset_snap_rebuild`, off `dev` at `9ba403cd`. Log: `onset-snap-rebuild-log.md`.

**Goal.** Lines still light up early after the onset snap. Find a rule for the first word's start that
fixes them without making good lines late. This plan covers one listen (GATE L) and stops there;
the build is specified only if the listen passes.

**Status:** GATE L heard 2026-12-28 (log section 5): the rule was better on 19 of 20. Spot 19 is open,
its verdict contradicts itself. Next: Ken's answers to the questions below, then the spec. No code yet.

## The fault

The snap takes a line whose claimed start is loud as on time. Often the loud voice is the previous
line's held note. Its one way out needs whisper's word and a 10 dB rise to agree, and many true
starts have no such rise.

## Rulings (Ken, 2026-12-28)

1. **No new model.** CTC may check results offline on this box; it does not ship. (The same day he
   had dropped onset-only CTC, `archive/ctc_cue_align`.)
2. **Listen before any spec.**

Assumed, not yet put to Ken:

- The line-end snap stays as it is.
- Whole lines shifted early (SexyBack, Takedown) are a different fault and out of scope.

## The rule under test

For a line of two or more words, looking only between the claimed start and word 2:

1. Whisper heard the first word within 0.8 s of word 2: use whisper's time.
2. Otherwise: the strongest change of sound in the vocal stem (spectral, not only volume), favouring
   0.35 s before word 2.

Which lines the rule may touch (the trigger): GATE L supports **a first word of 0.8 s or more that
starts where the previous line ends, whatever whisper or CTC says about it**. Still open: lines whisper
does not hear (spot 19), and everything GATE L did not play (a gap before the line, word 2 under 0.8 s,
one-word lines, moves under 0.5 s, whisper hearing the word before the line's start).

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

## Next

Question Ken (spot 19; lines whisper does not hear; lines GATE L did not play; what counts as done;
whether a full regen follows), then write the spec with the replay check over the whole library.

Neither whisper nor CTC can judge that replay on these lines: Ken heard today's start as early on all 8
that whisper called on time and on 6 of the 7 that CTC did. The replay can count and list moves; whether
they are right takes a listen.

## Fixed facts

- **Read-only on `~/pikaraoke-songs`.** Outputs go to `~/pikaraoke-handmade/early-lines/`.
- `work/` there holds the scratch scripts and their data (lyric text, never committed). Run them from
  inside `work/` with the `pik` env. Order: `feat.py`, `flag.py`, `ctc.py` (GPU, 2 min), `final.py`,
  `sheet.py`, `listen.py`, `noctc.py`, `round2.py`. `listen.py` and `sheet.py` overwrite their outputs,
  and Ken's round 1 verdicts are in `listen.py`'s: do not rerun it.
- The rule's code is `rule()` in `round2.py` and `one()` in `noctc.py`.
