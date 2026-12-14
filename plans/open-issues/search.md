# Open issues: Search

Part of `plans/open-issues.md`; the rules for entries are there.

## Search results (on `dev`)

Found in the `search_official_first` review and its live checks, 2026-11-08. Ken left the
review's other findings for now. Record: `plans/search-official-first.md` on tag
`archive/search_official_first`, "Review follow-ups" and the Results log.

The ranking was rewritten on branch `search_official_captions` (now tag
`archive/search_official_captions`; 2026-11-17, `37ba443`..`a97f945` there) and landed
on `dev` 2026-11-24 with the rest of its Parts 1-2b (`64d7d657`..`4c260de3`,
as copies); the entries below that say "the rewrite" describe it. Rules, "Not doing" and the
measurements: `plans/search-official-captions.md` on the tag.

- **A blocked-word title plays as soon as it downloads, with no vocals slider.** A download
  whose title contains a word in `blocked_processing_words` is marked skipped, and the queue
  hold releases a skipped song at once (by design since `12e5c153`). Ken's list is
  `karaoke,instrumental`, so a full mix titled "KARAOKE" is never processed and gets no stems,
  no timed lyrics, no vocals slider. Bilibili's official KTV uploads say KARAOKE, and the
  Bilibili download takes the full mix (原唱). An "instrumental" upload has no vocals, so no
  processing could give it the slider. Proposed, no code: drop "karaoke" from the list and keep
  "instrumental". On a KTV video with burned-in lyrics, the timed lyrics would then show on top
  of them; there is no "stems, no lyrics" mode. Found testing `bilibili_download` (now `archive/bilibili_download`)
  (`「官方港版KARAOKE」陈小春 - 献世`), 2026-12-14. Ken waits on a group session.
- **The Advanced link queues by default.** Ken, 2026-12-14: the Advanced link box will mostly
  take Bilibili songs, which likely need a lyrics pick first, so its "Add to queue after
  download" should start unticked. That box is also the search dialog's Queue tick (one box
  since `0ad2e13d`), so unticking it by default turns every guest's Queue into "Add to
  library". Options: give the link its own box, unticked (recommended); one box, unticked;
  the link never queues. Ken waits on a group session.
- **Find official can't judge a title outside ASCII.** The ranking refuses a query with
  CJK, Cyrillic or Greek letters, so Find official on such a playlist video always says
  "No official upload found." Found landing `playlist_find_official`, 2026-12-07. Not ruled.
- **A restored search page shows the library as it was at that render.** After Show more, the
  page saves the cards so coming back to Search restores them. A song downloaded from the page
  since still offers Queue… (the download dialog) on its card, not the in-library Queue, and no
  "In library" badge shows it, until the next search. Harmless since 2026-11-27: that Queue…
  now queues the library copy instead of downloading it again (K4 in `plans/search-phone.md`
  on tag `archive/search_phone`, "Not doing": redrawing restored cards was not chosen). The stuck
  loading button this entry used to name is fixed: the dialog's half by
  `archive/download_modal_speed` (O11), the cards' half by `8d95c0e7`, which makes the saved
  copy once at load and never reads the live page again. Found in the `/code-review` of
  `search_official_captions` commits 5-9, 2026-11-19. Not ruled.
- **A "Song - Artist" title is read the wrong way round** when the query also names the
  artist: for "queen bohemian rhapsody", "Bohemian Rhapsody - Queen" credits the song name as
  the artist. Official uploads are nearly always "Artist - Song". Left by Ken 2026-11-08.
  An artist-only search ("queen") now reads every title as "Act - Song"
  (`archive/artist_search`); song searches still have this.
