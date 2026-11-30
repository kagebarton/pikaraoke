Model: Claude Sonnet 5.5 (executor, Phases 1-2). Author: Claude Opus 5.5, 2026-11-29.

# Similar-song flag: clean titles the way Genius matching does

**Status: spec written 2026-11-29, prototype measured (below); raw-library leg added
2026-11-30 (Decision 6). Phases 1-2 executed 2026-11-30 (Sonnet): code commits `7ee7ca83`,
`904998bb`, `6df9be65`, open-issues `38a123e3`. Review ran; its fixes are in (Results row 4).
Gate re-run on the fixed code (row 5) and judged a pass by Opus (row 6). Next: land on `dev`
by cherry-pick.**

## Goal

The search page notes "looks like a song you have" under a result whose title matches a
library song under another YouTube ID (`routes/search.py` `_note_library_copies`). The
playlist check groups new videos the same way (`library_tools._similar_groups`). Both run
on `pikaraoke/lib/song_match.py`, whose parser predates the Genius title work and shares
none of it. Some junk stays stuck to the song name, so a clean `Artist - Title` library file
is missed.

Over the 273 distinct YouTube titles in `tests/unit/data/genius_search/{gate_g,unseen}.jsonl`,
about 16 leave the song name polluted, for three reasons:

1. **A trailing `ft. Name` outside brackets.** `NOISE_PATTERN` drops the word `ft` and keeps
   the name: `Mark Ronson - Uptown Funk (Official Video) ft. Bruno Mars` gives the part
   `uptown funk bruno mars`.
2. **Trailing junk words it does not know**: `Scene`, `Sing-Along`, `Full`, `BluRay`,
   `60FPS`, a trailing year. `Mamma Mia! (2008) - Dancing Queen Scene (3/10) | Movieclips`
   gives `dancing queen scene`.
3. **Separators it does not split on**: `│` (box drawing, which NFKC leaves alone), `//`,
   `||`, and a colon with no space before it (`... from KPop Demon Hunters: Golden`).

`genius_query.py` already handles all three. This plan reuses its pieces inside
`song_match`'s own split. It does **not** use `genius_query.parse()`: that commits to one
title and sometimes picks the wrong side of a dash (`Creep - Vintage Postmodern Jukebox
Radiohead Cover ...`), while `song_match` compares every part and is order-blind by design.

## Decisions (author, 2026-11-29; nothing was open for Ken)

1. Reuse, don't copy: `song_match` imports `FEAT`, `TRAILING_YEAR` and the junk-tail strip
   from `genius_query`. The strip is private today (`_strip_junk_tail`), so it is renamed
   `strip_junk_tail` and its four callers in `genius_query.py` are updated. Because of this
   coupling, a later change to those word lists moves the similar-song flag too, and
   `test_song_match.py` guards against that.
2. Tail-only cleanup. Junk words are cut from the end of a segment, never from the middle,
   so `Live and Let Die` and `Video Killed the Radio Star` stay whole.
3. The cleanup runs per segment, **after** quote detection and only on the segment path.
   Run before it, the junk strip eats a lone closing `'` (`BTS 'Butter (Hotter Remix)'
   Official MV` lost its match in the first prototype).
4. The library side gets the same cleanup. Several library files still carry
   `ft. Name` outside brackets (`Ariana Grande - Almost Is Never Enough (Official Video) ft.
   Nathan Sykes`).
5. Rules A-D from `archive/similar_song_flag` (the lead rule, partner-set frequency, quote
   pairing, fullwidth folding) are unchanged.
6. (Ken, 2026-11-30) The gate also runs against a **raw library**. Ken mass-renames the
   library to `Artist - Title` before a session, but songs downloaded during it keep their
   YouTube title as the filename, and a later search for another upload of the same song
   then compares raw against raw. The playlist check compares raw against raw too. The
   search side stays raw YouTube titles in every leg. The raw library is built from the
   fixture titles passed through the filename sanitizer pikaraoke's yt-dlp call uses
   (`--compat-options filename-sanitization`: `:` becomes ` -`, `/` `|` become `_`, runs of
   `_` collapse), so `//` and `Hunters: Golden` arrive as `_` and ` - ` on that side.

Out of scope, so Phase 2 proposes `plans/open-issues.md` entries for them:

- CJK song names. `_normalize` folds to ASCII, so `Beyond - 海闊天空 (Boundless Oceans, Vast
  Skies)` keeps only `beyond`: the CJK title vanishes and the English one sits in a dropped
  bracket. Such songs never match by song name.
