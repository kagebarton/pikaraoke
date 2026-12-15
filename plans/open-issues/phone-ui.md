# Open issues: Phone and admin web pages

Part of `plans/open-issues.md`; the rules for entries are there.

## Web pages (pre-existing on `dev`)

Found 2026-10-27 during the `queue_hold` manual checks on the Windows box.
Record: `plans/queue-hold.md` on tag `archive/queue_hold`, the manual checks row.

- **Server messages never reach a screen.** `Karaoke.send_notification` emits
  the socket event `notification`, and its only listener was the browser splash
  (`static/js/splash.js`), removed by `367375cc` (2026-06-03). Every
  `events.emit("notification", ...)` since then shows only in the console log:
  added to the queue, download starting or failed, couldn't be processed,
  already in the queue, the per-user limit, library updated. Toasts the pages
  do show come from their own request's answer. Also: nothing emits
  `clear_notification` any more, so `now_playing_notification` stays set after
  the first message and later ones are not even sent. `queue_hold` relies on
  these messages for every case where it drops a held slot. Recommended: own
  small branch off `dev` after `queue_hold` lands (pages listen and toast); not
  ruled. When pages start listening, the refusal from `queue_hold.py:151` must
  reach only the guest who asked, in neutral wording: it names a hidden random pick.
  Triage 2026-12-15: Medium, wave 1 (own short branch).
- **One route still passes `admin=` that the context processor now supplies.**
  `inject_admin` (`routes/admin.py`, on `dev` as `5079f020`) gives
  every page `admin`. `home.py` still passes the same value. Nothing is wrong today: both
  are `is_admin()` in the same request. Drop it when a branch next edits that route. Its
  tests then need `admin_bp` registered and `admin.is_admin` patched; without that,
  `{{ admin | tojson }}` in `home.html` is a 500. Found
  2026-11-23 closing `queue_phone` Phase 3 (an Opus read of the call); record:
  `plans/queue-phone.md` Results log on tag `archive/queue_phone`. Not ruled. `files.py`,
  `info.py` and `queue.py` dropped theirs, with their tests, on `dev` 2026-11-24 (`df3febaf`,
  `81df2907`; from `archive/browse_phone`), and `processing.py` on `dev` 2026-11-28
  (`b29f83e2`, with `test_processing_page.py`'s `get()` changed to match; from
  `archive/processing_phone`).
  Triage 2026-12-15: Small; fold into the next commit that touches `home.py`.

- **On an SPA move the new page shows before its own styles arrive.** `navigateTo`
  (`static/spa-navigation.js`) swaps in the new page's markup first, then waits for
  `loadExternalResources` (which can fetch a stylesheet such as `phone-rows.css`), and only
  then injects the page's inline styles. Until then the new markup wears the old page's
  styles, so on a slow phone's first tap the page jumps once the styles land. Moving the
  style steps ahead of the swap is not two lines: `loadExternalResources` also loads the
  page's scripts, which must not run before the new markup is in. Found 2026-11-30 in the
  `ui_tweaks` review (`1507d29f..474a80d4`, on tag `archive/ui_tweaks`); pre-existing. Not ruled.
  Triage 2026-12-15: parked (cosmetic, and the fix reorders script loading).

- **A failed song stays "needs fix" while its retry runs.** Its state stays `failed` until the
  retry ends, and `_do_enqueue` (`routes/queue.py`) refuses a failed song whatever is running,
  so for the whole retry Queue refuses it and Browse shows the admin "needs
  fix" and hides it from guests; the old Browse showed "processing". Taking a failed song whose
  retry is running as processing (`library_tools.is_busy`) would change both, through
  `QueueHold.add_outcome`. Found by Opus speccing `browse_phone` Phase 1 and again in its
  `/code-review` (finding 4), 2026-11-24; record: `plans/browse-phone.md` "Checked against the
  code" on tag `archive/browse_phone`. Not ruled.
  Triage 2026-12-15: Small, wave 1.

## Processing page: review findings (on `dev`)

From `/code-review high 1da370a9..46469ee9` (2026-11-28); the rest were fixed in `526d37f0`
(on `dev` as `beb4898f`). The range and the Results log are in `plans/processing-phone.md` on
tag `archive/processing_phone`.

- **Song Info and Delete for a file name that isn't UTF-8 reach a path no file has.**
  `_page_rows` (`routes/processing.py`) builds `info_url` and `delete_url` from the path's
  bytes, so the page no longer throws in `encodeURIComponent` and the list no longer freezes.
  But Flask's query decoding hands the route a byte that isn't valid UTF-8 as a literal `%E9`
  (checked 2026-11-28 with the test client), not the byte, so Song Info gets a path that is not
  in the library and sends the admin to Browse with "Song file not found" (a notice since
  `song_info_fold`), and `/files/delete` refuses it with "Song file
  not found" (since `song_info_fold`; before, it flashed "Song deleted" and deleted nothing).
  Since `song_info_fold` Browse's gear opens Song Info, so such a song can't be renamed or
  deleted from the phone at all. `TestSongLinks` only
  checks the link is built, not that a route reads it back. The Library tools lists
  (`songs` in `routes/library.py`) build their Song Info links the same way. Fix shape:
  one helper that turns the query's `%XX` back into bytes with `surrogateescape`, used by
  `library_song` and `delete_file`. It changes how three routes read `song`, and such names
  only come from files put in the library by hand, so not done. Found 2026-11-28 reading
  `beb4898f` after the landing, not by the `/code-review`. Not ruled.
  Triage 2026-12-15: Small, wave 1 (low: hand-placed files only).

