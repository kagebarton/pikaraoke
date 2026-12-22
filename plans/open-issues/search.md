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

- **The Advanced link queues by default.** Ken, 2026-12-14: the Advanced link box will mostly
  take Bilibili songs, which likely need a lyrics pick first, so its "Add to queue after
  download" should start unticked. That box is also the search dialog's Queue tick (one box
  since `0ad2e13d`), so unticking it by default turns every guest's Queue into "Add to
  library". Options: give the link its own box, unticked (recommended); one box, unticked;
  the link never queues.
  Triage 2026-12-18: Small, parked (Ken 2026-12-16: wait to see whether users hit it).
- **Find official can't judge a title outside ASCII.** The ranking refuses a query with
  CJK, Cyrillic or Greek letters, so Find official on such a playlist video always says
  "No official upload found." Found landing `playlist_find_official`, 2026-12-07. Not ruled.
  Triage 2026-12-18: Large, search-ranking cluster (one plan, later).
  Ken 2026-12-22: parked with the rest of search ranking.
- **A "Song - Artist" title is read the wrong way round** when the query also names the
  artist: for "queen bohemian rhapsody", "Bohemian Rhapsody - Queen" credits the song name as
  the artist. Official uploads are nearly always "Artist - Song". Left by Ken 2026-11-08.
  An artist-only search ("queen") now reads every title as "Act - Song"
  (`archive/artist_search`); song searches still have this.
  Triage 2026-12-18: Large, search-ranking cluster.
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
  Rechecked 2026-12-18 with yt-dlp 2026.12.12: 24 song searches (one CJK), each fetched twice
  straight through yt-dlp, 48 fetches, 0 bare pages. Every video row had a channel and 8 to 10
  of 10 rows had a description, so YouTube served only the old layout and nothing was learned
  about whether 2026.12.12 reads the new one. Before, about 1 fetch in 4 was bare, so 0 in 48
  means the new layout has stopped being served to this box for now, not that the parser
  improved. The retry stays.
  Triage 2026-12-18: parked. Recheck when the log next shows "came back with no video
  description" (a new-layout page has returned, so it can be tested) or at the next yt-dlp
  bump; if rows then carry descriptions and verified flags, delete the retry and this entry.
- **A label channel's other cast can be a different song of the same name.** The rewrite
  lifts another act's video from a label channel (a film song's second cast), and four rows
  in the 84 searches are wrong: Spinnin' Records' "Martin Solveig & Dragonette - Hello" for
  "hello", DisneyMusicVEVO's `Stronger (From "Under the Sea: A Descendants Short Story"/Official
  Video)` for "stronger", and two concert or signed versions titled as from the film
  (`(From "Encanto at the Hollywood Bowl")`, `(From "The Little Mermaid"/British Sign Language
  Version)`). Requiring the channel to carry the original too would remove the first two and
  also the badge from four right rows, so it was not taken. Not ruled further.
  Triage 2026-12-18: Large, search-ranking cluster.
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
  Triage 2026-12-18: Large, search-ranking cluster.
- **A "from" or "with" bracket hides a live upload from the "say what it is" check.** Guests
  and the film are dropped before the check, and "from …" or "with …" is dropped to the
  bracket's end, so "(From Wembley Stadium)", "(from The Tonight Show)" and "(With The Royal
  Philharmonic Orchestra)" pass on the act's own channel while "(Wembley Stadium)" fails.
  Dropping only a quoted film would stop `Speechless (from Aladdin)` lifting. Not seen in the
  84 searches. Two of the 20 artist-only captures of 2026-11-27 go wrong through it (`blackpink`
  28, `celine_dion` 20); an act search counts the song a title names as explained, so the
  bracket alone decides, and the two are pinned as known wrong lifts in
  `test_official_rank.py`. Not ruled. Record: as above, finding 4.
  Triage 2026-12-18: Large, search-ranking cluster.
- **An artist search lifts a plain-titled compilation from the act's own channel**
  (`archive/artist_search`). In an act search the song a title names counts as explained (that
  plan's decision 2), and only brackets and the existing marks still have to say what the upload
  is. So "Queen - Greatest Hits Full Album" or "Alpha - Song Dance Practice" on the act's own
  channel is badged and lifted as a video. None of the 20 artist captures has one; the bracketed
  compilations there ("Queen - Greatest Hits (1) [1 hour long]") fail as they should. Fix: marks
  such as "full album", "greatest hits", "dance practice" and "interview". They would apply to
  song searches too, so the 50-search gate has to be re-run. Not ruled. Record: `/code-review`
  of `b628c438..dad6b236` on `archive/artist_search`, finding 1.
  Triage 2026-12-18: Large, search-ranking cluster.
- **A song named like an act reads as an artist search** (`archive/artist_search`). Two
  trusted rows from a channel named exactly as the query make an act search, so for "kiss"
  (wanting Prince) KISS's verified channel takes the page: KISS's videos lift, and Prince's
  "Kiss" can lift only if Prince ties KISS in the vote. On a made-up page with three KISS rows and
  two Prince rows, only KISS lifts. "chicago" can go the same way. A guard needs a signal the
  page does not carry yet. None of the 50 song captures is read as an act search. Not ruled.
  Record: as above, finding 3.
  Triage 2026-12-18: Large, search-ranking cluster.
- **An act whose name holds a channel noise word is never on its own channel.** The
  own-channel test strips "music", "tv", "official", "records" and the like from the channel
  but not from the name a title credits, so Roxy Music's channel reads "roxy" and never
  equals "roxymusic". Its own videos do not lift for "roxy music avalon" (checked on made-up
  rows). On `archive/artist_search`, "roxy music" alone is never read as an artist search and
  keeps YouTube's order. The same applies to TV on the Radio, Music Soulchild and Official HIGE
  DANdism. Cleaning the query the same way fixes only the act-search test, not the lift.
  Not ruled. Record: as above, finding 4.
  Triage 2026-12-18: Large, search-ranking cluster.
  Ken 2026-12-22: waits for a case (none of the library's 85 leading act names has a noise word).
  Then Medium, on its own, checked against the captured searches.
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
  Triage 2026-12-18: Large, search-ranking cluster.
- **Nothing tests what the search dialog's script does** (landed from `archive/download_modal_speed`).
  The render tests check the markup only. Late answers dropped after a close or an SPA
  move, the list held after Queue, a refused play, and the Queue label following the box
  are covered only by the plan's ui-check runs (Playwright scripts kept in session
  scratchpads, not the repo), so a regression in any of them passes the suite. Closing it
  needs a JavaScript test setup in the repo, its own plan. Found in the `/code-review` of
  `9110167..def8493`, 2026-11-19 (finding 13; Results log in `plans/download-modal-speed.md`
  on tag `archive/download_modal_speed`). The playlist page's Find official script (swap, Undo, Skip, the dropped late
  answer) has the same gap. Not ruled. Now Playing's script has the same gap (see "Now Playing remote:
  review findings"); one setup would close both.
  Triage 2026-12-18: Medium, parked; one JavaScript test setup plan with Now Playing's entry in `phone-ui.md`.