- The `•` separator (`Eminem - Lose Yourself • LIVE • The 92nd Academy Awards`). Genius does
  not split on it either.
- Hashtags and handles stay as parts (`@disneykids`). This is harmless: they become common
  parts and are ignored. `test_yt_dlp_underscore_separator` pins it.
- The partner-set threshold (Rule B) on a small or raw library. A part is common once it
  sits beside three different sets of other parts. So a film with only two songs in the
  library stays distinctive and matches its other songs (`Wicked`, `Lion King` in the raw
  leg), and a song with three versions by different singers goes common and stops matching
  (`Remember Me` from Coco). The raw leg shows both; the cleanup only exposes them by
  parsing more titles correctly.

## The rules (source of truth)

In `parse_title`, after NFKC and the bracket drop:

- **Split** on the existing separators, plus a run of them (`||`, `--`), plus `│` / `┃`
  with or without spaces, plus ` // `, plus a colon that follows a non-space and is
  followed by a space (`Hunters: Golden`, `Beat Saber: I Just Can't Wait`). A time like
  `3:16` does not split.
- **Quotes**: found on the raw segments; when no segment holds one, on the whole
  bracket-stripped title, so a quote holding a separator (`"Hamilton: My Shot"`) is read
  whole (review fix, 2026-11-30).
- **Segment path only**, before `_normalize`, repeated until nothing changes:
  1. cut `FEAT` to the segment's end (`ft. X`, `feat. X`, `featuring X`, `w/ X`), but
     not one that opens the segment (`Ft. Lauderdale`; review fix);
  2. `strip_junk_tail` (genius's rule: trailing junk words go when at least one is strong
     or is `scene` / `clip`; a segment that is only junk stays as it is);
  3. drop a trailing 19xx/20xx year that follows other text (`Bohemian Rhapsody 1981`).
     A segment that is only a year stays (`Prince - 1999`), and so does a year after only
     junk words (`Remastered 2009`, `Full HD 2019`), which cut would give unrelated songs a
     shared part (review fix).

Prototype (scratch, from before the review: it lacks rule 1's leading-credit guard, rule 3's
year-after-junk guard and the whole-title quote fallback; the code is the reference):

```python
SEPARATOR = re.compile(r"\s[-|–—_:]+\s|\s*[│┃]\s*|\s//\s|(?<=\S):\s")

def clean_segment(s: str) -> str:
    s = FEAT.sub("", s).strip()
    prev = None
    while prev != s:
        prev = s
        s = strip_junk_tail(s).strip()
        s = TRAILING_YEAR.sub(r"\1", s)
    return s

# parse_title: segments = SEPARATOR.split(...); quotes found on raw segments as today;
# normalized = [_normalize(clean_segment(seg)) for seg in segments]
```

`TRAILING_YEAR` in `genius_query` has two groups; `.sub(r"\1", s)` keeps the text.

## Prototype measurement (Opus, 2026-11-29)

Search side: the 283 fixture titles against the real library (`~/pikaraoke-songs`, 249
songs). Library side: each library song against the rest of the library.

| | before | after |
| --- | --- | --- |
| search titles with a library match | 111 | 120 |
| matches lost | | 0 |
| library-vs-library changes | | 0 |
| `test_song_match` + `test_search_routes` + `test_library_tools` | 522 pass | 522 pass |

Matches gained, all of them correct:

| Search title | Library song gained |
| --- | --- |
| Aladdin & Jasmine 1992 │ A Whole New World BluRay 4K 60FPS | Aladdin (2019) - A Whole New World; ZAYN & Zhavia Ward - A Whole New World (End Title) (Aladdin, 2019) |
| Queen - Bohemian Rhapsody 1981 Live Video Full HD | Queen - Bohemian Rhapsody |
| EJAE, Audrey Nuna and Rei Ami from KPop Demon Hunters: Golden \| The Tonight Show | KPop Demon Hunters (2025) - Golden |
| John Legend - Vevo Go Shows: All Of Me | John Legend - All of Me |
| Jung Kook (정국) - Seven (Lyrics) ft. Latto | Jung Kook 정국 - Seven (feat. Latto) |
| Justin Timberlake - Suit & Tie (Official Audio / Official Video / Live on SNL) ft. JAY Z (3 titles) | Justin Timberlake - Suit & Tie (feat. JAY-Z) |
| SNL Digital Short: Threw It on the Ground - SNL | The Lonely Island - Threw It On The Ground |

Uptown Funk, Dancing Queen Scene, Remember Me (Dúo) and the other fixes are not in the
library, so they show up only in the tests.