- **The ranking repeats work.** Each row re-normalises the query, and the lift is worked out
  for every row twice (whether the page lifts a video, then the order) and a third time for
  the art tracks (the record's own words), after the vote's own pass. Thirty rows a page, so
  nothing visible. Left by Ken 2026-11-08; the rewrite did not change it.
- **YouTube sometimes drops the channel fields.** About 1 in 12 live searches came back with
  no channel, uploader, verified flag or description on any row (3 of 40 captures on
  2026-11-16: `toxic`, `what is this feeling wicked`, `周杰倫 晴天`, all fine on a second fetch
  the same day). No row is trusted then, so such a page gets no badges and no lifts, and the
  channel line is missing, as before the rewrite. YouTube-side; recorded, not chased. A fourth
  case on 2026-11-27: the first fetch of `the_beatles` had no channel fields, and the fixture
  is its second fetch. Chased on `archive/artist_search` 2026-11-28: see the next entry.
- **A search can still end on a page with no verified flags or descriptions**
  (`archive/artist_search`, `73cbbeaa`, 2026-11-28). About 1 search in 4 comes back in a newer
  YouTube layout that yt-dlp parses with no verified flag and no description on any row, and a
  channel on about 1 row in 30, so the ranker lifts and badges nothing. yt-dlp 2026.11.23 is the
  latest release and its master parser reads the layout the same way, so upgrading does not
  help. `get_search_results` now fetches a page again when it has video rows and no video has a
  description: at most 2 more fetches, a warning each time, and a page still bare after the
  third is returned as it is. The trigger is the description, not the channel or the verified
  flag, because new-layout pages keep a channel on 1 row and a real song page can have no
  verified row. Left over: about 1 search in 80 ends bare, if each fetch is independent, which
  is unproven (two back-to-back fetches both came back in the new layout). The retry can go once
  yt-dlp's new-layout parser (upstream PR #16965) reads the badge and the description. Ruled
  out: trusting a channel named like the query (those pages carry no channel names) and parsing
  the raw page ourselves. Not ruled further.
- **The ranking misses a few searches and leaves YouTube's order.** Found on the 44 fixtures
  and 40 held-out searches (2026-11-16): "for good wicked" and "popular wicked" (the vote
  picks the song's name, or nothing), "colors of the wind" (the vote picks the film's name
  from karaoke channels), "soda pop kpop demon hunters", and "toxic" (the vote picks
  BoyWithUke, whose song of that name fills the page). Each costs only YouTube's order. Not
  ruled; the rewrite's "Not doing" lists them as left alone.
- **The ranking lifts two kinds of wrong video it cannot tell apart.** A foreign-language cast
  that shares a credited singer with the original lifts as the original's (DisneyMusicAsiaVEVO's
  Thai "Into the Unknown" credits AURORA). A duet re-recording on the other singer's channel
  lifts ("Calum Scott, Whitney Houston - I Wanna Dance With Somebody", uncaptioned); barring it
  also bars Reba McEntire's and Lindsey Stirling's duets, both captioned. Left as they are
  (the plan's "Not doing"). Not ruled further.
- **A label channel's other cast can be a different song of the same name.** The rewrite
  lifts another act's video from a label channel (a film song's second cast), and four rows
  in the 84 searches are wrong: Spinnin' Records' "Martin Solveig & Dragonette - Hello" for
  "hello", DisneyMusicVEVO's `Stronger (From "Under the Sea: A Descendants Short Story"/Official
  Video)` for "stronger", and two concert or signed versions titled as from the film
  (`(From "Encanto at the Hollywood Bowl")`, `(From "The Little Mermaid"/British Sign Language
  Version)`). Requiring the channel to carry the original too would remove the first two and
  also the badge from four right rows, so it was not taken. Not ruled further.
- **A different song of the same name can still lift in two more ways.** Neither happens in
  the 84 captured searches.
  - A title that names no act is credited to its channel's name as spelled, and whether that
    counts as the act's own channel depends on the spelling. So an act's VEVO channel can pass
    as a label: a "LionelRichieVEVO" upload titled just "Hello (Official Music Video)" would
    lift as another cast for "hello". The same spelling accident lifts DisneyMusicVEVO's `We
    Don't Talk About Bruno (From "Encanto")`, and two of the residue rows above. Making the
    names agree loses the Bruno lift, and "Walt Disney Records" (spaced) already fails to lift
    such a title. Keeping Bruno while blocking the act's own channel needs a new signal, such
    as whether the channel's name is credited elsewhere on the page, and a re-measure.
  - Rule 2 makes every act tied for the most credits an original (for duets and film casts),
    so two acts with different songs of one name, tied exactly, both lift: Adele's and Lionel
    Richie's "Hello", two credits each.

  Not ruled. Record: `/code-review` of `23ad51e..25a3f81` on `archive/search_official_captions`,
  findings 1, 2 and 7.
