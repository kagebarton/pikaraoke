# LRCLIB as a lyric pick for Chinese songs

Model: Claude Sonnet 5.5 builds; Claude Opus 5.5 reviews. Size: Medium. Branch `lrclib_lyrics` off
`dev` (`b0c6fa20`).

**Goal.** A Chinese song with no usable Genius page can take an LRCLIB record's text as its
lyrics without the paste-as-custom workaround. This is the way back that ruling 17 of
`plans/chinese-character-timing.md` (`archive/chinese_karaoke`) left open, and it carries out
ruling 3 of `regen_language` (`archive/regen_language`). Trigger: 陳小春 - 獻世 (`BV1Jj411c7zG`).

## Rulings (Ken, 2026-12-15)

1. **Chinese songs only.** English songs keep Song Repair's LRCLIB timing.
2. **Where:** pick page, Song Repair, and the download dialog. The dialog offers LRCLIB only
   when Genius returns no results.
3. **Always its own mode** on the pick page and in Song Repair (Genius / LRCLIB / Custom). It
   searches only when chosen.
4. **Recorded as a custom sheet plus the LRCLIB id.** It is saved and replayed like custom
   lyrics, so language retime and Edit words work unchanged. Song Info and History read
   "Custom lyrics · LRCLIB #id".
5. **Song Repair's Chinese view hides YouTube caption, Movie subtitles and LRCLIB timing.** It
   shows Genius, LRCLIB lyrics, Custom and the language toggle.
6. **A picked row fills the editable custom box** on the pick page and in Song Repair. In the
   download dialog it goes straight through.
7. **Credit lines are left in** (作词/作曲, tags). They are fixed by hand in the box.
8. **One row per distinct text.** Merge on `lrclib.normalize_line` over the whole text. Each
   row shows the record count and a Traditional/Simplified tag. Order by closeness of record
   length to video length, then by count. No script preference.
9. **The download dialog accepts credit lines.** A song that comes out with them is fixed
   afterwards in Song Repair.
10. **Done check:** three screens and one listen (below).
11. **Search auto-runs** on artist and title. If that finds nothing, it retries with the title
    alone. The box stays editable.
