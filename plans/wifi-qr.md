# Wi-Fi join code on the TV

Model: Claude Sonnet 5.6. Size: Medium (one small polling thread). Branch `wifi_qr`, cut from `Dev2027` at `1f184613`. Every code commit ends `Feature: wifi_qr`.

Guests need the host's Wi-Fi before the remote's QR code is any use. The corner QR takes turns: join the Wi-Fi, then open the remote. This does not fix the Android 17 block (`plans/open-issues/future.md`).

## Rulings (Ken, 2027-01-01)

- Never two QR codes on screen: one place, two codes, 15 s each, during songs as well as between them.
- An admin switch turns it on and off by hand, with no timer. It is remembered across restarts.
- Label only: no network name and no password as text.
- Both codes and the address on the TV follow the network when the laptop changes Wi-Fi.

## Assumed (Ken can overrule)

- The switch is off until first turned on. With it off, the TV looks as it does today, without a label.
- The codes crossfade over 0.6 s; a code that appears, hides, moves or resizes does so at once. Two boxes under the code, 4 px down and 2 px apart, no numbers: the top one (white) names the code that is up, the lower one (40% black) the other. The boxes stay solid and only their words dissolve. (Ken, 2027-01-01, from https://claude.ai/artifact/9fVGmc3FBJPLndUfstiXNs; replaces the instant swap and one numbered label.)
- The boxes may overlap the between-songs column at large margins and scales.
- "Hide the URL and QR code" hides both codes and the labels.
- No Wi-Fi code for a wired-only laptop, a login-per-person network, or a password that can't be read: the remote's code stays up alone, unlabelled.
- While the codes rotate, the empty screen says "Join the Wi-Fi, then scan the code to add a song."
- `--url` still wins over the detected address.

## Commits

1. **The address follows the network.**
   - A daemon thread started by `run()` and ended by `stop()` checks every 5 s, off the overlay and playback threads.
   - It calls `get_ip()`, not `get_url()` (which can block 30 s on a Pi). On `127.0.0.1` or an error it keeps the last good address.
   - On a change, update `k.url` and the controller's server URL from one source of truth, and wake the overlay.
   - `_apply_qr` compares only placement today: it must also redraw when the code's content changes. Make the QR image from the text being shown, in place of the one-time `_generate_qr` file.
2. **The Wi-Fi code.**
   - New `lib/wifi.py`, `current_wifi()`: `nmcli` with list arguments, a timeout and `-e no`, one field per call. Find the connected Wi-Fi device, then its connection by UUID; read the SSID from the connection, not its display name.
   - QR text `WIFI:T:WPA;S:...;P:...;;`, with `\ ; , : "` escaped; `T:nopass` for open networks, `H:true` for hidden ones. WPA-PSK and SAE are both `WPA`. Anything else returns None.
   - The thread from commit 1 reads it only while the switch is on.
   - The password must never reach a log, an API response or a page. `log_settings_to_debug` dumps `vars(k)`, so keep it off `Karaoke` and give its dataclass field `repr=False`.
   - Preference `show_wifi_qr`, default False, in `_OVERLAY_PREFS`; checkbox "Show a Wi-Fi code" beside the QR one on the Info page, with a note: it takes turns with the remote's code, and anyone who can see the TV can join.
   - `build_overlay_state` picks the code from the monotonic clock, so layers stay a pure function of the state. The label is a corner layer that scales with the overlay.
   - At scale 1.0 the label must end above the between-songs column (y 260). The QR already runs into that column at large scales; don't solve that here.

Tests ride with each commit: nmcli parsing (mocked), escaping, no password in the logs, address change and network drop, rotation, every fallback above, redraw on content change.

## How Ken checks it

1. Switch on: the codes swap every 15 s, between songs and during one. Is the movement fine while singing?
2. A phone that is not on the Wi-Fi joins with code 1, then opens the remote with code 2.
3. Move the laptop to another network (a phone hotspot will do): both codes and the address change within about 10 s.
4. Switch off: the TV looks as it did before.

Then one `/code-review medium` by Opus in a fresh session, and landing by Sonnet, which also removes the entry from `plans/open-issues/future.md`.

## Built (2027-01-01, Sonnet)

Commits `17ed8001` (address) and the `feat: a Wi-Fi join code` commit after it. Suite 6834. ui-check on the Info page: the switch saves, survives a reload and reads this laptop's real network; the password is in neither the page, the log nor config.ini. The TV layout is covered by unit tests only.

Guessed, where the plan was silent:

- The controller's own copy of the URL is gone; `k.url` is the only one and the overlay asks for it each frame.
- The label pill is as wide as the code, its words in Bold 28.
- The empty screen says the plan's sentence as written, without "The queue is empty."
- An "enhanced open" (OWE) network gets no code.
- `get_ip` runs every 5 s now, so its "selected interface" debug line is gone and its fallback warning is debug.
- After the switch is turned on, the Wi-Fi code can take up to 20 s to appear (5 s look, then its turn).

## Review (2027-01-01)

`/code-review medium` of the branch at `016d5f9a`.

- Fixed in `5ab78fc8`: the QR bitmap file, which can hold the Wi-Fi password, stayed on disk; the address-change log line printed the `--url` override instead of the new address.
- Logged in `plans/open-issues/tv.md`: cable and Wi-Fi on different networks.

Suite 6835.

## Built: crossfade and stacked labels (2027-01-01, Sonnet)

Done from Ken's TV look (Small, one commit). The words dissolve only when the turn changes: a new address or network crossfades the code and leaves the words. A failed send during a crossfade ends it and sends the new code whole.

Not seen on the TV. Next: Ken's TV check, then the four checks above.

## Ken's checks (2027-01-01)

Ken ran all four checks of "How Ken checks it" on 2027-01-01, the network change with a phone hotspot. All passed.