- **A "from" or "with" bracket hides a live upload from the "say what it is" check.** Guests
  and the film are dropped before the check, and "from …" or "with …" is dropped to the
  bracket's end, so "(From Wembley Stadium)", "(from The Tonight Show)" and "(With The Royal
  Philharmonic Orchestra)" pass on the act's own channel while "(Wembley Stadium)" fails.
  Dropping only a quoted film would stop `Speechless (from Aladdin)` lifting. Not seen in the
  84 searches. Two of the 20 artist-only captures of 2026-11-27 go wrong through it (`blackpink`
  28, `celine_dion` 20); an act search counts the song a title names as explained, so the
  bracket alone decides, and the two are pinned as known wrong lifts in
  `test_official_rank.py`. Not ruled. Record: as above, finding 4.
- **Real official videos the ranking gives up.** Only a channel's name makes it the act's or a
  label's (decision 6), so Ed Sheeran's "Perfect Symphony" on "Ed Sheeran and Andrea Bocelli",
  RHINO's Vitamin C video and Netflix Philippines' "Golden" are not lifted. None has captions,
  so the miss costs nothing on those searches. Accepted, with the plan's decision 6.
- **An act plus a browsing word is not an artist search** ("adele songs", "queen greatest
  hits", "taylor swift karaoke"). Ken's decision 4 of 2026-11-27: only the exact act name
  counts, so these stay as they were before `archive/artist_search`. The vote still finds
  the act on each, but no row is badged, because the extra word reads as a song word that
  no official title carries. Fix, if wanted: strip a short list of browsing words (songs,
  greatest hits, best of, karaoke, lyrics) from the query before the act-search test; that
  touches song searches too, so the 50-search gate has to be re-run. Not ruled.
- **An artist search lifts a plain-titled compilation from the act's own channel**
  (`archive/artist_search`). In an act search the song a title names counts as explained (that
  plan's decision 2), and only brackets and the existing marks still have to say what the upload
  is. So "Queen - Greatest Hits Full Album" or "Alpha - Song Dance Practice" on the act's own
  channel is badged and lifted as a video. None of the 20 artist captures has one; the bracketed
  compilations there ("Queen - Greatest Hits (1) [1 hour long]") fail as they should. Fix: marks
  such as "full album", "greatest hits", "dance practice" and "interview". They would apply to
  song searches too, so the 50-search gate has to be re-run. Not ruled. Record: `/code-review`
  of `b628c438..dad6b236` on `archive/artist_search`, finding 1.
- **A song named like an act reads as an artist search** (`archive/artist_search`). Two
  trusted rows from a channel named exactly as the query make an act search, so for "kiss"
  (wanting Prince) KISS's verified channel takes the page: KISS's videos lift, and Prince's
  "Kiss" can lift only if Prince ties KISS in the vote. On a made-up page with three KISS rows and
  two Prince rows, only KISS lifts. "chicago" can go the same way. A guard needs a signal the
  page does not carry yet. None of the 50 song captures is read as an act search. Not ruled.
  Record: as above, finding 3.
- **An act whose name holds a channel noise word is never on its own channel.** The
  own-channel test strips "music", "tv", "official", "records" and the like from the channel
  but not from the name a title credits, so Roxy Music's channel reads "roxy" and never
  equals "roxymusic". Its own videos do not lift for "roxy music avalon" (checked on made-up
  rows). On `archive/artist_search`, "roxy music" alone is never read as an artist search and
  keeps YouTube's order. The same applies to TV on the Radio, Music Soulchild and Official HIGE
  DANdism. Cleaning the query the same way fixes only the act-search test, not the lift.
  Not ruled. Record: as above, finding 4.
- **A Genius hit is preselected when it does not account for the whole video title.**
  GATE G found two in 63 preselects, both film or stage: a hit titled `You Will Be
  Found (Reprise)` for a video of the full song, and `Mamma Mia — Meryl Streep` for
  `Mamma Mia! - The Winner Takes It All - Meryl Streep`, whose middle part the parse
  dropped. Both are pinned in `test_genius_query.py`. A guard that withholds the
  preselect when the hit's title carries a bracket the video's lacks, or a dash part
  went unread, can only withhold; its cost (right preselects withheld) is countable on
  the 500 frozen titles with no network. Not ruled, including whether it needs a new
  gate. Record: `plans/genius-search-spec.md` on tag `archive/genius_search_accuracy`,
  "Ruling on the failed gate" and `plans/genius-search-accuracy/gate_g/verdicts.md`.
- **For a film or stage video the first Genius hit is wrong about 4 times in 10.**
  GATE G: 18 of 47 on fresh titles, against 6 of 43 on the library titles the order
  was shaped on. Seven are another recording of the song (a later film, a stage cast,
  a live cast), eleven another song (the film's name read as the title, a page by an
  act named like the show). Apart from the two above none was preselected: the page
  asks the person to choose, with the year and artist shown. Shipped as it is (Ken,
  2026-11-16): no order tried fixes one film title without breaking another. Record:
  as above.
- **The dialog's caption check reads the preview link's client** (landed from
  `archive/download_modal_speed`). One lookup asks `tv_simply,default` for both the link and the
  caption, while a download asks yt-dlp's default clients. If they list different manual
  English tracks, the dialog offers YouTube captions from one track and the download saves
  another, or none (then the song is listed for a lyrics pick). Five videos agreed when it was built; nothing
  enforces it. Closing it costs the second call the landing removed. Found in the
  `/code-review` of `9110167..def8493`, 2026-11-19 (Results log in
  `plans/download-modal-speed.md` on tag `archive/download_modal_speed`). Not ruled.
- **Nothing tests what the search dialog's script does** (landed from `archive/download_modal_speed`).
  The render tests check the markup only. Late answers dropped after a close or an SPA
  move, the list held after Queue, a refused play, and the Queue label following the box
  are covered only by the plan's ui-check runs (Playwright scripts kept in session
  scratchpads, not the repo), so a regression in any of them passes the suite. Closing it
  needs a JavaScript test setup in the repo, its own plan. Found in the same review
  (finding 13). The playlist page's Find official script (swap, Undo, Skip, the dropped late
  answer) has the same gap. Not ruled. Now Playing's script has the same gap (see "Now Playing remote:
  review findings"); one setup would close both.
