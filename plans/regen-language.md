Model: Claude Sonnet 5.5 (executor, every phase). Plan written by Claude Opus 5.5, 2026-12-14.

# Regen language: the Chinese language moves into Regenerate, and transcription closes

**Goal.** Two changes on one branch, as Ken asked (2026-12-14):

1. **Song Info.** A Chinese song's Mandarin / Cantonese choice leaves the Picks card, where two
   bare 30 px buttons retimed the song on one tap. The Picks row only shows the language, and
   the choice moves into a Regenerate panel with the reference toggle. The Alignment tab says
   "character by character" for a Chinese song.
2. **Transcription closes everywhere.** It went from the download dialog (`1faa8b5c`, 11-17) and
   from the pick list (`bilibili_download` Phase 4). What's left goes: Song Repair's "No lyrics
   (transcribe)", the bulk run's Transcribe pick, and every pipeline fallback to transcription.
   A song that reaches a dead end is listed for a lyrics pick instead.

Success: the ui-check runs in Phase 3 pass, the suite passes, and no code path that writes
lyrics transcribes any more.

**Branch** `regen_language`, off `dev` at `f99c6634`, worktree `.claude/worktrees/regen_language`.
Run the app and the tests from the worktree (memory: symlink `models/` first).

**Mockup** (ratified by Ken 2026-12-14): canvas `e16a52aa-61f8-465c-a90f-4201a7625115`
(https://claude.ai/artifact/UqSmMqyTtJtDM23WhVUEmJ). Boards: `Main.dc.html` (as built, for
comparison), `SongInfoZhRegen.dc.html` (the target, interactive), `SongInfoZhAlignment.dc.html`
(the wording). The blue note beside them is the spec in prose.

## Ken's rulings (2026-12-14)

1. **The language is changed in Regenerate, not on the Picks card.** The Picks row shows the
   language with an (i) next to the **Language** label (not next to the value). For a Chinese
   song, Regenerate opens a panel under the button row: "Language of the song" with its own (i),
   the `.sr-toggle` with the current language picked, a filled grey go button and a Cancel
   outline. The same language gives a plain regen (label "Regenerate"); the other language
   relabels the button "Retime in Mandarin" / "Retime in Cantonese". The panel is the confirm.
   Every explanation sits in an (i), never in a grey line. Regenerate is blue while the panel is
   open. Other songs keep the one-tap Regenerate.
2. **A Chinese song with no language set**: nothing preselected, the go button off until a
   language is picked (as the download dialog does).
3. **Song Repair's Chinese handling goes in the LRCLIB branch, not this one.** That feature
   changes which sources a Chinese song can have (Genius, LRCLIB, custom, plus the language
   toggle). Here Song Repair only loses its transcribe option.
4. **Transcribed library songs are ignored.** The library has none (checked 12-14: 259 songs,
   all `current`), and once transcription is closed no new one can appear. No handling, no
   migration. Code that only displays the `no_lyrics` category stays as it is.
5. **A dead end is listed for a pick.** Where the pipeline used to fall back to transcription,
   the job stops with no karaoke file and the song joins the pick list, as the Chinese stop does
   today. One exception, my reading (flagged to Ken): a Genius pick the admin already made that
   Genius doesn't return, with no caption to fall back to, **fails** with "Genius didn't return
   the lyrics picked for this song. Retry when Genius answers." Listing it again would ask for
   the same pick. The Chinese route already does this.
6. **The bulk run's pick pass keeps Skip only.** No custom option there.
7. **Custom lyrics is the only way out** for a song with no caption, Genius page or LRCLIB match.
   No "backing track only" pick.
8. **Order:** this branch, then LRCLIB as a lyric pick (`plans/open-issues.md`), which takes
   ruling 3.

## Invariants

- No route, worker or plan that writes a song's lyrics transcribes. Whisper's internal
  transcription for alignment (the joint route's heard words, `Phase.TRANSCRIBE` inside
  alignment, `transcribe_words`) is untouched: it is how lyrics are timed, not a lyric source.
- `set_language` and `/song_info/language` keep their server behaviour (validation, the
  list-for-pick branch); only the page that calls them changes.
- Tests: mocked I/O, real `EventSystem` and `PreferenceManager`. One catalog regen, its own
  commit, at the end (Phase 3).

