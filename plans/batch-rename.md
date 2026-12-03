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
- Landing on `dev` (after GATE A): copy commits 1-6 in order with their messages; this plan stays on
  the branch.

## Log

| # | commit | hash | notes |
| --- | --- | --- | --- |
| 1 | `fix(renamer): a batch rename keeps the song's YouTube ID` | 5d15d3c6 | `_rename` appends `youtube_id_suffix(old_name)` before the case-only check unless `new_name` already ends with it; 4 new tests (dashed ID, bracketed ID, case-only via temp name, no-ID file); `test_batch_renamer.py` 22 passed, pre-commit clean |
| 2 | `feat(scanner): a renamed song that keeps its YouTube ID is a move` | 224f6b5d | `_detect_moves` runs `_pair_by_key` by basename then by `extract_youtube_id`; 5 new tests (3 of 4 renamed = 3 moves with state kept, IDs dropped still trips, shared ID pairs nothing, rename + folder move, no-ID file); `test_library_scanner.py` 29 passed, pre-commit clean |
| 3 | `feat(library): Force Sync removes missing songs past the safety check` | 0f1b6c93 | `LibraryScanner._plan` (pure diff) + `scan(force=)` + `preview` (`ScanPreview`); `Karaoke.sync_library(force)`/`preview_library_sync`; `GET /sync_library/preview`, `POST /force_sync_library` (admin 403 for guests); info.html Force Sync button, confirm, help line; tripped notice points to Force Sync. 13 new tests (scanner, routes, karaoke pass-through); full `tests/unit` 5362 passed; pre-commit clean. ui-check screenshots not done. **Review due** (plan Checkpoints, 3 angles) |
| 4 | `fix(genius_query): read "w_" as a credit` | ad2b6809 | **Only the `w_` fix landed.** `_prepare` maps `\bw_(?=\s)` to `w/` before the pipe rule; `After Last Night w_ Thundercat ...` now parses to title `After Last Night`; 1 new test (not a fixture row). **Leading-dots fix dropped:** keeping the dots in `_tidy` changed 2 fixture rows in `test_every_title_parses_into_its_frozen_parts` (the `Britney Spears - ...Baby One More Time (Official Video)` row's title becomes `...Baby One More Time`, and `The Disturbing Truth About Mirrors Nobody Talks About \|. Spooky Week 2026` gets film `. Spooky Week`) and 2 query-replay tests; reverted, no fixture row edited. `Britney Spears - ...Baby One More Time` goes to commit 5's expected-miss list (or song_naming restores the dots itself, Ken's call). `test_genius_query.py`, `test_song_match.py`, `test_search_routes.py`: 157 passed; pre-commit clean |