12. **Song Repair's Chinese view is for a song with a language set or a Chinese title**
    (`title_triggers`, the pick page's own test). With no language set, a language must be
    picked before Regenerate.
13. **Dialog rows:** an "LRCLIB" group of up to 5 merged rows, labelled
    `artist – title · length · script · ×count`. Nothing preselected.
14. **Any change to the box text marks it edited:** "Custom lyrics · LRCLIB #id (edited)",
    through `qualified_name`.

**Assumptions (Ken can overrule):** text is `plainLyrics`, or else `syncedLyrics` with its
stamps stripped; instrumental and empty records are dropped. The script tag compares the text
with its OpenCC t2s conversion (already a dependency): unchanged reads Simplified, changed
reads Traditional. When LRCLIB is unreachable, show the existing "LRCLIB can't be reached"
message. The LRCLIB id goes in a new key beside the custom sheet. The bundle's `lrclib` key
keeps meaning the timing match.

## Commits

1. **Row builder and search route.** A pure function in `lib/lrclib.py`: records and video
   length go in, merged rows come out. It carries text, ids, count, script and length gap.
   Add an admin JSON route with the title-alone retry. Tests: merge, order, script tag,
   synced-only record, instrumental dropped.
2. **Custom pick carries an LRCLIB id.** `pick_lyrics` and `repair(..., "custom")` accept an
   optional `lrclib_id` and `edited`. They store both with the sheet, keep them through a
   regen, and label Song Info and History (rulings 4 and 14). Tests: label, id kept through
   language retime.
3. **Pick page LRCLIB mode.** Third mode in `pick_pass.html`. A chosen row fills the custom
   box and sends the custom pick with its id.
4. **Song Repair Chinese view.** Rulings 5 and 12 in `song_repair.html` and `repair_page`. The
   new source "LRCLIB lyrics" has a search, the merged list, a preview, and the custom box.
5. **Download dialog.** For a Chinese video with no Genius hits, `search.html` lists the
   LRCLIB group (ruling 13). Its choice file is `{"lrclib_id": id}`. `lyrics_fetch` gets a
   branch that fetches the record, writes its text as the song's custom sheet with the id, and
   still raises `PickNeeded("chinese")` without a language. Tests: the branch, the record
   gone, LRCLIB down.

Landing removes the "LRCLIB as a lyric pick when Genius has nothing" entry from
`plans/open-issues.md`.

## Done check (Ken, before landing)

1. 獻世 in Song Repair. Only Chinese sources show. LRCLIB rows are merged. Fix 力歇/力竭 in
   the box and regenerate. Song Info reads "Custom lyrics · LRCLIB #id (edited)".
2. The same song from the pick page.
3. A Chinese video with no Genius page through the download dialog. Choose an LRCLIB row, and
   it processes.
4. Sing or listen to 獻世 once for timing.

Any "no" is a finding to fix or log. Four yeses, and landing is Ken's go.

## Review

One `/code-review medium dev..lrclib_lyrics` by Opus in a fresh session, with the production
profile from CLAUDE.md.

## Log

(Builder appends per commit, ending with a **Guessed** line.)

### Commit 1: row builder and search route

`lrclib.lyric_rows` / `search_lyric_rows` (title-alone retry) in `lib/lrclib.py`; admin route
`GET /song_info/lrclib_lyrics?q=&title=&duration=` returns `{"rows": [...]}`. A row carries `id`
(closest-length record), `ids`, `count`, `text`, `script`, `title`, `artist`, `duration`,
`duration_diff_s`. Full suite 6340 passed.

**Guessed:** (1) Ruling 8 says merge on `normalize_line`, but that ASCII-folds and deletes every
Han character, so every Chinese text would share one key. Merged on a Han-aware key instead
(letters and Han only, case-folded; Traditional and Simplified stay separate rows). (2) OpenCC is
a declared dependency but not installed in the VM `pik` env, so it is imported lazily and the
tests stub it; the real converter was not run here. (3) Route takes `q`, `title`, `duration`
(no song), so one route serves the pick page, Song Repair and the dialog; it lives in
`song_info.py`. (4) Records with a non-integer id are dropped. (5) No cap on row count (LRCLIB
returns at most ~20 records); the dialog's limit of 5 is applied in commit 5.

### Commit 2: custom pick carries an LRCLIB id

`repair(..., "custom", lyrics_lrclib_id=, edited=)` and `pick_lyrics` (custom pick keys
`lyrics_lrclib_id`, `edited`) put `{"id", "edited"}` in the plan's seed as `lrclib_lyrics`. The
lyric stage writes it to the bundle as `lyrics.lrclib_lyrics`; `custom_plan` copies it from the
previous bundle onto a replayed custom sheet, so a regen and a language retime keep it. Song Info
(source row) and History read "Custom lyrics · LRCLIB #id" and "(edited)" through
`qualified_name`. Full suite 6351 passed.

**Guessed:** (1) The spec's `lrclib_id` is already `repair`'s timing-match argument, so the new
one is `lyrics_lrclib_id` everywhere (repair, pick dict, later the POST body). (2) "A new key
beside the custom sheet" read as a key in the bundle's `lyrics` dict, not a sidecar file: no new
file for snapshot, backup, delete and reset to know about, and History reads it from old backups.
Cost: a custom sheet whose bundle is gone loses the id. (3) `edited` is stored only with an id,
and sent by the page; the server does not compare text with the record. (4) `SongStatus` and
`HistoryEntry` got `lyrics_lrclib` as a defaulted last field; `status.edited` keeps meaning a cue
sheet's word edit. (5) Repair's "current" tag and the Processing page still say plain custom.

### Commit 3: pick page LRCLIB mode

`pick_pass.html` (list mode) gets a middle mode "LRCLIB" (Genius / LRCLIB / Custom lyrics), shown
for a song the list flags Chinese. Choosing the mode runs the search (the file name's artist and
title, title-alone retry on the server); choosing a row fills an editable box; Use lyrics sends
`{kind: custom, text, lyrics_lrclib_id, edited, language}`. `/song_info/lrclib_lyrics` now also
takes `song` (library path) for the video length and returns each row's `label`
(`artist – title · length · script · ×count`). `needs_pick_view` songs carry `lrclib:
{query, title}`. Checked in headless Chromium (ui-check) against the live LRCLIB for 陳小春 -
獻世: three modes, 9 records merged into one row, box filled, edited pick posted. Full suite 6356
passed.

**Guessed:** (1) LRCLIB mode only for a song the list flags Chinese (ruling 1), so a non-Chinese
listed song keeps Genius / Custom. (2) The page's start query is built from the file name by
`split_title` and `query_text`, not from Genius. (3) Choosing another row replaces the box text,
edits included, without asking. (4) Plain Custom mode sends no id, even after an LRCLIB row was
used in the other mode; each mode keeps its own box. (5) Search results that arrive while the
admin types in a box are held until the next render. (6) OpenCC is missing from the VM `pik` env
(the route 500s without it); the live check ran with it installed in the scratchpad only.

