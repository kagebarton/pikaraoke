Model: Claude Sonnet 5.5

# Song Info fold: rename and delete move onto Song Info

Branch `song_info_fold`, cut from `dev` at `835b8f73`. Designed by Opus 5.5 with Ken on 2026-12-04;
Ken ratified the mockups and the rulings below the same day.

## Why

Edit Song (`templates/edit.html`, `files.edit_file`) and Song Info are two admin pages for one
song. Browse's gear opens a two-entry menu (Edit song, Song info) to choose between them. Song Info
becomes the one page: Rename and Delete are its actions, each in a dialog, and the Edit page, its
routes and Browse's menu go.

While here, a gap closes: the song that is playing can be renamed or deleted today. A song leaves
the queue when it starts (`QueueManager.pop_next`), so the queue check misses it.

## Ken's rulings (2026-12-04), not to reopen

- Rename and Delete are Song Info actions, each in a dialog (mockups below), not a sub-page.
- Auto-format, Swap artist/song and Suggest from Last.fm are dropped, not moved. Last.fm is not
  used for naming at all; a Genius-backed refinement of the suggester is its own future feature
  (open-issues, Future features).
- Rename and delete are refused while the song is playing, as well as while it is queued,
  processing or waiting for a lyrics pick.
- Delete confirms in an in-app dialog, not the browser's confirm box.

## Mockups

