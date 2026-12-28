# CTC inside cue align: first look

Model: Claude Sonnet (builds Phase 1); Claude Opus reads the gate.
Size: Large. Branch `ctc_cue_align`, off `dev` at `9ba403cd`. Log: `ctc-cue-align-log.md`.

**Goal.** Find out whether CTC should replace whisper as the word aligner on songs with captions or
LRCLIB timing. Whisper stays the transcriber. This plan covers a 6-song first look and stops there;
the full set is specified only if the first look passes.

**Status:** GATE F failed 2026-12-28 on ruling 5. Whisper beat both CTC versions at all six Mirrors
spots, and the bar needs a CTC version at least as good on all three overlap songs, so the four songs
not heard cannot change it. CTC is closed as cue align's word aligner.

**Onsets, Ken's real aim:** a listen of eight late-start spots on the three repeat songs followed.
Whisper was better at three, CTC clearly started a line better at one (Into the Unknown 0:25).
**Ken's ruling 2026-12-28:** the narrower idea (whisper places, CTC corrects starts) is dropped too.

Nothing lands on `dev`; the branch is retired as `archive/ctc_cue_align`.

## Why again

July 2026 (S-C, `archive/edge_snap_refine:plans/route-srt.md`): over 16 songs CTC guessed fewer lines
and overlapped less on average, and Ken heard tighter words. It was closed on Mirrors (worst overlap
2.6 s against 0.8 s) and on his ear: it struggled where voices overlap. Since then cue align has
gained the one-line rescue with windows that follow the singing, the check against the
transcriber's words, and backing echoes as lines of their own.

## Rulings (Ken, 2026-12-28)

1. **The aim is to replace whisper** on the cue route if CTC is better, so it must not hurt songs that
   are fine today. That is checked in the full set, not here.
