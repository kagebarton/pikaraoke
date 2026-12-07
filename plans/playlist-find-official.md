Model: Claude Sonnet 5.5

# Add playlist: Find official and the v2 restyle

Branch `playlist_find_official`, cut from `dev` at `835b8f73`. Rulings by Ken on 2026-12-05
(`plans/playlist-find-official-decisions.md`, the full record) and 2026-12-07 (below). Plan written
by Opus 5.5 on 2026-12-07.

## Why

A playlist someone else made is full of lyric-channel and karaoke-channel uploads. The admin wants
the act's own upload in the library instead, and today the Add playlist page gives no way to tell
or to swap: most rows show the title alone. Two changes, one feature:

- Every new video shows its channel, length and a YouTube link, and gets a Find official button
  that runs the search page's official ranking for that song and offers up to three official
  uploads to download instead.
- The whole page moves to the v2 look of the Phone UI reference (the page predates it).

## Ken's rulings, not to reopen

From the decisions doc (2026-12-05), in short; the doc has every detail:

- One Find button per new video; nothing is searched until it is tapped. It is an icon.
- Channel · length · YouTube ↗ on every new video.
- At most 3 official uploads, in the ranking's order, each badged Official video or Official
  audio. Use downloads that upload instead; Undo reopens the list and puts the row's tick back
  as it was before Use (Ken, 2026-12-07, from the review). "This video" marks the
  playlist's own upload. An upload In library or In this playlist offers Skip, which leaves the
  playlist's video out. Keep mine closes the list. Nothing found: one line under the row.
- A swap doesn't regroup the possible duplicates. No caption information on the options.
- Possible duplicates start unticked; their (i) note changes to match.
- Whole-page restyle: 6 px state strip on every row (amber: possible duplicates and not processed;
  grey: new and already waiting; green: in library); counts in the section labels and one grey
  summary line instead of the coloured pills; YouTube ↗ links kept; checkbox on the left, 22 px,
  blue; Check and Download filled grey; Find a 40 px grey square, blue while its list is open,
  info-blue spinner while searching; Use filled grey, Skip grey outline, Keep mine and Undo teal
  text buttons with 44 px tap areas; 17 px bold wrapping titles, 13 px sub-lines, alternate row
  shading, no dividers; duplicate groups in inset boxes, a library copy with the green folder and
  "In library"; Cancel and Show more grey outlines; back link to Library tools.