The Phone UI reference canvas (https://claude.ai/artifact/RLxbcwiEeprw1MfaspcMkL), section "Song
Info: rename and delete (song_info_fold)": boards `SongInfoFile`, `SongInfoRename`,
`SongInfoDelete`, `SongInfoPlaying`, and the blue note `songInfoNote` beside them. Read the four
boards and the note before commit 2 (artifact tools: `read_file` with slug
`c524b8e6-c9ec-42ea-bb1d-20a7a3dd6489`, paths `project/SongInfoFile.dc.html`,
`project/SongInfoRename.dc.html`, `project/SongInfoDelete.dc.html`,
`project/SongInfoPlaying.dc.html`, `project/canvas.json` for the note).

The boards use literal hex values; the page uses the theme variables and the classes Song Info
already has (`.si-btn`, `.si-muted`, `.si-actions`). The dialogs take the Download dialog's look
(`templates/search.html`, `#modal-js-example`): content on the `--dark-bg-tertiary` card, 8 px
corners, 16 px padding, the close X inside the card at the top right beside the title (the same
inline SVG as `#modal-close`) with a 44 px tap area, a tap on the backdrop closes. Where a board
and this plan differ, this plan wins.

## Checked against the code (2026-12-04, Opus)

- `song_held_for_change` (`routes/files.py`) is the one hold every rename and delete takes:
  `files.delete_file`, `files.rename_file` and the batch renamer's `rename_song`
  (`routes/batch_song_renamer.py`). Each of the three also runs its own
  `queue_manager.is_song_in_queue` check first, with its own message.
- The playing song is `k.playback_controller.now_playing_filename` (`karaoke.py` wires the same
  comparison into `ProcessingManager(is_playing=...)`).
- `song_busy_message` (`routes/files.py`) has one caller, `files.edit_file`, which goes.
- The batch renamer's `POST /batch-song-renamer/rename-song` already does all a single rename
  needs: admin check, the hold, keeps the YouTube ID, case-only renames in two steps, JSON errors
  (`{"success": false, "message": ...}`), and answers `{"success": true, "new_file_name": path,
  "name": ...}` (`_renamed`). Song Info's dialog posts to it; no new rename route.
- `files.delete_file` stays: Processing's failed and needs-pick rows call it
  (`routes/processing.py:35`, `delete_url`). `/files/delete` is already excluded from SPA
  navigation (`static/spa-navigation.js`).
- `.confirm-delete-file` (the browser confirm, `static/spa-navigation.js`) and the
  `confirmDeleteFromLibrary` string (`templates/base.html`) have one user, `edit.html`. Processing
  confirms in place.
- The Edit page is the only user of `routes/metadata_api.py` (`/metadata/tidy-name`,
  `/metadata/suggest-names`) and of the Last.fm code in `lib/metadata_parser.py`. `regex_tidy`
  (`song_manager`) and `clean_search_query` (`library_regen`) stay.
- Song Info's lyric buttons sit inside `{% if not video %} ... {% else %} ... {% endif %}`
  (`templates/song_info.html`); the new row goes after that `{% endif %}` so every song gets it.
- Song Info tests (`tests/unit/test_library_routes.py`, `Env`) run on `self.k = MagicMock()`.
  An unset `k.queue_manager.is_song_in_queue(...)` returns a truthy MagicMock, so `Env` must set
  `is_song_in_queue.return_value = False` and `playback_controller.now_playing_filename = None`,
  or every Song Info page renders refused. The test app registers only `song_info_bp` and
  `library_bp`: add `files.delete_file` and `batch_song_renamer.rename_song` to
  `_STUB_ENDPOINTS`.

## Commits

One commit per item; tests ride with their code. Write a log row after each commit (hash, what
changed, test counts, pre-commit).

**Rules for every commit:**

- Every new user-facing string is marked for translation with a `{# MSG: ... #}` comment (or
  `# MSG:` in Python), as the files do now. Catalogs are regenerated once, in commit 4.
- Delete what a commit replaces (markup, scripts, styles, strings, routes, tests and imports that
  lose their only user). Never comment code out.
- Tests: page tests parse the rendered template, as `test_library_routes.py` and
  `test_files_routes.py` do; script behaviour is checked by asserting the script holds the
  handler, endpoint and strings. Server changes use a real `EventSystem` where one is involved.
- Run tests with `/home/ken/miniconda3/envs/pik/bin/python -m pytest`; pre-commit on changed
  files only (`pre-commit run --config code_quality/.pre-commit-config.yaml --files ...`).

### Commit 1: `feat(files): a song that is playing can't be renamed or deleted`

- `routes/files.py`: `song_busy_message` becomes `song_change_refusal(k, song_path) -> str | None`:
  why the song can't be renamed or deleted right now, as a sentence without the path, checked in
  this order:
  1. playing (`k.playback_controller.now_playing_filename == song_path`): "This song is playing
     now, so it can't be renamed or deleted."
  2. queued (`k.queue_manager.is_song_in_queue(song_path)`): "This song is in the queue, so it
     can't be renamed or deleted."
  3. processing or waiting for a lyrics pick (`tools.is_busy` / `tools.is_waiting_for_pick`): the
     existing `_busy_text` sentence, without the path.
- `song_held_for_change`: first `song_change_refusal`; when it refuses, yield that sentence plus
  `": " + song_path` (as every refusal reads today) and take no hold. Otherwise the hold as now,
  with its busy / in-use texts.
- Delete the three separate queue checks and their messages: `delete_file`, `rename_file` (still
  here until commit 2) and the batch renamer's `rename_song`. The shared check now covers them.
- Tests (`test_files_routes.py`, `test_batch_renamer.py`): delete and both renames refuse the
  playing song and a queued song, without calling `song_manager.delete` / `rename`, with the new
  message naming the path; a song that is neither still goes through. Existing queue tests change
  to the new message. Mocked karaoke objects need `playback_controller.now_playing_filename` set
  (a MagicMock attribute never equals a path, so the default passes, but set it where a test means
  "not playing").

### Commit 2: `feat(song_info): rename and delete move onto Song Info; the Edit page goes`

Server:

- `routes/song_info.py`, `song_info()`: pass `file_refusal=song_change_refusal(k, song)`,
  `raw_name=k.song_manager.filename_from_path(song, tidy=False)` (the name without its ID,
  untidied: what the Edit page's box held), and two URLs built from the song as bytes
  (`song.encode("utf-8", "surrogateescape")`, as `routes/processing.py:33-35` does):
  `delete_url = url_for("files.delete_file", song=raw, referrer=url_for("files.browse"))` and
  `rename_url = url_for("batch_song_renamer.rename_song")`.
- `routes/batch_song_renamer.py`, `_renamed`: add `"info_url"`: the Song Info URL for the new
  path, built from bytes the same way, so a name with any character makes a link. The batch page
  ignores it.

Page (`templates/song_info.html`), as board `SongInfoFile`:

- After the video branch's `{% endif %}`: a "Song file" label (`si-muted`) and a row of two
  `.si-btn` buttons: Rename (grey outline, the page's plain `button`) and Delete (red outline,
  Bulma `is-danger is-outlined`). Both `disabled` when `file_refusal`; then one `si-muted` line
  under them with `file_refusal` (board `SongInfoPlaying`).
- Rename dialog (board `SongInfoRename`), a Bulma `.modal` with `.modal-background`:
  - Title "Rename song", close X.
  - `<label for>` "New name" and a `<textarea rows="3">` holding `raw_name`. Enter saves (no
    newline); the script turns any newline in the value into a space before posting.
  - One `si-muted` line: with a YouTube ID (`status.youtube_id`) "The YouTube ID and the file
    type stay on the end.", without one "The file type stays on the end."; then "The lyric files
    and the History versions move with the song."
  - A hidden error line in `--dark-danger-text`.
  - Cancel and Save (`is-primary`).
  - Save: disable Save, POST form `old_name=song`, `new_name=<value>` to `rename_url`. Success:
    `window.location.href = data.info_url`. `success: false`: show `data.message` in the error
    line, enable Save. Request failure: "Could not rename the song." in the error line.
- Delete dialog (board `SongInfoDelete`): title "Delete this song?", close X, the song's `name`
  in bold, one `si-muted` line "The video is deleted for good. Its lyric files are copied to a
  backup folder first.", Cancel and Delete. Delete is `<a class="button is-danger"
  href="{{ delete_url }}">`: a full page load to `files.delete_file`, which flashes and lands on
  Browse. No `.confirm-delete-file` class (that would add the browser confirm).
- Both dialogs close on X, Cancel and the backdrop. Opening one focuses its first control
  (the textarea; Cancel for Delete).
- The page stays a full page load (`no-spa` links into it, as now).

Browse (`templates/files.html`, `routes/files.py`):

- The admin gear becomes a link straight to Song Info: `<a class="button sr-btn sr-gear no-spa"
  href=...>` with the song quoted as the gear's `data-song` is now, `aria-label` "Song info"
  (existing msgid), cog icon unchanged.
- Delete `#browse-options` (markup and its two handlers), `urls.edit` / `urls.info` / `urls.here`,
  the gear's `data-title`, and `current_url` in `browse()` if nothing else uses them.

Delete:

- `templates/edit.html`; `files.edit_file` and `files.rename_file`; `EditFileForm`;
  `_rename_song`; `youtube_id_suffix` and any other import in `routes/files.py` that loses its
  last user.
- `static/spa-navigation.js`: the `'/files/edit'` exclusion, the `.confirm-delete-file` handler,
  its `off` line and its class exclusion. `templates/base.html`: `confirmDeleteFromLibrary`.

Tests:

- `test_library_routes.py` (`Env` per "Checked against the code"): the Song file row shows for a
  video and for a non-video song; both buttons enabled when nothing refuses; disabled with the
  playing / queued / processing line otherwise; the rename dialog's textarea holds the name
  without the ID; the delete link's URL carries the song and a Browse referrer, and survives a
  name with URL characters (as `test_the_song_info_link_survives_a_name_with_url_characters`
  does); the script holds the rename endpoint, `info_url` and the request-failure string.
- `test_batch_renamer.py`: the success reply carries `info_url` for the new path.
- `test_files_routes.py`: delete the edit-page and `/files/edit` tests (keep the delete-route
  ones); the gear is a link to Song Info with the song quoted
  (rewrite `test_the_gear_carries_the_song_and_the_row_text_for_the_menu`); delete
  `test_the_menus_edit_link_returns_to_this_mode_and_letter`; no `browse-options` in the page.

Screenshots: no `ui-check` skill on this box. If the app starts (run it as
`python -m pikaraoke.app` from the checkout), shoot Song Info at 390 px wide with each dialog open
and with the row refused, using the Playwright pattern in the main checkout's
`.claude/ui-check/processing_phone/`, and look at the shots before calling the commit done. Not a
blocker if the app can't start; say so in the log.

### Commit 3: `refactor(metadata): drop the Last.fm lookup and the name-helper routes`

- Delete `routes/metadata_api.py` and its registration in `app.py`.
- `lib/metadata_parser.py`: delete `LASTFM_API_KEY`, `LASTFM_API_URL`, `LASTFM_RATE_LIMIT`,
  `_MAX_RETRIES`, `_BACKOFF_BASE`, `_last_api_request_time`, `_lastfm_track_search`,
  `search_lastfm_tracks`, and imports that lose their last user. `regex_tidy`,
  `clean_search_query` and the ID helpers stay.
- `tests/unit/test_metadata_parser.py`: delete `TestRateLimiting` and `TestSearchLastfmTracks`.
- `git grep -i -e lastfm -e last.fm -e audioscrobbler -e metadata/` over the repo (code, docs,
  README, templates) and remove what's left, except history in `plans/`.

### Commit 4: `i18n: regenerate translation catalogs for the Song Info fold`

The same steps as `7205844c`: `pybabel extract` / `update`, the pre-commit whitespace fix,
`compile_translations.py`. Log the new and obsolete msgid counts.

## GATE A (Ken)

After commit 4, Ken uses it on his phone: renames a song with a long name and lands on its Song
Info under the new name; deletes a throwaway song and lands on Browse with the notice; opens Song
Info for the song playing and for a queued song and sees both buttons refused; taps a Browse gear
and lands on Song Info. Stop here with the log written.

## Checkpoints

- Commit 1: Self-Review covers it.
- **Review due** after commit 3, over commits 1-3 (`835b8f73..HEAD`, files `routes/files.py`,
  `routes/song_info.py`, `routes/batch_song_renamer.py`, `templates/song_info.html`,
  `templates/files.html`, `static/spa-navigation.js`, `lib/metadata_parser.py`), with three finder
  angles:
  - correctness: every rename and delete path (Song Info's dialogs, Processing's delete, the batch
    renamer) refuses the playing, queued, processing and waiting song, and lands where the plan
    says on success and on refusal;
  - simplicity: nothing the fold replaced is left (Edit page, its routes and form, Browse's menu,
    the browser-confirm handler and string, Last.fm and the metadata routes, imports and tests
    that lost their user);
  - robustness: the page's refusal line and the server's agree; the rename and delete URLs work
    for a name with URL or non-UTF-8 characters; the hold is still taken around every change.
  Production profile for the prompt: one admin (Ken); songs on a local disk on the Linux box, in
  one library folder that is not a drive root.
- After GATE A: land on `dev` by copying commits 1-4 and any review fixes in order with their
  messages (this plan stays on the branch); remove the open-issues entry "Fold Edit Song (rename,
  delete) into Song Info" in its own `docs(open-issues)` commit on `dev`; retire the branch as
  `archive/song_info_fold`.

## Log

| # | commit | hash | notes |
| --- | --- | --- | --- |
| 1 | `feat(files): a song that is playing can't be renamed or deleted` | f6759321 | `song_busy_message` became `song_change_refusal` (playing, queued, processing/pick; sentence without path); `song_held_for_change` takes it first. Three queue checks removed (`delete_file`, `rename_file`, `rename_song`); `edit_file` also uses it. Tests: new playing/queued cases for delete, `/files/edit` rename and batch rename. Full suite 5789 passed (files + batch renamer 100). Pre-commit: all passed. |
| 2 | `feat(song_info): rename and delete move onto Song Info; the Edit page goes` | dd6c52bc | Song file row, rename and delete dialogs on `song_info.html`; `song_info()` passes `file_refusal`, `raw_name`, `rename_url`, `delete_url`; `_renamed` adds `info_url`. Browse gear is a `no-spa` link to Song Info. Removed: `edit.html`, `files.edit_file` / `rename_file`, `EditFileForm`, `_rename_song`, `youtube_id_suffix` and `os` imports in `files.py`, `current_url` in `browse()`, `#browse-options`, `/files/edit` and `.confirm-delete-file` in `spa-navigation.js`, `confirmDeleteFromLibrary`. Tests: full suite 5789 passed (library routes +9 Song file tests, batch renamer +2 and `info_url` in the reply, files routes: edit/rename tests deleted, gear-link and delete refusal tests). Pre-commit: black reformatted one test file, rerun all passed. Screenshots: app ran under `ui-check` (port 5871, joined through `POST /singer`), shot at 390 px (default, rename dialog with error, delete dialog, refused row); looked right. Driven end to end: gear to Song Info, rename by Enter lands on the new name's page, name taken shows the server's message in the dialog, backdrop closes, delete lands on Browse with the notice and the file is gone, a song with a waiting job shows both buttons disabled with the line. Not covered by a test: a non-UTF-8 name (the test client and the page's own `library_song` lookup reject the query, as Processing's Song info link would); only the URL-character case. Observed, not changed: a blank name with a YouTube ID renames the file to just its ID (server: `new_name.strip()` + suffix, same as the old Edit page); the name-taken message names the full path. |
| 3 | `refactor(metadata): drop the Last.fm lookup and the name-helper routes` | 524cd389 | Deleted `routes/metadata_api.py` and its registration in `app.py`; in `metadata_parser.py` the Last.fm constants, `_lastfm_track_search`, `search_lastfm_tracks` and the `logging` / `time` imports; in the tests `TestRateLimiting`, `TestSearchLastfmTracks` and the mock imports. `git grep` for lastfm, last.fm, audioscrobbler, `metadata/` finds nothing outside `plans/` and the `.po` / `.pot` catalogs (commit 4 regenerates those). Tests: full suite 5782 passed. Pre-commit: pycln removed the unused `logging` import, rerun all passed. |
| 3r | `fix(files): review fixes for rename and delete` | 240d276a | From `/code-review high 835b8f73..HEAD` (at 33b01660), 8 findings, 2 dropped by the profile (double Enter in the rename dialog; a rename as the song leaves the queue to play: both need two requests in one second). Ken's rulings 2026-12-07: Processing's Remove on a finished download keeps deleting the song (Dismiss and Clear finished already clear without deleting); a song waiting for a lyrics pick can be deleted. Fixed: (1) `/processing/<id>/remove` takes `song_held_for_change(deleting=True)` for a row `PipelineTracker.song_removed_at_once` names (complete, error, needs_pick); a running row still goes to cancel with no hold. (2) `song_change_refusal(deleting=)`: waiting for a pick refuses rename only, with its own sentence; Song Info passes `rename_refusal` / `delete_refusal` (line shows the rename one). (3) blank new name gets no ID suffix, so the manager refuses it. (4) periods dropped from the playing/queued sentences. (5) busy sentence is now "This song is processing, so it can't be renamed or deleted" (no "Error:", no pick clause), `busy_text()` public. (6) Regenerate's success disables Rename/Delete and shows `busy_refusal`. (7) rename uses `location.replace`; Song Info redirects a song not in the library to Browse instead of 400. (8) `delete_file` refuses a path not in `song_manager.songs` ("Song file not found", reused msgid); comment at `song_info.py` corrected. Also: open-issues "redirect to any `referrer`" fixed (`_local_url`: a path starting `/`, not `//` or `/\`, else Browse) and the entry removed; the non-UTF-8 entry updated. Processing's confirm-delete clears its question so a refusal shows only the toast. Tests: full suite 5797 passed (processing remove 1 test became 7; files +7 incl. referrer cases, waiting-song delete, not-found; batch renamer blank test now checks the manager gets ""; Song Info +2, 400 test became redirect). Blank-name test checked failing without the fix (2 failed). Pre-commit: all passed. Not run in a browser. |
| 3r2 | `fix(processing): Remove on a finished row is a plain library delete`; `fix(files): refusal wording and Song Info's line after Regenerate` | 7ae2eea2, 7455024a | From `/code-review high 240d276a^..240d276a`, 7 findings, none dropped. (1) race: `remove()` looped and deleted an at-once row with no hold when the row finished between the route's `song_removed_at_once` and its own lock, or between its lock and `cancel()`. Fixed with (3): `PipelineTracker.remove` now only cancels a running download row (returns False for an at-once row, no loop, never deletes); the route deletes an at-once row's song through `files.delete_song` (was `_delete_song`, now returns the error text instead of flashing) under `song_held_for_change`, and `_on_song_deleted` drops the rows. (2) pre-existing: a failed delete now answers `success: false` with "Error deleting file: ..." and the row stays; the tracker's `_delete_song` (cancel paths) keeps its catch-all, not changed. (4) `_in_use_text` removed; the in-use sentence is now "This song's files are in use right now; try again in a moment" + ": " + path inside `song_held_for_change` (new msgid; `processing.py`'s enqueue keeps the old one); blank-name refusal drops "Error:". (5) Regenerate's done handler sets `#file-refusal` only when the page loaded with no `delete_refusal` (the reviewer's "only when hidden" would leave the pick line up with Delete off). (6) confirm-delete on a tracker row calls `render()`. (7) `song_info()` flashes "Song file not found: %s" (reused msgid) before the Browse redirect. Open-issues: non-UTF-8 entry says Browse now shows the notice. Tests: tracker `test_remove_terminal_item_removes_directly` became `test_remove_leaves_a_row_that_finished_and_its_song_alone` (complete, error, needs_pick); deleted `test_a_download_that_just_failed_can_be_removed_before_the_next_status_read` (no Remove on a row with no song; Dismiss covers it); needs-pick remove test now checks `song_removed_at_once`; route fixture deletes through `k.song_manager` and emits `song_deleted`; +1 failed-delete route test; files in-use refusal checks `: path` and no `.:`; batch renamer checks the message start; Song Info +2 (playing/queued keep their reason), not-found redirect checks both flashes. Full suite 5801 passed. Pre-commit: all passed. Not run in a browser. |
| 4 | `i18n: regenerate translation catalogs for the Song Info fold` | 6d996fb1 | `pybabel extract` / `update`, pre-commit whitespace fix (run twice, second clean), `compile_translations.py`. 31 msgids new (17 the fold's: Song file row, Rename and Delete and their dialogs, the five refusal sentences, empty-name and could-not-rename; 14 from `random_well_known`, landed on dev since the last regeneration), 14 obsolete (Edit Song page text, Auto-format, Swap artist/song order, No suggestion, "Already in the queue", the old `Error:`-prefixed refusals, "Renamed file"). New strings are untranslated in every locale; pybabel added 10 fuzzy guesses per translated locale, which the compile leaves out. `.mo` files shrink about 0.8 KB for the dropped Edit page strings; ja/ko/nl/no/th unchanged. Full suite 5801 passed. |
| A | GATE A, Ken on the `ui-check` instance (port 5611, `be549170`, phone) | | Ken, 2026-12-07: checks good (long-name rename lands on the new name's Song Info; throwaway delete lands on Browse with the notice; playing and queued songs show both buttons refused; Browse gear lands on Song Info). Seen, not part of this branch: every library sync logs a `TypeError` in `PopularityFiller._enqueue_missing` (handler takes no arguments, `sync_finished` passes two); logged in open-issues on `dev` (a7f595b4). Next: land commits 1-4 and review fixes on `dev`, retire as `archive/song_info_fold`. |
