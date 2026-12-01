# Random songs: well-known songs only, dealt to the guests

Model: Claude Opus 5.5 (spec 2026-11-29, Phase 3 spec 2026-12-01). Executor: Claude Sonnet 5.5,
Phases 1-3.

Branch `random_well_known`, off `dev` at `1507d29f`. Worktree
`.claude/worktrees/random_well_known`. Run the app from inside the worktree
(`python -m pikaraoke.app`, `models/` symlinked, and only one instance at a time: check that
Ken's own instance isn't running first).

## Purpose (Ken, 2026-11-29)

A party game: the admin's "Add random songs" button pushes guests out of their comfort zone
by giving them a song **almost everyone has heard**. Today it picks uniformly from the whole
library and queues every pick as "Randomizer".

## Rulings (Ken, 2026-11-29)

1. **Popularity = the video's YouTube view count**, read once from one metadata-only yt-dlp
   call. **Ken, 2026-11-30, after reading both ranked lists (Results log): straight views, to
   lean the list toward classics rather than new mega hits.** This replaces the first draft
   (views per day since upload, ruled 2026-11-29), which was meant to keep newer hits from
   being buried under old classics.
2. *Superseded 2026-11-30 by 1.* Age ran from the upload date to the fetch date, not to today.
   No age enters the score now, so no upload date or fetch date is stored.
3. *Superseded 2026-11-30 by 1.* Videos younger than a year counted as a year old. There is no
   floor now: a video that is new when its count is read scores low, and stays low.
4. **Eligible = a view count at or above the admin's random-songs setting on the Info page,
   and not a foreign-language song.** Ken, 2026-11-30, from the ranked table in the Results
   log. The setting is a dropdown with three choices: 100M views (the default), 300M and 1B.
   Today they leave 108, 74 and 28 songs eligible. 1B is the songs the whole world knows (last
   in Queen - Don't Stop Me Now, 1.02B; first out Jessie J - Flashlight, 872M); 300M adds the
   big 2000s pop and Disney classics (last in Backstreet Boys - Quit Playing Games, 304M; first
   out NSYNC - It's Gonna Be Me, 276M); 100M adds the hits a notch down (last in YOLO, 100.5M;
   first out Backstreet Boys - All I Have To Give, 99.9M). The setting is read at each press,
   so a change applies at the next press. Foreign-language songs are never picked, whatever
   the setting: not every guest can sing them, never mind know them. A song counts as
   foreign-language when the title part of its file name (after the first " - ", or the whole
   name when there is none) contains Chinese, Japanese or Korean characters; the artist part is
   not checked, so BTS - Butter and Jung Kook's songs, sung in English, stay. Today that drops
   the 17 Chinese-language songs. Songs in a Latin-script language (Spanish, French) are not
   caught; there are none today. The top-third cut is dropped: it ranked a song against the
   rest of the library, so a song moved in or out as the library grew, and at 207 songs its
   line (334M, rank 69) sat above every choice but 1B, so it was the real rule.
5. **Songs with no score are never picked.** That covers songs with no YouTube ID (42 of 249
   today: imports and movie splits), lookups that failed, and songs not yet filled.
6. **Users: the guests who joined this run, dealt evenly.** Shuffle the guests, then deal round
   robin, so within one press nobody gets a second song before everyone has one. With no
   guests joined, songs go to "Randomizer" as today.
7. **The per-guest song limit applies.** Guests at `limit_user_songs_by` are skipped in the
   deal. If every guest is at the limit, the rest of the songs go to "Randomizer", so the
   button still adds the number asked for.
8. **The fill runs automatically in the background**: at startup for every song with a YouTube
   ID and no view count, after each library sync, and after each download. There is no button. A
   failed lookup stays empty and is retried at the next startup.
9. **No per-song TV notice** for random songs: they are queued with `log_action=False`. The
   admin's existing "Added N random tracks" / "Ran out of songs!" flash stays as it is.
10. The button, its amount input and the route stay the same.

### Phase 3 rulings (Ken, 2026-12-01)

Purpose: the group wants to see the picks on the TV, and laugh at the mismatch between song
and singer, before the singing starts. Today the first pick gets only the normal countdown.

11. **Random picks are added paused.** With nothing else playable, the TV's between-songs screen
    already shows "Every song in the queue is paused." with the IN THE QUEUE panel (singer and
    song per row, each marked paused), and it holds there until the picks are released. The
    reveal comes when the current song ends; nothing changes on the during-song screen. Ken
    expects the feature to be used on an empty queue.
12. **A Start button releases only the random picks still waiting.** Songs paused for any other
    reason (a guest who stepped away) stay paused. Chosen over an "unpause everything" button,
    which would push stepped-away guests' songs back into play.
13. **The queue order does not change.** No bump to the top: the fair queue places each pick by
    its guest's round, as in Phase 2. An admin who wants a clean round clears the queue first.

## The code today (read 2026-11-29 at `dev` `1507d29f`)

- `QueueManager.queue_add_random` (`lib/queue_manager.py:185`): samples from
  `_get_available_songs()` (the `SongList`) minus queued paths, enqueues each as
  "Randomizer". `_get_available_songs` has no other use.
- `enqueue` (`queue_manager.py:116`) is `@_locked` (an `RLock`), refuses duplicates and users
  at the limit (`is_user_limited`, which exempts `RESERVED_NAMES`), and with
  `enable_fair_queue` places the song by the user's round.
- `SingerRegistry` (`lib/singers.py`) holds this run's guests in `_guests` (key -> `_Guest`
  with `.name`). It has no method that lists names. Lock order is registry, then queue.
- `KaraokeDatabase` (`lib/karaoke_database.py`): `songs` has `youtube_id`. The schema is at
  `user_version` 2, migrated in `_create_schema` by `_migrate_v2_pipeline_columns`, and the
  same columns are also in `_SCHEMA` for new databases. `update_path` moves a row on rename,
  so per-song columns follow the file.
- `SongManager.register_download` (wired first on `song_downloaded`, `karaoke.py:251`)
  inserts the DB row, so later `song_downloaded` handlers find it.
- `karaoke.py:262` builds `QueueManager` with `get_available_songs=lambda:
  self.song_manager.songs`. `self.singers` is built right after. The library startup block
  (warm: `sync_library()` in the background, which emits `sync_finished`; cold: a blocking
  scan with no event) is at the end of `__init__`.
- `lib/youtube_dl.py`: `yt_dlp_cmd`, `_impersonate_args()`, `_js_runtime_args()`; the
  metadata-only call `lookup_video` uses `--print`, which implies simulate.
- Tests: `tests/conftest.py` `MockKaraoke` builds a real `QueueManager` with
  `get_available_songs`; random tests are in `tests/unit/test_karaoke_queue.py:146` and
  `tests/unit/test_karaoke_delegation.py:40`.

## Design

### Storage (`lib/karaoke_database.py`)

One nullable column on `songs`, `view_count INTEGER`, added to `_SCHEMA` and by a new
idempotent `_migrate_v3_view_count_column` (same pattern as v2); `_create_schema` runs it when
`user_version < 3` and sets 3. (The first draft also stored `upload_date` and
`views_fetched_at` for the views-per-day score; ruling 1 dropped them.)

Methods:

- `set_popularity(file_path, view_count)`.
- `get_paths_missing_popularity() -> list[str]`: rows with a `youtube_id` and no `view_count`.
- `get_popularity() -> dict[str, int]`: the view count of every row that has one.

### Fetch (`lib/youtube_dl.py`)

`fetch_popularity(video_id: str) -> int | None`: one yt-dlp call printing `%(view_count)s` for
`https://www.youtube.com/watch?v=<id>`, with
`--skip-download`, `--ignore-no-formats-error`, `--no-warnings`, and `_impersonate_args()`.
Add `_js_runtime_args()` only if the Phase 1 probe shows it's needed. 30 s timeout. Returns
`None` and logs a warning on a non-zero exit, a timeout, `OSError`, or output that doesn't
parse (`NA`). No proxy, the same as search and `lookup_video`.

### Score and pick (`lib/popularity.py`, new)

- `well_known(paths: Iterable[str], popularity: dict[str, int], min_views: int) -> list[str]`:
  the given library paths whose view count is at least `min_views` and that are not
  foreign-language (ruling 4). Paths with no view count, and paths not in `paths` (deleted
  files whose rows linger), are left out.
- `is_foreign_language(path: str) -> bool`: take
  `SongManager.filename_from_path(path, tidy=False)` (the file name without the extension and
  the ID), keep the part after the first `" - "` (the whole name when there is none), and
  return whether it matches `genius_query.CJK` (kana, Han and Hangul). Reuse that pattern; do
  not write a second one. Checked against the 207 filled songs: it catches exactly the 17
  Chinese-language songs, and the artist-only Hangul in `BTS 방탄소년단 - Butter` and the three
  `Jung Kook 정국 - ...` songs does not trip it.

### Setting (`lib/preference_manager.py`, Info page)

- `PreferenceManager.DEFAULTS` gains `"random_min_views": 100_000_000`. As for every default,
  `apply_all` puts it on the `Karaoke` instance and `set` keeps `k.random_min_views` in step
  (an `int` through `_convert_value`). The `/change_preferences` route takes any key, so it
  needs no change.
- `routes/info.py` passes `random_min_views=k.random_min_views` to the template.
- `templates/info.html`: a `<select>` built like `pref-audio-device`
  (`class="user-preference-input"`, `data-pref="random_min_views"`, `data-start-value`), placed
  in the queue group right after the per-guest song limit. Options, values in views:
  - `100000000`: "Well known songs (100M+ views)"
  - `300000000`: "Very well known songs (300M+ views)"
  - `1000000000`: "The biggest songs only (1B+ views)"

  Label: "Random songs come from". Every string gets `{% trans %}` and a `{# MSG: #}` comment
  like its neighbours; the catalogs are not regenerated here (the next catalog regen picks the
  strings up).
- A value outside the three (a hand-edited `config.ini`) still works as a floor; no check.

### Fill (`lib/popularity.py`, `PopularityFiller`)

`PopularityFiller(db, events, fetch=fetch_popularity, spacing_s=4.0, sleep=time.sleep)`; the
injectable `fetch` and `sleep` are for tests.

- On construction it subscribes to `song_downloaded` (enqueue that path) and `sync_finished`
  (enqueue `get_paths_missing_popularity()`).
- `start()` starts one daemon worker thread and enqueues `get_paths_missing_popularity()`.
- The worker reads a `queue.Queue` of paths. A `pending` set under a lock drops a path that is
  already queued or in flight. For each path: `extract_youtube_id`; skip if none; `fetch`; on
  a result, `db.set_popularity(path, views)`; then `sleep(spacing_s)`
  whatever the outcome, so YouTube sees at most one lookup every few seconds.
- Handlers only enqueue; all network work stays on the worker.

Wiring in `karaoke.py`: build `self.popularity = PopularityFiller(self.db, self.events)` after
`self.library_tools`' handler is registered and **before** the library startup block, so it
hears the warm start's `sync_finished`; call `self.popularity.start()` right after that block.

### Deal (`lib/queue_manager.py`, `lib/singers.py`)

- `SingerRegistry.names() -> list[str]`: the joined guests' current spellings, read under the
  registry lock.
- `QueueManager.__init__`: replace `get_available_songs` with
  `get_well_known_songs: Callable[[], list[str]] | None` and add
  `get_guests: Callable[[], list[str]] | None`. In `karaoke.py`:
  `get_well_known_songs=lambda: well_known(self.song_manager.songs, self.db.get_popularity(),
  self.random_min_views)` (read at each press, so a changed setting applies at the next one),
  `get_guests=lambda: self.singers.names()` (late-bound; `singers` is built next).