Ruled 2026-12-07 (Ken, answering this plan's questions):

- **The query rule** below.
- **Use ticks the row.** Use means "download this one instead", so it also ticks a row that was
  unticked (a possible duplicate starts unticked). Unticking afterwards leaves it out and keeps
  the swap.
- **After "No official upload found." the Find button stays**, and a tap searches again (fresh,
  not the cached answer). About 1 YouTube search in 80 still comes back in a layout the ranking
  can't read, and it shows the same way. After a failed search the button stays too.
- **Grey strip on both new and already-waiting rows**, as drawn.

## The query rule (Ken, 2026-12-07)

The query is the act (or, with no act, the film) and the song that `genius_query.parse` reads
from the playlist video's title, with every bracket dropped and spaces squeezed. The channel is not
used (a lyric channel's name would reach the search: "Lyrics Vault" puts "lyrics" in the query).
When nothing is left, the title is searched as it is.

Why brackets go whole: the ranking excuses a mark ("lyrics", "cover", "live", "sped up") in a
result only when the query holds it, and a query word the official title lacks lowers its
song-word share until it no longer counts as the song. The parser already drops junk brackets
("(Lyrics)", "(Karaoke Version)", "(Official Video)") but keeps others ("(Sped Up)", "(Cover)",
"(Remix)"). A mark in the song's own name sits outside brackets and stays.

| Playlist title | Query |
| --- | --- |
| The Killers - Mr. Brightside (Lyrics) | The Killers Mr. Brightside |
| Neil Diamond - Sweet Caroline (Karaoke Version) | Neil Diamond Sweet Caroline |
| Bohemian Rhapsody - Queen (Lyrics) | Bohemian Rhapsody Queen |
| Let It Go (From "Frozen") - Lyrics | Frozen Let It Go |
| Billie Eilish - bad guy (Sped Up) | Billie Eilish bad guy |
| Hallelujah - Pentatonix (Cover) | Hallelujah Pentatonix |
| Adele - Someone Like You (Live at the Royal Albert Hall) | Adele Someone Like You |
| Paul McCartney & Wings - Live and Let Die | Paul McCartney & Wings Live and Let Die |
| Bruce Springsteen - Cover Me | Bruce Springsteen Cover Me |
| Whitney Houston - I Wanna Dance with Somebody (Who Loves Me) (Official Video) | Whitney Houston I Wanna Dance with Somebody |
| Mr. Brightside - The Killers \| Karaoke Version \| KaraFun | Mr. Brightside The Killers |
| Shallow (Lyrics) | Shallow |
| Video Killed the Radio Star - The Buggles | Killed the Radio Star The Buggles |
| 周杰倫 Jay Chou【晴天 Sunny Day】 | 周杰倫 Jay Chou 晴天 |
| Official Video | Official Video |

Measured 2026-12-07 (Opus, offline, scratch script): on 12 captured search pages in
`tests/unit/data/youtube_search/`, the ranking run with the built query badges the same first
three uploads as with the capture's own query, every time. Keeping the parser's bracket words
instead ("Billie Eilish bad guy Sped Up") finds nothing on the `bad_guy` page. "Video" is a junk
word to the parser, so the Buggles title loses it; the ranking still finds that song. A title in
CJK (or any letters outside ASCII) can't be read by the ranking at all: see "Checked against the
code".

## Mockups

`plans/playlist-find-official-board/`: `ProposedFindOfficial.dc.html` (the proposal, interactive:
its script's `answers` show every list state), `Main.dc.html` (the page as built today),
`canvas.json` (the boards and both notes). The live canvas is
https://claude.ai/artifact/3rm9e6Tmxq4sv31X1yb5YM (slug `1724ee08-27de-41f7-9d81-2e1422512ffa`).

The board uses literal hex values; the page uses the theme variables and the classes
`phone-rows.css` already has. Where the board and this plan differ, this plan wins. Known
differences: a left-out row fades with `phone-rows.css`'s `.is-faded` (text to 40 %, strip and
Find at full strength; the board fades strip and text to 55 %); rows bleed into the card's
padding as on Processing and Queue; Use also ticks the row; the Find button stays after nothing
found.

## Checked against the code (2026-12-07, Opus)

- `library_links.read_playlist` gives every video's `channel` and `duration` (int seconds; either
  may be missing) and `LibraryTools.check_playlist` passes both on. `templates/playlist.html`
  draws them only in groups: `newRow(video, withDetails)`, `videoDetails(video)`.
- The search page ranks in `routes/search.py` `search()`: `get_search_results(q, PAGE_SIZE)`,
  `_videos` (drops channel rows), `read_first_page` over the first page, `official_first`.
  `official_first` returns every row with its kind or `None`; keeping the rows with a kind gives
  the originals' videos, other casts' videos, then audio in YouTube's order. `PAGE_SIZE` (30) is
  used only in `routes/search.py`.
- `get_search_results` raises `subprocess.CalledProcessError`; `_parse_search_line` can raise
  `ValueError` on a bad line. No timeout, as on the search page. `check_playlist` catches
  `(subprocess.SubprocessError, OSError, ValueError)`; Find does the same.
- **A query with letters outside ASCII gets nothing.** `read_first_page` returns `Acts()` and
  `_lift` returns `None` when `_has_letters_without_ascii(query)`, so Find on a CJK, Cyrillic or
  Greek title always answers "No official upload found."
- `add_playlist` takes any list of `{"id", "title"}`, skips an id already in the library or
  waiting to download, and marks it a playlist download. A swap therefore needs no server change
  to the add: the page sends the upload's id and title.
- The server keeps no checked playlist. "This video" and "In this playlist" are the page's to
  mark; `in_library` is the server's, from `library_files(self._folder)` as the check uses.
- The Add playlist box is on Library tools' Regenerate pill (`processing.html`,
  `data-pill="regen"`); `#tools-regen` opens it (`showTab`, `PILLS`). Today's back link,
  `#tools`, lands on the Songs pill. "Library tools" is an existing msgid
  (`batch-song-renamer.html`'s back link).
- The state strip is `.pr-strip` in `processing.html`'s inline style (grey `--dark-border`,
  amber `--dark-warning`, green `--dark-success`, red, blue), used by `.pr-row.is-open .pr-strip`
  and two strings in its script (`'pr-strip is-'`). No test names it.
- `phone-rows.css` gives `.sr-row` (60 px min height, 8 px bleed, every other row shaded),
  `.sr-main`, `.sr-title` (17 px bold, wraps), `.sr-sub` (13 px `--dark-text-sub`), `.sr-btn`
  (the 40 px grey square) and `.sr-row.is-faded`. Processing's expandable row is the pattern for a
  row with something under it: `.pr-tool` (`display: block; padding: 0`) holding a flex
  `.pr-tool-line`.
