# Add playlist: Find official and v2 restyle, decisions so far

Model: Claude Opus 5.5 (decisions only; the build plan is not written yet)

Two changes to the Add playlist page (`pikaraoke/templates/playlist.html`), one feature: a per-video
"Find official" lookup, and the whole page moved to the v2 look of the Phone UI reference. Branch
`playlist_find_official`, cut from `dev` 2026-12-05.

Mockup canvas (standalone, not yet moved onto the Phone UI reference):
https://claude.ai/artifact/3rm9e6Tmxq4sv31X1yb5YM (slug `1724ee08-27de-41f7-9d81-2e1422512ffa`).
Boards: `Main` (the page as built today), `ProposedFindOfficial` (the proposal). A snapshot of the
canvas source as of these rulings is in `plans/playlist-find-official-board/`.

## What the code gives today

- `library_links.read_playlist` (yt-dlp `--flat-playlist -J`) already returns each video's channel
  and length, and `LibraryTools.check_playlist` passes both to the page. The template draws them
  only on rows inside a possible-duplicates group; every other list shows the title alone.
- The search page's official ranking (`official_rank.read_first_page` + `official_first`) judges a
  whole search page, not one video: it votes the original act from the verified and "Topic" rows,
  then lifts that act's uploads. So deciding whether a playlist video is official takes one YouTube
  search for its song (`youtube_dl.get_search_results`), a few seconds each.

## Ruled by Ken, 2026-12-05

- **One button per video, nothing searched until tapped.** Speed: a playlist check stays as fast as
  today, and the admin taps only when the channel name looks wrong.
- **Channel · length · YouTube ↗ on every new video**, so the channel name usually settles it
  without a search.
- **The button is an icon**, to leave the row's width to the title.
- **A short list, not one pick: at most 3 official uploads**, in the ranking's order, each badged
  Official video or Official audio as on the search page.
  - Use: download that upload instead of the playlist's. Undo reopens the list.
  - "This video": the playlist's own upload is on the list.
  - In library / In this playlist: the official one is already here, so the option offers Skip,
    which leaves the playlist's video out.
  - Keep mine closes the list and changes nothing. Nothing found: one line under the row.
- **A swap doesn't regroup the possible duplicates.** The groups stay as the Check found them.
- **No caption information on the options**, in line with the standing no-caption-lookup ruling
  for search.
- **Possible duplicates start unticked.** The admin ticks the ones to download; the section's (i)
  note changes to match (today it says to untick).

## Consistency pass, ruled by Ken 2026-12-05

The proposal was checked against the Phone UI reference (palette board and `phone-rows.css`) and
redrawn:

- **The whole page restyles**, not only the new parts: the current page predates the v2 look.
- **A 6 px state strip on every row**, as on Processing: amber for possible duplicates and for in
  library but not processed, grey for new and already waiting, green for already in library. The
  section label says the state in words.
- **The coloured count pills go.** Counts move into the section labels; one 13 px grey line under
  the link box gives the playlist's title and size.
- **Keep the YouTube ↗ links.** The v2 search page dropped them for its in-card preview; this page
  has no preview, and the link is how the admin checks a video.
- **Checkbox on the left** (the right holds the Find button), in Info's blue (#375a7f) at 22 px.
- **Check and Download are filled grey**: blue means chosen, never an action, and green means a tap
  that queues. The reference's renamer board uses blue for its confirm; that board is the outlier.
- Find official: the 40 px grey square row button, blue while its list is open, info-blue spinner
  while searching. Use is filled grey, Skip a grey outline, Keep mine and Undo teal text buttons
  with 44 px tap areas.
- Rows: 17 px bold titles that wrap, 13 px #b5bfc0 sub-lines, alternate row shading, no dividers.
  Section labels 13 px #b5bfc0, sentence case. Duplicate groups in #282f2f inset boxes; a library
  copy shows the green folder and "In library" instead of a green pill.
- Cancel and Show more are grey outlines; disabled Download takes the reference's disabled look.
  The back link goes to Library tools.

## Still open

- New and already-waiting rows share the grey strip; their section labels tell them apart. Ken may
  prefer new videos with no strip.
- How the search query is built from a playlist title (strip "lyrics", "karaoke", "cover" and the
  like before searching).
- Which open-issues entries the build touches; not checked yet.