## Queue page: review findings (on `dev`)

From `/code-review high 08556079^..de80acd9` (2026-11-21); the rest were fixed in `c00a2821`
(landed on `dev` 2026-11-23 as `d3903850`).

- **BRB ignores a tap until its own refresh is on screen.** Since `c00a2821` the button stays
  locked until a queue fetched after the tap has drawn, so the label is always true; a tap in
  that gap (about one round trip after the colour changes) does nothing. A route that sets
  paused or unpaused, rather than toggling, would need no lock at all: two taps on the same
  label would ask for the same state. Changes the pause route's ruling, so not done.
  Triage 2026-12-15: Small, wave 1, one fix with the timed-out Pause entry: the pause route sets paused or playing instead of toggling (Ken approved reversing the toggle ruling).

## Now Playing remote: review findings (on `dev`)

Landed 2026-11-23 as `997e3dfb`..`c9c3b010`. Found by the `/code-review` of the first five of
those (`997e3dfb`..`26192b06`), 2026-11-21 (findings 3 and 8). Their fixes and the other six
findings are in `9f1ce8d3`; these two were left open (the iPhone pointer-cancel one dropped in
triage 2026-12-15: no iPhone to check it on). Record: `plans/now-playing-remote.md` on
tag `archive/now_playing_remote`, "Review 1"; its "Landing" section maps the branch's hashes to
`dev`'s.

- **Nothing tests Now Playing's script.** The render tests (`test_home_page.py`) check the
  markup only. The steppers' ends, the held-or-sending rule that keeps a push from moving a
  knob under a finger, the transport, the Paused tag and Resume's colour are covered only by
  Playwright scripts outside the repo, so a regression in any of them passes the suite. The
  Phase 1 script (89 assertions, `np_check.py`) and Review 2's (21 assertions,
  `np_review2.py`: the reload after a dropped Key change, the timeout, the seek bar's lock, the
  page hiding mid-drag, Pause held) and Review 3's (22 assertions, `np_review3.py`: a second
  finger lifting mid-drag, the volume knob let go after its request settled, two seeks inside
  the grace, the Paused tag while Pause is out) and Review 4's (19 assertions, `np_review4.py`:
  a second finger on the held control itself, a fresh tap taking over a stranded hold, the
  Paused tag and bars at the tap, no reload while hidden or off-page) are kept untracked at
  `.claude/ui-check/now_playing_remote/` in the main checkout, with `np_app.py`, whose fake now
  drops a Key change between songs and can make a route slow (`delays`, seek included). Review 1's extension (102 assertions at `9f1ce8d3`) was
  lost with its session scratchpad, and Ken let it go. Same gap as the search dialog's entry
  under "Search results (on `dev`)"; closing it needs a JavaScript test setup in the repo, its
  own plan. Not ruled.
  Triage 2026-12-15: parked; one JavaScript test setup plan with the search dialog's entry in `search.md`.

Found by the `/code-review high` of `26192b06..c9c3b010` (Review 2), 2026-11-23. Findings 1, 4, 5
and 7 are fixed in `335d19d1`; finding 3 was dropped; the iPhone
pointer-cancel finding was dropped in triage 2026-12-15 (no iPhone to check it on); this one is
left open.

- **A Key tap just before a song ends can shift the next song.** The tap goes out after a
  300 ms debounce, and `transpose_current` applies to whatever is playing when the request
  arrives, so a tap in a song's last moments transposes the next singer's song. The knob then
  agrees, because the reload shows the server's new value. Fix: the request names its song
  (`/transpose/<semitones>?song=...`) and the server drops it when that song is no longer
  playing, plus route and `Karaoke.transpose_current` tests. Whether Original vocals carries
  to the next song the same way was not checked. Not ruled.
  Triage 2026-12-15: Small, wave 1.

Found by the `/code-review high` of `4d23ac25..335d19d1` (Review 3), 2026-11-23. Findings 1, 3,
4, 5, 7 and 8 are fixed in `5c9888bd`, checked in Chromium by `np_review3.py` (all
22 pass; 13 fail on `335d19d1`); the reload-order finding was dropped in triage 2026-12-15
(it needs two answers out of order within a second); this one is left open.

- **A timed-out Pause can be tapped twice.** `/pause` toggles. When its request times out
  (5 s), the page lets go and reloads, but the server may still be handling it, so the button
  shows the old state until the late push. A second tap in that window toggles again, leaving
  playback where it started. Needs a server too slow to handle a pause in 5 s. The route that
  sets paused or playing rather than toggling, raised under "Queue page: review findings"
  (BRB), closes this too. Not ruled.
  Triage 2026-12-15: Small, wave 1, fixed with the BRB entry above.

Found by the `/code-review high` of `442269f6..5c9888bd` (Review 4), 2026-11-23. Findings 2, 3
and 7 are fixed in `9ccdc8b5`, checked in Chromium by `np_review4.py` (all 19 pass; 8 fail on
`5c9888bd`; Reviews 2-3 and Phase 1's scripts still pass). Finding 6 (a touch that never
ends) went with the iPhone entry, dropped in triage 2026-12-15. Dropped: 1 (the seek's reload snapping the bar back: real mpv reports the new
position within a few ms of the seek, measured on a library song), 4 (a spare reload on most
releases, its answer discarded) and 5 (a zero-delay timer on every send).