2. **Six songs first:** three with overlapping voices (Mirrors, ZAYN's A Whole New World, Will I) and
   three with late repeats (Baby One More Time, Into the Unknown, King of Anything).
3. **Two CTC versions against today's whisper:** the plain swap, and the swap with CTC's confidence
   sending a line to the rescue. "Time every line alone" is out: the rescue already does that
   for lines it finds bad.
4. **Blind listen** in VLC at chosen spots, up to about 6 a song.
5. **The bar:** one CTC version is at least as good as whisper on all three overlap songs and better on
   at least two of the three repeat songs. Otherwise CTC is closed for cue align again.
6. **This goes before the Chinese line windows plan** (`chinese_second_pass`, untouched).

Assumed, not objected to:

- The CTC model is July's (`torchaudio.pipelines.MMS_FA`, already in the torch hub cache).
- The edge snaps run on every arm, as in production.
- Songs whose fault is not the aligner's are not tested: wrong lyrics, a crawling last line, the
  joint route.

## Fixed facts

- **Read-only on `~/pikaraoke-songs`.** Outputs go to `~/pikaraoke-handmade/ctc-cue/`.
- Video ids: `uuZE_IRwLNI` Mirrors, `rg_zwK_sSEY` ZAYN, `Rent (2005) - Will I` (no id), `C-u5WLJ9Yk4`
  Baby One More Time, `mzhv_dg_UBA` Into the Unknown, `eR7-AUmiNcA` King of Anything.
- The bundles came from the Windows box in November, with backslashes in `lyrics.source_path`. They
  give the sheet and its origin; they are not the baseline.
- Close the app before a GPU run. Whisper and the CTC model are never loaded together. Leave
  15 minutes between long GPU runs.

## The three arms

**Shared by all three, so that only the aligner differs:** the stem, the sheet, cue spans and parens
(loaded as `LyricAlignStage` loads them: `_load_lyrics`, `_sheet_parens`, `is_edited`), one saved
whisper transcript per song from today's code (after the de-reverb gate), the envelope,
`cue_align.align_song`, `snap_line_edges` with the stage's arguments, `show_parens`, `generate_ass`.

- **W, whisper today.** `align_song` with the stage's own `_slice_align` (align and refine).
- **P, plain swap.** `align_song` with the CTC `slice_align` below. No change to `cue_align.py`.
- **C, swap with confidence.** P, plus the rescue change below.

### The CTC `slice_align`

- The model hears the song once. Reuse `decode_16k_mono`, `chunked_emission` and `unit_spans` from
  `ctc_align_worker.py`: 0.02 s a frame, blank 0, the model's own dictionary. Keep the emission and
  cut `[t0, t1]` from it by frame.
- Words are split on whitespace. For the model, a word is lower-cased, accents folded, curly
  apostrophes straightened, everything outside a-z and `'` dropped. A word with nothing left (digits)
  is not sent and is missing from the answer, as when whisper drops a word. Log every one.
- **A word shorter than 0.1 s is stretched to 0.1 s, or to the next word's start if that is sooner.**
  CTC marks a letter in one or a few 0.02 s frames, so "I" and "a" can come back shorter than cue
  align's 0.05 s failure mark and send good lines to the rescue. Words really crammed together
  still come out short, which keeps the mark's meaning. All other word ends are CTC's own.
- A window with too few frames for its letters answers None.

### The rescue change (arm C)

`_Rescue.process` returns a placed line with all its words timed without looking further. CTC times
every word even when guessing, so a displaced line can pass.

- Words may carry a `score` (`unit_spans` gives it). `split_section_to_lines` and
  `_line_from_realigned` keep it when it is there. A line's score is the mean over its words.
- `align_song` and `repace_bad_lines` take `min_score: float | None = None`. With None, nothing
  changes for any caller.
- **Unsure** = placed, all words timed, score under `min_score`, and not confirmed by the transcriber
  (`_Rescue.confirmed`). An unsure line goes to the rescue like a partial one: the heard-aimed try
  first where it applies, then the cue-aimed one.
- A retry replaces an unsure line only if it passes today's checks and its score is higher by at least
  0.05. The "times more words" test does not apply to an unsure line. Otherwise the line stays.
- Record `unsure_line_ids` and `unsure_kept_line_ids` in the rescue stats when `min_score` is given.

**The cutoff, fixed before Ken listens, one for all songs:** over arm P's lines on the six songs, take
those the transcriber confirms; `min_score` is their 10th percentile. The 0.05 margin is a
starting value. Neither is changed after seeing any song's timing.

## Phase 1: build, run, listening sheet

`scripts/ctc_cue/first_look.py`, with steps that can be run one at a time:

1. `whisper`: transcribe and arm W for all six. Save the transcript and line objects as JSON.
2. `ctc`: emissions, arm P, the cutoff, arm C.
3. `sheet`: the `.ass` files and the listening sheet. CPU only.

**Tests:** the rescue change in `test_cue_align.py` (None changes nothing; an unsure line takes a surer
retry; keeps itself against one that is not surer; a confirmed line is left alone), and the short-word
rule and the untimed-word rule of the CTC `slice_align`.

**Log per song and arm:** sections, lines filled, re-aligned, crammed, unsure and kept; words guessed;
words not sent; aligner failures; worst overlap and every overlap over 0.5 s. Also:

- P: how many lines the rescue acted on, and why (missing words, short words, a gap, out of span).
- Line starts at the logged fault times, for all arms, beside the stem and cue columns of the table
  under "Late repeats" in `plans/open-issues/alignment-parked.md`.
- W against the library's current `.ass`: how many line starts differ by more than 0.3 s.
- Seconds per song: W's aligns with refine; CTC's emission and aligns; loading and unloading each
  model. A replacement would swap the two models on the card for every song.

**Listening sheet** in `~/pikaraoke-handmade/ctc-cue/first-look/`:

- Per song, `A.ass`, `B.ass`, `C.ass` in random order; the order goes in `KEY.txt`, which `LISTEN.md`
  tells Ken not to open. If two arms are the same to within 0.05 s throughout a song, give two files
  and say so.
- Up to 6 spots a song. First the faults Ken has named: Baby One More Time 0:28, 0:38, 2:22; Into the
  Unknown 0:25, 1:43, 2:50 to 3:05; King of Anything 0:00, 2:19; ZAYN's six overlapping caption pairs
  (lines 24, 26, 28, 32, 43, 45), grouped where close. Then the places the arms differ most.
- Each spot: m:ss, the words, and one VLC command per file with `--start-time` and `--stop-time`
  (`_play` in `scripts/zh_build/end_snap_listen.py`). Answer line: best to worst, ties allowed.
- Each song ends with one overall ranking. The bar is read from that.
- Nothing in `LISTEN.md` says which arm a file is, the numbers included.

**Stop and call Opus before Ken listens if** a CTC arm fails on more than 1 section in 10, arm C never
differs from arm P, or arm W differs from the library by over 1 s on more than a tenth of a song's
lines and the log can't say why.

Commits: (1) the rescue change with its tests; (2) the script with its tests; (3) the log entry.

## GATE F: Ken's listen

Ken fills in `LISTEN.md`; Opus opens `KEY.txt` and reads ruling 5.

- **Pass:** Opus specifies Phase 2 here, the full set: the other 13 songs with logged faults or
  overlaps, and 3 that are fine today.
- **Fail:** CTC is closed for cue align, with this log as the record. Nothing lands on `dev` and the
  branch is retired as `archive/ctc_cue_align`.
- **Split** (P passes one half of the bar and C the other): that is a fail by ruling 5. Opus says so
  and puts any case for going on to Ken.

## If it ever ships

Not this plan's work, but it decides whether a pass is worth much: the per-song model swap on a 6 GB
card, the edge snaps (tuned to whisper starting words early), non-English lyrics on the cue route,
and the model's licence.
