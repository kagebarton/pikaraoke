# Random songs: well-known songs only, dealt to the guests

Model: Claude Opus 5.5 (spec 2026-11-29). Executor: Claude Sonnet 5.5, Phases 1-2.

Branch `random_well_known`, off `dev` at `1507d29f`. Worktree
`.claude/worktrees/random_well_known`. Run the app from inside the worktree
(`python -m pikaraoke.app`, `models/` symlinked, and only one instance at a time: check that
Ken's own instance isn't running first).

## Purpose (Ken, 2026-11-29)

A party game: the admin's "Add random songs" button pushes guests out of their comfort zone
by giving them a song **almost everyone has heard**. Today it picks uniformly from the whole
library and queues every pick as "Randomizer".

## Rulings (Ken, 2026-11-29)

1. **Popularity = YouTube views per day since upload**, so newer hits aren't buried under old
   classics. View count and upload date both come from one metadata-only yt-dlp call.
2. Age runs **from the upload date to the date the count was fetched**, not to today. The count
   is a snapshot that is never refreshed, so measuring to today would make every score sink
   over time, and the songs fetched earliest would sink fastest. (Opus, agreed by Ken.)
3. **Videos younger than a year count as a year old.** A new video gets most of its views in
   its first weeks. Without this floor, a two-week-old upload with 5M views would score like a
   billion-view classic. (Opus, agreed by Ken.)
4. **Eligible = in the top third of the library by score AND at or above a minimum score.**
   The minimum is set by Ken from the real ranked list at the end of Phase 1 (see the STOP
   there), not guessed up front.
5. **Songs with no score are never picked.** That covers songs with no YouTube ID (42 of 249
   today: imports and movie splits), lookups that failed, and songs not yet filled.
6. **Users: the guests who joined this run, dealt evenly.** Shuffle the guests, then deal round
   robin, so within one press nobody gets a second song before everyone has one. With no
   guests joined, songs go to "Randomizer" as today.
7. **The per-guest song limit applies.** Guests at `limit_user_songs_by` are skipped in the
   deal. If every guest is at the limit, the rest of the songs go to "Randomizer", so the
   button still adds the number asked for.
8. **The fill runs automatically in the background**: at startup for every song with a YouTube
   ID and no data, after each library sync, and after each download. There is no button. A
   failed lookup stays empty and is retried at the next startup.
9. **No per-song TV notice** for random songs: they are queued with `log_action=False`. The
   admin's existing "Added N random tracks" / "Ran out of songs!" flash stays as it is.
10. The button, its amount input and the route stay the same.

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

Three nullable columns on `songs`, added to `_SCHEMA` and by a new idempotent
`_migrate_v3_popularity_columns` (same pattern as v2); `_create_schema` runs it when
`user_version < 3` and sets 3:

- `view_count INTEGER`
- `upload_date TEXT` (ISO `YYYY-MM-DD`)
- `views_fetched_at TEXT` (ISO date)

Methods:

- `set_popularity(file_path, view_count, upload_date, fetched_at)`; `upload_date` and
  `fetched_at` are `datetime.date`, stored ISO.
- `get_paths_missing_popularity() -> list[str]`: rows with a `youtube_id` and no
  `views_fetched_at`.
- `get_popularity() -> dict[str, Popularity]`: every row that has data, where `Popularity` is
  a frozen dataclass `(view_count: int, upload_date: date, fetched_at: date)` defined in
  `lib/popularity.py`.

### Fetch (`lib/youtube_dl.py`)

`fetch_popularity(video_id: str) -> tuple[int, date] | None`: one yt-dlp call printing
`%(view_count)s %(upload_date)s` for `https://www.youtube.com/watch?v=<id>`, with
`--skip-download`, `--ignore-no-formats-error`, `--no-warnings`, and `_impersonate_args()`.
Add `_js_runtime_args()` only if the Phase 1 probe shows it's needed. 30 s timeout. Returns
`None` and logs a warning on a non-zero exit, a timeout, `OSError`, or output that doesn't
parse (`NA` for either field). No proxy, the same as search and `lookup_video`.

### Score and pick (`lib/popularity.py`, new)

- `MIN_AGE_DAYS = 365`, `WELL_KNOWN_SHARE = 1 / 3`, `MIN_DAILY_VIEWS = <Ken, end of Phase 1>`.
- `daily_views(p: Popularity) -> float`:
  `p.view_count / max((p.fetched_at - p.upload_date).days, MIN_AGE_DAYS)`.