- `.button[disabled]` (`bulma-dark.css`) is the reference's disabled look; a plain `.button` is
  the filled grey. `--dark-primary` is the chosen blue (#375a7f), `--dark-info` the spinner's
  (#3298dc).
- The Official badge's seal and check paths are in `templates/search_result.html`. Existing
  msgids: "Official video", "Official audio", "In library", "Skip", "Undo", "Library tools".
- `test_every_video_starts_ticked_and_grouped_ones_count_toward_the_button`
  (`test_library_routes.py`) pins the old "start ticked" rule.
- `TestPlaylistCheckRoute` runs the real `LibraryTools` and monkeypatches
  `pikaraoke.lib.library_tools.read_playlist`; the Find tests patch
  `pikaraoke.lib.library_tools.get_search_results` the same way.
- The page is reached by full page loads only (Processing's Check sets `window.location`; the
  back links are `no-spa`), so the SPA's late-stylesheet issue doesn't reach it.

## Where the decisions and the code disagree

Listed before the commits (CLAUDE.md, Design Proposals). Each is settled.

1. Possible duplicates start unticked, but a test pins the old rule ("a group is a warning, not
   a default to skip"). The ruling wins; commit 3 rewrites the test.
2. On the board, Use on an unticked duplicate leaves it unticked, so nothing would download for
   it. Ken 2026-12-07: Use ticks the row.
3. The board hides Find after nothing found, but YouTube's unreadable pages also read as nothing
   found. Ken 2026-12-07: the button stays and searches again.
4. A title outside ASCII can never be judged, and its line still says "No official upload
   found." Built as ruled; an open-issues entry after landing (Checkpoints).
5. "Back link to Library tools": today's `#tools` opens the Songs pill, not the Regenerate pill
   that holds the playlist box. The link goes to `#tools-regen`.
6. "A 6 px strip, as on Processing": that strip lives in Processing's inline style. Commit 1
   moves it to `phone-rows.css`, so both pages draw the same one.
7. The board fades a left-out row to 55 %, strip included; the reference's one fade is
   `.is-faded` (text to 40 %). The plan uses `.is-faded`.

## Open-issues entries this build touches

Read 2026-12-07. None is fixed by the build and none becomes a few-line fix.

- **Search results: "The m:ss clock is on its third copy."** `playlist.html`'s `clock` stays for
  the rows; an upload carries the server's "M:SS" string, so Find adds no fourth copy.
- **Search results: "A search can still end on a page with no verified flags or descriptions"**
  and **"YouTube sometimes drops the channel fields."** Such a page reads as "No official upload
  found."; the Find button stays so a tap searches again (2026-12-07).
- **Search results: the ranking's known misses** ("The ranking misses a few searches", "lifts two
  kinds of wrong video", "A label channel's other cast", "A different song of the same name", "A
  'from' or 'with' bracket", "Real official videos the ranking gives up", "A 'Song - Artist' title
  is read the wrong way round"). Find lists what the search page would badge, so each shows up the
  same way; the admin reads channel and title before tapping Use.
- **Search results: "An act plus a browsing word is not an artist search."** Not reached: the
  query rule drops "karaoke" and "lyrics" before the search.
- **Search results: "Nothing tests what the search dialog's script does."** The Find script joins
  the gap (string asserts and screenshots only). Amend the entry after landing.
- **Search results: "A video asked for again while it waits or downloads."** Use can pick an
  upload already waiting to download; `add_playlist` skips a waiting URL, so it is not fetched
  twice, and that row's own video is not downloaded either. Rare; not marked on the list.
- **Search results: "Similar-song flag: titles it still cannot match."** Groups are unchanged (a
  swap doesn't regroup).
- **Library tools: "A link pasted into the direct box in another form."** A swapped upload goes
  through the same `watch_url(id)` comparison.
- **Rare races: "Two playlist adds from two tabs"** and **"A failed or cancelled playlist download
  leaves its id remembered."** A swapped upload is a playlist download like any other.

## Commits

One commit per item; tests ride with their code. Write a log row after each commit (hash, what
changed, test counts, pre-commit).

**Rules for every commit:**

- Every new user-facing string is marked for translation with a `{# MSG: ... #}` comment on the
  line before it (or `# MSG:` in Python). Catalogs are regenerated once, in commit 5.
- Delete what a commit replaces (markup, scripts, styles, strings, tests and imports that lose
  their only user). Never comment code out.
- Text from YouTube goes into the page as text only (`libraryPages.el`, `.text()`, `.attr()`),
  never `.html()` or `innerHTML`; a test already guards the playlist script for this.
- Tests: page tests parse the rendered template, as `TestPlaylistPage` does; script behaviour is
  checked by asserting the script holds the handler, endpoint and strings. Rewrite an existing
  assertion to the new code when its intent still holds; delete it when its rule is gone.
- Run tests with `/home/ken/miniconda3/envs/pik/bin/python -m pytest`; pre-commit on changed files
  only (`pre-commit run --config code_quality/.pre-commit-config.yaml --files ...`).

### Commit 1: `refactor(phone-rows): the state strip moves to phone-rows.css`

- `static/phone-rows.css`: add `.sr-strip` (flex none, 6 px wide, stretched, 3 px corners) and its
  five colours `.is-red`, `.is-amber`, `.is-grey`, `.is-green`, `.is-blue` with Processing's
  values, under a comment: a row's state in colour; the row or its section label says it in words.
- `templates/processing.html`: delete the `.pr-strip` rules; `.pr-row.is-open .pr-strip` becomes
  `.pr-row.is-open .sr-strip`; the script's two `'pr-strip is-'` strings become `'sr-strip is-'`.
  `git grep pr-strip` is empty afterwards.
- No new tests; the processing suite must still pass.

### Commit 2: `feat(library): find a playlist video's official uploads`

Server only.

- `lib/official_rank.py`:
  - `FIRST_PAGE = 30`: the rows a search fetches as its first page, which the vote is measured on.
    `routes/search.py` deletes `PAGE_SIZE` and every use of it reads `FIRST_PAGE` (the fetch
    sizes, the Show more test and the first-page slices).
  - `song_query(title: str) -> str`, the query rule above:
    `parsed = parse(title)` (from `genius_query`), then
    `" ".join(_BRACKETED.sub(" ", f"{parsed.artist or parsed.film} {parsed.title}").split())`, or
    `title.strip()` when that is empty. The docstring says why brackets go whole and why the
    channel is left out.
- `lib/library_tools.py`:
  - Constants: `OFFICIAL_LISTED = 3`; `FIND_NOT_A_TITLE = "Not a playlist video."`;
    `FIND_UNSEARCHABLE = "Couldn't search YouTube."` (worded like `PLAYLIST_UNREADABLE`).
  - `find_official(self, title: object) -> list[dict]`: `title = pick_text(title)`; empty raises
    `RegenError(FIND_NOT_A_TITLE)` without searching. `query = song_query(title)`;
    `get_search_results(query, FIRST_PAGE)`, catching
    `(subprocess.SubprocessError, OSError, ValueError)`: log a warning naming the query, raise
    `RegenError(FIND_UNSEARCHABLE)`. Keep the video rows (`result.is_video`), `read_first_page`
    over them, `official_first`, keep the rows with a kind, the first `OFFICIAL_LISTED`. Return
    each as `{"id", "title", "channel", "duration", "kind", "in_library"}` (`duration` is the
    search's "M:SS" or ""; `in_library`: the id is in `library_files(self._folder)`). Docstring:
    one YouTube search, the search page's ranking, why the first page only.
- `routes/library.py`: `POST /library/playlist/find`, body `{"title"}`, answers
  `{"success": true, "uploads": [...]}`. Not admin: 403 "Admin only". A body that isn't a JSON
  object passes `None` and gets the `RegenError` message. `RegenError`: 400 with its message, as
  `playlist_check` does.

Tests:

- `test_official_rank.py`:
  - `song_query` over the query rule's table (parametrized, every row).
  - The built query finds what the typed search finds: for
    `("Billie Eilish - bad guy (Sped Up)", "bad_guy")`,
    `("Bohemian Rhapsody - Queen (Lyrics)", "queen_bohemian_rhapsody")` and
    `('Let It Go (From "Frozen") - Lyrics', "let_it_go_frozen")`, the first three badged rows of
    `official_first` on the capture (`_load`) are the same ids with `song_query(title)` as with the
    capture's own query.
- `test_library_tools.py` (`get_search_results` patched to record `(query, count)` and return a
  capture's rows, read with `youtube_dl._parse_search_line` from
  `tests/unit/data/youtube_search/`):
  - It searches `song_query(title)` with `FIRST_PAGE` and answers the first three badged rows in
    the ranking's order, each with its id, title, channel, duration and kind
    (`never_gonna_give_you_up` has more than three, so the cap shows).
  - An upload whose id has a file in the library folder is `in_library`; the others are not.
  - A page with no official upload answers `[]` (`hallelujah` with
    `"Hallelujah - Pentatonix (Cover)"`).
  - A failed search (`CalledProcessError`, `ValueError`) raises `RegenError` with
    `FIND_UNSEARCHABLE`.
  - A title that is `None`, `""`, `"   "` or `5` raises `RegenError` with `FIND_NOT_A_TITLE` and
    never searches.
- `test_library_routes.py`, `TestPlaylistFindRoute`: a guest gets 403 and no search; the answer
  carries `uploads`; a failed search is 400 with "Couldn't search YouTube."; a non-JSON body is 400
  with "Not a playlist video."
- No test reads `PAGE_SIZE` (checked 2026-12-07); the search suite must still pass after the
  move.

### Commit 3: `feat(playlist): the Add playlist page takes the v2 look`

The restyle and "Channel · length · YouTube ↗ on every new video"; no Find yet. Board
`ProposedFindOfficial` with every list closed.

Page shell:

- Load `phone-rows.css` (keep `library-pages.css` and `.js`).
- Back link: `&lsaquo; Library tools` to `url_for('processing.processing') ~ '#tools-regen'`.
  Cancel goes to the same URL.
- Check and Download lose `is-primary`: plain `.button`, filled grey; a disabled Download takes
  the theme's `.button[disabled]`. Cancel and Show more: grey outlines (a page class with a
  transparent fill, `--dark-text-light` text, weight 400, 44 px), full width.
- The pills go: `#pl-pills`, `.pl-pills`, `pill()`, and the strings `pillNew`,
  `pillSimilarOne`, `pillSimilarMany`, `pillUnprocessed`, `pillLibrary`. In their place, under
  the link box, one 13 px `--dark-text-sub` line: the playlist's title, " · ", and the video count
  (`videoOne` / `videoMany`); the title and its separator are left off when the playlist has no
  title.

Sections:

- Labels: 13 px `--dark-text-sub`, sentence case, no capitals or letter spacing, 24 px above and
  8 px below (Processing's `.pr-sec` values), the (i) after the label as now. Counts move into the
  labels as new msgids: "Possible duplicates · %(n)s", "New, will download · %(n)s", "In library,
  not processed · %(n)s", "Already waiting · %(n)s", "Already in library · %(n)s". The five
  "(%(n)s)" strings go.
- Lists lose `.pl-card`'s fill, corners and dividers: plain containers of rows with the
  alternate shading `phone-rows.css` gives.
- Possible duplicates: each group is an inset box (`--dark-bg-secondary`, 8 px corners,
  6 px 8 px 4 px padding), its shared part as a 15 px bold head (capitalised as now), then its
  library copies, then its new videos. Rows inside a group are not shaded.
- Show more keeps its place under "Already in library", now an outline button.

Rows:

- Every row is `div.sr-row.pl-item` (`display: block; padding: 0`, as `.pr-tool`) holding a
  flex `.pl-line` (60 px min height, 10 px gap, 6 px 8 px padding, as `.pr-tool-line`). Commit 4
  puts the note line and the list under `.pl-line`, inside the item.
- New video (grouped or not): a `<label>` holding the strip, the checkbox (22 px,
  `accent-color: var(--dark-primary)`) and `.sr-main` with the title (`.sr-title`) and
  `videoDetails(video)` as `.sr-sub`; "Left out" as a second `.sr-sub` when unticked. A left-out
  row also takes `.is-faded`. The `withDetails` flag goes: every new video shows its details.
- Listed row (not processed, waiting, in library): the strip and `.sr-main` with the title.
- A group's library copy: the green strip, its title, and a `.sr-sub` "In library" led by the
  folder icon (`icon icon-folder-open-empty`, as the search card's badge) in `--dark-success`.
  The green "In library" tag goes.
- Strips (`sr-strip`): `is-amber` for grouped videos and not-processed rows, `is-grey` for new
  and waiting rows, `is-green` for in-library rows and a group's library copies.
- "Already in library" rows lose their green "Skip" tag; `T.skip` goes until commit 4.
- `.pl-row`, `.pl-title` (one line with an ellipsis), `.pl-group-head`'s divider, `.pl-more`,
  `.pl-card` and `listedRow`'s tag argument go.

Behaviour:

- Possible duplicates start unticked: the check's `.done` seeds `state.left` with every grouped
  video's id. Ungrouped new videos start ticked.
- The (i) note on Possible duplicates: "These look like the same song, judged by title only.
  Tick the ones you want." (replaces "...Untick any you don't want.").

Tests (`TestPlaylistPage`):

- Rewrite `test_every_video_starts_ticked_and_grouped_ones_count_toward_the_button`: the check
  seeds `state.left` from the groups and nothing else; the button still counts `takenNew()`.
- Rewrite `test_possible_duplicates_get_a_section_above_new_with_a_note_and_a_pill`: no pill;
  the new label and note texts; the groups section still comes before New.
- Rewrite `test_a_waiting_video_has_a_section_with_no_box_and_is_not_counted_to_process` to the
  new row code (grey strip, no tag) and keep its counting assertions.
- Delete `test_the_new_list_does_not_pass_the_index_as_the_details_flag` (the flag is gone).
  Rename the details test to "every new video shows the channel, the length and a YouTube link".
- New: the page loads `phone-rows.css`; the back link and Cancel go to `#tools-regen` and read
  "Library tools"; no `is-primary`, `tag is-rounded` or pill string in the page; each status gets
  its strip colour; the summary line's script leaves the title off when it is empty.

Screenshots: `ui-check` skill, on an unusual port (relaunch it after each template commit). The
page draws from the check's JSON, so intercept `POST /library/playlist/check` in Playwright
(`page.route(...).fulfill`) with a playlist shaped like the board's (two groups, six new, one not
processed, one waiting, thirteen in library) and no network is needed. Shoot at 390 px wide: the
top, the duplicates, a left-out row, Show more, the disabled Download (everything unticked).
Compare with the board and look at the shots before calling the commit done.

### Commit 4: `feat(playlist): Find official on every new video`

Board `ProposedFindOfficial` as interacted with (its `answers`).

State (reset by every Check, as `state.left` is):

- `state.find`: id to `{phase, uploads, error}`; phase is `idle`, `searching`, `open`, `none`
  or `failed`.
- `state.swap`: id to the upload used in its place.

The button (`URLS.find = url_for('library.playlist_find')`):

- On every new video's `.pl-line`, after the label, except while the row is swapped:
  `button.button.sr-btn.pl-find`, `aria-label` "Find official uploads", `aria-expanded` true
  while its list is open. Icon: the board's magnifier with a check.
- Open: Processing's open chevron (`.pr-chev[aria-expanded="true"]`): `--dark-primary` fill,
  `--dark-border-light` border, `--dark-text-primary` icon. Searching: disabled, the icon swapped for an 18 px ring spinner in `--dark-info`
  (Processing's `.pr-spin` look, page-local; slowed under `prefers-reduced-motion`).
- A tap: open, close it (phase `idle`, uploads kept); idle with uploads, reopen them without a
  search; otherwise (`idle` with none yet, `none`, `failed`) search: phase `searching`, POST
  `{title: video.title}`; on answer, phase `open` when there are uploads, else `none`; on failure,
  phase `failed` with `errorOf(xhr, T.findFailed)`. An answer or failure is dropped when
  `state.seq` has moved on (a new Check), as the check's own answer is.

The note line (under `.pl-line`, 13 px `--dark-text-sub`, lined up with the title):

- `none`: "No official upload found."; `failed`: the error, in `--dark-danger-text`; swapped:
  "Swapped for an official upload." then Undo (teal text button, 44 px tall).

The list (phase `open`), under the note line:

- An inset box (`--dark-bg-secondary`, 8 px corners, 12 px side padding, 8 px side margins):
  a header row with "Official uploads" (13 px `--dark-text-sub`) and Keep mine (teal text
  button, 44 px), then one row per upload with a 1 px divider above it (the board's one divider).
- An upload row: its title (15 px bold, wraps); `channel · duration · YouTube ↗` (the link to
  `watch?v=<id>`, new tab, `noopener noreferrer`, built as `videoDetails` builds its link); a
  badge line: the search card's seal and check (seal `--dark-info`, check white, 14 px) and
  "Official video" or "Official audio", then:
  - "· This video" when the upload is the row's own video;
  - else "· " and the green folder with "In library" when `in_library`;
  - else "· " and the green folder with "In this playlist" when the add already brings it in
    (`playlistBrings`): a video of the playlist with its id that is waiting, or a ticked row
    that downloads it, its own video or its swap. An unticked video doesn't count (review fix).
- Its button: Use (filled grey `.button`, 44 px) when none of the three marks applies; Skip (grey
  outline, `aria-label` "Skip the playlist's video") when In library or In this playlist and the
  row is ticked; none otherwise.

Actions:

- Use: `state.swap[id] = upload`, `delete state.left[id]` (Use ticks, 2026-12-07), phase `idle`.
  The row then shows the upload's title and details, the note "Swapped for an official upload."
  with Undo, and no Find button.
- Undo: `delete state.swap[id]`, phase `open` (the list again, from its uploads); a row Use
  ticked from left out (`state.usedLeft`) is left out again (review fix).
- Skip: `state.left[id] = true`, phase `idle`.
- Keep mine: phase `idle`.
- Download: `takenNew()` maps a swapped video to `{id: upload.id, title: upload.title}`, the
  rest as now. The duplicate groups are never rebuilt.

Strings (new msgids with `MSG` comments): "Find official uploads", "Official uploads", "Keep
mine", "Use", "Skip the playlist's video", "This video", "In this playlist", "Swapped for an
official upload.", "No official upload found.", "Couldn't search YouTube." Reused: "Skip",
"Undo", "In library", "Official video", "Official audio".

Tests (`TestPlaylistPage`):

- The page carries the find endpoint; the find request sends only the title; its `.done` and
  `.fail` return early on `seq !== state.seq`.
- Use sets the swap and deletes `state.left[id]`; Undo deletes the swap and opens the list;
  Skip sets `state.left`; the add maps a swap to the upload's id and title.
- The mark order (this video, then in library, then in this playlist) and which button each
  gets; the new strings are in the page; the Find button is left out of a swapped row.
- A `none` or `failed` row keeps its button and searches again on a tap.

Screenshots: as commit 3, also intercepting `POST /library/playlist/find` with canned answers
(the board's `answers`, an empty list, a 400, and a delayed answer for the spinner). Shoot: a
spinner, an open list with Use and This video, an In library upload with Skip, an In this
playlist upload, a swapped row with Undo, nothing found with the button still there, a failed
search. Check that a find answer arriving after a new Check draws nothing. Look at the shots
before calling the commit done.

### Commit 5: `i18n: regenerate translation catalogs for playlist Find official`

The same steps as `7205844c`: `pybabel extract` / `update`, the pre-commit whitespace fix,
`compile_translations.py`. Log the new and obsolete msgid counts.

## GATE A (Ken)

After commit 5, Ken uses it on his phone with a real playlist that has lyric-channel uploads: the
page looks like the board; every new row shows channel, length and YouTube ↗; possible duplicates
start unticked; Find on a few rows: Use swaps (and ticks an unticked duplicate), Undo reopens,
Skip on an In library upload, Keep mine, a nothing-found row searches again on a tap; Download
lands on Processing's jobs with the swapped uploads downloading, not the playlist's. Stop here
with the log written.

## Checkpoints

- Commit 1: Self-Review covers it. Commit 2: Self-Review covers it (one search through existing
  code); the review below reads it again.
- **Review due** after commit 4, over commits 1-4 (`d1725b6b..HEAD`, files
  `lib/official_rank.py`, `lib/library_tools.py`, `routes/library.py`, `routes/search.py`,
  `templates/playlist.html`, `templates/processing.html`, `static/phone-rows.css`), with three
  finder angles:
  - correctness: Find answers the ranking's first three badged uploads for the built query;
    every Find state (searching, open, closed with uploads, none, failed, swapped) draws the
    button, note and list the plan says; Use, Undo, Skip and Keep mine change `state.left` and
    `state.swap` as ruled; the add sends a swapped row's upload; a late answer after a new Check
    draws nothing;
  - simplicity: nothing the restyle replaced is left (pills and their strings, the "(n)" labels,
    `.pl-card` / `.pl-row` / `.pl-title` / `.pl-more`, `withDetails`, the tag argument,
    `.pr-strip`, `PAGE_SIZE`); the ranking is called, never re-implemented; no state the page
    never reads;
  - robustness: search failures caught by type and logged, never swallowed; YouTube titles and
    channels reach the page as text only; the request body is checked before any search; the
    answer tells "nothing found" from "couldn't search".
  Production profile for the prompt: one admin (Ken); songs on a local disk on the Linux box, in
  one library folder that is not a drive root.
- After GATE A: land on `dev` by copying commits 1-5 and any review fixes in order with their
  messages (the plans stay on the branch). Then, in one `docs(open-issues)` commit on `dev`:
  - add under "Search results": **Find official can't judge a title outside ASCII.** The ranking
    refuses a query with CJK, Cyrillic or Greek letters, so Find on such a playlist video always
    says "No official upload found." Not ruled.
  - amend "Nothing tests what the search dialog's script does": the playlist page's Find script
    (swap, Undo, Skip, the dropped late answer) has the same gap.
  Retire the branch as `archive/playlist_find_official`.

## Log

| # | commit | hash | notes |
| --- | --- | --- | --- |
| 1 | refactor(phone-rows): the state strip moves to phone-rows.css | 1ddc391f | `.sr-strip` and its five colours in `phone-rows.css`; `.pr-strip` rules gone from `processing.html`, its two script strings and the open-row rule renamed; `git grep pr-strip` empty outside plans. Processing suite 353 passed (`-k processing`). Pre-commit clean. |
| 2 | feat(library): find a playlist video's official uploads | 7286af5b | `official_rank.FIRST_PAGE` (replaces `search.PAGE_SIZE`) and `song_query` (all 15 table rows match); `LibraryTools.find_official`; `POST /library/playlist/find`. New tests: 15 + 3 in `test_official_rank.py`, 9 in `test_library_tools.py`, 4 in `test_library_routes.py`. Full suite 5816 passed before the last small cleanup; Find tests rerun green after. Pre-commit clean. Failure messages are plain constants like their `PLAYLIST_*` neighbours (no `MSG`: the server doesn't translate them). |
| 3 | feat(playlist): the Add playlist page takes the v2 look | 2ea6dd8d | Restyle and details on every new video; duplicates start unticked. Rewrote 3 `TestPlaylistPage` tests, deleted the index-flag test, renamed the details test, added 4 (v2 look and back link, strip colours, summary line, seeding). Full suite 5818 passed. Pre-commit clean (black reflowed the test file once). Screenshots at 390 px (ui-check, port 5741, check answer intercepted; join via `POST /singer`): top, duplicates, left-out row, Show more, disabled Download (the board's "Process 0" label is the old wording for zero ticked, unchanged); all match the board. |
| 4 | feat(playlist): Find official on every new video | 1d276fe0 | `state.find` / `state.swap`, the icon button, note line, list and Use / Undo / Skip / Keep mine; `clock` returns an upload's "M:SS" string as it is (no fourth clock copy); the add maps a swapped row to the upload's id and title. 4 new `TestPlaylistPage` tests (find request and late answer, Use/Undo/Skip/add, mark order and buttons, swapped row and none/failed rows); 2 earlier tests adjusted to the new row code. Full suite 5822 passed. Pre-commit clean (black reflowed the test file). Screenshots at 390 px (ui-check, port 5741, find answers intercepted): spinner, open list with Use and This video, In library with Skip, In this playlist with Skip, swapped row with Undo, Undo reopening the list, nothing found with the button kept, failed search; Skip leaves the row faded; Download posted the swapped upload's id (Neil Diamond row) and left out the unticked rows; a find answer arriving after a new Check drew nothing (no list, no spinner). |
| R | fix(playlist): review fixes for Find official | 68cd9f7f | From `/code-review d1725b6b..523ad96a` (6 findings, none dropped). Fixed: (1) "In this playlist" marked an upload whose playlist video was unticked, so Skip dropped both; now `playlistBrings` (waiting, or a ticked row whose own video or swap is the upload). (2) `song_query` kept an unclosed bracket ("(Live at the Royal" put "live" into the query); `_UNCLOSED` now stripped, test row added. (3) `/search` 500 on a failed yt-dlp search; caught as `(SubprocessError, OSError, ValueError)`, logged, "Couldn't search YouTube." shown; tests for failure and for nothing found. (4) Undo after Use left a left-out row ticked; Ken ruled Undo restores the tick (`state.usedLeft`). (5) the same upload could be used on two rows; covered by (1), a swapped-to upload is marked. (6) Find copied the search page's video filter; now `official_rank.only_videos`. From open issues: none. Full suite 5825 passed. Pre-commit clean (black reflowed `search.py` and the page tests). ui-check (port 5743, check/find/add intercepted): unticked official row leaves Use on offer; a second row sees a swapped-to upload as In this playlist, Skip once ticked; Undo after Use on a left-out row leaves it out; Skip with the official row ticked sends it once; no page errors. |
| 5 | i18n: regenerate translation catalogs for playlist Find official | 53ac3c54 | `pybabel extract` / `update`, pre-commit whitespace fix (6 .po files), `compile_translations.py`. 30 msgids new, 12 obsolete (the plural pairs count once). New ones are untranslated in every locale. 14 of the 30 are this plan's (Find official uploads, Official uploads, Use, This video, Keep mine, Skip the playlist's video, Swapped for an official upload., No official upload found., Couldn't search YouTube., In this playlist, and the reworded Check summaries and duplicate hint); the other 16 were already in the source at `d1725b6b` (random songs, Re-roll, Hide song, Show all, `Can't add this song right now: %s`) and had never been extracted on this branch. The obsolete 12 are the old `(n)` labels, the pills' `%(n)s new` / `in library` / `not processed` / `possible duplicate(s)` strings, `Already in the queue: %s`, and the old duplicate hint. |
