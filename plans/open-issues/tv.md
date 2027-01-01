# Open issues: TV screens

Part of `plans/open-issues.md`; the rules for entries are there.

## TV screens (on `Dev2027`)

Landed on `dev` 2026-11-29 (`a53ca6b3`..`be0af289`, sixteen code commits as copies, then the
six open-issues commits as `17af9173`..`5fe32977`; 5243 passed). Retired as
`archive/tv_screens`: the plan, its Results log and the design canvases are on the tag, and its
"Landing" section maps the branch's hashes, which the entries below still cite, to `dev`'s.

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
  `toggle_pause_user`'s comment says to avoid. The same cache fixes both. Record: `/code-review`
  of `7d491fb7..71c6eeda`, finding 5.
  Triage 2026-12-15: Medium, wave 2 (own branch: the cache touches every preference read).
  Ken 2026-12-22: the cache only if the faster reels need it on the TV box (one frame's six reads
  took 0.7 ms on the VM). Reels checked on the TV 2026-12-22: more than acceptable, so they do not
  need it.
- **Cable and Wi-Fi on different networks: code 2 opens the cable's address.** With the laptop on
  both, the Wi-Fi code joins a guest to the Wi-Fi network, but the remote's code can carry the
  cable's address, which a phone there cannot reach. Fix shape: while the Wi-Fi code is on, use
  the Wi-Fi device's own IPv4 for the remote's address. Not seen. Record: `/code-review medium`
  of `wifi_qr` (2027-01-01); plan `plans/wifi-qr.md` on tag `archive/wifi_qr`.