- **Leaving Search mid-preview keeps the clip loaded** (from `search_official_captions`, now
  `archive/search_official_captions`, Part 2b commits 10-12). An SPA move swaps the page
  out and the browser pauses the removed
  video, but the page's document handlers and frame watcher hold it, link and buffer
  included, until the next Search visit re-binds them. Nothing plays or misbehaves: the old
  handlers find the preview paused and do nothing (checked with `ui-check` in commit 12's
  run, check 6). Closing it needs a "page leaving" signal from `spa-navigation.js` (none
  exists) that Search answers by ending the preview. Found in the `/code-review high` of
  `570a0ad6^..b1e262b7`, 2026-11-23 (finding 3). Not ruled. Weighed 2026-11-24 (`browse_phone`
  review): every other page's leftover handlers already do nothing once their page is gone (they
  check for their own element), so the signal earns its place only when a second thing must be
  actively stopped on leave (a timer polling the server, a playing preview). Build it then, after
  the phone branches land, with the JavaScript test setup above; it touches every page's script.
- **The m:ss clock is on its third copy.** `home.html` (`fmtTime`), `playlist.html`
  (`clock`, with hours) and Search's card bar (`clock`, `search_official_captions` commit
  11) each format a time. One shared formatter (the one with hours) needs a script all
  three load; `home.html` loads none of the shared ones. It was mid-change on
  `now_playing_remote`, which landed 2026-11-23, and `search_official_captions` landed
  2026-11-24, so all three copies are on `dev` and nothing blocks it. Part 2b's "Not doing"
  already left it out. Found in the same review (finding 6). Not ruled.