### Raw-library leg (Opus, 2026-11-30)

Decision 6. The 294 distinct fixture videos (by ID) each get a download path
`sanitize_filename(yt_title, restricted=False, is_id=False) + "---" + id + ".mp4"`, the call
yt-dlp makes for `%(title)s` under the compat option. Each raw `yt_title` is matched with
`similar_songs` against an index of every other video's path (leave-one-out, so a title
never finds its own download).

| | before | after |
| --- | --- | --- |
| search titles with a match | 214 | 224 |
| pairs gained | | 86 |
| pairs lost | | 12 |

By hand, against the song each video is:

| | correct pair | wrong pair |
| --- | --- | --- |
| gained | 79 | 7 |
| lost | 3 | 9 |

Every wrong gain and every loss comes from the partner-set threshold, not from the cleanup
misreading a title (out of scope, above):

- Wrong gains: `The Lion King: Circle of Life by LEBO M. ...` and
  `The Circle of Life - Song - Lion King 2019` each find the three
  `I Just Can't Wait To Be King - Lion King ...` titles; `Defying Gravity AO VIVO | Wicked: One Wonderful Night` finds `The Wizard and I -
  Wicked (Cover ...)`. The colon split and the year strip now leave `lion king` and `wicked`
  as parts of their own. With the searched title left out, each has two partners, one short
  of common.
- Wrong pairs dropped: the three `I Just Can't Wait To Be King` titles no longer find the two
  Circle of Life titles, and `Circle of Life (w/ lyrics) From Disney's "The Lion King"` no
  longer finds the three `I Just Can't Wait` titles: `lion king` reaches three partners.