- `queue_add_random(amount)`:
  1. `guests = self._get_guests()` **before** taking the queue lock (lock order: registry, then
     queue), then `random.shuffle(guests)`.
  2. Under `self.lock`: eligible = well-known minus queued paths; sample
     `min(amount, len(eligible))`.
  3. Deal: keep a rotation index into `guests`. For each song, take the next guest in rotation
     for whom `is_user_limited` is false; if none is left, use "Randomizer". Then
     `enqueue(song, user, log_action=False)`.
  4. Return `False` when fewer than `amount` were added (the route's "Ran out" flash), as today.
     Keep the existing log lines' meaning.

### Reveal (Phase 3; read 2026-12-01 at `badef8aa`)

The code today: `enqueue` builds the item dict with `"paused": False`; `is_playable` skips a
paused item and `pop_next` gives a paused item no turn, so it keeps its place. `queue_view`
(`lib/tv/queue_view.py`) sets `waiting = ALL_PAUSED` when nothing is playable and nothing is
being made ready, and `inter_song_layers` then draws the waiting line plus the panel of the
first `ROWS_SHOWN` (5) rows and "+ N more". `toggle_pause_song` and `toggle_pause_user` are the
only other writers of `paused`. The admin footer of `templates/queue.html` holds "Add random
songs", its amount box and "Clear the whole queue"; the click handler is in
`static/spa-navigation.js` (`.add-random`). `GET /queue/addrandom/<amount>` checks
`is_admin()`; `POST /queue/user/pause` is the JSON-returning pattern to copy.

- **Mark.** `enqueue` gains `held_random: bool = False`. When true the item is built with
  `"paused": True` and `"held_random": True`. `_deal` passes `held_random=True` for every pick,
  "Randomizer" ones included. No other caller changes.
- **Release.** `QueueManager.start_random() -> int`, `@_locked`: for every item with
  `held_random`, set `paused` to False and delete the key; return how many. When the count is
  above 0, emit `queue_update` and `now_playing_update` (as `toggle_pause_song` does); with 0,
  emit nothing.
- **A hand toggle takes the song back.** `toggle_pause_song` and `toggle_pause_user` delete
  `held_random` from every item they flip. Once someone has paused or unpaused a pick by hand,
  its state is their choice, so Start leaves it alone. (Without this, a guest who stepped away
  after their pick was unpaused early would have it unpaused again by Start.)
- **Route.** `POST /queue/random/start`, in `routes/queue.py` next to `add_random`: not admin
  gives 403 with `{"success": false}`; otherwise `{"success": count > 0, "count": count}`.
- **Button.** In the admin footer, beside "Add random songs":
  `<a class="button is-info start-random" href="#">` labelled "Start the random songs", with
  `{% trans %}` and a `{# MSG: #}` comment; catalogs not regenerated. Always shown (no state to
  show or hide it by); a press with nothing held does nothing. Its handler in
  `spa-navigation.js` posts to the route next to the `.add-random` handler; the queue page
  refreshes from the `queue_update` event.
- **No TV code changes.** The paused screen is the existing one.

### Accepted edges

1. A deleted or private video is looked up again at every startup. There are a handful, at
   ~5 s each, on the background thread.
2. Counts are never refreshed. A song is scored on its count when first filled, so a song
   that was new then stays low, which suits the purpose (classics over new hits).
3. For about the first half hour after the first deploy, the button finds few or no eligible
   songs and says "Ran out of songs!" until the fill finishes.
4. A famous song whose library copy is a karaoke-channel or lyric-video upload can score below
   the floor and is never picked. This is a missed song, never an obscure one picked, which
   suits the purpose.
5. A guest who has gone home stays in the registry until the app restarts and can still be
   dealt songs. The registry is the only guest list there is; the admin removes the song.
6. A path renamed while waiting in the fill queue updates no row; the song is filled at the
   next startup.
7. A foreign-language song in a Latin-script language (Spanish, French) is not caught by the
   title test and can be picked. There are none in the library today.
8. At the 1B setting the pool is small (28 songs today), so the same songs come round from one
   party to the next. That is what the strictest choice is for, and the pool grows with the
   library.
9. (Phase 3) The TV panel shows 5 rows and "+ N more", so a press for more than 5 shows only the
   first 5 picks on the TV. The phone's queue page lists them all.
10. (Phase 3) Pressed on a queue that already has playable songs, those play first and the held
    picks wait behind them in the TV panel; the reveal moment comes when the last of them ends,
    or whenever the admin presses Start. Ruling 13: clear the queue first for a clean round.

## Phases

Every commit: tests ride with their code, using real `EventSystem`, `PreferenceManager` and
`KaraokeDatabase` (on `tmp_path`); mock subprocess. Before each commit run the full suite
(`/home/ken/miniconda3/envs/pik/bin/python -m pytest`), then
`pre-commit run --config code_quality/.pre-commit-config.yaml --files <changed files>`, then
read `git diff --cached` against this spec. Delete what each commit replaces, tests included.
Log each commit as a row in the Results log.

### Phase 1: store and fill popularity (2 commits)

0. **Probe first, no code.** Take three IDs from
   `sqlite3 ~/.pikaraoke/pikaraoke.db "select youtube_id from songs where youtube_id is not null limit 3"`
   and run the `fetch_popularity` command by hand on each, without `_js_runtime_args()`
   first. Record the exact command, output and wall time per call in the Results log. If
   `view_count` or `upload_date` comes back `NA`, retry with `_js_runtime_args()`. If both
   ways give `NA`, **stop** and report.
1. `feat(library): store each song's YouTube view count`: the column, migration, the three DB
   methods, `fetch_popularity`. Tests: a v2 database migrates and keeps its rows; a fresh
   database has the column; set/get round trip; the missing query skips rows with no
   `youtube_id` and rows already filled; `update_path` carries the count; `fetch_popularity`
   parses a good line and returns `None` for `NA`, a non-zero exit, a timeout and `OSError`.
2. `feat(library): fill view counts in the background`: `PopularityFiller` and its wiring. Tests
   (fake `fetch`, `sleep`, `today`): `start` queues every missing path; `song_downloaded` and
   `sync_finished` queue paths; a path already pending is not queued twice; a `None` fetch
   leaves the row empty; a song with no ID is skipped without a fetch; `sleep` runs after each
   lookup.
3. **Run the fill on this box**: start the app from the worktree and leave it until the log
   shows the queue empty (~30 min). Record in the Results log: rows filled, rows failed (with
   the IDs), and one raw table of **every** filled song, ranked by score (views per day in the
   first draft, the view count since ruling 1): rank, score, views, upload date, and the title
   from the filename.

**STOP at the end of Phase 1.** Ken reads the ranked table and sets `MIN_VIEWS`: the view
count below which songs are no longer ones "almost everyone has heard". He also says whether
the top-third cut is still wanted once the floor is in. Write his ruling into Rulings before
Phase 2. **Done 2026-11-30: ruling 4 (a three-way Info page setting, no top-third cut).**

### Phase 2: pick well-known songs and deal them (2 commits)

1. `feat(queue): random songs are well-known ones dealt to the guests`: `well_known`,
   `is_foreign_language`, the `random_min_views` default, `SingerRegistry.names`, the
   `QueueManager` change, the `karaoke.py` wiring, `MockKaraoke` updated to the new callbacks.
   Replace the tests at `test_karaoke_queue.py:146` and `test_karaoke_delegation.py:40`.
2. `feat(info): admin picks how well known random songs must be`: the Info page dropdown
   (`routes/info.py`, `templates/info.html`). Test: the Info page renders with the saved
   choice selected.

Tests for 1:

- `well_known`: a song exactly at `min_views` is kept and one just below is dropped; songs
  without a view count and paths outside the library are left out; a foreign-language song
  above the floor is dropped.
- `is_foreign_language`: Chinese characters in the title part are caught (`Beyond - 海闊天空
  (...)`, and `富士山下` with no `" - "`); Hangul only in the artist part is not
  (`BTS 방탄소년단 - Butter`); a plain English name is not.
- The floor follows the setting: with a real `PreferenceManager`, `set("random_min_views",
  "1000000000")` and the next `queue_add_random` picks only songs at or above it.
- `names()`: lists joined guests, with the new spelling after a rename.
- `queue_add_random`: picks only well-known songs; skips queued ones; three guests and amount
  3 give one each; amount 4 gives nobody a second song before all have one; a guest at the
  limit is skipped; all at the limit gives "Randomizer"; no guests gives "Randomizer"; no
  `notification` event is emitted; fewer eligible songs than asked returns `False`.

Then, on this box with the app running from the worktree (on a scratch `HOME` holding a copy of
the database, as in Phase 1 step 3, never Ken's own `~/.pikaraoke`): join two guests from two
browser sessions, press the button for 3, and record in the Results log who got which song and
where the fair queue put them. Then set the Info page dropdown to 1B, reload the page to check
it kept the choice, press for 3 again, and record that every pick is at 1B views or more.

**Review: one `/code-review` over both phases, after Phase 2** (Ken, 2026-11-30), range
`e30c8173..<Phase 2 HEAD>`, before any landing. Phase 1 is not reviewed on its own. It still
needs a review: its two commits add a schema migration on the database every branch shares (the
rewritten migration has only run in tests; the fill run used the first draft) and a background
worker thread fed by events. The fill run proved only the happy path. The review should cover
what the run never hit: a failed lookup, a rename while a path waits in the queue, one path
queued twice from two events, shutdown with paths queued, and a real v2 database migrated by
the shipped code. Phase 2 touches shared state too (registry, then queue lock). The executor
does not run the review: it stops after the Results log rows, and Ken runs it.

### Phase 3: show the picks before they play (1 commit)

1. `feat(queue): random songs wait paused until the admin starts them`: the `held_random`
   mark in `enqueue` and `_deal`, `start_random`, the mark dropped by both toggles, the route,
   the button and its handler.

Tests:

- A press queues every pick paused and marked, "Randomizer" picks included.
- `start_random` unpauses the marked picks, drops the mark and returns the count; a song paused
  before the press stays paused; a second call returns 0 and emits no event.
- `toggle_pause_song` on a pick, and `toggle_pause_user` on a guest holding one, drop the mark:
  after either, `start_random` leaves that song's `paused` as the toggle set it.
- With a real `QueueManager`, after a press on an empty queue `queue_view` has no `up_next`,
  `waiting == ALL_PAUSED` and one row per pick (up to 5); after `start_random` it has an
  `up_next`.
- Route: a non-admin gets 403 and nothing is released; an admin gets the count.

Then, on this box (scratch `HOME`, as in Phase 2): join two guests, have one pause a song of
their own, press for 3 on an empty queue, and record the queue page (every pick paused) and,
if the `ui-check` harness can capture the mpv window, the TV screen. Press Start and record
that the picks are unpaused, the guest's own paused song is still paused, and the first pick's
countdown starts.

**Review:** Self-Review covers it (one small commit over existing pause code).

## Results log

| Step | Commit | What | Notes |
| --- | --- | --- | --- |
| 0 | - | Probe, no code | Three IDs from the DB, no `_js_runtime_args()` (it returns `[]` on this box anyway: deno is yt-dlp's default). All three answered at the first try, so the JS runtime is not added. Detail below. |
| 1 | `81baa62b` | `feat(library): store each song's YouTube view count` | Schema v3 (one nullable column, idempotent migration), `set_popularity` / `get_paths_missing_popularity` / `get_popularity`, `fetch_popularity`. Rewritten 2026-11-30 after ruling 1; the first version (`a3f36cc0`, unpushed) also stored the upload and fetch dates. |
| 2 | `5b7dae19` | `feat(library): fill view counts in the background` | `PopularityFiller` and its wiring in `karaoke.py`. Rewritten with 1 (was `b3fea932`). Full suite 5264 passed. Two small choices beyond the spec text: the worker logs `Popularity fill: queue empty` when the queue drains (step 3 needs a line to wait on), and it sleeps only after a real lookup, not after a path skipped for having no ID (no request was made). |
| 3 | - | Fill run on this box | Detail below. Run on the first-draft code, which also stored the upload and fetch dates; the view counts it stored are the ones ruling 1 uses, so no rerun. **STOP: Ken sets `MIN_VIEWS`.** |
| - | - | Ruling 1 changed | Ken, 2026-11-30: straight view count instead of views per day, to lean toward classics. Code commits 1 and 2 rewritten to drop the upload and fetch dates; plan Rulings, Design and Phase 2 updated. Ranked table by view count below the views-per-day one. |
| - | - | Ruling 4 set | Ken, 2026-11-30: the floor is an Info page setting (100M default, 300M, 1B); foreign-language songs (CJK in the title part of the file name) are never picked; the top-third cut is dropped. Design (Score and pick, new Setting section, Deal wiring), Accepted edges 7-8 and Phase 2 (now 2 commits) updated. |
| - | - | Review deferred | Ken, 2026-11-30: Phase 1's pending `/code-review` (`e30c8173..5b7dae19`) folds into one review of both phases after Phase 2. Reasons and what it must cover: end of Phase 2. |
| 4 | `04e16b6f` | `feat(queue): random songs are well-known ones dealt to the guests` | `well_known`, `is_foreign_language`, the `random_min_views` default, `SingerRegistry.names`, the `QueueManager` deal, the `karaoke.py` wiring, `MockKaraoke`. Full suite 5290 passed, pre-commit clean. Choices beyond the spec text: (a) the well-known list is read before the queue lock as well as the guest list (the spec had only the guests first), and the lock then covers the whole deal; (b) the old log lines "No available songs!" and "All songs are already in queue!" became one, "No well-known songs left to add!"; (c) `well_known` tests `path in popularity`, so a floor of 0 (hand-edited config) does not let uncounted songs in; (d) `test_karaoke_delegation.py:40` was left as it was, not replaced: it still passes (empty library, returns a bool) and the new tests in `test_karaoke_queue.py` cover the same call; (e) the `get_available_songs=lambda: []` lines in `test_queue_manager.py` and `test_queue_routes.py` were deleted (the argument is optional). |
| 5 | `05c52781` | `feat(info): admin picks how well known random songs must be` | Info page dropdown (`routes/info.py`, `templates/info.html`) and a render test with the saved choice selected, one case per option. Full suite 5293 passed, pre-commit clean. Catalogs not regenerated, as specified. |
| 6 | - | Manual check on a scratch `HOME` | Detail below. |
| 7 | - | `/code-review e30c8173..633e02c7` (2026-12-01) | 7 findings, 2 Important, 5 Nit. Fixed: fill thread dies on an unexpected error (popularity.py:91); random song dealt to a renamed guest's old name (queue_manager.py:202); non-numeric `random_min_views` crashes the button (karaoke.py:271); CJK artist with no `" - "` drops an English song (popularity.py:31); failed lookups retried every sync against ruling 8 (popularity.py:87); two sources for a song's ID (popularity.py:102). Dropped: `fetch_popularity` lacks `_js_runtime_args()` (youtube_dl.py:467), ruled out by the step 0 probe. Reviewer's fix for the rename finding (re-read names after the deal, `rename_user`) rejected: the new name is unknown after the fact. |
| 8 | `3194bd0c` | `fix(popularity): the fill survives errors and stops re-asking for dead videos` | `_run` logs and continues on any exception; failed paths kept in a per-run set that `_enqueue_missing` skips; `get_paths_missing_popularity` renamed `get_songs_missing_popularity`, returns `(file_path, youtube_id)`, and `song_downloaded` now re-runs that query instead of queueing its path; the spacing sleep moves to `_run`, after every queued song (all have an ID now). Separator regex `" [-–—_] "`: the library (VM DB, 168 songs) holds no `" \| "`, en or em dash, and one `" _ "` (yt-dlp `filename-sanitization` turns `\|` into `_`), so `\|` is not matched. 8 CJK names in that DB have no separator; all are Chinese songs, so reading the whole name is right for them. Floor read via `preferences.get_number("random_min_views", 0, inf)` in `karaoke.py` and `MockKaraoke`; `MockKaraoke.random_min_views` removed. |
| 9 | `fc21e1b4` | `fix(queue): a random song never goes to a guest's old name` | `rename_user` bumps `_renames`; `queue_add_random` snapshots it before the guest read and re-reads if it changed by the time it holds the queue lock. Deal body extracted to `_deal`. Log lines "No well-known songs left to add!" and "Ran out of songs! Only added N" merged into "Ran out of well-known songs! Only added N"; `amount=0` still returns True. Full suite 5302 passed before the split into two commits; affected files 127 passed after; pre-commit clean. |
| - | - | Phase 3 specced | Ken, 2026-12-01: rulings 11-13 (picks added paused so the TV's paused screen shows them; a Start button releases only the held picks; no bump to the top). Design (Reveal), Accepted edges 9-10 and Phase 3 (1 commit) added. Options weighed and passed over: a one-off longer countdown (a fixed timer cuts the laughing short or drags), a dedicated reveal screen listing every pick (most code; can be built later on the same Start button), an unpause-everything button (would release stepped-away guests' songs). |
| 10 | `2fa20105` | `feat(queue): random songs wait paused until the admin starts them` | `held_random` mark in `enqueue` and `_deal`, `QueueManager.start_random`, the mark dropped by `toggle_pause_song` and `toggle_pause_user`, `POST /queue/random/start`, the "Start the random songs" button and its handler. 11 new tests (9 in `test_queue_manager.py`, 2 route tests in `test_queue_routes.py`). Full suite 5313 passed, pre-commit clean. Choices beyond the spec text: (a) the button sits on its own row in the admin footer, between the "Add random songs" row and "Clear the whole queue", not inside the `.qp-add` row that already holds the amount box; (b) the 403 body is `{"success": false, "error": "Unauthorized"}`, as `/queue/reorder` answers; (c) `start-random` is also listed in `shouldExcludeLink` next to `add-random` (the nav listener skips `href="#"` anyway; listed for the same reason `add-random` is); (d) `held_random` shows in the `/get_queue` JSON (the route copies every key). Self-Review only, as the plan says. |
| 11 | - | Phase 3 manual check on a scratch `HOME` | Detail below. |

### Step 0: probe (2026-11-30, yt-dlp 2026.11.23, `curl_cffi` impersonation on)

Command, once per ID (`<id>` substituted):

```
python -m yt_dlp --skip-download --ignore-no-formats-error --no-warnings --impersonate chrome --print '%(view_count)s %(upload_date)s' https://www.youtube.com/watch?v=<id>
```

| ID | Output | Exit | Wall time |
| --- | --- | ---: | ---: |
| `1OwfYjemrYw` | `83030612 20110525` | 0 | 4.86 s |
| `WMweEpGlu_U` | `1123795219 20210521` | 0 | 4.85 s |
| `0Gl2QnHNpkA` | `761909124 20110525` | 0 | 4.68 s |
| `AAAAAAAAAAA` (no such video) | `NA NA` | 0 | 1.46 s |

An unavailable video exits 0 and prints `NA NA`, so `fetch_popularity` treats `NA` as a failed
lookup, not only a non-zero exit.

### Step 3: fill run (2026-11-30)

How it ran: the worktree's app, started through the `ui-check` launcher (`run_app.py`: fake
processing jobs, headless mpv) on port 5733 with `HOME` pointed at a scratch directory holding a
**copy** of `~/.pikaraoke/pikaraoke.db` and `config.ini`, and `-d` on the real library
(read-only use: every song is `skipped`, nothing was queued for processing). Ken's own
`~/.pikaraoke/pikaraoke.db` was not opened by this app; it is still at `user_version` 2 with 168
rows. No other pikaraoke instance was running. The copy had 168 songs (126 with an ID); the warm
start's sync added 81, giving 249 songs, 207 with a YouTube ID, 42 without, which are the plan's
figures. The `sync_finished` path therefore did queue the new rows.

- Rows filled: **207 of 207**. Rows failed: **0** (no IDs to list).
- First lookup 13:45:39, `Popularity fill: queue empty` at 14:16:39: 31 min, about 9 s a song
  (about 5 s for the lookup, 4 s spacing).
- No `WARNING`, `ERROR` or traceback in the log. Every row's `views_fetched_at` is `2026-11-30`.
- Score = views / max(days from upload to fetch date, 365). Titles are the file names without
  the ID.

#### Ranked table: every filled song (207)

| Rank | Score (views/day) | Views | Uploaded | Title |
| ---: | ---: | ---: | --- | --- |
| 1 | 3,567,442 | 1,872,907,058 | 2025-06-23 | KPop Demon Hunters (2025) - Golden |
| 2 | 1,908,698 | 6,854,135,271 | 2017-01-30 | Ed Sheeran - Shape of You |
| 3 | 1,638,192 | 860,050,793 | 2025-06-23 | KPop Demon Hunters (2025) - Soda Pop |
| 4 | 1,292,020 | 4,274,001,433 | 2017-11-09 | Ed Sheeran - Perfect |
| 5 | 917,140 | 4,069,352,111 | 2014-10-07 | Ed Sheeran - Thinking Out Loud |
| 6 | 726,479 | 2,448,960,939 | 2017-09-07 | ZAYN - Dusk Till Dawn (Official Video) ft. Sia |
| 7 | 586,485 | 3,347,659,101 | 2011-04-15 | Bruno Mars - The Lazy Song (Official Music Video) |
| 8 | 573,358 | 2,756,131,609 | 2013-10-02 | John Legend - All of Me |
| 9 | 556,610 | 1,123,796,593 | 2021-05-21 | BTS 방탄소년단 - Butter |
| 10 | 533,624 | 1,414,103,679 | 2019-08-29 | Lewis Capaldi - Someone You Loved |
| 11 | 523,912 | 2,016,535,674 | 2016-05-17 | Justin Timberlake - CAN'T STOP THE FEELING! (from DreamWorks Animation's 'TROLLS') (Official Video) |
| 12 | 519,757 | 1,899,191,833 | 2016-11-28 | Moana (2016) - You're Welcome |
| 13 | 507,398 | 2,965,231,910 | 2010-11-30 | Adele - Rolling in the Deep (Official Music Video) |
| 14 | 471,710 | 2,613,746,180 | 2011-09-29 | Adele - Someone Like You |
| 15 | 424,016 | 1,543,419,294 | 2016-12-12 | Moana (2016) - How Far I'll Go |
| 16 | 393,076 | 2,506,254,591 | 2009-06-16 | Eminem - Without Me (Official Music Video) |
| 17 | 382,836 | 759,546,359 | 2021-06-25 | Ed Sheeran - Bad Habits [Official Video] |
| 18 | 377,557 | 2,237,781,225 | 2010-09-08 | Bruno Mars - Just The Way You Are (Official Music Video) |
| 19 | 337,230 | 1,992,015,922 | 2010-09-28 | Whitney Houston - I Will Always Love You (The Bodyguard, 1992) |
| 20 | 320,048 | 770,036,683 | 2020-04-29 | Where You Are (From 'Moana'_Sing-Along) |
| 21 | 316,825 | 2,121,145,283 | 2008-08-01 | Queen - Bohemian Rhapsody |
| 22 | 315,208 | 1,590,540,907 | 2013-02-05 | Bruno Mars - When I Was Your Man (Official Music Video) |
| 23 | 304,387 | 1,522,848,770 | 2013-03-20 | Justin Timberlake - Mirrors |
| 24 | 295,436 | 1,844,999,688 | 2009-10-25 | Backstreet Boys - I Want It That Way |
| 25 | 275,211 | 1,057,634,892 | 2016-05-23 | Adele - Send My Love (To Your New Lover) |
| 26 | 270,570 | 659,919,341 | 2020-03-27 | Idina Menzel, Evan Rachel Wood - Show Yourself (From 'Frozen 2'_ Sing-Along) |
| 27 | 256,901 | 1,325,354,360 | 2012-10-15 | Bruno Mars - Locked Out Of Heaven (Official Music Video) |
| 28 | 256,499 | 611,238,234 | 2020-05-22 | Frozen (2013) - Do You Want to Build a Snowman (Sing-Along) |
| 29 | 229,489 | 437,864,793 | 2021-09-09 | Ed Sheeran - Shivers [Official Video] |
| 30 | 219,727 | 1,285,843,233 | 2010-11-22 | Bruno Mars - Grenade (Official Music Video) |
| 31 | 208,170 | 496,069,057 | 2020-05-22 | Kristen Bell, Idina Menzel - For the First Time in Forever (From 'Frozen'_Sing-Along) |
| 32 | 205,744 | 872,147,889 | 2015-04-23 | Jessie J - Flashlight (from Pitch Perfect 2) (Official Video) |
| 33 | 203,999 | 1,207,676,768 | 2010-09-15 | Eminem - The Real Slim Shady (Official Video - Clean Version) |
| 34 | 199,389 | 1,245,182,778 | 2009-10-25 | Britney Spears - ...Baby One More Time |
| 35 | 196,926 | 492,708,666 | 2020-01-24 | Lewis Capaldi - Before You Go (Official Video) |
| 36 | 194,354 | 705,895,346 | 2016-12-20 | Moana (2016) - Shiny |
| 37 | 181,202 | 1,048,798,527 | 2011-01-25 | Jessie J - Price Tag ft. B.o.B |
| 38 | 169,679 | 466,277,021 | 2019-05-23 | Aladdin (2019) - Speechless |
| 39 | 164,357 | 591,356,514 | 2017-01-23 | Ed Sheeran - Castle On The Hill |
| 40 | 152,768 | 1,022,782,187 | 2008-08-01 | Queen - Don't Stop Me Now (Official Video Remastered 4K) |
| 41 | 142,761 | 334,346,993 | 2020-07-02 | Tangled (2010) - When Will My Life Begin (Sing-Along) |
| 42 | 141,661 | 444,672,482 | 2018-04-27 | Ed Sheeran - Happier |
| 43 | 140,117 | 623,381,580 | 2014-09-25 | The Lion King (1994) - Circle of Life |
| 44 | 139,090 | 724,798,937 | 2012-08-24 | Céline Dion - I'm Alive (Stuart Little 2, 2002) |
| 45 | 138,485 | 256,335,354 | 2021-11-05 | Bruno Mars, Anderson .Paak, Silk Sonic - Smokin Out The Window [Official Music Video] |
| 46 | 134,423 | 761,912,125 | 2011-05-25 | Backstreet Boys - As Long As You Love Me |
| 47 | 130,545 | 360,564,559 | 2019-05-09 | ZAYN & Zhavia Ward - A Whole New World (End Title) (Aladdin, 2019) |
| 48 | 129,881 | 811,107,822 | 2009-10-25 | Britney Spears - Toxic (Official HD Video) |
| 49 | 129,003 | 159,190,122 | 2023-07-15 | Jung Kook 정국 - Seven (feat. Latto) |
| 50 | 127,121 | 304,709,703 | 2020-05-08 | Will Smith - Prince Ali (From 'Aladdin') |
| 51 | 120,792 | 684,647,328 | 2011-05-25 | Backstreet Boys - Everybody (Backstreet's Back) |
| 52 | 111,184 | 688,785,241 | 2009-12-14 | Ne-Yo - Miss Independent |
| 53 | 107,437 | 39,214,448 | 2026-02-07 | KPop Demon Hunters (2025) - Your Idol |
| 54 | 107,130 | 671,490,454 | 2009-10-02 | Kelly Clarkson - Because Of You |
| 55 | 104,005 | 649,512,868 | 2009-10-25 | NSYNC - Bye Bye Bye |
| 56 | 101,373 | 255,053,270 | 2020-01-10 | Some Things Never Change (From 'Frozen 2'_Sing-Along) |
| 57 | 100,891 | 571,849,890 | 2011-05-25 | Backstreet Boys - Shape Of My Heart |
| 58 | 98,865 | 351,565,208 | 2017-03-06 | Ariana Grande & John Legend - Beauty and the Beast (Beauty and the Beast, 2017) |
| 59 | 95,935 | 228,612,284 | 2020-05-22 | Frozen (2013) - Love Is an Open Door (Sing-Along) |
| 60 | 92,449 | 437,285,339 | 2013-12-18 | Frozen (2013) - Let It Go |
| 61 | 90,762 | 212,563,641 | 2020-07-02 | Mandy Moore, Zachary Levi - I See the Light (From 'Tangled'_Sing-Along) |
| 62 | 88,565 | 421,217,425 | 2013-11-22 | The Little Mermaid (1989) - Under the Sea |
| 63 | 88,079 | 550,056,135 | 2009-10-25 | Britney Spears - Oops!...I Did It Again |
| 64 | 83,406 | 522,370,410 | 2009-10-07 | Ne-Yo - So Sick |
| 65 | 80,882 | 90,506,641 | 2023-11-07 | Jung Kook 정국 - Standing Next to You |
| 66 | 80,676 | 220,488,604 | 2019-06-07 | Aladdin (2019) - A Whole New World |
| 67 | 77,484 | 151,016,710 | 2021-07-30 | Silk Sonic (Bruno Mars & Anderson .Paak) - Skate |
| 68 | 76,845 | 341,883,820 | 2014-09-25 | The Lion King (1994) - Can You Feel The Love Tonight |
| 69 | 76,691 | 546,809,106 | 2007-05-24 | Eminem - Lose Yourself (8 Mile, 2002) |
| 70 | 76,455 | 334,260,977 | 2014-12-11 | The Little Mermaid (1989) - Part of Your World |
| 71 | 71,268 | 388,623,506 | 2011-12-26 | Jessie J - Domino |
| 72 | 70,849 | 25,860,003 | 2026-01-09 | Bruno Mars - I Just Might |
| 73 | 69,988 | 438,611,730 | 2009-10-03 | Westlife - My Love (Official Video) |
| 74 | 69,917 | 80,894,174 | 2023-09-30 | Jung Kook 정국 - 3D (feat. Jack Harlow) (Live) |
| 75 | 69,102 | 161,906,239 | 2020-07-01 | Camp Rock (2008) - This Is Me (Sing-Along) |
| 76 | 68,935 | 430,500,831 | 2009-10-25 | Céline Dion - That's The Way It Is |
| 77 | 67,654 | 401,323,354 | 2010-09-03 | Ne-Yo - One In A Million |
| 78 | 66,900 | 245,588,733 | 2016-11-11 | John Legend - Love Me Now (Official Video) |
| 79 | 66,532 | 415,491,788 | 2009-10-25 | NSYNC - This I Promise You |
| 80 | 65,952 | 48,672,311 | 2024-11-22 | Wicked _ What Is This Feeling |
| 81 | 64,618 | 366,253,685 | 2011-05-25 | Backstreet Boys - Show Me The Meaning Of Being Lonely (Official Video) |
| 82 | 63,565 | 398,359,533 | 2009-10-03 | Christina Aguilera - Genie In A Bottle (Official Video) |
| 83 | 63,501 | 113,729,459 | 2022-01-04 | Jessica Darrow - Surface Pressure (From 'Encanto'_Sing-Along) |
| 84 | 63,458 | 384,938,393 | 2010-04-22 | Ed Sheeran - The A Team |
| 85 | 61,297 | 357,053,060 | 2010-12-19 | I Just Had Sex (feat. Akon) |
| 86 | 60,128 | 81,052,691 | 2023-03-23 | Céline Dion - My Heart Will Go On (Titanic, 1997) |
| 87 | 58,936 | 61,293,618 | 2024-01-25 | Justin Timberlake - Selfish |
| 88 | 55,448 | 316,994,109 | 2011-04-06 | Backstreet Boys - Drowning |
| 89 | 54,855 | 343,774,008 | 2009-10-03 | Justin Timberlake - SexyBack (Official HD Video) ft. Timbaland |
| 90 | 53,590 | 303,747,022 | 2011-05-25 | Backstreet Boys - Quit Playing Games (With My Heart) |
| 91 | 52,794 | 330,596,721 | 2009-10-08 | Ne-Yo - Because Of You |
| 92 | 51,761 | 18,892,598 | 2025-12-26 | A-Lin - 幸福在歌唱 (Happiness Is Singing) |
| 93 | 48,471 | 151,860,268 | 2018-05-03 | Céline Dion - Ashes (Deadpool 2, 2018) |
| 94 | 47,190 | 83,715,905 | 2022-01-21 | Stephanie Beatriz - Waiting On A Miracle (From 'Encanto') |
| 95 | 47,036 | 171,258,625 | 2016-12-11 | Mulan (1998) - I'll Make a Man Out of You |
| 96 | 44,599 | 253,546,513 | 2011-05-08 | Jack Sparrow (feat. Michael Bolton) |
| 97 | 44,202 | 276,040,298 | 2009-10-25 | NSYNC - It's Gonna Be Me |
| 98 | 43,819 | 102,623,016 | 2020-07-02 | Tangled - Cast - I've Got a Dream (From 'Tangled'_Sing-Along) |
| 99 | 42,060 | 262,667,180 | 2009-10-25 | Britney Spears - (You Drive Me) Crazy |
| 100 | 41,465 | 62,529,006 | 2022-10-14 | Encanto - Cast - We Don't Talk About Bruno (From 'Encanto'_Sing-Along) |
| 101 | 41,310 | 208,078,631 | 2013-02-14 | Justin Timberlake - Suit & Tie (feat. JAY-Z) |
| 102 | 38,040 | 238,395,738 | 2009-10-03 | Justin Timberlake - Rock Your Body |
| 103 | 37,546 | 234,474,056 | 2009-10-25 | Britney Spears - I'm A Slave 4 U (Official 4K Video) |
| 104 | 37,488 | 89,332,742 | 2020-05-22 | Maia Wilson, Cast of Frozen - Fixer Upper (From 'Frozen'_Sing-Along) |
| 105 | 36,607 | 85,734,691 | 2020-07-02 | Donna Murphy - Mother Knows Best (From 'Tangled'_Sing-Along) |
| 106 | 36,146 | 225,733,511 | 2009-10-25 | Backstreet Boys - Incomplete |
| 107 | 35,859 | 198,658,016 | 2011-09-30 | Jessie J - Who You Are |
| 108 | 33,722 | 166,854,737 | 2013-05-14 | Sara Bareilles - Brave (Official Video) |
| 109 | 33,700 | 209,479,103 | 2009-11-23 | Jason Mraz - Lucky (feat. Colbie Caillat) [Official Video] [HD Remaster] |
| 110 | 33,120 | 184,016,450 | 2011-09-14 | Beyond - 海闊天空 (Boundless Oceans, Vast Skies) |
| 111 | 31,205 | 193,750,006 | 2009-11-30 | Ne-Yo - Closer [Official Video] |
| 112 | 31,121 | 194,353,228 | 2009-10-25 | Britney Spears - Stronger |
| 113 | 30,255 | 154,966,463 | 2012-11-21 | Backstreet Boys - Larger Than Life (Official Video) |
| 114 | 30,170 | 71,895,991 | 2020-05-22 | Frozen (2013) - In Summer (Sing-Along) |
| 115 | 29,544 | 183,057,600 | 2009-12-13 | Colbie Caillat - Bubbly (Official Music Video) |
| 116 | 29,101 | 69,959,017 | 2020-05-01 | Jonathan Groff - Lost in the Woods (From 'Frozen 2'_Sing-Along) |
| 117 | 29,100 | 141,162,366 | 2013-08-19 | Ariana Grande - Almost Is Never Enough (Official Video) ft. Nathan Sykes |
| 118 | 27,757 | 51,183,569 | 2021-11-12 | Bruno Mars, Anderson .Paak, Silk Sonic - After Last Night w_ Thundercat & Bootsy [Official Audio] |
| 119 | 27,549 | 73,169,635 | 2019-08-23 | Troy, Gabriella - Breaking Free (From 'High School Musical') |
| 120 | 27,281 | 160,548,394 | 2010-10-20 | Tenacious D - Tribute |
| 121 | 26,886 | 168,492,375 | 2009-10-03 | Kelly Clarkson - Breakaway (Official Video) |
| 122 | 25,894 | 161,705,483 | 2009-10-25 | NSYNC - Tearin' Up My Heart (Official Video) |
| 123 | 25,573 | 58,434,553 | 2020-08-28 | Christina Aguilera - Reflection (Mulan, 2020) |
| 124 | 25,544 | 96,837,492 | 2016-07-14 | Backstreet Boys - Get Down (You're The One For Me) |
| 125 | 25,082 | 140,609,122 | 2011-07-26 | The Lonely Island - Threw It On The Ground |
| 126 | 24,945 | 72,017,510 | 2019-01-04 | Backstreet Boys - The Call |
| 127 | 24,543 | 59,000,556 | 2020-05-01 | Idina Menzel, AURORA - Into the Unknown (From 'Frozen 2'_Sing-Along) |
| 128 | 23,018 | 53,931,885 | 2020-07-01 | Demi Lovato, Joe Jonas - Wouldn't Change a Thing (From 'Camp Rock 2 - The Final Jam'_Sing-Along) |
| 129 | 22,853 | 8,341,236 | 2026-07-13 | Cast of Camp Rock - One Beat Away (From 'Camp Rock 3') |
| 130 | 19,886 | 100,525,150 | 2013-01-27 | YOLO (feat. Adam Levine & Kendrick Lamar) |
| 131 | 19,688 | 97,946,085 | 2013-04-17 | Jay Chou 周杰倫 - 晴天 (Sunny Day) |
| 132 | 18,330 | 114,871,798 | 2009-10-03 | Justin Timberlake - Like I Love You |
| 133 | 18,103 | 64,971,845 | 2017-02-01 | Westlife - Flying Without Wings (Official Video) |
| 134 | 17,572 | 51,713,727 | 2018-11-09 | Backstreet Boys - Chances (Official Video) |
| 135 | 17,470 | 99,875,912 | 2011-04-06 | Backstreet Boys - All I Have To Give |
| 136 | 17,193 | 69,716,914 | 2015-10-24 | Sara Bareilles - She Used To Be Mine |
| 137 | 16,680 | 95,361,939 | 2011-04-06 | Backstreet Boys - I'll Never Break Your Heart |
| 138 | 15,744 | 96,178,293 | 2010-03-10 | Kelly Clarkson - Behind These Hazel Eyes (Official Video) |
| 139 | 15,485 | 41,809,682 | 2019-07-10 | Ed Sheeran - Best Part Of Me (feat. YEBBA) (Live At Abbey Road) |
| 140 | 14,649 | 83,030,796 | 2011-05-25 | Backstreet Boys - More Than That |
| 141 | 14,050 | 72,089,326 | 2012-11-12 | Kelly Clarkson - Catch My Breath |
| 142 | 13,046 | 83,178,861 | 2009-06-16 | The Lonely Island - I'm On A Boat (Explicit Version) ft. T-Pain (Official Video) |
| 143 | 12,336 | 77,040,865 | 2009-10-25 | NSYNC - Pop |
| 144 | 11,443 | 83,589,314 | 2006-11-30 | TENACIOUS D - Kickapoo |
| 145 | 11,163 | 69,402,758 | 2009-11-22 | Colbie Caillat - Realize |
| 146 | 11,157 | 32,154,540 | 2019-01-09 | 富士山下 |
| 147 | 10,844 | 8,035,543 | 2024-11-19 | The Lonely Island - Here I Go (feat. Charli xcx) |
| 148 | 10,752 | 3,924,656 | 2026-06-15 | Moana - Cast - Along The Way (From 'Moana') |
| 149 | 10,356 | 64,670,719 | 2009-10-25 | Backstreet Boys - Inconsolable |
| 150 | 10,246 | 24,005,263 | 2020-07-01 | Cast of Camp Rock 2 - It's On (From 'Camp Rock 2 - The Final Jam'_Sing-Along) |
| 151 | 9,622 | 48,080,219 | 2013-03-26 | 周杰倫 Jay Chou【千里之外 Far Away (feat.費玉清 Fei Yu-ching)】-Official Music Video |
| 152 | 8,968 | 10,259,085 | 2023-10-13 | NSYNC - Thinking Of You (I Drive Myself Crazy) |
| 153 | 8,139 | 50,584,465 | 2009-11-24 | NSYNC - Gone |
| 154 | 8,079 | 5,162,548 | 2025-03-01 | Wicked (2024) 4K - Dancing Through Life _ Movieclips |
| 155 | 7,920 | 37,004,508 | 2014-02-14 | Michelle Branch - Everywhere [Official Music Video] |
| 156 | 7,686 | 32,821,288 | 2015-03-23 | Ed Sheeran & Rudimental - Bloodstream |
| 157 | 7,599 | 33,504,228 | 2014-11-04 | S Club 7 - Never Had A Dream Come True |
| 158 | 7,386 | 32,581,628 | 2014-11-02 | S Club - Bring It All Back |
| 159 | 7,182 | 8,216,138 | 2023-10-13 | NSYNC - I Want You Back (US Version - Official Video) |
| 160 | 6,686 | 41,754,076 | 2009-10-25 | NSYNC - (God Must Have Spent) A Little More Time On You |
| 161 | 6,465 | 24,956,273 | 2016-05-06 | Wicked (2003) - For Good |
| 162 | 6,370 | 18,358,401 | 2019-01-09 | 愛情轉移 |
| 163 | 6,354 | 2,319,360 | 2026-08-07 | Cast of Camp Rock - Play My Music (From 'Camp Rock 3') |
| 164 | 6,294 | 39,119,697 | 2009-11-24 | Sara Bareilles - Gravity (Official HD Video) |
| 165 | 6,164 | 38,481,980 | 2009-10-27 | Michelle Branch - All You Wanted (Official Music Video) _ Warner Records |
| 166 | 6,115 | 12,431,877 | 2021-05-07 | Vitamin C - Graduation (Friends Forever) |
| 167 | 5,991 | 6,811,251 | 2023-10-20 | Wicked (2003) - Defying Gravity |
| 168 | 5,958 | 35,734,205 | 2010-06-29 | Sara Bareilles - King of Anything (Official Video) |
| 169 | 5,244 | 32,748,370 | 2009-10-25 | NSYNC - Girlfriend |
| 170 | 5,051 | 26,197,146 | 2012-09-17 | Jay Chou 周杰倫 - 龍捲風 (Tornado) |
| 171 | 4,864 | 1,775,500 | 2026-10-28 | KPop Demon Hunters (2025) - Takedown |
| 172 | 4,731 | 29,965,833 | 2009-07-28 | Colbie Caillat - Fallin' For You |
| 173 | 4,038 | 4,591,308 | 2023-10-20 | Silk Sonic (Bruno Mars & Anderson .Paak) - Leave the Door Open |
| 174 | 2,966 | 10,141,047 | 2017-07-21 | Sun Yan-Zi 孫燕姿 - 遇見 (Encounter) |
| 175 | 2,947 | 3,371,882 | 2023-10-13 | NSYNC - Here We Go (Official Video) |
| 176 | 2,865 | 8,765,128 | 2018-07-16 | 林子祥 George Lam  -《男兒當自強》Official MV (電影《黃飛鴻之二》主題曲) |
| 177 | 2,774 | 16,322,375 | 2010-10-20 | Tenacious D - Wonderboy (Official Video) |
| 178 | 2,648 | 13,491,882 | 2012-12-17 | Eason Chan 陳奕迅 - 明年今日 (This Day Next Year) |
| 179 | 2,502 | 14,939,560 | 2010-07-26 | Ingrid Michaelson - You and I |
| 180 | 2,239 | 11,325,045 | 2013-01-25 | 陳奕迅 Eason Chan《十年(國) [OT  - 明年今日]》[Official MV] |
| 181 | 1,893 | 3,790,516 | 2021-06-07 | 風繼續吹_ 電影《縱橫四海》主題曲 _ 張國榮 Leslie Cheung _ Official Music Video _ 曲：Uzaki Ryudo _ 詞：Aki Yoko |
| 182 | 1,850 | 9,400,943 | 2012-12-31 | Twins《下一站天后》[Official MV] |
| 183 | 1,669 | 8,616,768 | 2012-10-11 | 周杰倫 Jay Chou【雙截棍 Nunchucks】Official MV |
| 184 | 1,585 | 1,802,513 | 2023-10-20 | Wicked (2003) - Popular |
| 185 | 1,341 | 5,443,221 | 2015-10-19 | #OutofOz - 'Defying Gravity' WICKED Studio Sessions _ WICKED the Musical |
| 186 | 1,275 | 1,643,412 | 2023-05-21 | I Wanna Dance with Somebody (Who Loves Me) |
| 187 | 1,183 | 7,384,999 | 2009-10-27 | Michelle Branch - Are You Happy Now (Official Music Video) _ Warner Vault |
| 188 | 911 | 863,042 | 2024-04-27 | The Lion King (1994) - Hakuna Matata |
| 189 | 879 | 4,265,976 | 2013-08-19 | Pocahontas (1995) - Colors of the Wind |
| 190 | 870 | 5,797,735 | 2008-09-04 | Ingrid Michaelson 'Be OK' (Official Video) |
| 191 | 834 | 2,441,073 | 2018-11-24 | 王菲 - 容易受傷的女人 (粵語版) (Official Music Video) |
| 192 | 696 | 2,595,459 | 2016-09-12 | Pocahontas 'Savages' 1080p HD |
| 193 | 615 | 224,362 | 2026-03-10 | Wicked For Good (2025) - The Girl in the Bubble |
| 194 | 584 | 2,576,987 | 2014-11-03 | S Club - Natural |
| 195 | 536 | 531,051 | 2024-03-15 | The Outsiders (2024) - Stay Gold |
| 196 | 422 | 1,216,607 | 2019-01-09 | 月亮代表我的心 |
| 197 | 406 | 1,115,411 | 2019-05-23 | The Lonely Island - Jose & Mark |
| 198 | 341 | 760,088 | 2020-10-20 | Take Me Or Leave Me - Rent (2005) (Subtitled) |
| 199 | 310 | 850,595 | 2019-05-23 | The Lonely Island - Let's Bash |
| 200 | 307 | 461,921 | 2022-10-15 | Beauty and the Beast (1991) - Belle |
| 201 | 170 | 255,999 | 2022-10-15 | Beauty and the Beast (1991) - Be Our Guest |
| 202 | 165 | 675,372 | 2015-09-12 | Ingrid Michaelson - The Way I Am |
| 203 | 94 | 225,000 | 2020-05-05 | 楊千嬅 Miriam Yeung - 少女的祈禱 (Official Music Video) |
| 204 | 67 | 305,002 | 2014-05-15 | RENT 2005  - Over The Moon (Film-Cut) [HD] |
| 205 | 39 | 32,816 | 2024-08-02 | The Philosopher Kings - Cry |
| 206 | 34 | 29,195 | 2024-07-18 | The Philosopher Kings - Hurts To Love You |
| 207 | 17 | 15,001 | 2024-07-18 | The Philosopher Kings - You Don't Love Me (Like You Used To Do) |


#### Ranked table by view count: every filled song (207), for ruling 1

Same run, same counts. Last column is the song's rank in the views-per-day table above.

| Rank | Views | Uploaded | Title | Rank by views/day |
| ---: | ---: | --- | --- | ---: |
| 1 | 6,854,135,271 | 2017-01-30 | Ed Sheeran - Shape of You | 2 |
| 2 | 4,274,001,433 | 2017-11-09 | Ed Sheeran - Perfect | 4 |
| 3 | 4,069,352,111 | 2014-10-07 | Ed Sheeran - Thinking Out Loud | 5 |
| 4 | 3,347,659,101 | 2011-04-15 | Bruno Mars - The Lazy Song (Official Music Video) | 7 |
| 5 | 2,965,231,910 | 2010-11-30 | Adele - Rolling in the Deep (Official Music Video) | 13 |
| 6 | 2,756,131,609 | 2013-10-02 | John Legend - All of Me | 8 |
| 7 | 2,613,746,180 | 2011-09-29 | Adele - Someone Like You | 14 |
| 8 | 2,506,254,591 | 2009-06-16 | Eminem - Without Me (Official Music Video) | 16 |
| 9 | 2,448,960,939 | 2017-09-07 | ZAYN - Dusk Till Dawn (Official Video) ft. Sia | 6 |
| 10 | 2,237,781,225 | 2010-09-08 | Bruno Mars - Just The Way You Are (Official Music Video) | 18 |
| 11 | 2,121,145,283 | 2008-08-01 | Queen - Bohemian Rhapsody | 21 |
| 12 | 2,016,535,674 | 2016-05-17 | Justin Timberlake - CAN'T STOP THE FEELING! (from DreamWorks Animation's 'TROLLS') (Official Video) | 11 |
| 13 | 1,992,015,922 | 2010-09-28 | Whitney Houston - I Will Always Love You (The Bodyguard, 1992) | 19 |
| 14 | 1,899,191,833 | 2016-11-28 | Moana (2016) - You're Welcome | 12 |
| 15 | 1,872,907,058 | 2025-06-23 | KPop Demon Hunters (2025) - Golden | 1 |
| 16 | 1,844,999,688 | 2009-10-25 | Backstreet Boys - I Want It That Way | 24 |
| 17 | 1,590,540,907 | 2013-02-05 | Bruno Mars - When I Was Your Man (Official Music Video) | 22 |
| 18 | 1,543,419,294 | 2016-12-12 | Moana (2016) - How Far I'll Go | 15 |
| 19 | 1,522,848,770 | 2013-03-20 | Justin Timberlake - Mirrors | 23 |
| 20 | 1,414,103,679 | 2019-08-29 | Lewis Capaldi - Someone You Loved | 10 |
| 21 | 1,325,354,360 | 2012-10-15 | Bruno Mars - Locked Out Of Heaven (Official Music Video) | 27 |
| 22 | 1,285,843,233 | 2010-11-22 | Bruno Mars - Grenade (Official Music Video) | 30 |
| 23 | 1,245,182,778 | 2009-10-25 | Britney Spears - ...Baby One More Time | 34 |
| 24 | 1,207,676,768 | 2010-09-15 | Eminem - The Real Slim Shady (Official Video - Clean Version) | 33 |
| 25 | 1,123,796,593 | 2021-05-21 | BTS 방탄소년단 - Butter | 9 |
| 26 | 1,057,634,892 | 2016-05-23 | Adele - Send My Love (To Your New Lover) | 25 |
| 27 | 1,048,798,527 | 2011-01-25 | Jessie J - Price Tag ft. B.o.B | 37 |
| 28 | 1,022,782,187 | 2008-08-01 | Queen - Don't Stop Me Now (Official Video Remastered 4K) | 40 |
| 29 | 872,147,889 | 2015-04-23 | Jessie J - Flashlight (from Pitch Perfect 2) (Official Video) | 32 |
| 30 | 860,050,793 | 2025-06-23 | KPop Demon Hunters (2025) - Soda Pop | 3 |
| 31 | 811,107,822 | 2009-10-25 | Britney Spears - Toxic (Official HD Video) | 48 |
| 32 | 770,036,683 | 2020-04-29 | Where You Are (From 'Moana'_Sing-Along) | 20 |
| 33 | 761,912,125 | 2011-05-25 | Backstreet Boys - As Long As You Love Me | 46 |
| 34 | 759,546,359 | 2021-06-25 | Ed Sheeran - Bad Habits [Official Video] | 17 |
| 35 | 724,798,937 | 2012-08-24 | Céline Dion - I'm Alive (Stuart Little 2, 2002) | 44 |
| 36 | 705,895,346 | 2016-12-20 | Moana (2016) - Shiny | 36 |
| 37 | 688,785,241 | 2009-12-14 | Ne-Yo - Miss Independent | 52 |
| 38 | 684,647,328 | 2011-05-25 | Backstreet Boys - Everybody (Backstreet's Back) | 51 |
| 39 | 671,490,454 | 2009-10-02 | Kelly Clarkson - Because Of You | 54 |
| 40 | 659,919,341 | 2020-03-27 | Idina Menzel, Evan Rachel Wood - Show Yourself (From 'Frozen 2'_ Sing-Along) | 26 |
| 41 | 649,512,868 | 2009-10-25 | NSYNC - Bye Bye Bye | 55 |
| 42 | 623,381,580 | 2014-09-25 | The Lion King (1994) - Circle of Life | 43 |
| 43 | 611,238,234 | 2020-05-22 | Frozen (2013) - Do You Want to Build a Snowman (Sing-Along) | 28 |
| 44 | 591,356,514 | 2017-01-23 | Ed Sheeran - Castle On The Hill | 39 |
| 45 | 571,849,890 | 2011-05-25 | Backstreet Boys - Shape Of My Heart | 57 |
| 46 | 550,056,135 | 2009-10-25 | Britney Spears - Oops!...I Did It Again | 63 |
| 47 | 546,809,106 | 2007-05-24 | Eminem - Lose Yourself (8 Mile, 2002) | 69 |
| 48 | 522,370,410 | 2009-10-07 | Ne-Yo - So Sick | 64 |
| 49 | 496,069,057 | 2020-05-22 | Kristen Bell, Idina Menzel - For the First Time in Forever (From 'Frozen'_Sing-Along) | 31 |
| 50 | 492,708,666 | 2020-01-24 | Lewis Capaldi - Before You Go (Official Video) | 35 |
| 51 | 466,277,021 | 2019-05-23 | Aladdin (2019) - Speechless | 38 |
| 52 | 444,672,482 | 2018-04-27 | Ed Sheeran - Happier | 42 |
| 53 | 438,611,730 | 2009-10-03 | Westlife - My Love (Official Video) | 73 |
| 54 | 437,864,793 | 2021-09-09 | Ed Sheeran - Shivers [Official Video] | 29 |
| 55 | 437,285,339 | 2013-12-18 | Frozen (2013) - Let It Go | 60 |
| 56 | 430,500,831 | 2009-10-25 | Céline Dion - That's The Way It Is | 76 |
| 57 | 421,217,425 | 2013-11-22 | The Little Mermaid (1989) - Under the Sea | 62 |
| 58 | 415,491,788 | 2009-10-25 | NSYNC - This I Promise You | 79 |
| 59 | 401,323,354 | 2010-09-03 | Ne-Yo - One In A Million | 77 |
| 60 | 398,359,533 | 2009-10-03 | Christina Aguilera - Genie In A Bottle (Official Video) | 82 |
| 61 | 388,623,506 | 2011-12-26 | Jessie J - Domino | 71 |
| 62 | 384,938,393 | 2010-04-22 | Ed Sheeran - The A Team | 84 |
| 63 | 366,253,685 | 2011-05-25 | Backstreet Boys - Show Me The Meaning Of Being Lonely (Official Video) | 81 |
| 64 | 360,564,559 | 2019-05-09 | ZAYN & Zhavia Ward - A Whole New World (End Title) (Aladdin, 2019) | 47 |
| 65 | 357,053,060 | 2010-12-19 | I Just Had Sex (feat. Akon) | 85 |
| 66 | 351,565,208 | 2017-03-06 | Ariana Grande & John Legend - Beauty and the Beast (Beauty and the Beast, 2017) | 58 |
| 67 | 343,774,008 | 2009-10-03 | Justin Timberlake - SexyBack (Official HD Video) ft. Timbaland | 89 |
| 68 | 341,883,820 | 2014-09-25 | The Lion King (1994) - Can You Feel The Love Tonight | 68 |
| 69 | 334,346,993 | 2020-07-02 | Tangled (2010) - When Will My Life Begin (Sing-Along) | 41 |
| 70 | 334,260,977 | 2014-12-11 | The Little Mermaid (1989) - Part of Your World | 70 |
| 71 | 330,596,721 | 2009-10-08 | Ne-Yo - Because Of You | 91 |
| 72 | 316,994,109 | 2011-04-06 | Backstreet Boys - Drowning | 88 |
| 73 | 304,709,703 | 2020-05-08 | Will Smith - Prince Ali (From 'Aladdin') | 50 |
| 74 | 303,747,022 | 2011-05-25 | Backstreet Boys - Quit Playing Games (With My Heart) | 90 |
| 75 | 276,040,298 | 2009-10-25 | NSYNC - It's Gonna Be Me | 97 |
| 76 | 262,667,180 | 2009-10-25 | Britney Spears - (You Drive Me) Crazy | 99 |
| 77 | 256,335,354 | 2021-11-05 | Bruno Mars, Anderson .Paak, Silk Sonic - Smokin Out The Window [Official Music Video] | 45 |
| 78 | 255,053,270 | 2020-01-10 | Some Things Never Change (From 'Frozen 2'_Sing-Along) | 56 |
| 79 | 253,546,513 | 2011-05-08 | Jack Sparrow (feat. Michael Bolton) | 96 |
| 80 | 245,588,733 | 2016-11-11 | John Legend - Love Me Now (Official Video) | 78 |
| 81 | 238,395,738 | 2009-10-03 | Justin Timberlake - Rock Your Body | 102 |
| 82 | 234,474,056 | 2009-10-25 | Britney Spears - I'm A Slave 4 U (Official 4K Video) | 103 |
| 83 | 228,612,284 | 2020-05-22 | Frozen (2013) - Love Is an Open Door (Sing-Along) | 59 |
| 84 | 225,733,511 | 2009-10-25 | Backstreet Boys - Incomplete | 106 |
| 85 | 220,488,604 | 2019-06-07 | Aladdin (2019) - A Whole New World | 66 |
| 86 | 212,563,641 | 2020-07-02 | Mandy Moore, Zachary Levi - I See the Light (From 'Tangled'_Sing-Along) | 61 |
| 87 | 209,479,103 | 2009-11-23 | Jason Mraz - Lucky (feat. Colbie Caillat) [Official Video] [HD Remaster] | 109 |
| 88 | 208,078,631 | 2013-02-14 | Justin Timberlake - Suit & Tie (feat. JAY-Z) | 101 |
| 89 | 198,658,016 | 2011-09-30 | Jessie J - Who You Are | 107 |
| 90 | 194,353,228 | 2009-10-25 | Britney Spears - Stronger | 112 |
| 91 | 193,750,006 | 2009-11-30 | Ne-Yo - Closer [Official Video] | 111 |
| 92 | 184,016,450 | 2011-09-14 | Beyond - 海闊天空 (Boundless Oceans, Vast Skies) | 110 |
| 93 | 183,057,600 | 2009-12-13 | Colbie Caillat - Bubbly (Official Music Video) | 115 |
| 94 | 171,258,625 | 2016-12-11 | Mulan (1998) - I'll Make a Man Out of You | 95 |
| 95 | 168,492,375 | 2009-10-03 | Kelly Clarkson - Breakaway (Official Video) | 121 |
| 96 | 166,854,737 | 2013-05-14 | Sara Bareilles - Brave (Official Video) | 108 |
| 97 | 161,906,239 | 2020-07-01 | Camp Rock (2008) - This Is Me (Sing-Along) | 75 |
| 98 | 161,705,483 | 2009-10-25 | NSYNC - Tearin' Up My Heart (Official Video) | 122 |
| 99 | 160,548,394 | 2010-10-20 | Tenacious D - Tribute | 120 |
| 100 | 159,190,122 | 2023-07-15 | Jung Kook 정국 - Seven (feat. Latto) | 49 |
| 101 | 154,966,463 | 2012-11-21 | Backstreet Boys - Larger Than Life (Official Video) | 113 |
| 102 | 151,860,268 | 2018-05-03 | Céline Dion - Ashes (Deadpool 2, 2018) | 93 |
| 103 | 151,016,710 | 2021-07-30 | Silk Sonic (Bruno Mars & Anderson .Paak) - Skate | 67 |
| 104 | 141,162,366 | 2013-08-19 | Ariana Grande - Almost Is Never Enough (Official Video) ft. Nathan Sykes | 117 |
| 105 | 140,609,122 | 2011-07-26 | The Lonely Island - Threw It On The Ground | 125 |
| 106 | 114,871,798 | 2009-10-03 | Justin Timberlake - Like I Love You | 132 |
| 107 | 113,729,459 | 2022-01-04 | Jessica Darrow - Surface Pressure (From 'Encanto'_Sing-Along) | 83 |
| 108 | 102,623,016 | 2020-07-02 | Tangled - Cast - I've Got a Dream (From 'Tangled'_Sing-Along) | 98 |
| 109 | 100,525,150 | 2013-01-27 | YOLO (feat. Adam Levine & Kendrick Lamar) | 130 |
| 110 | 99,875,912 | 2011-04-06 | Backstreet Boys - All I Have To Give | 135 |
| 111 | 97,946,085 | 2013-04-17 | Jay Chou 周杰倫 - 晴天 (Sunny Day) | 131 |
| 112 | 96,837,492 | 2016-07-14 | Backstreet Boys - Get Down (You're The One For Me) | 124 |
| 113 | 96,178,293 | 2010-03-10 | Kelly Clarkson - Behind These Hazel Eyes (Official Video) | 138 |
| 114 | 95,361,939 | 2011-04-06 | Backstreet Boys - I'll Never Break Your Heart | 137 |
| 115 | 90,506,641 | 2023-11-07 | Jung Kook 정국 - Standing Next to You | 65 |
| 116 | 89,332,742 | 2020-05-22 | Maia Wilson, Cast of Frozen - Fixer Upper (From 'Frozen'_Sing-Along) | 104 |
| 117 | 85,734,691 | 2020-07-02 | Donna Murphy - Mother Knows Best (From 'Tangled'_Sing-Along) | 105 |
| 118 | 83,715,905 | 2022-01-21 | Stephanie Beatriz - Waiting On A Miracle (From 'Encanto') | 94 |
| 119 | 83,589,314 | 2006-11-30 | TENACIOUS D - Kickapoo | 144 |
| 120 | 83,178,861 | 2009-06-16 | The Lonely Island - I'm On A Boat (Explicit Version) ft. T-Pain (Official Video) | 142 |
| 121 | 83,030,796 | 2011-05-25 | Backstreet Boys - More Than That | 140 |
| 122 | 81,052,691 | 2023-03-23 | Céline Dion - My Heart Will Go On (Titanic, 1997) | 86 |
| 123 | 80,894,174 | 2023-09-30 | Jung Kook 정국 - 3D (feat. Jack Harlow) (Live) | 74 |
| 124 | 77,040,865 | 2009-10-25 | NSYNC - Pop | 143 |
| 125 | 73,169,635 | 2019-08-23 | Troy, Gabriella - Breaking Free (From 'High School Musical') | 119 |
| 126 | 72,089,326 | 2012-11-12 | Kelly Clarkson - Catch My Breath | 141 |
| 127 | 72,017,510 | 2019-01-04 | Backstreet Boys - The Call | 126 |
| 128 | 71,895,991 | 2020-05-22 | Frozen (2013) - In Summer (Sing-Along) | 114 |
| 129 | 69,959,017 | 2020-05-01 | Jonathan Groff - Lost in the Woods (From 'Frozen 2'_Sing-Along) | 116 |
| 130 | 69,716,914 | 2015-10-24 | Sara Bareilles - She Used To Be Mine | 136 |
| 131 | 69,402,758 | 2009-11-22 | Colbie Caillat - Realize | 145 |
| 132 | 64,971,845 | 2017-02-01 | Westlife - Flying Without Wings (Official Video) | 133 |
| 133 | 64,670,719 | 2009-10-25 | Backstreet Boys - Inconsolable | 149 |
| 134 | 62,529,006 | 2022-10-14 | Encanto - Cast - We Don't Talk About Bruno (From 'Encanto'_Sing-Along) | 100 |
| 135 | 61,293,618 | 2024-01-25 | Justin Timberlake - Selfish | 87 |
| 136 | 59,000,556 | 2020-05-01 | Idina Menzel, AURORA - Into the Unknown (From 'Frozen 2'_Sing-Along) | 127 |
| 137 | 58,434,553 | 2020-08-28 | Christina Aguilera - Reflection (Mulan, 2020) | 123 |
| 138 | 53,931,885 | 2020-07-01 | Demi Lovato, Joe Jonas - Wouldn't Change a Thing (From 'Camp Rock 2 - The Final Jam'_Sing-Along) | 128 |
| 139 | 51,713,727 | 2018-11-09 | Backstreet Boys - Chances (Official Video) | 134 |
| 140 | 51,183,569 | 2021-11-12 | Bruno Mars, Anderson .Paak, Silk Sonic - After Last Night w_ Thundercat & Bootsy [Official Audio] | 118 |
| 141 | 50,584,465 | 2009-11-24 | NSYNC - Gone | 153 |
| 142 | 48,672,311 | 2024-11-22 | Wicked _ What Is This Feeling | 80 |
| 143 | 48,080,219 | 2013-03-26 | 周杰倫 Jay Chou【千里之外 Far Away (feat.費玉清 Fei Yu-ching)】-Official Music Video | 151 |
| 144 | 41,809,682 | 2019-07-10 | Ed Sheeran - Best Part Of Me (feat. YEBBA) (Live At Abbey Road) | 139 |
| 145 | 41,754,076 | 2009-10-25 | NSYNC - (God Must Have Spent) A Little More Time On You | 160 |
| 146 | 39,214,448 | 2026-02-07 | KPop Demon Hunters (2025) - Your Idol | 53 |
| 147 | 39,119,697 | 2009-11-24 | Sara Bareilles - Gravity (Official HD Video) | 164 |
| 148 | 38,481,980 | 2009-10-27 | Michelle Branch - All You Wanted (Official Music Video) _ Warner Records | 165 |
| 149 | 37,004,508 | 2014-02-14 | Michelle Branch - Everywhere [Official Music Video] | 155 |
| 150 | 35,734,205 | 2010-06-29 | Sara Bareilles - King of Anything (Official Video) | 168 |
| 151 | 33,504,228 | 2014-11-04 | S Club 7 - Never Had A Dream Come True | 157 |
| 152 | 32,821,288 | 2015-03-23 | Ed Sheeran & Rudimental - Bloodstream | 156 |
| 153 | 32,748,370 | 2009-10-25 | NSYNC - Girlfriend | 169 |
| 154 | 32,581,628 | 2014-11-02 | S Club - Bring It All Back | 158 |
| 155 | 32,154,540 | 2019-01-09 | 富士山下 | 146 |
| 156 | 29,965,833 | 2009-07-28 | Colbie Caillat - Fallin' For You | 172 |
| 157 | 26,197,146 | 2012-09-17 | Jay Chou 周杰倫 - 龍捲風 (Tornado) | 170 |
| 158 | 25,860,003 | 2026-01-09 | Bruno Mars - I Just Might | 72 |
| 159 | 24,956,273 | 2016-05-06 | Wicked (2003) - For Good | 161 |
| 160 | 24,005,263 | 2020-07-01 | Cast of Camp Rock 2 - It's On (From 'Camp Rock 2 - The Final Jam'_Sing-Along) | 150 |
| 161 | 18,892,598 | 2025-12-26 | A-Lin - 幸福在歌唱 (Happiness Is Singing) | 92 |
| 162 | 18,358,401 | 2019-01-09 | 愛情轉移 | 162 |
| 163 | 16,322,375 | 2010-10-20 | Tenacious D - Wonderboy (Official Video) | 177 |
| 164 | 14,939,560 | 2010-07-26 | Ingrid Michaelson - You and I | 179 |
| 165 | 13,491,882 | 2012-12-17 | Eason Chan 陳奕迅 - 明年今日 (This Day Next Year) | 178 |
| 166 | 12,431,877 | 2021-05-07 | Vitamin C - Graduation (Friends Forever) | 166 |
| 167 | 11,325,045 | 2013-01-25 | 陳奕迅 Eason Chan《十年(國) [OT  - 明年今日]》[Official MV] | 180 |
| 168 | 10,259,085 | 2023-10-13 | NSYNC - Thinking Of You (I Drive Myself Crazy) | 152 |
| 169 | 10,141,047 | 2017-07-21 | Sun Yan-Zi 孫燕姿 - 遇見 (Encounter) | 174 |
| 170 | 9,400,943 | 2012-12-31 | Twins《下一站天后》[Official MV] | 182 |
| 171 | 8,765,128 | 2018-07-16 | 林子祥 George Lam  -《男兒當自強》Official MV (電影《黃飛鴻之二》主題曲) | 176 |
| 172 | 8,616,768 | 2012-10-11 | 周杰倫 Jay Chou【雙截棍 Nunchucks】Official MV | 183 |
| 173 | 8,341,236 | 2026-07-13 | Cast of Camp Rock - One Beat Away (From 'Camp Rock 3') | 129 |
| 174 | 8,216,138 | 2023-10-13 | NSYNC - I Want You Back (US Version - Official Video) | 159 |
| 175 | 8,035,543 | 2024-11-19 | The Lonely Island - Here I Go (feat. Charli xcx) | 147 |
| 176 | 7,384,999 | 2009-10-27 | Michelle Branch - Are You Happy Now (Official Music Video) _ Warner Vault | 187 |
| 177 | 6,811,251 | 2023-10-20 | Wicked (2003) - Defying Gravity | 167 |
| 178 | 5,797,735 | 2008-09-04 | Ingrid Michaelson 'Be OK' (Official Video) | 190 |
| 179 | 5,443,221 | 2015-10-19 | #OutofOz - 'Defying Gravity' WICKED Studio Sessions _ WICKED the Musical | 185 |
| 180 | 5,162,548 | 2025-03-01 | Wicked (2024) 4K - Dancing Through Life _ Movieclips | 154 |
| 181 | 4,591,308 | 2023-10-20 | Silk Sonic (Bruno Mars & Anderson .Paak) - Leave the Door Open | 173 |
| 182 | 4,265,976 | 2013-08-19 | Pocahontas (1995) - Colors of the Wind | 189 |
| 183 | 3,924,656 | 2026-06-15 | Moana - Cast - Along The Way (From 'Moana') | 148 |
| 184 | 3,790,516 | 2021-06-07 | 風繼續吹_ 電影《縱橫四海》主題曲 _ 張國榮 Leslie Cheung _ Official Music Video _ 曲：Uzaki Ryudo _ 詞：Aki Yoko | 181 |
| 185 | 3,371,882 | 2023-10-13 | NSYNC - Here We Go (Official Video) | 175 |
| 186 | 2,595,459 | 2016-09-12 | Pocahontas 'Savages' 1080p HD | 192 |
| 187 | 2,576,987 | 2014-11-03 | S Club - Natural | 194 |
| 188 | 2,441,073 | 2018-11-24 | 王菲 - 容易受傷的女人 (粵語版) (Official Music Video) | 191 |
| 189 | 2,319,360 | 2026-08-07 | Cast of Camp Rock - Play My Music (From 'Camp Rock 3') | 163 |
| 190 | 1,802,513 | 2023-10-20 | Wicked (2003) - Popular | 184 |
| 191 | 1,775,500 | 2026-10-28 | KPop Demon Hunters (2025) - Takedown | 171 |
| 192 | 1,643,412 | 2023-05-21 | I Wanna Dance with Somebody (Who Loves Me) | 186 |
| 193 | 1,216,607 | 2019-01-09 | 月亮代表我的心 | 196 |
| 194 | 1,115,411 | 2019-05-23 | The Lonely Island - Jose & Mark | 197 |
| 195 | 863,042 | 2024-04-27 | The Lion King (1994) - Hakuna Matata | 188 |
| 196 | 850,595 | 2019-05-23 | The Lonely Island - Let's Bash | 199 |
| 197 | 760,088 | 2020-10-20 | Take Me Or Leave Me - Rent (2005) (Subtitled) | 198 |
| 198 | 675,372 | 2015-09-12 | Ingrid Michaelson - The Way I Am | 202 |
| 199 | 531,051 | 2024-03-15 | The Outsiders (2024) - Stay Gold | 195 |
| 200 | 461,921 | 2022-10-15 | Beauty and the Beast (1991) - Belle | 200 |
| 201 | 305,002 | 2014-05-15 | RENT 2005  - Over The Moon (Film-Cut) [HD] | 204 |
| 202 | 255,999 | 2022-10-15 | Beauty and the Beast (1991) - Be Our Guest | 201 |
| 203 | 225,000 | 2020-05-05 | 楊千嬅 Miriam Yeung - 少女的祈禱 (Official Music Video) | 203 |
| 204 | 224,362 | 2026-03-10 | Wicked For Good (2025) - The Girl in the Bubble | 193 |
| 205 | 32,816 | 2024-08-02 | The Philosopher Kings - Cry | 205 |
| 206 | 29,195 | 2024-07-18 | The Philosopher Kings - Hurts To Love You | 206 |
| 207 | 15,001 | 2024-07-18 | The Philosopher Kings - You Don't Love Me (Like You Used To Do) | 207 |

### Phase 2 manual check (2026-12-01)

How it ran: the worktree's app (`04e16b6f`..`05c52781`) through the `ui-check` `run_app.py` (fake processing
jobs, headless mpv) on port 5741, `HOME` =
`/tmp/claude-1000/-home-ken-pikaraoke/58852bcb-2193-4d00-8fc4-c5e3e6889556/scratchpad/rwk2/home5741`,
`-d` on the real library (read-only use, nothing was queued for processing). No other pikaraoke instance was
running; the listener's `/proc/<pid>/environ` showed the worktree `PYTHONPATH` and the scratch `HOME`.

- **Database.** The Phase 1 filled copy no longer existed, so a fresh copy was taken with `sqlite3 .backup`
  from `~/.pikaraoke/pikaraoke.db` opened `mode=ro` (it was `user_version` 2, 168 rows, no `view_count`
  column). The first launch of the shipped code migrated it: `user_version` 3, and the sync brought it to 249
  songs, 207 with a YouTube ID (the Phase 1 figures). That launch read 3 songs' counts live from YouTube; the
  other 204 `view_count` values were written into the scratch copy from the "every filled song" table
  above (matched by file name without the ID: 207 table rows, 204 matched, 0 left over), then the app was
  relaunched. So the counts in this check are Phase 1's of 2026-11-30, not a fresh fill.
- **Config.** A new `config.ini` in the scratch `HOME` (nothing copied from Ken's): `enable_fair_queue =
  True`, `song_countdown = 99` (so no song started playing and the queue held still), no admin password (every
  browser is admin), `limit_user_songs_by` left at its default of 0.
- **Real files after the run.** `~/.pikaraoke/pikaraoke.db` still `user_version` 2, 168 rows, same modified
  time (2026-11-30 13:07); only its `-shm` index file's timestamp moved, from the read-only open for the backup.
  `~/.pikaraoke/config.ini` untouched. The log of the second launch (the first was overwritten by it) has no `ERROR`, no traceback and no `Popularity` line (no song was missing a count).
- **Pool sizes** through `well_known` on this database, whole library: 108 eligible at 100M, 74 at 300M, 28 at
  1B (ruling 4's figures); 17 counted songs are foreign-language.
- **Guests.** Two browser contexts joined through `POST /singer` as `Alice` and `Bob`. Alice's context pressed
  "Add random songs" on the Queue page (the page's own button, the amount box set to 3). Script:
  `.../rwk2/check_random.py`; screenshots in the same folder: `queue_after_press1.png`,
  `queue_after_press2.png`, `info_after_reload.png`, `info_dropdown.png`.

Press 1: floor 100M (the default), queue empty before. Positions are the queue order the page showed.

| Pos | User | Views | Title |
| ---: | --- | ---: | --- |
| 1 | Bob | 659,919,341 | Idina Menzel, Evan Rachel Wood - Show Yourself (From 'Frozen 2' Sing-Along) |
| 2 | Alice | 330,596,721 | Ne-Yo - Because Of You |
| 3 | Bob | 334,260,977 | The Little Mermaid (1989) - Part of Your World |

Three songs, two guests: Bob got two and Alice one, and the fair queue put Bob's first song, then Alice's first,
then Bob's second. Every pick is at 100M views or more.

Info page: dropdown showed `100000000` on first load. Set to `1000000000` with the page's own save (waited
2.5 s); `config.ini` then held `random_min_views = 1000000000`. After a full reload the dropdown showed
`1000000000` again.

Press 2: floor 1B, three songs already queued. Rows marked `*` are press 1's.

| Pos | User | Views | Title |
| ---: | --- | ---: | --- |
| 1 * | Bob | 659,919,341 | Idina Menzel, Evan Rachel Wood - Show Yourself (From 'Frozen 2' Sing-Along) |
| 2 * | Alice | 330,596,721 | Ne-Yo - Because Of You |
| 3 * | Bob | 334,260,977 | The Little Mermaid (1989) - Part of Your World |
| 4 | Alice | 2,965,231,910 | Adele - Rolling in the Deep |
| 5 | Bob | 4,069,352,111 | Ed Sheeran - Thinking Out Loud |
| 6 | Alice | 1,844,999,688 | Backstreet Boys - I Want It That Way |

Three new songs, every one at 1B views or more (smallest 1,844,999,688). The page reported no console errors
or uncaught exceptions during the whole run. App stopped afterwards (port 5741 free).

Not exercised here, covered only by the unit tests: a guest at the song limit (the scratch limit was 0), and
the "Ran out of songs!" flash.

### Phase 3 manual check (2026-12-01)

How it ran: the worktree's app at `2fa20105` through a copy of the `ui-check` `run_app.py` (same fake processing
jobs) on port 5743, `HOME` =
`/tmp/claude-1000/-home-ken-pikaraoke/cdb3c813-a1a3-4576-b321-eb147127dd3a/scratchpad/rwk3/home5743`, `-d` on the
real library (read-only use; playing a song only reads from it). The copy, `rwk3/run_tv.py`, differs from
`run_app.py` in one way: mpv gets a minimized 1920x1080 x11 window on the RDP desktop (`DISPLAY=:10.0`, no
sound) and a thread that saves a window screenshot when a path is written to `rwk3/shot.req`, so the TV screen
could be captured. No other pikaraoke instance was running; the listener's `/proc/<pid>/environ` showed the
worktree `PYTHONPATH` and the scratch `HOME`.

- **Database.** A `sqlite3 .backup` of the Phase 2 scratch DB (`rwk2/home5741`): `user_version` 3, 249 songs, 207
  with a view count, the same counts as the Phase 2 check. Floor left at its default (100M).
- **Config.** A new `config.ini` in the scratch `HOME`: `enable_fair_queue = True`, `song_countdown = 8`, no admin
  password (every browser is admin), `limit_user_songs_by` at its default of 0.
- **Real files after the run.** `~/.pikaraoke/pikaraoke.db` still `user_version` 2, 168 rows, modified
  2026-11-30 13:07 (the same as before this session); `~/.pikaraoke/config.ini` untouched. After the stop, port
  5743 was free and no app or terminal-reader process was left. The app log has one `ERROR` line,
  `Failed to upgrade yt-dlp.` at startup, and no traceback; the page reported no console errors or uncaught
  exceptions.
- **Guests.** Two browser contexts joined through `POST /singer` as `Alice` and `Bob`. Alice's context added
  `Rent (2005) - Seasons of Love` (a song with no YouTube ID, so a random press can never pick it) through
  `POST /enqueue`, then paused her songs through `POST /queue/user/pause`. The press and the Start click are the
  Queue page's own buttons (the amount box at 3). Script: `rwk3/check_reveal.py`; screenshots in the same folder:
  `tv_idle.png` (before anything), `tv_paused.png`, `queue_after_press.png`, `tv_countdown.png`,
  `queue_after_start.png`, `queue_playing.png`.

Before the press: Alice's song, paused, no `held_random`; nothing playing.

After the press (`now_playing` empty; Alice's own song and the three picks all `paused`):

| Pos | User | paused | held_random | Title |
| ---: | --- | --- | --- | --- |
| 1 | Alice | True | False | Rent (2005) - Seasons of Love |
| 2 | Bob | True | True | Ed Sheeran - Perfect |
| 3 | Alice | True | True | Jessie J - Flashlight (from Pitch Perfect 2) |
| 4 | Bob | True | True | YOLO (feat. Adam Levine & Kendrick Lamar) |

The queue page (`queue_after_press.png`) shows all four rows marked "paused", with the "Add random songs" row, a
blue "Start the random songs" button on its own row, and "Clear the whole queue" below it. The TV
(`tv_paused.png`, taken right after the press) shows "Every song in the queue is paused." on the left and the
IN THE QUEUE panel on the right, four rows numbered 1-4 with singer, song and artist, each marked "paused".

Start (the page's button, no reload; poll every 0.1 s). The queue page showed the change at +0.1 s:

| Pos | User | paused | held_random | Title |
| ---: | --- | --- | --- | --- |
| 1 | Alice | True | False | Rent (2005) - Seasons of Love |
| 2 | Bob | False | False | Ed Sheeran - Perfect |
| 3 | Alice | False | False | Jessie J - Flashlight (from Pitch Perfect 2) |
| 4 | Bob | False | False | YOLO (feat. Adam Levine & Kendrick Lamar) |

`queue_after_start.png` (the same page, never reloaded) shows row 1 still "paused" and rows 2-4 with plain
numbers. The TV at +1.2 s (`tv_countdown.png`): UP NEXT, Bob, "Perfect", Ed Sheeran, a progress bar and "Starts
in 0:08"; the right panel is headed AFTER THAT and lists Alice's paused song (1, "paused"), then 3 and 4. At +9.0 s
`/now_playing` held `Ed Sheeran - Perfect` for Bob (the countdown was 8 s); the log has `Started 3 random songs`
at 10:38:56 and `Popped song from queue: Ed Sheeran - Perfect` at 10:39:04. The queue then held Alice's paused
song, then Alice's Flashlight and Bob's YOLO, both `paused` False.

Also seen: in `queue_after_start.png` the "Start the random songs" label reads teal on the lighter blue (the
button was just clicked, so it is likely the link hover or focus colour); in `queue_after_press.png` it reads dark
on blue.

Not exercised here, covered only by the unit tests: a press for more than 5 picks (the TV panel's "+ N more"; the
test checks 7 picks give 5 rows), a press on a queue that already has playable songs (accepted edge 10), the 403
for a non-admin, and a hand toggle on a pick from the phone page.
