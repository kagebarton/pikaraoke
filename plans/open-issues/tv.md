# Open issues: TV screens

Part of `plans/open-issues.md`; the rules for entries are there.

## TV screens (on `dev`)

Landed on `dev` 2026-11-29 (`a53ca6b3`..`be0af289`, sixteen code commits as copies, then the
six open-issues commits as `17af9173`..`5fe32977`; 5243 passed). Retired as
`archive/tv_screens`: the plan, its Results log and the design canvases are on the tag, and its
"Landing" section maps the branch's hashes, which the entries below still cite, to `dev`'s.

- **A failed overlay send is never retried.** `OverlayManager.render_frame` and `_apply_qr`
  record the text and the QR placement as sent whether or not the mpv call worked:
  `osd_overlay` and `send_qr_bitmap` go through `_safe`, which logs and returns None, and
  `send_qr_bitmap` also returns early, silently, when `qrcode_mpv.png` is missing. One failed
  send leaves the TV blank until the text next changes (up to a minute while idle, when only
  the clock moves), or with no QR until a resize. Already so before the branch (the old
  `_last_sent = desired`). Fix shape: the mpv calls return success and the manager records a
  send only when it worked. Not seen. Record: `/code-review` of `5cbd22d8..e25398ee`,
  finding 2.
  Triage 2026-12-15: Small, wave 2.
- **Every overlay frame re-reads `config.ini` six times.** `build_overlay_state` calls
  `get_or_default` / `get_number` for `hide_url`, `hide_now_playing_overlay`, `hide_clock`,
  `overlay_scale`, `overlay_margin` and `song_countdown`, and since `96e1dec0` each read holds
  the preference lock. At the 50 ms cadence (a countdown, the settings row, and Phase 5's
  fades) that is about 120 file reads a second, and a `set()` from a request thread waits
  behind them. Fix shape: `PreferenceManager` caches the parsed file, reloaded on `set()` or a
  changed mtime; it touches every preference read in the app, so on its own branch now that
  `tv_screens` has landed. Bring it forward if a save from the phone lags at the TV (Ken saw
  none in Phase 6). Not seen. Record: `/code-review` of `96e1dec0^..976ee290`, finding 6 (its cadence half was fixed
  in `68315644`).
  Random well-known songs add two more read sites: `Karaoke._count_down` reads `random_hide` on
  every 0.1 s poll, and `QueueManager.already_queued_message` reads it with the queue lock held
  (from `enqueue`, once per song a deal adds, and `QueueHold._on_song_downloaded`), the stall
  `toggle_pause_user`'s comment says to avoid. The same cache fixes both. Also: `get` catches
  only `NoOptionError` and `ValueError`, so a hand edit that breaks the file's syntax
  (`DuplicateOptionError`, `MissingSectionHeaderError`) raises from every read, and from
  `_count_down` that ends the run loop (`run()` catches only `KeyboardInterrupt`). The cache
  would keep the last good parse. Record: `/code-review` of `7d491fb7..71c6eeda`, findings 5
  and 6.
  Triage 2026-12-15: Medium, wave 2 (own branch: the cache touches every preference read; also stops a hand-broken `config.ini` ending the run loop).
