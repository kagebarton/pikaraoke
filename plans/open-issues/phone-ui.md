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

- **On an SPA move the new page shows before its own styles arrive.** `navigateTo`
  (`static/spa-navigation.js`) swaps in the new page's markup first, then waits for
  `loadExternalResources` (which can fetch a stylesheet such as `phone-rows.css`), and only
  then injects the page's inline styles. Until then the new markup wears the old page's
  styles, so on a slow phone's first tap the page jumps once the styles land. Moving the
  style steps ahead of the swap is not two lines: `loadExternalResources` also loads the
  page's scripts, which must not run before the new markup is in. Found 2026-11-30 in the
  `ui_tweaks` review (`1507d29f..474a80d4`, on tag `archive/ui_tweaks`); pre-existing. Not ruled.

- **A failed song stays "needs fix" while its retry runs.** Its state stays `failed` until the
  retry ends, and `_do_enqueue` (`routes/queue.py`) refuses a failed song whatever is running,
  so for the whole retry Queue refuses it and Browse shows the admin "needs
  fix" and hides it from guests; the old Browse showed "processing". Taking a failed song whose
  retry is running as processing (`library_tools.is_busy`) would change both, through
  `QueueHold.add_outcome`. Found by Opus speccing `browse_phone` Phase 1 and again in its
  `/code-review` (finding 4), 2026-11-24; record: `plans/browse-phone.md` "Checked against the
  code" on tag `archive/browse_phone`. Not ruled.

## Processing page: review findings (on `dev`)

From `/code-review high 1da370a9..46469ee9` (2026-11-28); the rest were fixed in `526d37f0`
(on `dev` as `beb4898f`). The range and the Results log are in `plans/processing-phone.md` on
tag `archive/processing_phone`.

- **Opening a job row by keyboard drops focus to the top of the page.** The open flag is part
  of a row's state key, so `syncList` replaces the whole row element, chevron included, and the
  Now card's `$now.html(...)` does the same. A keyboard or screen-reader user who presses Enter
  on a chevron lands on the document body, and the next Tab starts from the top. Fix shape:
  toggle `is-open`, `aria-expanded` and the detail in place, or put focus back on the new
  row's chevron after the rebuild. It touches how the list redraws, so not done in the review
  fixes. Not ruled.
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

## Queue page: review findings (on `dev`)

From `/code-review high 08556079^..de80acd9` (2026-11-21); the rest were fixed in `c00a2821`
(landed on `dev` 2026-11-23 as `d3903850`).

- **"Up next · N songs" has two plural forms only.** The page picks the singular or plural
  string with `place === 1`, because it counts the rows itself. Languages with more forms
  (Polish, Russian) get the wrong one. Matters only once such a catalog ships; the fix is a
  plural rule on the page (or the count from the server through `ngettext`).
- **BRB ignores a tap until its own refresh is on screen.** Since `c00a2821` the button stays
  locked until a queue fetched after the tap has drawn, so the label is always true; a tap in
  that gap (about one round trip after the colour changes) does nothing. A route that sets
  paused or unpaused, rather than toggling, would need no lock at all: two taps on the same
  label would ask for the same state. Changes the pause route's ruling, so not done.

## Now Playing remote: review findings (on `dev`)

Landed 2026-11-23 as `997e3dfb`..`c9c3b010`. Found by the `/code-review` of the first five of
those (`997e3dfb`..`26192b06`), 2026-11-21 (findings 3 and 8). Their fixes and the other six
findings are in `9f1ce8d3`; these two were left open. Record: `plans/now-playing-remote.md` on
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

Found by the `/code-review high` of `26192b06..c9c3b010` (Review 2), 2026-11-23. Findings 1, 4, 5
and 7 are fixed in `335d19d1`; finding 3 was dropped (below); these two were left open.

- **An early pointer cancel may let go of a control mid-drag (iPhone, not checked).** Was "A
  release anywhere lets go of every stepper". Its second-finger half is fixed in `5c9888bd` (Review 3, below):
  a control is held by the pointer that pressed it, and only that pointer's `pointerup` or
  `pointercancel` lets go. Left: if iPhone Safari cancels the pointer early in every slider
  drag, Key, Subtitle delay, Original vocals and (since `335d19d1`) the seek bar are let go at
  that cancel and unprotected for the rest of every iPhone drag. The first three send only on
  `change`, so the held mark is all that protects them; the seek bar used to lock on `input`,
  which a cancel did not undo. Not checked (no iPhone on hand); the first step is logging the
  pointer events of one Key drag on an iPhone. Marking the controls busy from their first
  `input` covers it, but needs another way to let go when a drag ends where it began, since no
  `change` fires then (the seek bar's old bug). Dropped with it (Review 2 finding 3): a push
  landing between letting go and `change`. Browsers fire both from the same input event, so no
  push fits between them; recheck if the iPhone log shows otherwise. The same log answers the
  opposite case (Review 4 finding 6): a touch that ends with no `pointerup` or `pointercancel`
  leaves its control held, ignoring pushes, until a fresh tap on that same control (which takes
  over the hold since `9ccdc8b5`) or the page hiding. No browser is known to do this. Not ruled.
- **A Key tap just before a song ends can shift the next song.** The tap goes out after a
  300 ms debounce, and `transpose_current` applies to whatever is playing when the request
  arrives, so a tap in a song's last moments transposes the next singer's song. The knob then
  agrees, because the reload shows the server's new value. Fix: the request names its song
  (`/transpose/<semitones>?song=...`) and the server drops it when that song is no longer
  playing, plus route and `Karaoke.transpose_current` tests. Whether Original vocals carries
  to the next song the same way was not checked. Not ruled.

Found by the `/code-review high` of `4d23ac25..335d19d1` (Review 3), 2026-11-23. Findings 1, 3,
4, 5, 7 and 8 are fixed in `5c9888bd`, checked in Chromium by `np_review3.py` (all
22 pass; 13 fail on `335d19d1`); these two were left open.

- **A reload's answer can land after a newer state.** The page reloads the state when a
  control's request settles or a held control is let go, and applies the answer whenever it
  arrives, even if a newer push or reload got there first. Reloads and pushes travel on separate
  connections, so their order is not guaranteed. Example: two Pause taps, and the first tap's
  reload answers after the second's: the button sticks on Resume while the song plays, until
  the next push, and a tap then pauses it. Rare on a LAN (the older reload must outlast a whole
  later request and its reload). A page-only guard (number the reloads, drop an answer older
  than one already applied) covers reload against reload, not push against reload; that needs
  the server to number each state it sends, reload and push alike, so the page drops anything
  older than what it shows. Not ruled.
- **A timed-out Pause can be tapped twice.** `/pause` toggles. When its request times out
  (5 s), the page lets go and reloads, but the server may still be handling it, so the button
  shows the old state until the late push. A second tap in that window toggles again, leaving
  playback where it started. Needs a server too slow to handle a pause in 5 s. The route that
  sets paused or playing rather than toggling, raised under "Queue page: review findings"
  (BRB), closes this too. Not ruled.

Found by the `/code-review high` of `442269f6..5c9888bd` (Review 4), 2026-11-23. Findings 2, 3
and 7 are fixed in `9ccdc8b5`, checked in Chromium by `np_review4.py` (all 19 pass; 8 fail on
`5c9888bd`; Reviews 2-3 and Phase 1's scripts still pass). Finding 6 is noted under the iPhone
entry above. Dropped: 1 (the seek's reload snapping the bar back: real mpv reports the new
position within a few ms of the seek, measured on a library song), 4 (a spare reload on most
releases, its answer discarded) and 5 (a zero-delay timer on every send).