## Phases

| # | What | Where | Model | Review |
|---|------|-------|-------|--------|
| 0 | the boards into the UI reference | canvas | Sonnet | none |
| 1 | close transcription (pipeline, tools, pages) | VM | Sonnet | `/code-review` after 1.3 |
| 2 | Song Info: the language in Regenerate; Alignment wording | VM | Sonnet | Self-Review |
| 3 | catalogs, ui-check, landing prep | VM | Sonnet | none |
| R | GATE R: Ken's checks on his phone | production box | Ken | findings fixed or logged |

Proceed between phases 0-3 without stopping (nothing in them is Ken's), committing and logging at each
boundary.

### Phase 0 — the boards into the UI reference

As `chinese-timing-build.md` 8.1 did: `copy_file` `SongInfoZhRegen.dc.html` and
`SongInfoZhAlignment.dc.html` from the mockup canvas into the Phone UI reference
(`c524b8e6-c9ec-42ea-bb1d-20a7a3dd6489`) as `SongInfoZhRegen.dc.html` and
`SongInfoZhAlignment.dc.html`. Add a `title1` note ("Song Info for a Chinese song
(regen_language)") and a blue note to `project/canvas.json`: the mockup's `zhRevNote` text with the
"As built" paragraph dropped and the first line "Proposed, not built (regen_language, ratified by
Ken 2026-12-14)". Use the usual layout (title ~300 px above a row of 390 px boards 470 px apart, the
520 px note to the right) in free space under the Info section's row, covering nothing. Not the
as-built `Main.dc.html` (memory: reference keeps no "before" boards). Then delete the mockup
canvas. No commit.

### Phase 1 — close transcription

**1.0 Census** (no commit, Results log only). List every hit of
`grep -rniE "transcri|\"raw\"|mode.*raw" pikaraoke --include=*.py --include=*.html --include=*.js`
outside `translations/`, each tagged **route** (transcription as a lyric source: remove) or
**align** (whisper hearing words to time given lyrics: keep). Expected route hits are below; any
other route hit goes into 1.1-1.3, and a hit you can't tag stops the phase for Opus.

**1.1 The stop.** `refactor(pipeline): one pick-needed stop, with a reason`.

- `pipeline/context.py`: `ChinesePickNeeded` becomes `PickNeeded(reason: str, detail: str)`,
  `reason` one of `NEEDS_PICK_REASONS` (`lib/library_tools.py:168`). Every current raise passes
  `"chinese"`.
- `processing_manager.py:790`: catch `PickNeeded`, emit `"pick_needed"` with
  `(song_path, reason)`.
- `library_tools.py`: `_on_chinese_pick_needed` becomes `_on_pick_needed(song_path, reason)`,
  same source logic, lists with the given reason. Rename the subscription at line 447.
- Tests follow the rename; one new test: a `PickNeeded("no_caption", …)` from the orchestrator
  lists the song with reason `no_caption` and emits `needs_pick`.

**1.2 The pipeline.** `feat(pipeline): no lyrics means a pick, never a transcription`.

