Model: Claude Sonnet 5.5 (executor, Phases 1-2). Author: Claude Opus 5.5, 2026-11-29.

# Similar-song flag: clean titles the way Genius matching does

**Status: spec written 2026-11-29, prototype measured (below). No code yet. Next: Phase 1,
Sonnet.**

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

Out of scope, so Phase 2 proposes `plans/open-issues.md` entries for them:

- CJK song names. `_normalize` folds to ASCII, so `Beyond - 海闊天空 (Boundless Oceans, Vast
  Skies)` keeps only `beyond`: the CJK title vanishes and the English one sits in a dropped
  bracket. Such songs never match by song name.
- The `•` separator (`Eminem - Lose Yourself • LIVE • The 92nd Academy Awards`). Genius does
  not split on it either.
- Hashtags and handles stay as parts (`@disneykids`). This is harmless: they become common
  parts and are ignored. `test_yt_dlp_underscore_separator` pins it.

## The rules (source of truth; the prototype below meets them)

In `parse_title`, after NFKC and the bracket drop:

- **Split** on the existing separators, plus a run of them (`||`, `--`), plus `│` / `┃`
  with or without spaces, plus ` // `, plus a colon that follows a non-space and is
  followed by a space (`Hunters: Golden`, `Beat Saber: I Just Can't Wait`). A time like
  `3:16` does not split.
- **Quotes**: unchanged, found on the raw segments.
- **Segment path only**, before `_normalize`, repeated until nothing changes:
  1. cut `FEAT` to the segment's end (`ft. X`, `feat. X`, `featuring X`, `w/ X`);
  2. `strip_junk_tail` (genius's rule: trailing junk words go when at least one is strong
     or is `scene` / `clip`; a segment that is only junk stays as it is);
  3. drop a trailing 19xx/20xx year that follows other text (`Bohemian Rhapsody 1981`).
     A segment that is only a year stays (`Prince - 1999`).

Prototype (scratch; the code may be restructured freely while the rules hold):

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
same two directions. The script is below; put it in the scratchpad, not the repo.

```python
# run from the worktree root with the pik env: python <scratchpad>/measure.py <old-commit>
# Prints matches gained (+) and lost (-) per search title, and library-vs-library changes.
# "before" = song_match.py at dev 1507d29f loaded via `git show`, "after" = the working tree.
```

Write it to: load `song_match.py` from `git show 1507d29f:pikaraoke/lib/song_match.py` as a
second module; collect the library like `library_scanner._walk_disk`, skipping the sidecar
folders (`alignment_debug backups regen_backups subtitles karaoke lyrics vocal nonvocal
dereverb`); match each fixture `yt_title` with `similar_songs`; match each library song's
`SongManager.filename_from_path(p, tidy=False)` against the index minus itself.

**Pass:** the gained list is the table above, nothing is lost, and the library-vs-library
side is unchanged. Any difference means you stop and report it with the diff. Don't tune
the rules.

Then, in its own commit `docs(open-issues): similar-song flag out-of-scope titles`, add one
entry under "Search results (on `dev`)" in `plans/open-issues.md` holding the three
out-of-scope items above (CJK names, `•`, handles as parts). Add a Results row here.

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