- Correct pairs lost: `Remember Me (Lullaby) (From "Coco"/Sing-Along)` loses the Reunion and
  Ernesto de la Cruz versions, because Miguel's `... Remember Me (Dúo) ... ft. Natalia
  Lafourcade` now parses to `remember me` and gives the song its third partner; `Circle of
  Life (w/ lyrics) ...` loses LEBO M.'s Circle of Life, because its only part is the quoted
  film name, now common.

The full diff, sorted, one pair per line (`search title => library display name`). Phase 2's
raw leg must reproduce it exactly (compare with trailing spaces stripped):

```text
+ A Star is Born - Shallow Sing-Along (Lady Gaga & Bradley Cooper) | Netflix => Lady Gaga, Bradley Cooper - Shallow (From A Star Is Born_Live From The Oscars)
+ A Star is Born - Shallow Sing-Along (Lady Gaga & Bradley Cooper) | Netflix => Lady Gaga, Bradley Cooper - Shallow (Lyrics)
+ A Star is Born - Shallow Sing-Along (Lady Gaga & Bradley Cooper) | Netflix => Lady Gaga, Bradley Cooper - Shallow (from A Star Is Born) (Official Music Video)
+ A Whole New World => Aladdin & Jasmine 1992 │ A Whole New World BluRay 4K 60FPS
+ A whole new world (English) => Aladdin & Jasmine 1992 │ A Whole New World BluRay 4K 60FPS
+ ABBA - Dancing Queen (Lyrics) => Mamma Mia! (2008) - Dancing Queen Scene (3_10) _ Movieclips
+ ABBA - Dancing Queen (Official Lyric Video) => Mamma Mia! (2008) - Dancing Queen Scene (3_10) _ Movieclips
+ ABBA - Dancing Queen (Official Music Video) => Mamma Mia! (2008) - Dancing Queen Scene (3_10) _ Movieclips
+ Aladdin & Jasmine 1992 │ A Whole New World BluRay 4K 60FPS => A Whole New World
+ Aladdin & Jasmine 1992 │ A Whole New World BluRay 4K 60FPS => A whole new world (English)
+ Anthony Gonzalez, Ana Ofelia Murguía - Remember Me (Reunion) (From "Coco"/Sing-Along) => Miguel - Remember Me (Dúo) (From 'Coco'_Official Lyric Video) ft. Natalia Lafourcade
+ Beat Saber: I Just Can't Wait To Be King (Lion King) => I Just Can't Wait To Be King - Lion King (Karaoke Version)
+ Beat Saber: I Just Can't Wait To Be King (Lion King) => I Just Can't Wait To Be King - Lion King (Rod Tuffcurls & The Bench Press Cover)
+ Beat Saber: I Just Can't Wait To Be King (Lion King) => I Just Can't Wait To Be King - Lion King Lyrics
+ Benjamin Bratt - Remember Me (Ernesto de la Cruz) (From "Coco") => Miguel - Remember Me (Dúo) (From 'Coco'_Official Lyric Video) ft. Natalia Lafourcade
+ Bohemian Rhapsody (Remastered 2011) => Queen - Bohemian Rhapsody 1981 Live Video Full HD
+ Bohemian Rhapsody - Queen Live In Wembley Stadium 12th July 1986 (4K - 60 FPS) => Queen - Bohemian Rhapsody 1981 Live Video Full HD
+ Bohemian Rhapsody => Queen - Bohemian Rhapsody 1981 Live Video Full HD
+ Bruno Mars - Uptown Funk | Dance workout | DJ Raphi => Mark Ronson - Uptown Funk (Lyrics) ft. Bruno Mars
+ Bruno Mars - Uptown Funk | Dance workout | DJ Raphi => Mark Ronson - Uptown Funk (Official Video) ft. Bruno Mars
+ Defying Gravity AO VIVO | Wicked: One Wonderful Night => Defying Gravity _ Wicked (HDR)
+ Defying Gravity AO VIVO | Wicked: One Wonderful Night => The Wizard and I - Wicked (Cover by Ana D'Abreu)
+ EJAE, Audrey Nuna and Rei Ami from KPop Demon Hunters: Golden | The Tonight Show => 'Golden' from Kpop Demon Hunters _ Kelly Clarkson Kellyoke Cover
+ EJAE, Audrey Nuna and Rei Ami from KPop Demon Hunters: Golden | The Tonight Show => HUNTR_X - 'Golden' _ KPop Demon Hunters
+ Go The Distance - Hercules Soundtrack | One Voice Children's Choir Cover (Official Music Video) => Hercules _ I can Go The Distance HD 720p
+ Go The Distance - Hercules Soundtrack | One Voice Children's Choir Cover (Official Music Video) => I Can Go The Distance - Hercules Lyrics
+ Hercules | I can Go The Distance HD 720p => Go The Distance - Hercules Soundtrack _ One Voice Children's Choir Cover (Official Music Video)
+ I Can Go The Distance - Hercules Lyrics => Go The Distance - Hercules Soundtrack _ One Voice Children's Choir Cover (Official Music Video)
+ I Dreamed a Dream (Lea Salonga) | Les Misérables in Concert: The 25th Anniversary | TUNE => Les Misérables (2012) - I Dreamed A Dream Scene (1_10) _ Movieclips
+ John Legend - Vevo Go Shows: All Of Me => John Legend - All Of Me (Live on Letterman)
+ John Legend - Vevo Go Shows: All Of Me => John Legend - All of Me (Lyrics)
+ John Legend - Vevo Go Shows: All Of Me => Lindsey Stirling & John Legend - All Of Me (Official Music Video)
+ Journey - Don't Stop Believin'  // BASS COVER + Play-Along Tabs => Journey - Don't Stop Believin' (Lyrics)
+ Journey - Don't Stop Believin'  // BASS COVER + Play-Along Tabs => Journey - Don't Stop Believin´ _ Guitar cover WITH TABS
+ Jung Kook (정국) - Seven (Lyrics) ft. Latto => Jung Kook - 'Seven' Live from London on The One Show - BBC
+ Jung Kook (정국) - Seven (Lyrics) ft. Latto => Jung Kook - Seven (Explicit Ver.) [Audio]
+ Jung Kook (정국) - Seven (Lyrics) ft. Latto => 정국 (Jung Kook) 'Seven (feat. Latto)' Official MV
+ Jung Kook - 'Seven' Live from London on The One Show - BBC => Jung Kook (정국) - Seven (Lyrics) ft. Latto
+ Jung Kook - Seven (Explicit Ver.) [Audio] => Jung Kook (정국) - Seven (Lyrics) ft. Latto
+ Justin Timberlake - Suit & Tie (Live on SNL) ft. JAY Z => Suit & Tie (feat. JAY Z) ([Radio Edit])
+ Justin Timberlake - Suit & Tie (Official Audio) ft. JAY Z => Suit & Tie (feat. JAY Z) ([Radio Edit])
+ Justin Timberlake - Suit & Tie (Official Video) ft. Jay-Z => Suit & Tie (feat. JAY Z) ([Radio Edit])
+ Lady Gaga, Bradley Cooper - Shallow (From A Star Is Born/Live From The Oscars) => A Star is Born - Shallow Sing-Along (Lady Gaga & Bradley Cooper) _ Netflix
+ Lady Gaga, Bradley Cooper - Shallow (Lyrics) => A Star is Born - Shallow Sing-Along (Lady Gaga & Bradley Cooper) _ Netflix
+ Lady Gaga, Bradley Cooper - Shallow (from A Star Is Born) (Official Music Video) => A Star is Born - Shallow Sing-Along (Lady Gaga & Bradley Cooper) _ Netflix
+ Les Misérables (2012) - I Dreamed A Dream Scene (1/10) | Movieclips => I Dreamed a Dream (Lea Salonga) _ Les Misérables in Concert - The 25th Anniversary _ TUNE
+ Les Misérables (2012) - I Dreamed A Dream Scene (1/10) | Movieclips => Ruthie Henshall - I Dreamed A Dream (Les Miserables 10th Anniversary Concert - Royal Albert Hall)
+ Mamma Mia! (2008) - Dancing Queen Scene (3/10) | Movieclips => ABBA - Dancing Queen (Lyrics)
+ Mamma Mia! (2008) - Dancing Queen Scene (3/10) | Movieclips => ABBA - Dancing Queen (Official Lyric Video)
+ Mamma Mia! (2008) - Dancing Queen Scene (3/10) | Movieclips => ABBA - Dancing Queen (Official Music Video)
+ Mark Ronson & Bruno Mars Perform 'Uptown Funk' => Mark Ronson - Uptown Funk (Lyrics) ft. Bruno Mars
+ Mark Ronson & Bruno Mars Perform 'Uptown Funk' => Mark Ronson - Uptown Funk (Official Video) ft. Bruno Mars
+ Mark Ronson - Uptown Funk (Lyrics) ft. Bruno Mars => Bruno Mars - Uptown Funk _ Dance workout _ DJ Raphi
+ Mark Ronson - Uptown Funk (Lyrics) ft. Bruno Mars => Mark Ronson & Bruno Mars Perform 'Uptown Funk'
+ Mark Ronson - Uptown Funk (Official Video) ft. Bruno Mars => Bruno Mars - Uptown Funk _ Dance workout _ DJ Raphi
+ Mark Ronson - Uptown Funk (Official Video) ft. Bruno Mars => Mark Ronson & Bruno Mars Perform 'Uptown Funk'
+ Miguel - Remember Me (Dúo) (From "Coco"/Official Lyric Video) ft. Natalia Lafourcade => Anthony Gonzalez, Ana Ofelia Murguía - Remember Me (Reunion) (From 'Coco'_Sing-Along)
+ Miguel - Remember Me (Dúo) (From "Coco"/Official Lyric Video) ft. Natalia Lafourcade => Benjamin Bratt - Remember Me (Ernesto de la Cruz) (From 'Coco')
+ Miguel - Remember Me (Dúo) (From "Coco"/Official Lyric Video) ft. Natalia Lafourcade => Remember Me (Lullaby) (From 'Coco'_Sing-Along)
+ Queen - Bohemian Rhapsody (Live Aid 1985) => Queen - Bohemian Rhapsody 1981 Live Video Full HD
+ Queen - Bohemian Rhapsody (Lyrics In Italian & English / Testo in Inglese e Italiano) => Queen - Bohemian Rhapsody 1981 Live Video Full HD
+ Queen - Bohemian Rhapsody (Lyrics) => Queen - Bohemian Rhapsody 1981 Live Video Full HD
+ Queen - Bohemian Rhapsody (Lyrics) => Queen - Bohemian Rhapsody 1981 Live Video Full HD
+ Queen - Bohemian Rhapsody 1981 Live Video Full HD => Bohemian Rhapsody
+ Queen - Bohemian Rhapsody 1981 Live Video Full HD => Bohemian Rhapsody (Remastered 2011)
+ Queen - Bohemian Rhapsody 1981 Live Video Full HD => Bohemian Rhapsody - Queen Live In Wembley Stadium 12th July 1986 (4K - 60 FPS)
+ Queen - Bohemian Rhapsody 1981 Live Video Full HD => Queen - Bohemian Rhapsody (Live Aid 1985)
+ Queen - Bohemian Rhapsody 1981 Live Video Full HD => Queen - Bohemian Rhapsody (Lyrics In Italian & English _ Testo in Inglese e Italiano)
+ Queen - Bohemian Rhapsody 1981 Live Video Full HD => Queen - Bohemian Rhapsody (Lyrics)
+ Queen - Bohemian Rhapsody 1981 Live Video Full HD => Queen - Bohemian Rhapsody (Lyrics)
+ Ruthie Henshall - I Dreamed A Dream (Les Miserables 10th Anniversary Concert - Royal Albert Hall) => Les Misérables (2012) - I Dreamed A Dream Scene (1_10) _ Movieclips
+ SNL Digital Short: Threw It on the Ground - SNL => Threw It On the Ground _ The Lonely Island and Seth Meyers Podcast Episode 73
+ Suit & Tie (feat. JAY Z) ([Radio Edit]) => Justin Timberlake - Suit & Tie (Live on SNL) ft. JAY Z
+ Suit & Tie (feat. JAY Z) ([Radio Edit]) => Justin Timberlake - Suit & Tie (Official Audio) ft. JAY Z
+ Suit & Tie (feat. JAY Z) ([Radio Edit]) => Justin Timberlake - Suit & Tie (Official Video) ft. Jay-Z
+ The Circle of Life - Song - Lion King 2019 => Circle of Life (w_ lyrics) From Disney's 'The Lion King'
+ The Circle of Life - Song - Lion King 2019 => I Just Can't Wait To Be King - Lion King (Karaoke Version)
+ The Circle of Life - Song - Lion King 2019 => I Just Can't Wait To Be King - Lion King (Rod Tuffcurls & The Bench Press Cover)
+ The Circle of Life - Song - Lion King 2019 => I Just Can't Wait To Be King - Lion King Lyrics
+ The Circle of Life - Song - Lion King 2019 => The Lion King - Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show
+ The Lion King: Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show => Circle of Life (w_ lyrics) From Disney's 'The Lion King'
+ The Lion King: Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show => I Just Can't Wait To Be King - Lion King (Karaoke Version)
+ The Lion King: Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show => I Just Can't Wait To Be King - Lion King (Rod Tuffcurls & The Bench Press Cover)
+ The Lion King: Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show => I Just Can't Wait To Be King - Lion King Lyrics
+ The Lion King: Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show => The Circle of Life - Song - Lion King 2019
+ 정국 (Jung Kook) 'Seven (feat. Latto)' Official MV => Jung Kook (정국) - Seven (Lyrics) ft. Latto
- Circle of Life (w/ lyrics) From Disney's "The Lion King" => I Just Can't Wait To Be King - Lion King (Karaoke Version)
- Circle of Life (w/ lyrics) From Disney's "The Lion King" => I Just Can't Wait To Be King - Lion King (Rod Tuffcurls & The Bench Press Cover)
- Circle of Life (w/ lyrics) From Disney's "The Lion King" => I Just Can't Wait To Be King - Lion King Lyrics
- Circle of Life (w/ lyrics) From Disney's "The Lion King" => The Lion King - Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show
- I Just Can't Wait To Be King - Lion King (Karaoke Version) => Circle of Life (w_ lyrics) From Disney's 'The Lion King'
- I Just Can't Wait To Be King - Lion King (Karaoke Version) => The Lion King - Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show
- I Just Can't Wait To Be King - Lion King (Rod Tuffcurls & The Bench Press Cover) => Circle of Life (w_ lyrics) From Disney's 'The Lion King'
- I Just Can't Wait To Be King - Lion King (Rod Tuffcurls & The Bench Press Cover) => The Lion King - Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show
- I Just Can't Wait To Be King - Lion King Lyrics => Circle of Life (w_ lyrics) From Disney's 'The Lion King'
- I Just Can't Wait To Be King - Lion King Lyrics => The Lion King - Circle of Life by LEBO M. — LIVE at the HAVASI Symphonic Concert Show
- Remember Me (Lullaby) (From "Coco"/Sing-Along) => Anthony Gonzalez, Ana Ofelia Murguía - Remember Me (Reunion) (From 'Coco'_Sing-Along)
- Remember Me (Lullaby) (From "Coco"/Sing-Along) => Benjamin Bratt - Remember Me (Ernesto de la Cruz) (From 'Coco')
```

## Phase 1: build (Sonnet)

Work in worktree `.claude/worktrees/similar_song_cleanup`, branch `similar_song_cleanup`,
off `dev` `1507d29f`.

**Commit 1: `refactor(lib): genius_query's junk-tail strip is public`.** Rename
`_strip_junk_tail` to `strip_junk_tail`, update the four callers, nothing else. The
`tests/unit/data/genius_search` fixture tests must pass unchanged.

**Commit 2: `fix(lib): song_match splits on the separators genius_query reads`.** This
covers the separator rule only. Tests in `TestSeparators`:

- `Aladdin & Jasmine 1992 │ A Whole New World` finds `Aladdin (2019) - A Whole New World`
- `Journey - Don't Stop Believin' // BASS COVER` finds `Journey - Don't Stop Believin'`
- `I'm Tired Alfred || Batman Tribute` has the part `im tired alfred`
- `Beat Saber: I Just Can't Wait To Be King` finds `The Lion King - I Just Can't Wait To Be
  King`
- `Bible 3:16 - Song Name` keeps `bible 3 16` as one part (no split at a time or verse)

**Commit 3: `fix(lib): song_match cleans each segment as genius_query does`.** This covers
feat, junk tail and year, plus the docstring note on where the rules come from. Tests in a
new `TestSegmentCleanup`, using the existing `found()` helper:

- `Mark Ronson - Uptown Funk (Official Video) ft. Bruno Mars` finds `Mark Ronson - Uptown
  Funk`
- `Justin Timberlake - Suit & Tie (Live on SNL) ft. JAY Z` finds `Justin Timberlake - Suit &
  Tie (feat. JAY-Z)`
- the library side: `Ariana Grande - Almost Is Never Enough` finds `Ariana Grande - Almost
  Is Never Enough (Official Video) ft. Nathan Sykes`
- `Mamma Mia! (2008) - Dancing Queen Scene (3/10) | Movieclips` finds `Mamma Mia! (2008) -
  Dancing Queen`
- `A Star is Born - Shallow Sing-Along (Lady Gaga & Bradley Cooper) | Netflix` finds `Lady
  Gaga & Bradley Cooper - Shallow (A Star Is Born, 2018)`
- `Queen - Bohemian Rhapsody 1981 Live Video Full HD` finds `Queen - Bohemian Rhapsody`
- `The Beatles - Hey Jude Remastered 2009` finds `The Beatles - Hey Jude` (year, then junk:
  the loop)
- guards: `Prince - 1999` keeps the part `1999`; `Wings - Live and Let Die` keeps `and let
  die` (the same as today: the tail strip leaves mid-title words alone, and `NOISE_PATTERN`
  already dropped `live`);
  `BTS 'Butter (Hotter Remix)' Official MV` still finds `BTS 방탄소년단 - Butter` (Decision
  3)

Every existing test in `test_song_match.py`, `test_search_routes.py` and
`test_library_tools.py` passes unchanged. If one needs editing, stop and report it, because
it means a rule moved.

Run the full suite, then pre-commit on the changed files.

## Phase 2: measure and log (Sonnet)

Rerun the prototype measurement on the built code: the same titles, the real library, the
same two directions, plus the raw-library leg. The script is below; put it in the
scratchpad, not the repo.

```python
# run from the worktree root with the pik env: python <scratchpad>/measure.py <old-commit>
# Prints matches gained (+) and lost (-) per search title, library-vs-library changes, and
# the raw leg's sorted pair diff in the format of the block above.
# "before" = song_match.py at dev 1507d29f loaded via `git show`, "after" = the working tree.
```

Write it to: load `song_match.py` from `git show 1507d29f:pikaraoke/lib/song_match.py` as a
second module; collect the library like `library_scanner._walk_disk`, skipping the sidecar
folders (`alignment_debug backups regen_backups subtitles karaoke lyrics vocal nonvocal
dereverb`); match each fixture `yt_title` with `similar_songs`; match each library song's
`SongManager.filename_from_path(p, tidy=False)` against the index minus itself. For the raw
leg, build the paths and the leave-one-out index as "Raw-library leg" above says, using
`yt_dlp.utils.sanitize_filename`, and print each changed pair as `+ <yt_title> => <display>`
or `- ...`, where display is `filename_from_path(path, tidy=False)`, sorted.

**Pass:** the gained list is the table above, nothing is lost, the library-vs-library side
is unchanged, and the raw leg's diff is the block above line for line. The raw leg's 12
losses and 7 wrong gains are expected (Decision 6); don't treat them as a failure. Any other
difference means you stop and report it with the diff. Don't tune the rules.

Then, in its own commit `docs(open-issues): similar-song flag out-of-scope titles`, add one
entry under "Search results (on `dev`)" in `plans/open-issues.md` holding the four
out-of-scope items above (CJK names, `•`, handles as parts, the partner-set threshold on a
small or raw library). Add a Results row here.

**Stop.** Report the commits and the measurement. The review checkpoint comes next. This
is multi-file and touches the Genius fixtures' module, so it is due before landing.

## Executor rules

- No pushing. No landing on `dev`: Ken does that by cherry-pick once the review passes.
- No changes to `genius_query.py` beyond the rename.
- Commit trailer: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Results log

| # | Date | Who | What |
| --- | --- | --- | --- |
| 1 | 2026-11-29 | Opus 5.5 | Spec and prototype measurement (above). |
| 2 | 2026-11-30 | Opus 5.5 | Decision 6: raw-library leg added to the gate; prototype measured on it (titles with a match 214 to 224, pairs +86 / -12; 79/7 gained correct/wrong, 3/9 lost correct/wrong; all wrong gains and losses from the partner-set threshold). |
| 3 | 2026-11-30 | Sonnet 5.5 | Phases 1-2 executed. Commits: `7ee7ca83` (rename `strip_junk_tail`), `904998bb` (separators, 5 tests), `6df9be65` (segment cleanup, 10 tests), `38a123e3` (open-issues entry). Full suite 5258 passed; `test_song_match` + `test_search_routes` + `test_library_tools` 537 passed (522 before + 15 new, none edited); pre-commit clean on the changed files. Measured by `measure.py` (scratchpad, not in the repo) against `1507d29f` on this VM: library `/home/ken/shared-drives/D:/Shared/pikaraoke-songs`, 249 songs; the fixtures hold 283 distinct titles in `gate_g` + `unseen` (the Goal's 273 differs) and 294 distinct IDs. Search side: titles with a library match 111 to 120, matches lost 0, matches gained 10 pairs over 9 titles (the table's seven rows: Aladdin & Jasmine 2 songs, Bohemian Rhapsody 1981, KPop Demon Hunters Golden, All Of Me, Jung Kook Seven, Suit & Tie 3 titles, Threw It on the Ground). Library vs library: 0 changes, whether the index is rebuilt without the song or one index drops the song from the result. Raw leg: videos with a match 214 to 224, pairs gained 86, lost 12; the 98-line sorted diff equals the block above line for line (`diff` of the plan's lines 182-279 against the script's output, trailing spaces stripped: identical). |
| 4 | 2026-11-30 | Opus 5.5 | `/code-review` of `1507d29f..6df9be65` (correctness, simplicity, robustness). Findings: junk+year segment cut to a bare junk word (`Remastered 2009` -> part `remastered`, unrelated remasters match); quote holding a new separator lost (`"Hamilton: My Shot"`); Live and Let Die test cannot fail (NOISE already drops `live`); leading `Ft.` cut (`Ft. Lauderdale`); genius_query docstring silent on song_match; names ending in a year/junk cut short; colon split makes film names parts. Fixed: `02b55728` (year kept after junk only, leading credit kept, test swapped to `Clean Bandit`), `361a6e24` (whole-title quote fallback), `f6ca7a1d` (docstring). The last two findings logged in `plans/open-issues.md` (`c7ec1bd1`). New tests fail on `6df9be65` (3) except the Clean Bandit guard, which fails only on a mid-segment cut. `test_song_match` + `test_search_routes` + `test_library_tools` + `test_genius_query` 584 passed. Rules above amended. Gate not yet re-run. |
| 5 | 2026-11-30 | Sonnet 5.5 | Gate re-run on the review-fixed code: worktree clean at `9c733ba7`, code last changed at `f6ca7a1d`. Same `measure.py` (copied unchanged into a new scratchpad), same library (249 songs, `/home/ken/shared-drives/D:/Shared/pikaraoke-songs`), same fixtures (283 distinct titles, 294 distinct IDs). **Run A, "before" = `1507d29f`:** search side, titles with a library match 111 to 120, matches lost 0, matches gained 10 (the same 10 pairs over 9 titles as row 3); library vs library 0 changes, whether the index is rebuilt without the song or one index drops the song from the result; raw leg, videos with a match 214 to 224, pairs gained 86, lost 12, 98-line sorted diff in `raw_vs_dev.txt`; `diff` of this plan's lines 190-287 against it, trailing spaces stripped, whole and sorted: no differing lines. **Run B, "before" = `6df9be65`** (so the review fixes `02b55728`, `361a6e24`, `f6ca7a1d` alone): search side 120 to 120, lost 0, gained 0; library vs library 0 changes, both ways; raw leg 224 to 224, pairs gained 0, lost 0, `raw_vs_review.txt` holds no pair lines. Outputs are in the session scratchpad (`out_vs_dev.txt`, `out_vs_review.txt`, `raw_vs_dev.txt`, `raw_vs_review.txt`), not the repo. |
| 6 | 2026-11-30 | Opus 5.5 | Judged row 5 against the Phase 2 Pass rule: Run A meets it (search gains are the table's, none lost; library vs library unchanged; raw-leg diff re-checked independently, identical to the block). Run B shows the review fixes move no fixture title, so only their unit tests cover them. Pass rule needs no change; rules heading and prototype note corrected. |