- `stages/lyrics_fetch.py`:
  - Delete branch b (the `"raw"` choice). An old `raw` choice file left on disk is then read as no
    choice: branch c handles it.
  - Branch b2 (caption picked, none on disk) and branch c (no caption): raise
    `PickNeeded("no_caption", …)`. Exception (ruling 5): if branch a's Genius fetch raised
    `GeniusUnavailable` and no caption exists, raise the existing `RuntimeError` ("Genius didn't
    return the lyrics picked for this song. Retry when Genius answers."), now for every
    language, not only Chinese. With a caption on disk, falling through to it stays as it is.
  - Docstring: drop branch b and the "will transcribe" lines.
- `stages/lyric_align.py`: delete transcription mode (the `else` from line ~256) and the
  `lyric_method = "transcribe"` branch. If `lyrics_path` is None on entry (an override or a regen
  plan that brings none), raise `PickNeeded("no_caption", "no lyrics to time")` as the
  last guard. Update the module docstring.
- `pipeline/workers/whisper_worker.py`: delete the `transcribe_refine` command, its
  `_do_transcribe_refine` and the client method, **only if** 1.0 found no other caller. The
  alignment calls (`transcribe` inside alignment) stay.
- `lib/library_regen.py`: delete the `transcribe` plan kind (docstring line 109, the
  `return None, None` "transcribe: no lyrics, no lyric stage" path at ~937). The sidecar path's
  `GeniusUnavailable` ("transcribing instead", ~918) raises the same `RuntimeError` as 1.2's
  fetch. `finish_regen_job`'s transcribe branch (~1260-1270) goes: no run sets
  `lyric_method == "transcribe"` any more.
- Tests: the fetch with no caption raises `PickNeeded` (reason `no_caption`); a missing picked
  caption too; Genius down with no caption fails with the retry message (non-Chinese); Genius
  down with a caption uses the caption; an old `raw` choice lists the song. Delete the tests of
  transcription mode and of the transcribe plan.

**1.3 The tools and pages.** `feat(lyrics): transcription goes from Song Repair and the bulk run`.

- `lib/library_tools.py`: delete `_transcribe_plan`; `repair(source="transcribe")` becomes
  "Unknown lyric source."; the `transcribe` pick kind (`_PICK_GROUPS`, the pick validation, line
  122's list) becomes "Unknown pick."; `undecided_group`'s `mode == "all"` and `no_lyrics` →
  `"transcribe"` branch goes; `_regen_job`'s `no_lyrics` → transcribe plan goes (a transcribed
  song then has no regen job, so Song Info hides Regenerate: ruling 4 accepts that).
- `templates/song_repair.html`: delete the `transcribe` source (the label at ~901, its state and
  `complete` check at ~262, the comment at ~178). `routes/song_info.py`: `_repair_source`
  (~621) no longer returns `"transcribe"`; delete it if nothing else is left in it.
- `templates/pick_pass.html`: the run pass's Transcribe button (~268-271) and its `T` strings
  (`transcribe`, `pickedTranscribe`) go; Skip stays (ruling 6).
- `templates/library_run.html`: the `transcribe` group, `T.transcribe`, `pickedTranscribe`,
  `willTranscribe` go; `noYoutubeId` reads "No YouTube ID: Genius only".
- Leave alone (ruling 4, display only): Processing's "No lyrics" tool row, `routes/library.py`'s
  "Transcribed" labels, `processing.html`'s `transcribe` method label and the
  `transcribing lyrics` phase name (alignment still reports `Phase.TRANSCRIBE`).
- Tests: Song Repair and the pick route refuse `transcribe`; the run pass renders no Transcribe;
  a `mode="all"` run puts a `no_lyrics` song where a song with no reuse plan goes.

**Review due** after 1.3: `/code-review high <1.1>^..<1.3>` on `lib/library_tools.py
lib/library_regen.py lib/processing_manager.py pipeline/stages/lyrics_fetch.py
pipeline/stages/lyric_align.py pipeline/context.py`. Angles: (1) correctness: every path that
reached transcription now stops for a pick or fails for retry, with the right reason and source,
and a regen of a processed song keeps its old outputs when it stops; (2) simplicity: no leftover
transcribe branch, plan kind, pick kind or string, and one stop exception; (3) robustness: an
old `raw` choice file, a regen whose plan brings no lyrics and a Genius outage each end listed or
failed, never with a half-written karaoke file. Production profile: one admin (Ken); songs on a
local disk on the Linux box, in one library folder that is not a drive root.

### Phase 2 — Song Info

One commit: `feat(song_info): a Chinese song's language is picked in Regenerate`.

- **Server** (`lib/library_tools.py`, `routes/song_info.py`): `LibraryTools.can_retime_language(song)`:
  the song's regen job plan is a Genius reuse or a custom plan (`is_genius_reuse` /
  `is_custom_plan`, the test `set_language` uses at ~614; make `set_language` call the helper too).
  The page gets `regen_language = video and (language or status.chinese_lyrics) and can_regenerate
  and tools.can_retime_language(song)`.
