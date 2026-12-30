# App redesign: findings

Model: Claude Opus 5.6 (findings, 2026-12-30). No builder yet.
Branch `app_redesign`, off `dev` at `c8eb8a32`.

**Status:** findings only. Nothing here is ruled, specified or built, and it is not a plan: the
questions at the end come first.

**The question** (Ken): karaoke processing aside, which parts of the program are a pile of fixes and
workarounds that could use a redesign?

**The answer:** two. How a song's progress is tracked, and how the phone pages load. Reading artist
and song from a title is a smaller third. Karaoke processing has its own file,
`plans/pipeline-rebuild.md` on branch `pipeline_rebuild`.

**How this was made:** read from the code on `dev`, the commit history, the open issues and the names
and messages of the archive tags. The tagged plans were searched for a few terms, not read through.
The rename bug below was run in a throwaway library; everything else is reading and judgement.

## Where the fixes are

Commits since the fork (2026-03-22), counted by subject. A fix can touch more than one row, and many
page fixes are about looks only.

| Area | Fixes | All commits |
|---|---|---|
| Phone pages (templates, `spa-navigation.js`, shared CSS and JS) | 91 | 233 |
| `library_tools.py` | 37 | 105 |
| Song progress (`pipeline_tracker`, `queue_hold`, `processing_manager`, `download_manager`) | 36 | 80 |
| Title reading (five modules, below) | 29 | 50 |

## 1. A song's progress from download to playable

**The problem:** no single place knows where a song stands. Six places each hold part of it:

| Place | What it holds |
|---|---|
| `DownloadManager` | downloads waiting and running |
| `ProcessingManager` | the two processing lanes, the running job, songs held for a file change |
| `PipelineTracker` | the Processing page's rows, in memory |
| the queue item's `waiting` (`QueueHold`) | whether a queued song can play yet |
| `LibraryTools`' `state.json` | songs waiting for a lyrics pick, and the open bulk run |
| `songs.pipeline_state` in the database | pending, failed, skipped or done |

They stay in step through events, and much of the code repairs moments when they disagree:

- A status read can call a row complete before its job is queued. `_find_called_complete` finds such
  rows so the next event can put them back.
- `QueueHold._catch_up` and `settle` handle events that came before the queue row existed.
- `karaoke.py` must register the `song_downloaded` handlers in one order: the tracker, then the queue
  hold, then `LibraryTools`.
- Retry, Remove, Cancel and Dismiss each work out what they may do from several of the six.

**The file path is the identity.** It keys the tracker's rows, the lanes, the queue, `state.json` and
the database lookups, so a rename has to reach every copy:

- Renaming is refused while a song is queued.
- `_library_spelling` exists because one path can be spelled two ways.
- A rename during a library sync can lose the song's row, and a rename outside the app drops it from
  the needs-a-pick list (both in `open-issues/library.md`).
- The tracker is never told of a rename. Remove on the old row then reports success and deletes
  nothing, and Retry queues a file that is gone (`open-issues/library.md`, found for this record).

**The design:**

1. One record per song, keyed by the database's `songs.id`. The path becomes a value on it.
2. One state for the whole trip (downloading, needs a pick, waiting, running, ready, failed,
   cancelling) and one table of allowed moves.
3. One owner makes every move, under one lock, and tells the others afterwards.
4. The Processing page, the phone queue, Browse and the Attention list read that record and keep no
   state of their own.
5. A download starts its record before it has a file, so nothing has to match a link to a path later.

**Keep:** files on disk stay named after the song, beside it. That part works.

**Risks:**

- It is concurrency, and the current code holds many hard-won cases. The tests of the four modules
  are the list of them; carry each case over before deleting its code.
- All worktrees share one database, so a schema change has to be one that older branches can live with.
- "Downloaded once" and "processed now" are not the same: a regen runs on a song that is already
  playable. The state needs both, or a regen would make a ready song unplayable.
- Queue ownership stays on the name cookie (standing ruling). This changes how a song is identified,
  not a guest.

**Size:** Large.

## 2. How the phone pages load

**The problem:** a tap fetches the next page, swaps its `.box` in and runs its scripts again. The old
page's listeners and timers stay alive, because the browser never left. So:

- Every page removes its own old handlers before adding them, and checks whether it is still on screen.
- `shouldExcludeLink` is a hand-kept list of links that must not be swapped.
- Script and style order is handled by hand. The open entry about a page showing before its styles
  (`open-issues/phone-ui.md`) comes from this.
- About 5,800 lines of script sit inside the templates, where they can only be tested in a browser.

**The design, cheapest first:**

1. **Try ordinary page loads.** On a home network they may be fast enough. The swap code, the link list
   and the cleanup could then be deleted.
2. **If they are not,** keep the swap and give each page one start and one stop function, called by the
   navigation code.
3. **Either way,** move page scripts into their own files. The translated strings need a way in, since
   a static file cannot use the template's `_()`.

**Risks:** each load reconnects the socket and could flash. The guest form, its half-typed text and the
search page's restored results lean on today's behaviour. The browser tests cover five areas, not every
page.

**Size:** Small for the trial, Large if it goes ahead.

## 3. Reading artist and song from a title

**The problem:** `metadata_parser`, `genius_query`, `song_match`, `official_rank` and `song_naming` all
read titles. They share some pieces, but keep overlapping junk-word lists and their own rules for
separators, brackets and featured artists. Several fixes only made one agree with another.

**The design:** one reader that returns the parts (artist, song, film, year, featured, tags). The five
keep only their own judgement about those parts. The database already has `artist` and `title` columns
that nothing fills; filling them is a separate question, because Ken's file names are the curated copy.

**It would not fix** the parked search-ranking entries. Those need signals the results page lacks.

**Safety:** the fixtures in `tests/unit/data` pin the behaviour per title.

**Size:** Medium, not urgent.

## Leave alone

- **`library_tools.py`** (2,117 lines, the most-changed file) needs splitting, not redesigning: bulk runs,
  the needs-a-pick list, repair, playlists and Edit words share one class. The needs-a-pick part goes away with 1.
- **Playback and the TV screens.** `tv_screens` gave them one timeline and one lock in November.
- **Settings.** `config.ini` is re-read on every lookup, but Ken ruled a cache is not needed (`open-issues/tv.md`).
- **Search ranking and the YouTube retries.** They are messy because YouTube is.

## Suggested order

1. The page-load trial: cheap, and it could delete the most code.
2. Song progress, before any pipeline rebuild, since the rebuild would plug into it.
3. The title reader, when something else next needs a change there.

Each stands alone.

## Questions for Ken before any plan

1. What is this for: fewer bugs, less code to look after, or features the current shape blocks (such as
   renaming a queued song)? The order above assumes fewer bugs.
2. Is a brief flash between pages acceptable on a phone, if it removes most of the navigation code?
3. Should a restart keep the processing queue? It is out of scope today (`open-issues.md`), but one
   saved record per song would make it much easier.
4. Does this go before the 2027 pipeline rebuild, or wait with it?

## Check again before using this

The counts and the code named here are as of 2026-12-30.
