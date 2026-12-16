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
   when Genius returns no results. *Superseded 2026-12-16 by follow-up ruling F2: whenever no
   Genius hit is preselected.*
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
3. The download dialog, per the follow-up's check (F7) below.
4. Sing or listen to 獻世 once for timing.

Any "no" is a finding to fix or log. Four yeses, and landing is Ken's go.

## Follow-up: Genius filter and LRCLIB reach in the download dialog

Check 3 failed (Ken, 2026-12-16): Genius returns wrong-song hits for most Chinese titles, so the
dialog never asked LRCLIB, and the typed search could not reach it. Probed live: Genius has no
page for 無間道; LRCLIB has 9 rows for "無間道" but none for the most-viewed upload's title
"無間道  (粵)－劉德華 / 梁朝偉" (`vi0DwtOGsBA`), which neither title parser reads.

**Rulings (Ken, 2026-12-16):**

- **F1. Wrong Genius hits are removed** from the dialog's title search for a Chinese video
  (the card's `chinese` flag). A hit stays when its title without brackets, squashed and
  OpenCC t2s-folded, appears in the video title folded the same way. Not the parser's
  `_match`: it misreads common Chinese upload titles and would drop right hits.
- **F2. LRCLIB rows show whenever no Genius hit is preselected**, under the Genius group.
- **F3. The typed search, for a Chinese video, asks Genius and LRCLIB** with the text as typed
  (no retries) and shows both groups; its Genius hits are not filtered. Its answers replace both.
- **F4. Download dialog only.** The pick page and Song Repair keep unfiltered Genius lists
  (open-issues entry in `plans/open-issues/library.md`).
- **F5. Guests get the same:** the filter, and LRCLIB rows (`/song_info/lrclib_lyrics` is no
  longer admin-only; it reads only LRCLIB and a song's length).
- **F6. Chinese-chunk retry.** When the dialog's LRCLIB search (`video_title`) and its
  title-alone retry find nothing, it tries each run of 2+ Han characters in the title, in order,
  skipping repeats of what was asked, at most 3 more calls, stopping at the first with rows.
- **F7. Done check** replaces check 3: (a) 無間道 `vi0DwtOGsBA`: LRCLIB rows show (Andy Lau's
  ×10 first); (b) 譚詠麟 愛在深秋: all 8 Genius hits gone, LRCLIB rows show; (c) 張學友 吻別:
  only the right Genius hit stays, LRCLIB rows below it; (d) 周杰倫 晴天: Genius hit kept and
  preselected, no LRCLIB group; (e) a typed search shows both groups; pick a language, Queue
  無間道 with an LRCLIB row, and it processes. Admin and a guest phone both.

**Assumptions (Ken can overrule):** the filter runs in `/lyrics_search` (title branch, Chinese
video), after `find_song`; a preselect whose hit is removed is cleared, not moved. Genius
"Artist - Title (Romanized)" pages fall to the filter (their lyrics are Latin letters). English
and other non-Chinese videos are untouched. The LRCLIB (i) note reads that Genius isn't sure of
any hit, rather than that it found nothing. Typed-search sequence numbers already make the
latest search win; an LRCLIB answer for an older search is dropped the same way.

**Commits:**

7. **Server.** The filter in `/lyrics_search`; the chunk retry for the `video_title` form of
   `/song_info/lrclib_lyrics`; the route opened to guests. Tests with a fake Genius client from
   the probes: 愛在深秋 (all removed), 吻別 (one kept), 晴天 (kept, preselected), a Romanized
   page removed and its preselect cleared, a Simplified page kept for a Traditional title, an
   English title unchanged; the 無間道 title reaching rows on the first chunk; a guest answered.
8. **Dialog page.** `search.html`: LRCLIB asked when nothing is preselected (F2); the typed
   search asks both and stops wiping the LRCLIB group (F3); (i) note text; catalogs regenerated.
   Checked in headless Chromium (`ui-check`) for an admin and a guest.
9. **Review fixes** (review of `fd938a49..cf694bb7`, below): F8, F9, and the two Easy filter
   fixes, with tests.

**Rulings from the follow-up review (Ken, 2026-12-16):**

- **F8. The Genius filter runs only when the video title has Han characters**
  (`has_han(title)`), not on `title_triggers` alone: a Chinese channel's English or Pinyin
  title ("Jacky Cheung - Kiss Goodbye" on 張學友) can never name a Chinese hit, so its Genius
  list and preselect stay as `find_song` left them.
- **F9. A Han-run LRCLIB search (F6) counts only rows whose song title the video title
  names**, by the same test as F1 (`title_in_video` on the row's title). A run that is the
  artist's name ("【劉德華】無間道 粵語版": 劉德華 returns his other songs) then has no
  usable rows, and the loop goes on to the next run. The first two searches (pair and
  title-alone) are not filtered.

## Review

One `/code-review medium dev..lrclib_lyrics` by Opus in a fresh session, with the production
profile from CLAUDE.md.

**Follow-up review** (`/code-review medium fd938a49..cf694bb7`, Opus, 2026-12-16), four findings,
all kept:

1. `routes/search.py` filter: `title_triggers` fires on a Han channel name, so an English
   title's right preselected Chinese hit is dropped. Ruled F8. Fix in commit 9.
2. `genius_query.title_in_video`: `_squash` removes spaces, so a short Latin hit title matches
   inside an unrelated Latin word ("Ai (Romanized)" in "... Live in Taipei" ->
   `liveintaipei`). Easy: when the bare key has no Han, match it as whole words in
   `_fold(video_title)`; keep the squashed substring test for Han keys. A Latin-titled right hit
   ("Mojito" by 周杰倫) must still stay. Fix in commit 9.
3. `genius_query.title_in_video`: `_bare` strips only ASCII brackets, so "晴天（Sunny Day）" keys as
   `晴天sunnyday` and the right hit drops. Easy: NFKC the hit title before `_bare` (full-width
   （） become ASCII). Fix in commit 9.
4. `song_info._title_rows`: the first Han run is often the artist, whose search returns other
   songs, and the loop stops there. Ruled F9. Fix in commit 9.

From open issues: none (the `library.md` entries on this code still need a network outage or new
wording).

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

### Commit 4: Song Repair Chinese view

`repair_page` passes `chinese` (a language is set, or `title_triggers` on the file title),
`language`, `lyrics_lrclib` and the search start. A Chinese page lists Language (Mandarin /
Cantonese), Genius, "LRCLIB lyrics" and Custom; it drops YouTube caption, Movie subtitles, LRCLIB
timing, "Step 1 of 2" and the second step. "LRCLIB lyrics" has a search (started on choosing),
the merged rows, a preview of the chosen record's text, and an editable box that sends
`{source: custom, text, lyrics_lrclib_id, edited, language}`. `repair` (library and route) takes
`language`, stores it with the repair and puts it back if the repair can't be queued; Regenerate
stays off until a language is set. Checked in headless Chromium against the live LRCLIB: the
page's cards, merged rows, box, and the posted body (edited flag true after 歇 -> 竭). Full suite
6368 passed.

**Guessed:** (1) Genius and Custom on a Chinese page send straight away (no LRCLIB timing step),
with the language; no `lrclib_skip` is sent, so the automatic rule stands, which a Chinese song's
timing never reads. (2) A song whose custom sheet came from LRCLIB opens on the "LRCLIB lyrics"
card with its sheet in the box and its recorded id; with no row picked, `edited` is the recorded
flag or "box differs from the sheet it opened with". (3) The "current" tag on that card reads
"current" (not the qualified name). (4) The language is chosen on this page and applied with the
regenerate, not by the separate language route, so changing it alone does not retime the song.
(5) The search start comes from the file name (as the pick page's), not from the bundle's Genius
title and artist. (6) `phone-rows.css` is now loaded on the Repair page for the toggle's look.
(7) The cards stay in the markup order Genius, LRCLIB lyrics, Custom. (8) The server does not
require a language on a repair; only the page does (ruling 12 reads as a page rule).

### Commit 5: download dialog

For a Chinese video (the card's flag) whose Genius title search returns no hits, `search.html`
asks `/song_info/lrclib_lyrics?video_title=&duration=` and lists an "LRCLIB" group of up to 5
rows (`artist – title · length · script · ×count`), nothing preselected, under "Choose the
lyrics". A typed search that finds Genius hits drops the group. Queue sends `{lrclib_id,
language}` to `/lyrics_select`, which writes it to the choice file (language required).
`lyrics_fetch` has a new branch: with a language it fetches the record, writes its text as
`lyrics/<stem>.custom.txt`, sets origin `custom` and the `{id, edited: false}` artifact (the
bundle's `lyrics.lrclib_lyrics`), and deletes the choice; without a language it raises
`PickNeeded("chinese")` before asking LRCLIB; a record LRCLIB doesn't return, or one with no
text, fails the job with "Retry when LRCLIB answers" and keeps the choice. The needs-a-pick check
counts an `lrclib_id` choice as a pick. Checked in headless Chromium against the live LRCLIB with
a faked YouTube search: group shown, language asked, Queue posted `lrclib_id` + `language`, then
the download. The real pipeline branch is unit-tested only (no GPU here). Also: the third copy of
"store a language, put it back on failure" (`pick_lyrics`, `set_language`, `repair`) is now one
helper, `_language_stored`. Full suite 6382 passed.

**Guessed:** (1) The route is admin-only (plan), so a guest's dialog gets a 403 and shows no
LRCLIB group. (2) The dialog sends the video title and `/song_info/lrclib_lyrics` derives the
search from it (`video_title`), instead of the page splitting artist and title in JS. (3) LRCLIB
rows are asked for only when the card's `chinese` flag is set, not when a typed Genius search
finds nothing. (4) A record gone and LRCLIB down read the same (`get_record` gives None), so both
fail the job to be retried. (5) An instrumental or text-less record fails the same way. (6) A
sheet written by the fetch ends with a newline. (7) `_resolve_ytasr` runs for this branch as for
a Genius pick, so a custom sheet still gets the auto-caption as a third source. (8) The language
helper now stores the language even when it equals the song's own, as `pick_lyrics` always did.


### Commit 6: review fixes

Fixes from the `/code-review medium dev..lrclib_lyrics` triage. (1) The Repair page and the
pick page send `title` (the title-alone retry) only while the search box still holds the
starting query; a typed search is searched as typed. (2) `_use_lrclib_lyrics` runs
`custom_sheet_lines` (which carries the length cap) on the record's text before writing; a
refusal logs the reason and fails the job as `PICKED_LRCLIB_UNAVAILABLE`, choice kept, no sheet
written. (3) `lrclib._script`: one cached OpenCC `t2s` after the lazy import; a row's `script` is
None when its text has no Han characters, and the label then leaves the script out. (4) The
Repair page's `edited` compares the box against its own `.val()` captured at load
(`LYRICS_LOADED`); `CUSTOM_PREFILL` had no other reader and is gone. (5) The lyrics route counts
`duration` only when finite and above 0, else None. (6) Long docstrings in `song_info.py`
`lrclib_lyrics` and `library_tools.py` `repair` rewrapped to 100 columns. (7) Two entries in
`plans/open-issues/library.md` (the retry entry gains the LRCLIB download pick's missing id; the
custom-sheet leftovers note the download's LRCLIB branch as a fourth `custom_sheet_lines` path).
Tests: refused record (headers only, over the cap) in `test_lyrics_fetch.py`; no-Han script, one
converter build, label without script, and bad durations (nan, inf, 0, negative) in
`test_lrclib.py` and `test_library_routes.py`. The two page changes are not browser-tested.
Full suite 6392 passed.

**Guessed:** (1) The "starting query" test compares the trimmed typed query with the start's
query exactly. (2) A refused record logs a warning but the job's message is the same "Retry when
LRCLIB answers" text as a missing record, as asked, though a retry will refuse again. (3) The
cached converter is cleared by the test fixture, not exposed otherwise. (4) A row with no script
shows no script word, rather than a default. (5) The open-issues edits ride on this branch's
copy of `library.md`, not `dev`'s.


### Commit 7: server

`/lyrics_search`, title form, for a Chinese video (`title_triggers(title, channel)`): after
`find_song`, hits are kept when `genius_query.title_in_video` says so (the hit's title without
brackets, squashed and folded to Simplified, is inside the video title folded the same way); a
preselect whose hit was dropped is cleared. The typed form is untouched. `/song_info/lrclib_lyrics`
is open to guests; for the `video_title` form it runs `_title_rows`: the artist-and-song search and
title-alone retry, then each distinct run of 2+ Han characters in the title that was not already
asked, at most 3 calls, stopping at the first with rows. OpenCC's `t2s` moved from `lrclib` to
`chinese_text` (`to_simplified`, `han_runs`) so the filter and the script tag share one converter.
Tests with a fake Genius client: 愛在深秋 (all removed), 吻別 (one kept), 晴天 (kept, preselected),
Romanized page removed and preselect cleared, Simplified page kept for a Traditional title, English
video and typed search unfiltered; 無間道 title reaching rows on the first run, the 3-call cap, a
run equal to the query skipped, a typed search not trying runs, a guest answered.

**Guessed:** (1) A hit with no text left after its brackets are removed is dropped. (2) The
preselect test of "dropped" is whether its id is among the kept hits; a case with no preselect is
left None. (3) The 3-call cap counts only the run searches, after the two the title form already
makes. (4) "Already asked" is exact string equality with the query or the title-alone text, not a
folded comparison. (5) A typed `q` with a `video_title` skips the runs, as it skips the title retry.
(6) Preselect for 晴天 is faked in the test (`find_song` does not preselect a Chinese title with the
mock's hit); the filter is what is under test.


### Commit 8: dialog page

`search.html`: after Genius answers for a Chinese video (the card's flag), LRCLIB is asked
(`video_title` form) whenever `preselect` is null, hits or not (F2). The typed search for a Chinese
video asks `/lyrics_search?q=` and `/song_info/lrclib_lyrics?q=` together with the text as typed;
when both have answered, any hit or row replaces both groups and the list opens on "Choose the
lyrics", else "found nothing" shows and the list is as it was (F3). An LRCLIB answer for an older
search is dropped by the typed sequence number, which the title-form ask also captures. The (i) note
reads "Genius is not sure of any lyrics for this video"; a typed search gets its own line (`lrclib-typed`).
`askLrclibLyrics` takes its params and a callback; the guest comment is gone. Test and the render
test's note list updated.

Checked in headless Chromium (`ui-check` harness with canned YouTube and Genius answers, LRCLIB live,
admin password set, once as admin and once with no admin cookie; the two came out identical):
(a) 無間道 `vi0DwtOGsBA`: Genius's wrong hits gone, "Choose the lyrics" first, LRCLIB 5 rows with
劉德華 ×10 on top; (b) 愛在深秋: the Romanized and other-song hits gone, LRCLIB 譚詠麟 ×19 first;
(c) 吻別: only 吻別 stays, LRCLIB rows below, nothing preselected; (d) 晴天: one Genius hit preselected,
no LRCLIB group; (e) typed 無間道: Genius 無間道 hit plus the same LRCLIB rows, a row and 粵 picked
enabled Queue and posted `{lrclib_id, language: "yue"}` to `/lyrics_select`, then `/download`.
The real pipeline run is not checked here (no GPU).

**Guessed:** (1) LRCLIB is asked for a Chinese video when `preselect` is null, so a title with hits
but no sure one also gets LRCLIB rows (F2); a title with a preselect never does, even if the
preselected hit is wrong. (2) The canned Genius hits for 愛在深秋 included one-character titles
(秋, 深秋, 愛在) that are substrings of the video title; F1's rule keeps those, so they stayed in the
check; Ken's real probe had none. (3) A typed search that finds only LRCLIB rows sets
`genius = {hits: [], source: "typed"}` and shows no Genius note line. (4) Typed LRCLIB errors read as
no rows, as the title ask's do. (5) Catalogs are regenerated in their own `i18n:` commit after this
one, as past features did, not folded in.


### Commit 9: review fixes

F8: `/lyrics_search` filters Genius hits only when the video title has Han characters
(`has_han(title)`), so an English title on a Chinese channel keeps `find_song`'s hits and
preselect. Findings 2-3: `title_in_video` NFKCs the hit title before removing brackets
(`晴天（Sunny Day）` keys as `晴天`); a key with Han is still a substring of the squashed,
Simplified-folded video title, a Latin key must be whole words in `_fold(video_title)`
("Ai (Romanized)" no longer sits inside "Live in Taipei"; "Mojito" still stays). F9 (finding 4):
`_title_rows` keeps a Han-run search's rows only when `title_in_video(row title, video title)`;
the pair and title-alone searches are unfiltered. Tests: English title + Han channel unfiltered;
"Ai (Romanized)" dropped for "... Live in Taipei"; "Mojito" kept; full-width-bracket `晴天` kept;
`劉德華－無間道 (粵) / 梁朝偉` asks 劉德華, drops its other-song rows, and goes on to 無間道; the
`_by_text` stand-in now titles each row for its search text.

**Guessed:** (1) A Latin key's word boundary is "not next to a-z or 0-9" rather than a
space, so "周杰倫Mojito" (no space) still names "Mojito". (2) A key mixing Han and Latin counts
as Han (substring test). (3) A row with no title counts as unnamed and is dropped. (4) The
response's `chinese` flag still uses `title_triggers` (channel included); only the filter changed.