- **A video asked for again while it waits or downloads.** `/download`'s library check sees
  only files already in the library. A second tap on the same video inside the download window
  (a stale page, two phones, a pasted link) still queues a second download, and its lyric
  choice overwrites the first one's. Closing it needs `DownloadManager.queue_download` to
  check and add under one lock; it is also called from `library_tools.py`. Left out of
  `search_phone` (Part 3) on purpose. Found in the Phase 2 `/code-review` (finding 5), Results
  log and "Not doing" in `plans/search-phone.md` on tag `archive/search_phone`. Not ruled.
- **A lyric choice can be left for a song the library has.** `/lyrics_select` and `/download`
  each check the library; a download of the same video that lands between the two calls lets
  the first write the choice and the second answer `in_library`, so that song's next lyrics
  run reads it. Fix: `/download` deletes the choice when it answers `in_library`, or one route
  checks once. Narrow window; not ruled. Found in the Phase 2 `/code-review` (finding 3),
  Results log in `plans/search-phone.md` on tag `archive/search_phone`.
- **Similar-song flag: titles it still cannot match** (on `dev`, measured 2026-11-30; branch
  retired as `archive/similar_song_cleanup`). The flag now cleans titles the way Genius matching
  does; six kinds stay out of its reach. None blocks anything, since the flag only adds a note.
  - **CJK song names.** The comparison folds to ASCII, so `Beyond - 海闊天空 (Boundless Oceans,
    Vast Skies)` keeps only `beyond`: the CJK title vanishes and the English one sits in a
    dropped bracket. Such songs never match by song name.
  - **The `•` separator** (`Eminem - Lose Yourself • LIVE • The 92nd Academy Awards`) is not
    split on. Genius does not split on it either.
  - **Hashtags and handles stay as parts** (`@disneykids`). Harmless: they become common parts
    and are ignored. `test_yt_dlp_underscore_separator` pins it.
  - **The partner-set threshold on a small or raw library.** A part is common once it sits
    beside three different sets of other parts. So a film with only two songs in the library
    stays distinctive and matches its other songs (`Wicked` and `Lion King` in the raw-library
    leg gave 7 wrong matches), and a song with three versions by different singers goes common
    and stops matching (`Remember Me` from Coco; the same leg lost 12 pairs, 3 of them
    real matches). The cleanup only exposes both by parsing more titles correctly.
  - **A colon turns a film or show name into a part of its own.** `John Williams - Star Wars:
    Main Title` and `... Star Wars: Imperial March` both get the part `star wars`, and with only
    the two in the library it is not common, so each flags the other; `Mission: Impossible
    Theme` gives `mission`. The partner-set threshold above, reached by more titles since the
    colon split.
  - **A song name that really ends in a year or junk word is cut short.** The tail rules cannot
    tell `Pulp - Disco 2000` or `Make a Scene` from noise, so they give `disco` and `make`, and
    `Happy Anniversary` gives `happy`, which matches Pharrell's `Happy`. A minimum length for
    what is left would narrow it.

  Record: "Out of scope" and "Raw-library leg" in `plans/similar-song-cleanup.md` on tag
  `archive/similar_song_cleanup`; the last two from its `/code-review` (Results log). Not ruled.
