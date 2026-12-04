Model: Claude Sonnet 5.5

# Batch rename: keep the ID, survive renames in the scan, suggest Ken's names

Branch `batch_rename`, cut from `dev` at `ba0d6540`. Designed by Opus 5.5 on 2026-12-01; Ken ratified
the naming rules (section 4) the same day.

## Why

1. **The batch renamer strips the YouTube ID.** Its suggestion is built from the display name, which
   has the ID removed, and `_rename` (`routes/batch_song_renamer.py:260`) never puts it back. The
   single-song edit does (`routes/files.py:273`). A song without its ID loses the search page's
   "in library" check, caption/lyric fetches by ID, and the scanner's rename matching below.
2. **A mass rename trips the scan's safety check.** `LibraryScanner._detect_moves` only pairs
   files whose basename is unchanged, so a rename reads as delete + insert. Past 50% "deleted" the
   circuit breaker skips the deletes but keeps the inserts, leaving stale entries that don't play,
   and Sync Now trips again every time. The likely trigger: the Windows box and the VM share the
   D: library but keep separate databases, so renames made in the app on one machine look like a
   mass delete to the other. No sidecars are orphaned in the library (checked 2026-12-01), so the
   app's rename already moves them; only the other machine's database falls behind.
3. **The renamer's "songs to rename" filter misses most of them.** It compares the suggestion with
   the *tidied display name*, which already hides "(Official Music Video)", so a file like
   `Bruno Mars - Grenade (Official Music Video)` reads as done. Its suggestions are `regex_tidy`
   plus a Last.fm guess, much weaker than `genius_query.parse`. Ken has been renaming by hand.

## Ruled out (do not build)

- **A "reset library" button that wipes the songs table.** The table's only live per-song data is
  `pipeline_state` (`failed`/`pending` drive the queue hold); `artist`, `title`, `year`, `genre`,
  `metadata_status` and the enrichment columns are never written or read. A wipe gains nothing
  over Force Sync (phase 3) and drops those states.
- **Moving sidecars from the scanner.** No orphans exist; the app's rename moves them.
- **Taking the Genius title or its capitalisation.** Only the Genius artist (when the title names
  none) and its English translation are used (section 4).
- **Changing genius_query's search behaviour** (ladder, ordering, preselect) for the renamer.

## Phases and commits

One commit per numbered item; tests ride with their code. Write a log row after each commit.

### Phase 1: the renamer keeps the ID

**Commit 1: `fix(renamer): a batch rename keeps the song's YouTube ID`**

- In `_rename`, append `youtube_id_suffix(old_name)` to `new_name` before anything else (the
  case-only comparison must see the full name, or it never fires for an ID file), unless
  `new_name` already ends with that suffix (a pasted full name).
- Tests in `tests/unit/test_batch_renamer.py`: a rename of an ID file passes `Title---<id>` to
  `song_manager.rename`; a case-only rename of an ID file goes through the temp name; a new name
  that already ends with the suffix doesn't get it twice; a file without an ID is unchanged.

### Phase 2: the scanner pairs renames by YouTube ID

**Commit 2: `feat(scanner): a renamed song that keeps its YouTube ID is a move`**

- In `LibraryScanner._detect_moves`, after the basename pass, pair the remaining gone and new paths
  by `extract_youtube_id`: accept only when exactly one gone and exactly one new path carry that ID
  (same 1:1 rule as basenames). Paths without an ID take no part. Update the class and `scan`
  docstrings.
- Tests in `tests/unit/test_library_scanner.py` (real `KaraokeDatabase` on a tmp path, as the file
  does now): renaming 3 of 4 songs with IDs kept is 3 moves, 0 deletes, breaker not tripped, and
  each row keeps its `pipeline_state`; the same with IDs dropped still trips; two new files sharing
  one ID pair with nothing; a rename plus a folder move pairs; a basename-only move still pairs.

### Phase 3: Force Sync

**Commit 3: `feat(library): Force Sync removes missing songs past the safety check`**

- `LibraryScanner`: split `scan` into a pure diff (walk + DB read + move detection, no writes) and
  the apply step; `scan(songs_dir, *, force: bool = False)` skips the breaker when `force`. A
  `preview(songs_dir)` returns the counts `{on_disk, new, moved, missing}` from the same diff, so
  the confirm and the run can't disagree on the rule. Even with `force`, refuse (no deletes,
  `circuit_tripped=True`) when `on_disk == 0`: that is an unmounted drive, never a rename.
- `Karaoke.sync_library(force: bool = False)` passes it through `_background_sync`.
- Routes in `routes/admin.py`, admin-only like `sync_library`: `GET /sync_library/preview` returns
  the counts; `POST /force_sync_library` starts a forced sync (same `already_syncing` reply).
- `templates/info.html`, Library card: a `Force Sync` button (`is-danger is-outlined`) beside Sync
  Now. Click: fetch the preview, then `confirm()` with "N songs found on disk. M library entries
  whose files are missing will be removed." (no confirm and a notice when `missing == 0`; refuse
  with a notice when `on_disk == 0`). Disable it with Sync Now during `sync_started`/`sync_finished`.
  Help text: one line saying when to use it (after renaming or deleting songs outside this app).
  Mark new strings with `{# MSG: #}` comments as the card does.
- `_apply_scan_result`'s tripped notice: replace "Click 'Sync Now' to retry after fixing." with a
  line that also points to Force Sync when the songs were renamed or deleted on purpose.
- Tests: scanner `force` deletes past the threshold; `force` with nothing on disk deletes nothing;
  `preview` counts match what `scan` then does; both routes refuse a guest and return the counts /
  status for an admin (mock the Karaoke instance as the admin route tests do).
- Check the button in the real page with the `ui-check` skill if time allows: one screenshot of the
  card and of the confirm text. Not a blocker.

### Phase 4: the naming suggestion

**Commit 4: `fix(genius_query): keep a title's leading dots and read "w_" as a credit`**

Two parser fixes the renamer needs, both guarded by genius_query's own rule (its docstring): every
row in `tests/unit/data/genius_search` must still hold, and `test_song_match.py` must pass.

- `Britney Spears - ...Baby One More Time` parses to `Baby One More Time` (`_tidy` strips the dots).
- `Bruno Mars, Anderson .Paak, Silk Sonic - After Last Night w_ Thundercat & Bootsy [Official
  Audio]` parses to title `After Last Night w`: `_prepare` turns `_ ` into a pipe before `FEAT`'s
  `w[/_]` can see it.

If a fix changes any existing fixture row, drop that fix, leave the case to the renamer's
expected-miss list (commit 5) and say so in the log. Do not edit fixture rows to fit.

**Commit 5: `feat(lib): song_naming suggests a filename in the library's own style`**

New module `pikaraoke/lib/song_naming.py`. Public API, roughly:

- `LibraryHints.from_names(names: Iterable[str])`: built from the library's current display names
  (ID stripped, untidied). Holds film years read **only** from film-first names
  (`^Film \((19|20)\d\d\) - `), never from `(Film, Year)` suffixes: those name a remake's pop single
  (`Reflection (Mulan, 2020)` beside `Mulan (1998)`). Also holds known artists: the left side of
  every `Artist - Title` name that isn't a film-first name.
- `suggest_name(title: str, hints: LibraryHints, genius: GeniusPick | None = None) -> str | None`:
  reads `title` with `genius_query.parse`, rebuilds a name by section 4, returns `None` when nothing
  reads as a song. `GeniusPick` is the `{artist, title}` a song's bundle holds at
  `lyrics.genius` (read with `library_regen.read_bundle`; the caller does the reading).

Update genius_query's module docstring to name `song_naming` as a consumer (it already names
`song_match`), so its fixture-guard rule covers this module's tests too.

### Phase 5: wire it into the page

**Commit 6: `feat(renamer): suggestions in the library's style, flagged against the real filename`**

- `routes/batch_song_renamer.py`: build `LibraryHints` once per request from `k.song_manager.songs`;
  per row, read the song's Genius pick from its bundle, call `suggest_name` on the untidied name
  (`filename_from_path(song, tidy=False)`, ID removed), and pass the result through
  `sanitize_filename` so the page shows what the rename would write.
