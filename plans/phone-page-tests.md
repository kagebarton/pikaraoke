# Browser tests for the phone pages

Model: Claude Sonnet 5.6 builds; Claude Opus 5.6 reviews. Size: Medium.

Nothing in the suite runs the phone pages' scripts. The Playwright scripts under
`.claude/ui-check/` are untracked and have drifted: on 2026-12-23 every Pause check failed because
the fake has no `set_paused`, and the Processing page answered 500 on a `MagicMock` it could not
serialise. Neither is an app bug. Closes the "Nothing tests..." entries in `phone-ui.md` and
`search.md`.

## Rulings (Ken, 2026-12-23)

1. Pages: Now Playing, the search dialog, the playlist page's Find official, and Processing.
2. They run in the normal `pytest -q`. A machine without the test browser skips them with a message
   that says how to install it.

Assumed, Ken's to overturn: Chromium only, at phone size; at most 60 s added to the suite; one test
per rule, not a port of every old assertion; no screenshots and no checks of looks.

## Shape

- `tests/browser/`, using Playwright's Python API (1.61 is already in env `pik`). Add `playwright`
  to both dev lists in `pyproject.toml`. Leave `uv.lock` alone: it is Ken's.
- The real Flask and Socket.IO app runs in a subprocess on a free port, with a temp home and
  library and no network. Real: routes, templates, `EventSystem`, `PreferenceManager`,
  `SingerRegistry`, `QueueManager`, `PipelineTracker`. Fake: playback, downloads and jobs.
- **Fakes come from the real classes** (`create_autospec`), so a renamed method fails loudly. An
  attribute a page reads that the fake lacks is an error, never a silent `MagicMock`.
- Slow, failed and late answers are made in the browser with `page.route`, not with server delays.
- Wait on conditions, never on fixed sleeps, except where the rule is "nothing happens".
- Every test also fails on an uncaught page error.

## Commits

Each commit's tests are shown to fail once, by breaking the rule they guard, before it lands.

1. **Harness and Now Playing.** A push never moves a held or sending control; a second finger does
   not release it; a fresh tap takes over a stranded hold; the control reloads once its request
   settles; steppers stop at their ends; Pause sends one request and shows Paused at the tap, and a
   stale push does not undo it; no reload while hidden or off the page.
   Source: `.claude/ui-check/now_playing_remote/np_*.py`.
2. **Search dialog.** Late answers are dropped after a close and after an in-app page move; a
   preselect is selected, and with none the list opens on "Choose the lyrics" with Queue off; the
   list stays locked after Queue; a failed send says so and unlocks; the Queue label follows the
   "Add to queue" box; a video that will not play says so and lyrics can still be picked.
3. **Find official.** Use swaps the row and Undo restores it, left out again if it was; Skip; "none"
   and "failed" can be searched again; an answer from before a new Check is dropped.
4. **Processing.** A row moves through waiting, running, done and failed on pushes; Retry, Cancel
   and Clear send one request each; an open row stays open across a redraw; a guest gets no admin
   buttons; the Library tools tab opens from its link.
   Source: `.claude/ui-check/processing_phone/pr_*.py`.
5. **Open issues.** Delete both entries. Leave the old `.claude/ui-check/` scripts for Ken to delete.

## Ken's check

None by eye. The build ends with the suite's count and time, before and after. Then one
`/code-review medium` by Opus in a fresh session, and landing.

## Review (2026-12-23)

`/code-review medium`: one finding, Easy, fixed.

- `tests/browser/test_find_official.py`, `test_a_check_overtaken_by_a_new_one_is_dropped`: the
  `.pl-item` count waited for nothing, because the old rows stay hidden in the page. It now waits
  for `#pl-result` to be visible. With the failed-check `seq` guard removed from `playlist.html`
  the test fails ("The old link failed." shows); with it back, the full suite gives 6687 passed
  in 131 s.