- `well_known(paths: Iterable[str], popularity: dict[str, Popularity]) -> list[str]`: score
  the given library paths that have data, rank them by score, keep the top
  `ceil(n * WELL_KNOWN_SHARE)`, then drop any below `MIN_DAILY_VIEWS`. Paths not in `paths`
  (deleted files whose rows linger) are ignored.

### Fill (`lib/popularity.py`, `PopularityFiller`)

`PopularityFiller(db, events, fetch=fetch_popularity, spacing_s=4.0, today=date.today,
sleep=time.sleep)`; the injectable `fetch`, `today` and `sleep` are for tests.

- On construction it subscribes to `song_downloaded` (enqueue that path) and `sync_finished`
  (enqueue `get_paths_missing_popularity()`).
- `start()` starts one daemon worker thread and enqueues `get_paths_missing_popularity()`.
- The worker reads a `queue.Queue` of paths. A `pending` set under a lock drops a path that is
  already queued or in flight. For each path: `extract_youtube_id`; skip if none; `fetch`; on
  a result, `db.set_popularity(path, views, upload_date, today())`; then `sleep(spacing_s)`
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
  `get_well_known_songs=lambda: well_known(self.song_manager.songs, self.db.get_popularity())`,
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

### Accepted edges

1. A deleted or private video is looked up again at every startup. There are a handful, at
   ~5 s each, on the background thread.
2. Counts are never refreshed. A song is scored on its count when first filled; the
   one-year floor keeps a fresh download from scoring on its launch burst.
3. For about the first half hour after the first deploy, the button finds few or no eligible
   songs and says "Ran out of songs!" until the fill finishes.
4. A famous song whose library copy is a karaoke-channel or lyric-video upload can score below
   the floor and is never picked. This is a missed song, never an obscure one picked, which
   suits the purpose.
5. A guest who has gone home stays in the registry until the app restarts and can still be
   dealt songs. The registry is the only guest list there is; the admin removes the song.
6. A path renamed while waiting in the fill queue updates no row; the song is filled at the
   next startup.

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
1. `feat(library): store each song's YouTube view count and upload date`: columns, migration,
   the three DB methods, `Popularity`, `fetch_popularity`. Tests: a v2 database migrates and
   keeps its rows; a fresh database has the columns; set/get round trip; the missing query
   skips rows with no `youtube_id` and rows already filled; `update_path` carries the data;
   `fetch_popularity` parses a good line and returns `None` for `NA`, a non-zero exit, a
   timeout and `OSError`.
2. `feat(library): fill popularity in the background`: `PopularityFiller` and its wiring. Tests
   (fake `fetch`, `sleep`, `today`): `start` queues every missing path; `song_downloaded` and
   `sync_finished` queue paths; a path already pending is not queued twice; a `None` fetch
   leaves the row empty; a song with no ID is skipped without a fetch; `sleep` runs after each
   lookup.
3. **Run the fill on this box**: start the app from the worktree and leave it until the log
   shows the queue empty (~30 min). Record in the Results log: rows filled, rows failed (with
   the IDs), and one raw table of **every** filled song, ranked by score: rank, score, views,
   upload date, and the title from the filename.

**STOP at the end of Phase 1.** Ken reads the ranked table and sets `MIN_DAILY_VIEWS`: the
score below which songs are no longer ones "almost everyone has heard". He also says whether
the top-third cut is still wanted once the floor is in. Write his ruling into Rulings before
Phase 2.

### Phase 2: pick well-known songs and deal them (1 commit)

`feat(queue): random songs are well-known ones dealt to the guests`: `daily_views`,
`well_known`, `SingerRegistry.names`, the `QueueManager` change, the `karaoke.py` wiring,
`MockKaraoke` updated to the new callbacks. Replace the tests at
`test_karaoke_queue.py:146` and `test_karaoke_delegation.py:40`. Tests:

- `daily_views`: an old video uses its true age; a video under a year uses 365; a same-day
  fetch doesn't divide by zero.
- `well_known`: top third uses `ceil`; songs below the floor are dropped even inside the top
  third; songs without data and paths outside the library are ignored.
- `names()`: lists joined guests, with the new spelling after a rename.
- `queue_add_random`: picks only well-known songs; skips queued ones; three guests and amount
  3 give one each; amount 4 gives nobody a second song before all have one; a guest at the
  limit is skipped; all at the limit gives "Randomizer"; no guests gives "Randomizer"; no
  `notification` event is emitted; fewer eligible songs than asked returns `False`.

Then, on this box with the app running from the worktree: join two guests from two browser
sessions, press the button for 3, and record in the Results log who got which song and where
the fair queue put them.

## Results log

| Step | Commit | What | Notes |
| --- | --- | --- | --- |