- The "songs to rename" filter and `is_equal` compare the suggestion with that same untidied name
  (keep `_names_match`'s normalisation), not the tidied display name.
- The `Old name` column shows the untidied name (what's on disk), so the row says why it's flagged.
- Delete what this supersedes: `get_song_correct_name`, `lookup_lastfm`, its cache and
  `clear_song_name_cache`, and any helper or test left with no caller. `search_lastfm_tracks` stays
  (`routes/metadata_api.py` uses it); check each helper's callers before deleting.
- Tests: the route flags a file whose untidied name differs and skips one that matches; a song with
  a bundle Genius pick gets its artist; the page's accept still posts through commit 1's path.

**GATE A (Ken):** Ken opens the Batch Song Renamer on his library and reads the flagged list.
Stop here with the log written; no further commits until he answers.

**GATE A result (Ken, 2026-12-03):** the list reads right except two rows, fixed in row 6r2: the
Trolls tie-in (`(from DreamWorks Animation's 'TROLLS')` keeps the singer, drops both brackets) and
`Take Me Or Leave Me - Rent (2005) (Subtitled)` (was N/A, now `Rent (2005) - Take Me Or Leave Me`).
Nothing lands on `dev` yet: Ken's UI items (Phase 6) come first, and the whole branch lands after them.

### Phase 6: page usability (Ken's list from GATE A; landing waits for it)

Designed by Opus 5.5 with Ken on 2026-12-04; executed by Sonnet 5.5. This is the last phase: when
its commits are done and Ken has used the pages (GATE B), the branch lands (see Checkpoints).

Ken's three GATE A items, and what answers them: 100 songs at a time (commit 12); an "Accept all"
button (commit 13); the number column cut long titles off, so it goes (commit 12).

**Mockups.** The Phone UI reference canvas (https://claude.ai/artifact/RLxbcwiEeprw1MfaspcMkL),
boards `ProcToolsFiles` (Library tools with the pills) and `RenameSongs` (the renamer); each has a
blue note beside it. Read both boards and notes before commit 7 (artifact tools: `read_file` with
slug `c524b8e6-c9ec-42ea-bb1d-20a7a3dd6489`, paths `project/ProcToolsFiles.dc.html`,
`project/RenameSongs.dc.html`, `project/canvas.json` for the notes). The boards use the palette's
literal hex values; the pages use the theme variables and `phone-rows.css` classes already on
Processing and Browse. Where a board and this section differ, this section wins.

**Ken's rulings (2026-12-04), not to reopen:**

- Pills, not collapsible section headers. Songs is selected when the tab opens.
- By lyric source stays as it is (seven rows), not folded into one row.
- The renamer's accept button is a check icon only, so the name box gets the width.
- A renamed or already-in-style row shows just its name: no "Renamed" / "In style" tag.

**Correction to the agreed list:** the "Library sync removed nothing" notice was to link to the
Files pill. After commit 9 that notice is shown on the Files pill itself (the page that started the
sync), so no link is needed; the renamer's back link is the only deep link.

**Rules for every commit in this phase:**

- Markup and styles follow the existing Processing page (`templates/processing.html`): shared row
  and slot styles from `static/phone-rows.css`, theme variables, the `.pr-btn` grey buttons, the
  in-place confirm pattern of `#pr-run-confirm`. New styles go in the page's own `<style>` block,
  named `pr-...` (Processing) or `rn-...` (renamer).
- Every new user-facing string is marked for translation with a `{# MSG: ... #}` comment, as the
  pages do now. Catalogs are regenerated once, in commit 13.
- Delete what a commit replaces (old markup, scripts, styles, strings, routes and tests that lose
  their only user). Never comment code out.
- Tests: the page tests parse the rendered template (`tests/unit/test_processing_page.py`,
  `test_files_routes.py`, `test_batch_renamer.py`); script behaviour is checked by asserting the
  script holds the handler and strings, as those files already do. Server changes use a real
  `EventSystem`.
- Screenshots: no `ui-check` skill on this box. The stand-in Playwright harness for Processing is
  in the main checkout at `.claude/ui-check/processing_phone/`; extend it for the pills, the Files
  pill and the renamer, run it at 390 px wide after commits 9 and 12, and look at the shots before
  calling the commit done. Not a blocker if the app can't start; say so in the log.

#### Commit 7: `feat(processing): Library tools splits into Songs, Files and Regenerate pills`

- `templates/processing.html`, pinned bar (`#pr-pin`): a second chip group, `.pr-pills`, shown only
  on the Library tools tab, in the place and style of the Jobs chips (`.pr-chip`; the Jobs chips
  stay hidden on tools as now). Three buttons with `aria-pressed`: Songs, Files, Regenerate. No
  counts on them.
- `#pr-tools` content in three containers, one per pill:
  - Songs: the Library section (header and info tip unchanged) and By lyric source.
  - Files: only its header "Library files" in this commit; commits 8 and 9 fill it.
  - Regenerate: the Regenerate section (banner, run cards) and Add playlist.
  - The first section header in each pill gets `.is-first` (no top margin).
- Script: `state.pill` (`'songs'` by default). `showPill(name)` sets `aria-pressed`, shows one
  container, calls `closeLists()`. The hash names the pill: `#tools` and `#tools-songs` give Songs,
  `#tools-files` Files, `#tools-regen` Regenerate; `showTab` keeps writing `#tools` plus the pill
  suffix through `history.replaceState`, as it writes `#tools` now. `firstTab` parsing accepts the
  suffix; anything unknown falls back to Jobs / Songs as now.
- Opening the tools tab keeps loading counts and the run once (`loadOverview`, `loadRun`), not per
  pill.
- Tests: the pills exist only for an admin, are inside the pinned bar, Songs is pressed by default;
  each section sits in its pill's container; the script reads `tools-files` and `tools-regen` from
  the hash (extend `test_the_tab_is_read_from_the_url_before_the_spa_drops_the_hash`).

#### Commit 8: `feat(processing): the batch renamer opens from Library tools, not Browse`

- Files pill, first row: a link row to `batch_song_renamer.browse`, class `no-spa` not needed (the
  SPA already excludes `/batch-song-renamer`, `static/spa-navigation.js`). Layout as the board:
  the 60 px slot holds a pencil icon (`icon-edit`, the icon Browse's link used) on the dark slot
  background, title "Rename songs", sub "Suggests names in the library's style", a right-pointing
  chevron in the 40 px grey button style (decorative inside the link; the link's accessible name is
  its text).
- `templates/files.html`: delete the `.bp-batch` link and its two CSS rules. Update
  `test_files_routes.py` (the guest test's "Edit all songs" assertion goes; add that an admin's
  Browse has no link to the renamer). Drop `batch_song_renamer.browse` from that file's stub list
  if nothing else in it needs it.
- Tests: an admin's Files pill links to the renamer.

#### Commit 9: `feat(processing): Sync now and Force sync move from Info to Library tools`

- Files pill, under the rename row, two cards in the Regenerate card style (`.pr-run`):
  - "Sync now", sub "Picks up songs added, moved or renamed outside the app", grey filled button
    "Sync" (`#pr-sync`).
  - "Force sync", sub "Also removes songs whose file is gone", red outline button "Preview"
    (`#pr-force`, same look as Reset all's button). Its confirmation opens inside the card, as
    `#pr-run-confirm` does: "%(missing)s of %(total)s songs have no file. Remove them from the
    library?", where `total` is the preview's `on_disk + missing`, with a red filled "Remove
    %(n)s" and an outline "Keep them". Keep them closes it; Remove posts.
- Move the script from `templates/info.html` into Processing's script, keeping its behaviour:
  `syncProblems`, `syncRequestFailed`, Sync calling `admin.sync_library`, Force sync fetching
  `admin.sync_library_preview` (missing 0: info notice; on_disk 0: the empty_disk notice; else the
  in-card confirm instead of `confirm()`), the POST to `admin.force_sync_library` with its
  `already_syncing` notice, and the `sync_started` / `sync_finished` socket handlers (detach with
  `off` before `on`, as the page does for `pipeline_updated`). Both buttons are disabled from
  `sync_started` to `sync_finished`; Sync shows the loading state. On `sync_finished` also call
  `loadOverview()` so the counts are fresh.
- Keep the existing msgids where the text is unchanged (the notices, the request-failed line), so
  their catalog entries carry over. The `confirm()` text and the two help lines are replaced by the
  card subs and the in-card question.
- `templates/info.html`: delete the Song Library `<h1>`, its card and the whole sync / library
  stats script. `routes/admin.py`: delete `library_stats` (its only callers were Info's) and its
  tests if any. `sync_library`, `sync_library_preview`, `force_sync_library` stay.
- Tests: Info has no sync buttons; the Files pill has both cards and the in-card confirm markup;
  the script holds the three endpoints, the socket handlers and the problem strings; the confirm is
  not `confirm(`.

#### Commit 10: `feat(library): a finished sync tells the page what it changed`

- `sync_finished` today carries only `problem`. Add the counts: `_background_sync` emits
  `("sync_finished", problem, changes)` where `changes` is `{"added", "moved", "deleted"}` from the
  `ScanResult` (None when the scan raised); `_send_sync_finished(problem, changes=None)` sends
  `{"problem": ..., "changes": ...}`. Keep the emit inside the lock as now.
- Files pill: a status line under the Sync now card (`#pr-sync-status`, 13 px, sub colour). On
  `sync_started`: "Syncing…". On `sync_finished` with no problem: "Library sync: %(added)s added,
  %(moved)s moved, %(removed)s removed", or "Library sync: nothing changed" when all are 0. With a
  problem: the problem text, in the danger colour. The line stays until the next sync or a reload;
  the toast notices stay too.
- Tests (`test_karaoke_sync_sweep.py`, real `EventSystem`): a clean sync sends its counts, a halted
  one sends the counts the halt left (deletes 0), a failed scan sends `changes` None; the socket
  payload has both keys. Page test: the status line and its strings exist.

#### Commit 11: `feat(processing): the stale list starts its own update`

- When the opened "Behind current version" list (`data-list="behind"`) has rows, append after them
  a full-width grey button "Update these %(n)s" with class `pr-run-open` and `data-mode="stale"`,
  so the existing handler opens the same run as Regenerate's Update stale songs. Built in
  `openList` for `name === 'behind'` only; the click is inside `.pr-songs`, which the row toggle
  already ignores.
- Tests: the script builds the button for the behind list only, with mode `stale`.

#### Commit 12: `feat(renamer): the renamer in the phone row style, 100 songs at a time`

Page, `templates/batch-song-renamer.html` (rewrite):

- Above the title, a back link "Library tools" with a left chevron to
  `url_for('processing.processing') + '#tools-files'`. Check in the running app that the hash
  survives the SPA (Processing reads it before the SPA drops it); if it doesn't, add `no-spa` to the
  link.
- Title "Rename songs" (replaces "Batch Song Renamer" in the template and the route's `title`).
- Pinned bar (`.pin-top`): the To rename / All songs toggle in Browse's `.bp-toggle` look (links
  with `aria-current`, as Browse's sort toggle), then the Accept all slot (commit 13 fills it).
- Rows (`#rn-rows`): one per song, alternating backgrounds as `.sr-row` does. Each row: the current
  name (untidied, ID removed: today's `song.name`) in 13 px sub colour, wrapping; under it either
  - the name box (`input.rn-name`, dark background, 44 px, 15 px bold) and a 44 x 44 grey check
    button (`button.rn-accept`, `aria-label` "Accept new name", the `icon-ok` icon), or
  - for a song whose name already matches its suggestion, just the name, 15 px bold, no box.
- Box states, set by the server on load and by the script on input (a class on the row):
  - suggestion: grey border;
  - hand edit (value differs from `data-suggestion`): amber border and the line "Your edit, not the
    suggestion" under the box;
  - no suggestion: empty box with placeholder "Type a new name", amber border, the line "No
    suggestion: type a name to rename it", check disabled until the box holds a non-blank name.
    The old `N/A` value goes.
- After a successful accept, the row becomes the name-only form showing the new name (from the
  server's `new_file_name`, ID removed via the same `filename_from_path` the route uses, or the
  submitted name if that is simpler to get right). Errors show the server's message as a notice, as
  now.
- Both views end with a full-width outline button: All songs "Load the next 100", To rename "Look
  for more to rename". Hidden when nothing is left.
- Delete: the "compared online / internet connection" paragraph, the "Showing all songs |" text
  links, the table CSS and its Portuguese comments, `alert()` error handling (use
  `showNotification`), and the misspelt `fecthSongs`/`fecthMoreSongs`.

Route, `routes/batch_song_renamer.py`:

- `RESULTS_PER_PAGE = 100`.
- Replace the three inline template strings with one row partial, `templates/rename_rows.html`
  (rendered with `render_template`), used by both endpoints. No number column, no `skip`.
- All songs pages by "load more" like To rename: `get_all_songs` takes the start index and returns
  `{"html", "next_index", "done"}`; To rename returns the same keys (its `song_index` cursor becomes
  `next_index`). Drop the numbered pagination and `flask_paginate`'s import; remove
  `flask-paginate` from `pyproject.toml` and `requirements.txt` if nothing else imports it (nothing
  did on 2026-12-04).
- Known and accepted: the song list is sorted by path, so a rename between two loads can shift the
  next load by a row. One admin; a reload fixes it. Don't fix; no open-issues entry.
- Tests (`test_batch_renamer.py`): rows render with the box and check for a differing name, the
  name-only form for a match, the empty amber box for no suggestion; no number column; a load
  returns at most 100 rows and the right `next_index` / `done` for both views; the page has the back
  link to `#tools-files` and no "online" text. Keep the existing suggestion and rename tests passing.

#### Commit 13: `feat(renamer): Accept all renames every shown song in turn`

- Pinned bar: "Accept all %(n)s shown" (grey filled, full width), `n` = rows that still have a box
  with a non-blank value; disabled at 0 ("Nothing left to accept"). Recount on every input, accept
  and load.
- Click: the bar shows an in-place confirm, "Rename %(n)s songs to the names in their boxes?",
  plus " Songs with an empty box are skipped." when any are, with "Rename %(n)s" (primary) and
  "Cancel".
- Rename: posts each row's box value to `batch_song_renamer.rename_song` one at a time, in page
  order (never in parallel: each rename moves files and updates the database). Each success turns
  its row name-only. On the first failure, stop, show that row's server message as a notice, and
  leave the rest as they are. Buttons stay disabled while it runs.
- Tests: the script holds the sequential chain (a single in-flight post), the skip rule and the
  stop-on-failure path; the confirm strings exist.

#### Commit 14: `i18n: regenerate translation catalogs for Phase 6`

`pybabel extract` / `update`, the pre-commit whitespace fix, `compile_translations.py`, as row 3s5
did. Log the count of new and obsolete msgids.

**GATE B (Ken):** Ken uses Library tools (all three pills, a sync, a Force sync preview) and renames
songs with the renamer, including Accept all. His findings become Phase 6 fixes; then the branch
lands.

## 4. Naming rules (ratified by Ken, 2026-12-01)

Derived from Ken's own renames (original YouTube titles in
`<library>/youtube_titles.txt`, current names on disk).

1. **Film songs go film-first, singer dropped:** `Film (Year) - Title`. The year comes from the
   title, else from `LibraryHints` when it knows exactly one year for that film, else it's left out.
   A name that already has the curated `Singer - Title (Film, Year)` form keeps it (Ken's pop
   singles; the suggestion must not flip a finished name). Ken flips new pop singles by hand.
2. **Cast uploads follow rule 1:** `Encanto - Cast - We Don't Talk About Bruno (From
   "Encanto"/Sing-Along)` gives `Encanto - We Don't Talk About Bruno (Sing-Along)`.
3. **Featured artists stay, as `(feat. X)` after the title** (`ft.`, `feat.`, `featuring`, `w/`
   all become `(feat. X)`).
4. **Version tags:** keep `(Sing-Along)`, `(Live)` (also from "Live Performance", "Live At ..."),
   `(End Title)` and `(粵語版)`. Drop everything else: "Official ..." tags, HD/UHD/4K, Remastered,
   `(Choreography ver.)`, "Performance Video", `(粵)`.
5. **Chinese, Japanese and Korean names:** artist with the Latin name first, then the native name,
   no brackets (`周杰倫 Jay Chou` and `정국 (Jung Kook)` give `Jay Chou 周杰倫`, `Jung Kook 정국`).
   Title: native, then the English translation in brackets (`晴天 (Sunny Day)`). A missing
   translation comes from the Genius pick's title when that reads `<same native> (<Latin>)`.

Also:

- **Several artists:** commas, and `&` before the last (`Ariana Grande, John Legend` gives
  `Ariana Grande & John Legend`).
- **Order inside the name:** `Artist - Title (Translation) (feat. X) (Tag) (Film, Year)`.
- **Library hints:**
  - An artist or pipe side that `LibraryHints` knows as a film makes the song film-first (`"Golden"
    ... | KPop Demon Hunters`, `The Lion King - Hakuna Matata`, `Mulan | I'll Make a Man Out of
    You`).
  - A `Title - Artist` whose right side is a known artist and whose left isn't is swapped
    (`You and I - Ingrid Michaelson`).
- **Genius pick artist** only when the title names neither an artist nor a film; rule 5's order
  applies to it.

## Tests for song_naming (commit 5)

**Fixture** `tests/unit/data/song_naming/renames.jsonl`, one row per song:
`{"id", "input", "expected", "source", "expect", "why", "genius"}`.

- **`source: "ken"` rows.** Generate them once from `youtube_titles.txt` and the library on D:
  (`/home/ken/shared-drives/D:/Shared/pikaraoke-songs`, present only while Ken's RDP session is
  up).
  - Fields: `input` is the YouTube title, `expected` the current filename with the ID removed, and
    `genius` the bundle's `lyrics.genius` `{artist, title}` or null.
  - Keep only real renames: drop a pair whose title and filename are equal once every
    non-alphanumeric character (underscore included) is removed. These are yt-dlp's character
    swaps, not Ken's renames (about 5 such rows).
  - Expect roughly 109 rows.
- **`source: "rule"` rows** pin rules Ken hasn't applied yet. Use filename forms where shown, since
  the renamer reads filenames:
  - `Encanto - Cast - We Don't Talk About Bruno (From 'Encanto'_Sing-Along)` gives `Encanto - We
    Don't Talk About Bruno (Sing-Along)`
  - `Mandy Moore, Zachary Levi - I See the Light (From 'Tangled'_Sing-Along)` gives `Tangled (2010)
    - I See the Light (Sing-Along)`
  - `ZAYN - Dusk Till Dawn (Official Video) ft. Sia` gives `ZAYN - Dusk Till Dawn (feat. Sia)`
  - `王菲 - 容易受傷的女人 (粵語版) (Official Music Video)` gives `王菲 - 容易受傷的女人 (粵語版)`
  - `Bruno Mars, Anderson .Paak, Silk Sonic - After Last Night w_ Thundercat & Bootsy [Official
    Audio]` gives `Bruno Mars, Anderson .Paak & Silk Sonic - After Last Night (feat. Thundercat &
    Bootsy)`
  - `周杰倫 Jay Chou【雙截棍 Nunchucks】Official MV` gives `Jay Chou 周杰倫 - 雙截棍 (Nunchucks)`
  - `Ed Sheeran - Best Part Of Me (feat. YEBBA) (Live At Abbey Road)` gives `Ed Sheeran - Best Part
    Of Me (feat. YEBBA) (Live)`

**Hints are leave-one-out:** for each row, build `LibraryHints` from every library name except that
row's own file, or the expected answer leaks in.

**Expected misses (`expect: "manual"`, with `why`).** These need knowledge no title holds:

| id | song | why |
| --- | --- | --- |
| axySrE0Kg6k, RNprQYHenNI, CX11yw6YL1w, rg_zwK_sSEY | Ariana Grande & John Legend, Reflection, Ashes, ZAYN & Zhavia Ward | pop single kept singer-first (rule 1) |
| NJsa6-y4sDs, 9bFHsd3o1w0, 3JWTaaS7LdU, xFYQQPAOz7Y | I'm Alive, My Heart Will Go On, I Will Always Love You, Lose Yourself | film not in the title |
| WB9_sf6oV1o, wIyNAsmGrl0, CEw-7cMnBDY | S Club 7, Silk Sonic x2 | act name from knowledge |
| luotSpkyCVU, 68LBPvFhMx0, hj4e709GYf4, gAYL5H46QnQ | I Just Might, Jose & Mark, Let's Bash, Threw It On The Ground | no artist and no Genius pick |
| 8NJVNkzhJM4 | 明年今日 | Genius translation differs from Ken's |
| qu_FSptjRic | Beyond | `BEYOND` casing |
| AoON1CyhQAM, TZ0pXUb5jVU, 22QYya-LGDY | Wicked (2003) x3 | library knows two Wicked years |

- **Mechanical rule:** also mark `manual` any row whose expected film year appears in no *other*
  film-first library name (Mulan 1998, Pocahontas 1995).
- **Any other miss:** fix the rules, or add the row as `manual` with its `why` and list it in the log
  for Ken. Never loosen an expected name.

**Assertions:**

- every `expect: "exact"` row's suggestion equals `expected`;
- **a finished name stays put:** `suggest_name(expected)` equals `expected` for every row, `manual`
  ones included (hints leave-one-out as above, with the row's Genius pick);
- report the exact/manual counts in the log. The 2026-12-01 prototype got 63 exact before these
  rules; about 85-90 is the target.

## Checkpoints

- **Review due** after commit 3 (scanner core + concurrency), with three finder angles:
  - the diff/apply split can't let preview and run disagree;
  - Force Sync never deletes with nothing on disk;
  - the sync lock still covers the forced path.
- **Review due** after commit 6 (new algorithm across files), with three finder angles:
  - a finished name never gets flagged;
  - hints never leak a remake's year;
  - no dead Last.fm code is left.
- Commits 1, 2 and 4: Self-Review covers them.
- **Review due** after commit 13 (the sync move, the new `sync_finished` payload and the renamer's
  Accept all chain), over commits 7-13, with three finder angles:
  - the moved sync keeps every behaviour Info had: buttons disabled from start to finish, every
    problem key shown, Force sync posts only after the in-card confirm;
  - Accept all renames only rows with a non-blank box, one at a time, and stops at the first
    failure with the rows after it untouched;
  - nothing the phase replaced is left: Info's card and script, `library_stats`, Browse's link,
    the renamer's table, pagination and Last.fm text.
  Commits 7, 8, 11 and 14: Self-Review covers them.
- Landing on `dev` (after Phase 6, not after GATE A): copy commits 1-6, Phase 6's commits and every
  review fix (rows 3s1-3s7, 6r1, 6r2, and any Phase 6 fixes) in order with their messages; this plan
  stays on the branch.

## Log

| # | commit | hash | notes |
| --- | --- | --- | --- |
| 1 | `fix(renamer): a batch rename keeps the song's YouTube ID` | 5d15d3c6 | `_rename` appends `youtube_id_suffix(old_name)` before the case-only check unless `new_name` already ends with it; 4 new tests (dashed ID, bracketed ID, case-only via temp name, no-ID file); `test_batch_renamer.py` 22 passed, pre-commit clean |
| 2 | `feat(scanner): a renamed song that keeps its YouTube ID is a move` | 224f6b5d | `_detect_moves` runs `_pair_by_key` by basename then by `extract_youtube_id`; 5 new tests (3 of 4 renamed = 3 moves with state kept, IDs dropped still trips, shared ID pairs nothing, rename + folder move, no-ID file); `test_library_scanner.py` 29 passed, pre-commit clean |
| 3 | `feat(library): Force Sync removes missing songs past the safety check` | 0f1b6c93 | `LibraryScanner._plan` (pure diff) + `scan(force=)` + `preview` (`ScanPreview`); `Karaoke.sync_library(force)`/`preview_library_sync`; `GET /sync_library/preview`, `POST /force_sync_library` (admin 403 for guests); info.html Force Sync button, confirm, help line; tripped notice points to Force Sync. 13 new tests (scanner, routes, karaoke pass-through); full `tests/unit` 5362 passed; pre-commit clean. ui-check screenshots not done. **Review due** (plan Checkpoints, 3 angles) |
| 3r | review of `5d15d3c6..0f1b6c93` (`/code-review`, 3 plan angles) | — | 9 findings. Fixed: 1 (preview and run walk separately; POST carries no count), 2 (`os.walk` without `onerror`: an unreadable folder's songs count as missing), 3 (page ignores `already_syncing`), 5 (pre-existing: `_plan` walks before reading the DB), 7 (forced empty-disk trip logs the breaker text), 8 (ID-pass move keeps old `format`), 9 (empty library gets the missing-drive notice). Dropped: 4 (an unmounted drive with one file in its mount point passes the `on_disk == 0` guard) per Ken 2026-12-03, production songs are always on local disk; 6 (`thread.start()` raising leaks `_sync_lock`), not a reachable state worth code. Server `notification` events still reach no page (open-issues "Server messages never reach a screen"), so 3 and 7 matter in the page and log only |
| 3r1 | `fix(scanner): Force Sync deletes only what the admin confirmed` | 4690c7d4 | `scan(confirmed_missing=)` replaces `scan(force=)`, through `Karaoke.sync_library`/`_background_sync`; `POST /force_sync_library` requires form `missing` (int >= 0, else 400). `ScanResult.halt: ScanHalt \| None` replaces `circuit_tripped`; `_halt` order: `UNREAD_FOLDER` (any scan), then forced `EMPTY_DISK` / `OVER_CONFIRMED` (deletes > confirmed), then directory change bypass, then `BREAKER`. `_walk_disk` returns `(paths, unreadable_folders)` via `onerror`, logged; `ScanPreview.unreadable_folders`. `_plan` reads the DB before the walk. `detect_format` moved to `karaoke_database`; `apply_scan_diff` moves set `format`. Notice names `halt.value`; Force Sync hint only for `BREAKER`. New tests: fewer than confirmed, over confirmed, unreadable folder (plain + forced, preview count; `os.walk` wrapper calls `onerror`), download during the walk keeps its row, zip-to-mp4 move updates format, route 400 for missing/non-int/negative count. Full suite 5373 passed; pre-commit clean |
| 3r2 | `fix(info): Force Sync sends the confirmed count and says when it didn't run` | 90f918a3 | POST sends `{missing: preview.missing}`; `already_syncing` answer shows an `is-warning` notice (buttons stay disabled until `sync_finished`); preview checks reordered: `missing === 0` (info), `unreadable_folders > 0` (danger, new string), `on_disk === 0` (danger). 2 new MSG strings, catalogs not regenerated. No ui-check run. Pre-commit clean |
| 3r3 | review of `0f1b6c93..90f918a3` (`/code-review`, 3 angles: every delete path passes the unreadable and confirmed checks; page and route agree; DB-before-walk never turns a mid-scan change into a delete) | — | 9 findings, none dropped. Fixed: 1 (any unreadable folder, e.g. `lost+found`/`$RECYCLE.BIN` at a drive root, halts every delete forever), 2 (Force Sync checks the missing count, not the set: same-size swap deletes an unseen song), 4 (halted scan still saves `last_scan_directory`), 5 (pre-existing: directory change to an empty folder deletes every row), 6 (pre-existing: moves applied during an unreadable-folder halt), 7 (pre-existing, raised to Critical: server notices reach no page, so a halted sync shows only "Library sync complete"), 8 (missing root reported as unreadable folder, not empty disk), 9 (over-confirmed halt advises "Sync again"), 3 docstring only. Logged: 3 (rename during the walk deletes a no-ID song's row; `SongManager.rename` moves files before `update_path`) in open-issues "Library tools: rare races" |
| 3r4 | `fix(scanner): Force Sync deletes only the missing songs the admin was shown` | 05190d64 | `ScanPreview.missing_digest` = sha256 of sorted `to_delete` joined by NUL; `scan(confirmed_digest=)` replaces `confirmed_missing`, through `Karaoke.sync_library`/`_background_sync`; `POST /force_sync_library` requires non-empty form `missing_digest` (else 400); page posts it. `ScanHalt.CHANGED_SINCE_PREVIEW` replaces `OVER_CONFIRMED` (any difference halts, fewer included). Retry text per halt: `BREAKER` (Sync Now / Force Sync), `CHANGED_SINCE_PREVIEW` (Force Sync again to review the new list), else "Sync again once it is fixed". Tests: same-count swap halts, more missing halts, forced tests use the preview digest; route tests for digest. Full suite 5372 passed; pre-commit clean |
| 3r5 | `fix(scanner): unreadable system folders block nothing; no songs on disk always halts` | 3de054d1 | `_walk_disk` returns failed folder paths; `_plan` counts only those `_may_hold_songs` (some DB path under the folder). With any such folder, `moves = []` and move targets stay out of `to_insert` (paired on the next full read). `_halt` order: `EMPTY_DISK` (every scan), `UNREAD_FOLDER`, forced digest check, directory-change bypass, `BREAKER`. `last_scan_directory` saved only when `halt is None`. Page preview order: `missing === 0`, `on_disk === 0`, `unreadable_folders > 0`. `_plan` docstring states the rename window. 5 new tests (system folder blocks nothing, copy elsewhere not a move, directory change to empty folder halts, halted change kept for next sync, missing root is `EMPTY_DISK`), all fail on the old scanner. Full suite 5377 passed; pre-commit clean |
| 3r6 | `fix(info): a halted or failed sync says so instead of "Library sync complete"` | 4bef5935 | `_apply_scan_result` returns the halt notice (or None); `_background_sync` emits `sync_finished` with it, default "Library sync failed. Check the log." when the scan raises; socket payload `{"notice": ...}`; page shows it `is-danger` for 10 s, else the success notice. Notice text is server English (untranslated). 3 new/changed tests. Full suite 5379 passed; pre-commit clean. No ui-check run |
| 3r7 | review of `90f918a3..4bef5935` (`/code-review`, 3 angles: fingerprint mismatch, empty disk or unreadable folder each stop the deletes and moves they should; page, route and `sync_finished` agree on every halt and failure; skipped moves and unsaved directory on a halt never repoint a row or lose a change) | — | 9 findings, none dropped. Fixed: 1 (Critical: `_may_hold_songs` lets a song moved into a new unreadable folder lose its row), 4 (`sync_finished` emitted after the lock is released), 5 (CHANGED_SINCE_PREVIEW notice says to check the song directory), 6 (halt and failure notices are server English), 7 (sync tests use a MagicMock `events`), 8 (failed sync requests re-enable the buttons silently), 9 (empty-folder notice only mentions the drive). Logged in open-issues "Library tools: rare races": 2 (pre-existing: breaker halt still applies moves), downgraded from Critical per Ken 2026-12-03, production songs always on local disk, so it needs a drive mounted inside the song folder; 3 (pre-existing: halted first scan with no saved directory loses the change). Open-issues TV screens catalog entry removed: 9552181d had already put both labels in every `.po` |
| 3r8 | `fix(scanner): every unreadable folder blocks deletes again` | 30381527 | `_may_hold_songs` deleted; `_plan` counts every failed folder (`unreadable_folders=len(failed_folders)`) and clears moves on any. Test `a_folder_holding_no_library_songs_blocks_nothing` replaced by `a_song_moved_into_a_new_locked_folder_keeps_its_row` (fails on the old scanner). `test_library_scanner.py` 46 passed; pre-commit clean |
| 3r9 | `fix(info): sync results arrive in order and in the page's language` | 038fc289 | `sync_finished` carries `problem`: `ScanHalt` name lower-cased, `"failed"` (default when the scan or apply raises), or None; socket payload `{"problem": ...}` via new `Karaoke._send_sync_finished` (replaces the lambda). `_background_sync` emits inside `try`, releases the lock in the inner `finally`. `_apply_scan_result` returns None again; halt sends one `danger` notification (`halt.value` + song folder), the separate `logging.error` and retry dict removed; `ScanHalt` import dropped from karaoke.py. `ScanHalt.EMPTY_DISK` text: "no songs were found in the song folder". info.html: `syncProblems` table (5 MSG strings) used by `sync_finished` (unknown key falls back to `failed`) and the preview's `on_disk === 0`; `syncRequestFailed` (1 MSG string) on the Sync Now, preview and POST `.fail`. Tests on a real `EventSystem`: `sync_finished` seen with the lock held for clean, each halt and failed; lock released when the handler raises; socket payload for None/breaker/failed. Page script parses (deno, template tags stripped). No ui-check run. Full suite 5385 passed; pre-commit clean |
| 3r10 | `i18n: regenerate translation catalogs for library sync` | 377485fe | `pybabel extract` / `update`, pre-commit whitespace fix, `compile_translations.py`. 13 new msgids (the 6 from 3r9, plus Force Sync button, help line, confirmation, 3 notices from 3r2/3r4, rename-in-use), 0 obsolete. All untranslated; every `.mo` differs only in POT-Creation-Date |
| 3rw | history rewritten 2026-12-03, per Ken | — | The commits of rows 3r1-3r10, and two removals made after them (`d928b4eb` `refactor(scanner): drop the unreadable-folder halt`: halt, preview count, page notice and move clearing deleted, walk logs only; `9be2bbcd` wip: Force Sync fingerprint dropped, `scan(force=)` back, route takes no form field), are no longer on the branch; all sit under the local tag `backup/batch_rename-before-rewrite` (not pushed). Why: under the production profile (CLAUDE.md, Ken 2026-12-03: one admin, local disk, one library folder not at a drive root) the unreadable-folder halt and the Force Sync fingerprint guarded nothing, and fixing them produced later findings 3r3 1, 2, 6, 8 and 3r7 1, 5, 8. The surviving changes are regrouped on `c45a68b2` as rows 3s1-3s7; rows 1-4 keep their hashes. Net code equals `9be2bbcd` except `Karaoke.sync_library`'s docstring (as `0f1b6c93` wrote it) and `test_admin_sync_routes.py` (unchanged from `0f1b6c93`). 3r7 findings 2 and 3, logged in open-issues by `8d343378`, are dropped under the profile: 2 needs a drive mounted inside the song folder; 3 needs no saved scan directory, which production has had since `aa61b5ac` |
| 3s1 | `fix(scanner): a rename to another file type updates the song's format` | 4ff2ffc6 | 3r finding 8. `detect_format` moves to `karaoke_database`; `apply_scan_diff` moves set `format`. Test: zip-to-mp4 rename by ID. `test_library_scanner.py` + `test_karaoke_database.py` 72 passed |
| 3s2 | `fix(scanner): read the DB before the walk, and log folders the walk can't read` | b65d2519 | 3r findings 5 and 2 (log only). `_plan` reads metadata and DB paths before `_walk_disk`; `os.walk(onerror=)` logs `Scan: cannot read <path>`. Test: download during the walk keeps its row. `test_library_scanner.py` 36 passed |
| 3s3 | `fix(scanner): no songs on disk halts every sync; a halted scan keeps the directory change` | e4da7b1c | 3r3 findings 4, 5, 8; 3r finding 7. `ScanHalt` (`BREAKER`, `EMPTY_DISK`) replaces `circuit_tripped`; `_halt` order: `EMPTY_DISK`, force, directory change, breaker. `last_scan_directory` saved only when `halt is None`. `_apply_scan_result` sends one `danger` notification naming `halt.value` and the song folder. Tests: directory change to an empty folder, halted change kept for the next sync, missing root is `EMPTY_DISK`; breaker notice on a real `EventSystem`. 53 passed (scanner, sync, routes) |
| 3s4 | `fix(info): the page says when a sync removed nothing or failed` | 96124f05 | 3r3 finding 7; 3r finding 3; 3r7 findings 4, 6, 7, 8, 9. `sync_finished` carries `problem` (`ScanHalt` name lower-cased, `"failed"`, or None) via `Karaoke._send_sync_finished`; emitted before the lock release (inner `finally`). info.html: `syncProblems` (breaker, empty_disk, failed) for `sync_finished` and the preview's `on_disk === 0`, now checked after `missing === 0`; `already_syncing` notice on the Force Sync POST; `syncRequestFailed` on all three `.fail`. Tests on a real `EventSystem`: lock held for clean, each halt and failed; lock released if the handler raises; socket payload. Page script parses (deno, template tags stripped). No ui-check run. 23 passed (sync, routes, info) |
| 3s5 | `i18n: regenerate translation catalogs for library sync` | 8d6cb67e | `pybabel extract` / `update`, pre-commit whitespace fix, `compile_translations.py`. 10 new msgids, 0 obsolete; all untranslated, every `.mo` differs only in POT-Creation-Date |
| 3s6 | `docs(open-issues): a rename during a library sync can drop a song's row; TV catalog entry done` | 3198183d | Entry from 3r3 finding 3 (record now points at this plan's row 3r3). TV screens catalog entry removed: `9552181d` had already regenerated both labels |
| 3s7 | `docs(claude): review findings are triaged against a production profile` | e1d9e80d | Review Triage gains the profile; findings outside it are dropped, not fixed or logged. Full suite on 3s7: 5374 passed; pre-commit clean on every changed file |
| 4 | `fix(genius_query): read "w_" as a credit` | ad2b6809 | **Only the `w_` fix landed.** `_prepare` maps `\bw_(?=\s)` to `w/` before the pipe rule; `After Last Night w_ Thundercat ...` now parses to title `After Last Night`; 1 new test (not a fixture row). **Leading-dots fix dropped:** keeping the dots in `_tidy` changed 2 fixture rows in `test_every_title_parses_into_its_frozen_parts` (the `Britney Spears - ...Baby One More Time (Official Video)` row's title becomes `...Baby One More Time`, and `The Disturbing Truth About Mirrors Nobody Talks About \|. Spooky Week 2026` gets film `. Spooky Week`) and 2 query-replay tests; reverted, no fixture row edited. `Britney Spears - ...Baby One More Time` goes to commit 5's expected-miss list (or song_naming restores the dots itself, Ken's call). `test_genius_query.py`, `test_song_match.py`, `test_search_routes.py`: 157 passed; pre-commit clean |
| 4→5 | ruling (Opus, 2026-12-03): leading dots, option B | — | **Changes commit 5's scope.** `song_naming.suggest_name` keeps a run of dots that sits directly before the parsed title in its input (title only, never artist or film; `genius_query` unchanged). The Britney row (C-u5WLJ9Yk4) is `exact`, not `manual`. Facts: the D: file is `Britney Spears - ...Baby One More Time` (Ken keeps the dots); its bundle has no `lyrics.genius`, so the input is the only source of the dots; `_tidy` strips ASCII `.` but not `…`. Option A fails §Tests' "a finished name stays put" assertion, which covers `manual` rows (the on-disk name would come back without the dots), and would flag a finished file in commit 6. Option C edits the `library.jsonl` Britney row and changes 2 query-replay tests. Running `genius_query.parse` over every D: name turned up no other title or artist that loses edge dots. |
| 5 | `feat(lib): song_naming suggests a filename in the library's own style` | cc9f6b87 | `pikaraoke/lib/song_naming.py`: `LibraryHints` (film years from film-first names only, known artists), `GeniusPick`, `suggest_name`; per the 4→5 ruling it keeps a run of dots directly before the parsed title in its input (title only; `genius_query` unchanged). Output drops `? * " < > : \` (Windows refuses them; Ken's names have none) and straightens curly apostrophes. `genius_query` docstring names `song_naming` as a consumer. Fixture `tests/unit/data/song_naming/renames.jsonl` (116 rows: 109 `ken` + 7 `rule`) and `library.txt` (the 249 file names, IDs kept so hints are leave-one-out by `id`). **Counts: 91 exact (84 `ken` + 7 `rule`), 25 manual (all `ken`)**; the Britney row (C-u5WLJ9Yk4) is exact. Manual = the plan's table of 20 + 5 by the mechanical year rule (Mulan 1998, Pocahontas 1995, Camp Rock 2008, Tangled 2010, The Outsiders 2024; Wicked For Good 2025 stays exact because its title holds the year). **No other misses.** The 3 Wicked rows' `why` says what the code does (the title names the act "Wicked the Musical", not the film), not the table's "two Wicked years": leave-one-out leaves one Wicked year (2003). Every row, manual included, stays put. `test_song_naming.py` 227 passed; with `test_genius_query.py` and `test_song_match.py` 340 passed; full `tests/unit` 5601 passed; pre-commit clean. Also swept over every library name (not asserted): the suggestions read right (Official tags dropped, feat. moved, film-first with known years), except pipe titles with no known film (`Mulan \| Title` before the library knows Mulan reads `Title - Mulan`) and the `#OutofOz - 'Defying Gravity' WICKED Studio Sessions` file (garbled): both are for commit 6's GATE A read |
| 6 | `feat(renamer): suggestions in the library's style, flagged against the real filename` | b394de0b | `routes/batch_song_renamer.py`: `_library_hints` (once per request, from every song's untidied name), `_genius_pick` (`read_bundle(parent, stem)` -> `lyrics.genius` `{artist, title}`, both non-empty strings or None), `_row` (untidied name, `suggest_name`, `sanitize_filename`, `_names_match` on the untidied name) shared by `get_all_songs` and `get_songs_to_rename`; the template's Old name column and `data-old-name` show the untidied name. A song with no suggestion still shows `N/A` and is flagged, as before. **Deleted:** `get_song_correct_name`, `lookup_lastfm`, `_song_name_cache`, `clear_song_name_cache`, `has_artist_title_separator`, and the Last.fm result scoring with every helper only it used (`score_result`, `get_best_result`, `_detect_artist_first`, `_preserve_original_artist`, `_strip_artist_from_track`, `_split_query_parts`, `_remove_accents`, `SPECIAL_VERSION_KEYWORDS`, ...); `metadata_parser` -361 lines. Kept: `search_lastfm_tracks`, `clean_search_query`, `regex_tidy` (callers: `metadata_api`, `library_regen`, `song_manager`). Tests: 5 new route tests (differing name flagged and match skipped, hints give a film its year, bundle Genius pick gives the artist, bundle without a pick leaves a bare title alone, accepting the suggestion posts through the ID-keeping path); `test_metadata_parser.py` loses the tests of deleted code and its rate-limit tests now call `search_lastfm_tracks`. Full `tests/unit` 5552 passed (5601 before: the deleted tests); pre-commit clean. Notes for the review: the page's hints include the song's own name (the fixture tests are leave-one-out); each row reads its bundle JSON, so "load more" over a long run of already-matching songs reads one bundle per song. No ui-check run. **Review due** (plan Checkpoints, 3 angles); then GATE A |
| 6r | review of `b394de0b` (`/code-review high`, 3 plan angles) | — | 9 findings. Fixed in 6r1: 1 (non-dict bundle levels raise in `_genius_pick`), 2 (`read_bundle` let `UnicodeDecodeError` through), 3 (film name holding " - " re-flagged after accept: Camp Rock 2 x2 in the library; Ken took the spelling `Camp Rock 2 The Final Jam - ...`), 5 (Genius tag `(TWN)` and `Genius ... Translations` accounts in the artist), 6 (`【官方MV】` read as the title, suggestion starts with "- "), 7 (`has_youtube_id` dead), 8 (`_RATE_LIMITED` sentinel dead), 9 (every row reads its bundle). Not fixed: 4 (hinted year goes to the other version of a film; follows ratified rule 1; all 8 library songs that take a hinted year get the right one) logged in `plans/open-issues.md` "A film song can be given the other version's year". Not done from 5: preferring a library-known artist over the Genius pick (stripping the tag already gives the library's `A-Lin`) |
| 6r1 | `fix(renamer): odd bundles, Genius tags, junk brackets and dashed films` | 02a27498 | `read_bundle` catches `ValueError` (bad JSON, non-UTF-8) and returns None for a non-dict; `_genius_pick` checks `lyrics` and `genius` are dicts. **`suggest_name`'s third argument is now `Callable[[], GeniusPick \| None]`** (section Phase 4's signature line is superseded), read at most once via `functools.cache` and only for the artist of a bare title or a native title's translation; the route passes `lambda: _genius_pick(song)`. `_usable_pick`: `GENIUS_ACCOUNT` (`^Genius\b`) gives no pick, `GENIUS_TAG` strips a trailing `([A-Z]{2,4})`. `JUNK_LENTICULAR` drops a `【...】` holding only upload words before `parse`. `_compose` writes a film-first film's inner " - " as a space. `has_youtube_id` + `TestHasYoutubeId` and `_RATE_LIMITED` removed. New tests: 5 odd-bundle shapes (route), pick not read when unneeded, tag dropped, translation account ignored, junk bracket, dashed film round-trip, every library suggestion suggests itself (all 249 names). Full `tests/unit` 5557 passed; pre-commit clean. No ui-check run. Next: GATE A |
| 6r2 | `fix(renamer): a song's own name no longer swaps its sides; studio tie-ins are not films` | a1973c06 | GATE A's two rows. `_read_sides` swaps a dash pair only when the artist side is non-empty: the page's hints include the song's own name, so `Take Me Or Leave Me - Rent (2005) (Subtitled)` (no artist) read its title as a known artist, swapped, and came out empty (N/A); it now gives `Rent (2005) - Take Me Or Leave Me`. `STUDIO_FILM` (`(from <Studio>'s 'Film')`) clears the film when a singer is named, so `Justin Timberlake - CAN'T STOP THE FEELING! (from DreamWorks Animation's 'TROLLS') (Official Video)` gives `Justin Timberlake - CAN'T STOP THE FEELING!`; chosen over the broader "drop the film when its year is unknown", which would reverse the pinned `Tangled - Title` rule 1 behaviour. 2 new tests. Full `tests/unit` 5559 passed; pre-commit clean. No ui-check run. Phase 6 (page usability) added to the plan, not started |
| 7 | `feat(processing): Library tools splits into Songs, Files and Regenerate pills` | f04a4cf1 | Read both mockup boards and notes first. `#pr-pin` gets `.pr-pills` (Songs / Files / Regenerate, `.pr-pill` buttons with `aria-pressed`, no counts) under the toggle, shown only on Library tools; the Jobs chips hide there as before. The old "no gap under the toggle" rule is deleted (the pills sit under it). `#pr-tools` is three `.pr-pane` containers: Songs (Library + By lyric source), Files (header "Library files" only), Regenerate (banner, run cards, Add playlist); each first header is `.is-first`. Script: `state.pill`, `PILLS`, `showPill` (sets pressed + pane, `closeLists()`, writes `#tools-<pill>`), `setHash`; `showTab(hash)` parses `tools`, `tools-songs`, `tools-files`, `tools-regen` (unknown tab: Jobs; unknown pill: the pill already showing, Songs at load); counts and run still load once per tab visit. Tests: pills pinned with Songs pressed, each section in its pane, hash reading and writing, a pill loads nothing; `aria-pressed="false"` count 4 -> 6, `section()` helper ends at `pr-sec` with or without `is-first`. `test_processing_page.py` 51 passed; script parses (deno, template tags stripped); pre-commit clean. No ui-check run yet (after commit 9). **Notes:** `library_run.html`, `playlist.html` and `routes/library.py:123` still link to `/processing#tools`, which now opens Songs; their Regenerate-side callers would land better on `#tools-regen` (not changed: not in the plan; Ken's call). The spec itself had not been committed when this phase started; it went in as its own docs commit just before this row |
| 8 | `feat(processing): the batch renamer opens from Library tools, not Browse` | 00ce4d5e | Files pane: `a.pr-go` link row to `batch_song_renamer.browse` (60 px slot with `icon-edit`, title "Rename songs", sub "Suggests names in the library's style", decorative inline-SVG chevron in `.button.sr-btn`, `aria-hidden`); the `pr-go` rule is in processing.html. `files.html`: `.bp-batch` link and its two rules deleted (Browse's `.box` rule kept: other children may anchor to it). Tests: `test_files_routes.py` loses the guest "Edit all songs" assertion and the stub for `batch_song_renamer.browse`, gains `test_an_admins_browse_has_no_link_to_the_renamer` (a template that still called `url_for` for it would now fail); `test_processing_page.py` stubs the endpoint and tests the Files row (link, pencil, text, chevron). The old `pr-link` guard test is why the class is `pr-go`. Both files 97 passed; pre-commit clean. No ui-check run yet |
| 9 | `feat(processing): Sync now and Force sync move from Info to Library tools` | 3865b496 | Files pane: two `.pr-run` cards under the rename row. Sync now: grey `#pr-sync` "Sync". Force sync: `.is-stacked` card, `#pr-force` "Preview" in `.is-delete` (the red outline; Reset all's own button is a grey outline and its test says "not red", so the spec's "same look as Reset all" is read as the board's red), in-card `#pr-force-confirm` with `#pr-force-text`, `#pr-force-yes` (`is-danger`, "Remove N") and `#pr-force-no` ("Keep them"). Script moved from `info.html`: `lockSync` (both buttons off, Sync loading) from the click or `sync_started` to `sync_finished`; Sync GETs `admin.sync_library`; Force's preview checks `missing === 0` (info notice), then `on_disk === 0` (empty_disk notice), else asks "%(missing)s of %(total)s songs have no file. Remove them from the library?" with `total = on_disk + missing`; Remove posts `admin.force_sync_library` (`already_syncing` gives the warning notice); every `.fail` goes through `syncRequestFailed`; `sync_started` also closes an open confirm; `sync_finished` re-enables, calls `loadOverview()`, shows the problem notice (10 s) or "Library sync complete". Socket handlers are `off` then `on` inside the ready block with `pipeline_updated`. Kept msgids: the 3 problem strings, request-failed, nothing-missing, already-syncing, "Library sync complete". New: Sync now, Sync, Force sync, the two subs, Preview, the question, "Remove %(n)s", "Keep them" (catalogs in commit 14). **Deleted:** Info's `<h1>Song Library</h1>` + card, its stats and sync script, the `confirm()` text and 2 help lines; `admin.library_stats` (no tests used it). Tests: Info has none of the sync controls (`test_info_renders`); Files pill has both cards in order, the in-card confirm markup, the script holds the 3 endpoints, the preview order, post-after-Remove, no `confirm(`, the `sync_finished` handler. Full `tests/unit` 5569 passed; pre-commit clean; script parses (deno). **Screenshots at 390 px** (a throwaway Playwright script against `pr_app.py` with `SEED=1`, shots in the scratchpad, not kept): Songs / Files / Regenerate pills with the right one pressed and the hash `#tools-songs/files/regen` written; the Files pane matches the board (pencil slot, chevron button, both cards, red outline Preview); Force sync's confirm opens in its card with Sync and Preview greyed behind it (the preview response is stubbed in the browser: the harness's fake karaoke has no `preview_library_sync`); a failed preview shows the request-failed notice. No console errors. Not looked at: a real sync (the harness karaoke can't run one) |
| 10 | `feat(library): a finished sync tells the page what it changed` | ace5e6f2 | `_background_sync` emits `("sync_finished", problem, changes)`, `changes = {added, moved, deleted}` read from the `ScanResult` right after the scan (so a halted scan sends what the halt left, deletes 0; None only when the scan raised), still inside the lock; `_send_sync_finished(problem, changes=None)` sends `{"problem", "changes"}`. Files pane: `#pr-sync-status` (`role="status"`, 13 px, sub colour) between the two cards: "Syncing…" on `sync_started`; on `sync_finished` the problem text in `--dark-danger-text` (`.is-bad`), else "Library sync: %(added)s added, %(moved)s moved, %(removed)s removed" or "Library sync: nothing changed"; the toasts stay. Tests (`test_karaoke_sync_sweep.py`, real `EventSystem`): clean sync sends 1/2/3, every halt sends the counts it left with deletes 0, failed scan sends None, socket payload has both keys for None/breaker/failed; page test for the status line, its three strings and the handler. `test_karaoke_sync_sweep.py` + `test_processing_page.py` 71 passed; pre-commit clean. Screenshots for it are in the commit 12 pass |
| 11 | `feat(processing): the stale list starts its own update` | 733867c3 | `openList` appends, for `behind` only and only when it has rows, a full-width grey `button.pr-btn.pr-run-open` `data-mode="stale"` "Update these %(n)s" (`n` = the rows shown; the list route has no cap), handled by the existing run-open click (it sits inside `.pr-songs`, which the row toggle ignores). **Side fix the button needs:** `loadOverview` disabled every `.pr-run-open` by its `[data-count]` child, which the new button has none of, so it would have been disabled by any refresh (a finished sync calls `loadOverview`); it now sizes only `#pr-run-card .pr-run-open`. Test asserts the script builds it for `behind` only, mode `stale`, after the song rows, and the narrowed selector. `test_processing_page.py` 58 passed; pre-commit clean. Screenshot at 390 px: the open stale list shows its rows, then the button, enabled, no console errors |
| 11a | `refactor(phone-rows): the pinned two-way toggle is one shared rule` | ec9f8274 | **Not in the plan's list; added before commit 12.** The renamer's To rename / All songs toggle would be the third copy of Browse's `.bp-toggle` (Processing's `.pr-toggle` was the second, its own comment said "a third user extracts them"; CLAUDE.md Refactoring: a pattern's third copy). `phone-rows.css` gains `.sr-toggle` (children `:is(a, button)`, the pressed one by `aria-current="true"` or `aria-pressed="true"`, same specificity as Browse's old rule so Bulma's link hover can't recolour it); `files.html` and `processing.html` use it and lose their copies; script selectors and tests renamed (`bp-toggle`/`pr-toggle` -> `sr-toggle`). The chips keep their one extra copy (only Processing and Browse). `test_files_routes.py` + `test_processing_page.py` 103 passed; pre-commit clean. Processing's toggle checked in the browser (computed height/colour/weight unchanged); Browse's page 500s under the harness's fake karaoke, so only its CSS equivalence is checked |
| 12 | `feat(renamer): the renamer in the phone row style, 100 songs at a time` | 58840038 | **Page** (`batch-song-renamer.html`, rewritten): back link `a.page-back.no-spa` "Library tools" to `processing#tools-files` (the other pages' back links to Processing are `no-spa` with the `&lsaquo;` glyph; `no-spa` chosen over testing whether the hash survives the SPA), title "Rename songs", pinned `.sr-toggle` of two links (`aria-current`), `#rn-rows`, "Loading songs..." line, "No songs to show." when a view ends empty, `#rn-more` full-width outline button (All songs "Load the next 100", To rename "Look for more to rename", hidden when `done`). **Rows** (`rename_rows.html`, one partial for both endpoints, `render_template`): `.sr-row.rn-row`; a pending row is the name on disk (13 px, sub colour), `input.rn-name` (44 px, 15 px bold, placeholder "Type a new name", `aria-label` "New name for <name>") and `button.rn-accept` (44 px, `icon-ok`, `aria-label` "Accept new name", disabled while blank); an in-style row is `.rn-final` alone, 15 px bold. State is a class: `is-none` (no suggestion or box cleared: amber border + "No suggestion: type a name to rename it"), `is-edited` (box differs from `data-suggestion`: amber + "Your edit, not the suggestion"), `is-done`; the script's `refreshRow` flips them on input, `renameRow` posts one row and turns it into `.rn-final` showing the server's `name`; errors go through `showNotification`. **Route:** `RESULTS_PER_PAGE = 100`; `SongsQuery(next_index >= 0)`; `get_all_songs` is `/batch-song-renamer/get-all-songs` (no page in the path) and both endpoints answer `{html, next_index, done}` via `_rows_reply`; To rename scans on from `next_index` until 100 flagged rows or the end. Rename's reply gains `name` (`filename_from_path(new_path, tidy=False)`, so what `SongManager.rename` actually wrote after sanitising). Deleted: the three inline template strings, the table CSS and Portuguese comments, `fecthSongs`/`fecthMoreSongs`, `alert()`, "compared online" paragraph, "Showing all songs |" links, the `page` query and `Pagination`; the stray `_("Accept suggested name")` MSG line. `flask-paginate` removed from `pyproject.toml`, `requirements.txt` and `uv.lock` (hand-edited: package block, the dependency entry and the `requires-dist` line; `uv lock --check --offline` passes; nothing else imports it, `.kilo/worktrees/*` aside). **Tests** (`test_batch_renamer.py`, 45): box and check for a differing row, name-only for a match (All songs), the empty amber disabled box for no suggestion (`Official Music Video`: `suggest_name` gives None; a bare title like "Karaoke night intro clip" is not no-suggestion, it is suggested "Karaoke night intro"), no number column or table, both views give 100/100/50 rows with `next_index` 100/200/250 and `done`, To rename skips 120 matches then stops at 100 flagged, empty and done when nothing is flagged, negative start refused (422), the page's back link / title / no "online" / no pagination / no `alert(`, the toggle and per-view button and endpoint, the script's state and notice lines; the old suggestion and rename tests pass on the new markup (`data-suggestion`). Full `tests/unit` 5584 passed; pre-commit clean. **Screenshots at 390 px** (row JSON made by the real route and template, served to the page in the browser; the harness karaoke has no library): rows read as the board, long names wrap, suggestion / hand edit / no suggestion boxes right, Accept posts the box value and turns the row into the returned name, All songs shows the in-style row as a bold name, back link `/processing#tools-files`; no console errors. Not seen: the real Accept (rename mocked) or a real 100-row load. Judgement calls for Ken: in-style rows and renamed rows show one bold line (the board's renamed row repeats the old name above it; the section says "just the name"); the empty-view line is new text |
| 13 | `feat(renamer): Accept all renames every shown song in turn` | 3f082011 | Pinned bar under the toggle: `#rn-all-ask` (grey, full width, "Accept all %(n)s shown", disabled "Nothing left to accept" at 0 and while the chain runs) and `#rn-all-confirm` (the question, "Rename %(n)s" `is-primary`, "Cancel"; the question adds " Songs with an empty box are skipped." when any row has a blank box). `n` = rows that still have a box with a non-blank value (`readyRows`); `recount()` runs from `refreshRow` (every input), after a successful rename and after a load, and withdraws an open question that is now out of date. **Chain:** `rows = readyRows().toArray()` taken at the click, then `renameRow(rows.shift()).then(ok => ok ? next() : setRunning(false))`: one post in flight, page order; `setRunning(true)` makes the boxes readonly, disables every check and `#rn-more` until the end; `renameRow` (the single-row path from commit 12) shows the server's message as a notice on a failure, so the chain stops with that message and the rows after it keep their box and state. Uses `libraryPages.fill` (the page now loads `library-pages.js`) rather than a second copy. Tests (`test_batch_renamer.py` 48): bar markup and strings, the count and the skip rule, the sequential chain (single `renameRow` call site, no `each`/`map`, `setRunning` before the first post, stop on the first `false`). Page script parses (deno). Browser run at 390 px against a mocked rename endpoint: button reads "Accept all 3 shown" with one blank box, the question carries the skipped line, Cancel restores the button, typing in the blank box makes it 4, Accept all posted row 1 then row 2 (answered with an error) and stopped: no third post, rows 3 and 4 untouched, row 1 now a bold name, buttons back on, no console errors. Not run: a real rename of real files (Ken's GATE B). Full-suite run after commit 14. **Review due now** (plan Checkpoints, over commits 7-13) |
| 13r | review of `f04a4cf1^..3f082011` (`/code-review high`, 3 plan angles) | — | 8 findings, all 3 angles clean. Verified by hand: 1 (Force sync total `on_disk + missing` counts new files on disk: 100 entries, 10 missing, 5 new reads "10 of 105"; Info gave the two counts separately) and 2 (loads continue from a position in the name-sorted `SongList`; every rename re-sorts it, so a song renamed from before the position to after it pushes an unseen song back past it; the old 10-row pages had the same mechanism, Accept all makes it 100 at once). Fixed in 13r1: 1, 2, 3 (rows from a load landing mid-chain arrive editable), 4 ("Update these N" shown while a run is open; `open_run` refuses), 5 (box typed back to the current name: `SongManager.rename` raises `FileExistsError`, the chain stops; only by hand, matching rows have no box), 7 (`files.html` `.box { position: relative; }` left from `.bp-batch`, `df3febaf`), 8 (`spa-navigation.js` comment "Edit all songs page"). Logged in open-issues: 6 (pre-existing on Info: the page never asks on load whether a sync runs). Dropped by profile: none. **Reload-after-Accept-all (proposed to Ken in the triage) ruled out while fixing 2:** a reload wipes boxes the admin typed below a failed row, and refills a box cleared to skip it with its suggestion, so the next Accept all renames it |
| 13r1 | `fix(renamer): review fixes for the moved sync and Accept all` | ac87b64c | **Loads by sort key:** `SongsQuery` is `after` (string, optional) in place of `next_index`; `_songs_after` snapshots `SongList` and `bisect_right`s on its new public `sort_key(path)` (the list's own `browse_key(basename)`, one definition); both endpoints answer `{html, after, done}`, `after` the sort key of the last song scanned (or the incoming `after` if none). Unseen songs never move behind the cursor; a song renamed to sort later can show again in All songs (To rename skips it, it now matches). Equal keys need two basenames equal after lowercase and accent folding, ID and extension included. **Accept all off while a load is in flight:** `recount` reads `state.loading`; `loadMore` recounts after setting it and in `always` after clearing it. **Same name:** `_rename` answers success with the song's own path when the ID-suffixed new name equals the old stem, no manager call (`_renamed` builds the success JSON for both paths). **Force sync:** `libraryCount(preview) = on_disk - new + missing` (moves cancel). **Update these N:** built `is-hidden` when `state.run`, and `renderRun` toggles `.pr-songs .pr-run-open`. `.box` rule and SPA comment fixed. Tests: cursor values per load (250 zero-padded flagged songs, both views), a rename between loads skips nothing (both views), past-the-end load, same-name accept, the loading guard; Processing's total and the hidden button. Full suite 5590 passed; pre-commit clean; both page scripts parse (deno). Not run in a browser |
| 14f | `fix(processing): Rename songs is a run card with an Open button` | e63dc826 | **Ken's GATE B finding, landed before the catalogs so there is one regen commit.** The Files pill's Rename songs row was a bare link with a pencil and a chevron; it is now `a.pr-run.pr-go` (the run card's grey box) with no icon and an "Open" `.button.pr-btn` label, the card staying the link. `.pr-go` keeps only the text colour and the 8px gap below. Files-pill tests updated. |
| 14 | `i18n: regenerate translation catalogs for Phase 6` | 1ec52f26 | `pybabel extract` / `update`, pre-commit whitespace fix, `compile_translations.py`. 34 new msgids (incl. "Open"), 15 obsolete (old Song Library and Batch Song Renamer page text, Force Sync / Sync Now wording, Accept suggested name). New strings untranslated in every locale. Already-translated old strings moved to the obsolete section: 8 in pt_BR, 5 in id_ID, 1 in de_DE (those `.mo` files shrink; the rest differ only in POT-Creation-Date). Full suite on 14: 5590 passed. |