- **Picks row** (`templates/song_info.html` ~221): the key is
  `Language{% call info_tip() %}…{% endcall %}` ("The language picks the model that times the
  lyrics. To change it, tap Regenerate."); the value is "Mandarin", "Cantonese" or "Not set".
  It shows when it does today (`language or status.chinese_lyrics`). The key column stays 80 px:
  give the (i) button `margin: -8px -10px` there so the label and icon fit (mockup board 2).
  Delete the `.si-lang-btn` buttons, their click handler (~100-131) and `.si-lang` CSS.
- **Regenerate** (`regen_language` only): `#regenerate` gets `aria-expanded` and
  `aria-controls="regen-panel"`; a tap toggles the panel and nothing is posted. While open it is
  blue (`#375a7f`, white label: the reference's "Blue while its list is open"). With
  `regen_language` false, Regenerate behaves as today.
- **The panel** (`#regen-panel`, after `.si-actions`, hidden by default; a `#343c3d` card, 8 px
  corners, 12 px padding, 10 px gaps):
  - A label row: `<span id="regen-lang-label">` "Language of the song" (the existing msgid) plus
    `info_tip` ("Regenerate redoes the timing from the same Genius lyrics, and the current version
    is backed up first. Pick the other language and the song is timed with that language's model
    from now on.").
  - `<div class="sr-toggle" role="group" aria-labelledby="regen-lang-label">` with two buttons,
    `data-language` `zh` / `yue`, `aria-pressed` for the current language (none when unset). Link
    `phone-rows.css` in the head, as `pick_pass.html` does since Phase 8.
  - The go button `#regen-go` (filled grey, 44 px) and `#regen-cancel` (grey outline). The go
    label is "Regenerate" when the picked language is the song's, else "Retime in Mandarin" /
    "Retime in Cantonese" (two full msgids, not a template). It is disabled while nothing is picked
    (ruling 2).
  - Go: same language → POST `/song_info/regenerate` as today; other language → POST
    `/song_info/language`. Both use one `queued()` function for the done path (the existing
    regenerate handler's note, button disabling and Rename/Delete refusal, folded into one; the
    language route's `queued: false` note is kept for its fallback). On success the panel closes
    and Regenerate loses its blue. Cancel closes the panel and resets the toggle to the song's
    language.
  - While busy (`busy`), Regenerate is disabled as today, so the panel can't open.
- **Alignment** (~244): with `alignment.chinese`, "of %(lines)s lines timed character by
  character" (new msgid); otherwise unchanged.
- Tests (`tests/unit/test_song_info*.py`, wherever the page renders): the Picks row with each of
  zh / yue / unset; the panel present only with `regen_language` (Chinese + Genius reuse), absent
  for an English song and for a Chinese song whose plan replays a caption; the go label's msgids
  in the page; the Alignment wording for a `ctc` song and an English one; `can_retime_language`
  for Genius, custom, caption and no plan.

### Phase 3 — catalogs and checks

- `i18n: regenerate translation catalogs` (`pikaraoke/_TRANSLATION.md`), its own commit.
- ui-check (`.claude/skills/ui-check/`), screenshots to the Results log:
  1. Song Info of a Chinese song with a Genius pick: the Picks row and its (i); Regenerate opens
     the panel (blue); the toggle starts on the song's language; picking the other relabels Go;
     Cancel resets it; Go on the same language queues a regen; Go on the other posts the language.
  2. The same with the language unset: Go disabled until a pick.
  3. An English song: Regenerate is one tap, no panel; the Alignment heading says "word by word".
  4. A Chinese song's Alignment tab says "character by character".
  5. Song Repair has no "No lyrics (transcribe)"; the bulk run's pick pass has no Transcribe.
- Suite: `/home/ken/miniconda3/envs/pik/bin/python -m pytest` from the worktree.
- `plans/open-issues.md` (a commit of its own, it lands): delete "Close transcribe everywhere";
  in "LRCLIB as a lyric pick", add ruling 3 (Song Repair for a Chinese song: Genius, LRCLIB,
  custom and the language toggle, Ken 2026-12-14). Add any review finding not fixed.

Then stop for GATE R.

### GATE R — Ken's checks (before landing)

The executor gives Ken a short sheet: the branch's run command (memory: run the app from the
worktree, one instance at a time) and which songs to use for each step. Ken runs them on his phone
against the branch app; the results go into the Results log as he reports them.

1. **The look.** A Chinese song's Song Info: does the Picks row with its (i), the Regenerate panel,
   and the "Retime in …" label read clearly next to the mockup (board `SongInfoZhRegen`)?
2. **A real language switch.** Retime one Chinese song in the other language, then back. Listen:
   does each version play, with no leftovers from the other? (The back-switch restores the
   original timing model; the backup in History shows both.)
3. **A plain regen.** Regenerate a Chinese song on its own language: same result as before, one
   History entry added.
4. **A dead end.** Download a video with no caption from the Advanced box without picking lyrics:
   it lands on the Processing pick list ("No usable caption: pick lyrics"), nothing is transcribed,
   and custom lyrics there gets it processed.
5. **Nothing offers transcription.** Song Repair's sources and a bulk run's pick pass.

Any "no" is a finding: fix or log it before landing. All five "yes": landing is Ken's go.

## Results log

| Date | Step | Commit | Notes |
|------|------|--------|-------|
| 2026-12-14 | plan | | written by Opus after Ken's grilling; mockup ratified |
| 2026-12-14 | 0 | | Boards `SongInfoZhRegen` + `SongInfoZhAlignment` and note `regenLangNote` (title `regenLangTitle`) copied into the UI reference at x 0-940, y 20000-20300 (below the Bilibili row, nothing else there; the Info row's gap was too small for a title plus 844 px boards). Note text: mockup's, "As built" paragraph dropped, board references and the Chinese-caption bullet reworded for ruling 3. Mockup canvas deleted. |
| 2026-12-14 | 1.0 census | | 426 grep hits in 32 files, no hit untaggable. **Route** (removed in 1.1-1.3): `lyrics_fetch` (raw branch, b2/c fall-through); `lyric_align` (transcription mode, `lyric_method="transcribe"`, `_check_language` with no lyrics); `whisper_worker` `transcribe_refine` + `_do_transcribe_refine` (only caller is `lyric_align`; tests stub it); `library_regen` (transcribe plan, sidecar fallback ~918, `finish_regen_job`); `library_tools` (`_transcribe_plan`, pick kind + group, `undecided_group`, `_regen_job`); `routes/song_info._repair_source`; `song_repair.html`, `pick_pass.html`, `library_run.html`. **Align/display** (kept): `transcribe_words`, `Phase.TRANSCRIBE` in the gate and de-reverb retry, `TranscribeKwargs`, joint/cue/heard-lines/onset/ytasr/windowed code, `library_status` "transcription" tally, `routes/library.py` labels, `processing.html` labels, `song_info.py` wording, `routes/search.py` (already refuses any mode but `srt`). No new route hit. |
| 2026-12-14 | 1.1 | ad04380d | `ChinesePickNeeded` -> `PickNeeded(reason, detail)`; event `chinese_pick_needed` -> `pick_needed(song_path, reason)`; `_on_pick_needed` lists with the given reason. New tests: reason carried by the manager's event, `no_caption` listing. |
| 2026-12-14 | 1.2 | 77efc0e2 | `lyrics_fetch`: raw branch gone, caption pick with no caption and no-pick-no-caption raise `PickNeeded("no_caption")`, Genius down + no caption fails with `PICKED_LYRICS_UNAVAILABLE` (new constant in `lib/genius.py`, shared with `prepare_lyrics`). `lyric_align`: transcription mode deleted, guard `PickNeeded("no_caption")` at entry, run body dedented, `_check_language` takes lines only. Worker: `transcribe_refine`, `_do_transcribe_refine`, `_segments_to_line_objects` deleted (no other caller). `library_regen`: transcribe plan, `finish_regen_job` (and its call in the manager) deleted; `prepare_lyrics` ends in a `RegenError` for a plan with no lyrics. **Not in the plan, found when `tests/` failed to import `scripts/`:** the CLI tools called the same code. `genius_prompt` loses `t`; `regen_alignment_bundles` drops `finish_regen_job` and skips a song with no local SRT; `backfill_artifacts` skips a song with no lyrics instead of transcribing it; `scripts/README.md` follows. Suite 6314 passed. |
| 2026-12-14 | 1.3 | feat(lyrics) commit | `library_tools`: `_transcribe_plan`, the `transcribe` repair source, pick kind and run group, the `mode == "all"` `no_lyrics` rule and `_regen_job`'s transcribe fallback gone; `_pick_reason` reads only a `genius_id` choice as a pick, so an old `raw` choice is checked like no choice. A transcribed song now sorts as needs-pick in an "all" run and has no Regenerate. Pages: `song_repair.html`, `pick_pass.html`, `library_run.html` lose Transcribe (strings included); `routes/song_info._current_source` no longer returns `transcribe` (the plan called it `_repair_source`; the function of that name in `routes/library.py` is unrelated and stays). Suite 6307 passed. **Review due:** `/code-review high ad04380d^..HEAD`, files and angles per the plan, offered to Ken, not run. |
| 2026-12-14 | 1 review | d2579d75, 06f4076b | `/code-review high ad04380d^..d583c520`, run by Opus: 6 findings, triaged with Ken. **Fixed:** (1) a song with no video ID that stopped for a pick took a Genius pick as a choice file named `None.json`, which the run never read, so it stopped again on every pick, and `_load_needs_pick` dropped it on restart. Now repaired like a processed song, and kept across a restart (`06f4076b`). (2) Genius down + a caption that fails the length gate timed a near-empty karaoke file (pre-existing). Now fails for a retry; the gate moved to `lib/caption_gate.py` (the stage can't import `library_regen`), and `ytasr` reads `MIN_CAPTION_WPM` from there (`d2579d75`, Ken asked for it). (3) `lyric_align`'s no-lyrics guard said `no_caption` for a song with a language set; now `chinese`. (5) Veto and tracker comments named transcription as a lyric method; `processing.html`'s `transcribe` label left alone (ruling 4). (6) Three docstring lines over 100 characters. **Dropped:** (4) an old `raw` choice file never deleted: the choice folder has none and nothing writes one now. Library check: every song with no ID is already processed. Suite 6311 passed. |
| 2026-12-14 | 2 | 94f052b7 | `LibraryTools.can_retime_language` (shared with `set_language` through `_replays_pick`); page flag `regen_language`; Picks row shows the language with its (i), `.si-lang-btn` buttons gone; Regenerate panel (`#regen-panel`, toggle, `#regen-go`, `#regen-cancel`) with one `queued()` done path; Alignment says "character by character" for `ctc`. Three new msgids besides the labels ("Retime in Mandarin", "Retime in Cantonese", "Not set", the two notes, the Alignment line). Page JS is only exercised in Phase 3's ui-check. Suite 6325 passed. |
| 2026-12-14 | 3 | 6205f291, 0d2c8923 | Catalogs regenerated (`6205f291`, new msgids left untranslated as in earlier regens); open-issues: "Close transcribe everywhere" deleted, ruling 3 added to "LRCLIB as a lyric pick", the download-dialog caption entry now says "listed for a lyrics pick" (`0d2c8923`, lands). **ui-check** (real app from the worktree on 5591, fake jobs, 31 of 31 checks, scratchpad `check.py` + `seed.py`): (1) zh song: Picks row "Mandarin" with (i) note, no buttons; Regenerate opens the panel and goes blue (`rgb(55, 90, 127)`); toggle starts on Mandarin; picking Cantonese relabels go to "Retime in Cantonese"; Cancel closes and resets; Go on Cantonese posts `/song_info/language` with `yue`, panel closes, "Queued" note, Regenerate/Rename/Delete disabled; after reload the row says Cantonese and the toggle starts there; Go on the same language posts `/song_info/regenerate`. (2) language unset: "Not set", nothing preselected, go disabled until a pick, then "Retime in Mandarin". (3) English song: no Language row, no panel, Regenerate one tap posts and queues; Alignment "word by word". (4) Chinese song's Alignment "character by character". (5) Song Repair page for a song and `/library/picks` have no "transcribe" anywhere; the run preview and run pick pass 302 without an open run, so their absence rests on the unit test. No console errors. Not checked here: a real regen (fake jobs), the fallback note for a language change on a song with no pick. Suite 6325 passed. Screenshots in the scratchpad (`s1_*.png`, `s2_unset.png`, `s4_alignment.png`). |
| 2026-12-14 | GATE R | | Ken: "checks are good" (all five). First Regenerate on 七里香 listed for a pick (`chinese`, "zh timing model is not downloaded (missing)"): not a code fault. The worktree app ran with a fresh `models/` (my `ln -s` landed inside it as `models/models`), so the Mandarin model was missing; a plain Regenerate never requests a download, only picking a language does. Relinked `models` to the main checkout's; rerun after restart was fine. Dropped under Review Triage: a plain regen with the model missing from disk needs a broken `models/`, not the production box. |
