# Genius preselect guard

Model: Claude Sonnet 5.6 collects and builds; Claude Opus 5.6 reads. Size: Medium.

The search dialog preselects a Genius hit when `genius_query._confident` accepts it. GATE G found
2 wrong in 63, both film or stage. This measures a guard on fresh videos and builds it only if it
earns its cost. Entry: `plans/open-issues/search.md`, "A Genius hit is preselected when...".

## Rulings (Ken, 2026-12-23)

1. Fresh set of about 600 videos: 150 searches, 4 videos each, half film or stage. The halves are
   reported apart.
2. Build a guard only if it withholds 5 or fewer right preselects per wrong one it stops, on the
   fresh videos. Otherwise close the entry unbuilt.
3. Ruled after reading step 2's counts: build N only, not M. N stopped one wrong preselect (46.1)
   and withheld no right one; M stopped none and withheld one right one (89.3).

Assumed, Ken's to overturn: "wrong" means the hit's words are not the words sung in the video, so
another recording with the same words is right. Each guard is judged alone. One that stops no
wrong preselect on the fresh videos is not built.

## The guards, fixed before collection

- **N, named version:** the hit's title has a bracket with "reprise" or "remix" and not all of
  that bracket's words are in the video title.
- **M, middle part:** the video title has three or more dash parts and a middle one, junk words
  aside, is in neither the hit's title or artist line nor the film.

On the 500 frozen titles (342 preselects) N withholds 4 and M withholds 1. That includes both known
wrong ones and `Butter (Hotter Remix)`, which preselects the Megan Thee Stallion remix. A guard on
any bracket the video lacks withholds 28, mostly translations and "Soundtrack Version": ruled out.
These titles shaped the guards, so they don't count toward ruling 2.

## Steps

1. **Collect (Sonnet).** `genius-preselect-guard/collect.py`, adapted from `gate_g/collect.py` on
   `archive/genius_search_accuracy`. Searches are `genius-preselect-guard/searches.tsv`, as written.
   - Keep the first 4 rows whose folded title holds the carried title. Skip videos in the three
     frozen fixture files, in the library, or already kept. Never top up; log shortfalls.
   - Read each with `find_song(channel=, typed=, max_calls=SEARCH_PAGE_CALLS)`.
   - YouTube searches three at a time. Genius one call at a time, 1.5 s apart, backing off 60 s x n:
     it answers 429 after about 90 unpaced calls. Expect about 900 calls, so run it in the
     background, cached so it can resume. `GeniusUnavailable` is a failed call, never "no hits".
   - Commit the script, the cached answers and `sheet.md`: preselected rows only, with title,
     channel, ID, length, hits and which guard fires. No lyric text; description snippets stay in
     `~/probes/genius_preselect_guard/`. Judge nothing.
   - **Guessed (collect):** M is cut as the code that counted the frozen titles cut it, which is
     narrower than its line above: brackets resolved, before the first pipe, no featuring tail,
     none for a title with a quoted song name (`collect.middle_part`; step 3 builds that one).
     Rows are in YouTube's order, not the dialog's official-first order. "In the library" is the
     DB's IDs and the video files'. A Han title gets `/lyrics_search`'s hit filter.
2. **Read (Opus, fresh session).** Mark every preselect right, wrong or unsure in `verdicts.md`,
   without looking at the guard column first. Unsure rows leave every count and are named. Give
   Ken, per half: preselects, wrong ones, and what N and M each stop and withhold.
3. **Build what passes (Sonnet).** In `genius_query.py`: a guarded hit stays first in the list but
   is not preselected. Whether it also stops the ladder is decided here: it does, as today, so no
   query changes. Pin the stopped and withheld rows by name in `test_genius_query.py`, update the
   frozen rows that move, and delete the open-issues entry.

   - **Built:** N only (ruling 3). 46.1 is pinned by name as stopped. On the frozen titles it
     withholds 4: `You Will Be Found (Reprise)`, `Butter`, `Bad Guy (HD)` and Lindsey Stirling's
     `All Of Me`, the last likely a right preselect (not read). `Mamma Mia` stays preselected.
   - **Guessed (build):** N is cut as `collect.named_version` cut it: the bracket's words against
     the whole video title, both folded, "remix" and "reprise" also inside a longer word. 46.1 is
     pinned with its real hit inside its test, not as a fixture row. `collect.py`'s frozen check
     stops on this code: its counts describe the HEAD it ran at.

## Ken's check

Ken reads step 2's counts and the withheld songs before step 3 starts.

## Review (2026-12-23)

`/code-review medium` of `c6668d5b..0678fdfa`: no Critical, no Easy, one Worthwhile, parked.
`geniusSelected` (`library-pages.js`) returns null before it looks for the song's own pick, so a
guarded search leaves a song's own remix or reprise page unticked on Repair and the pick pages.
0 of 263 songs on 2026-12-23. Entry: `plans/open-issues/search.md` on `dev`.
