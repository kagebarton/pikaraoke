Model: Claude Sonnet 5.5

# Info page restyle: build plan

Branch `info_restyle`. Plan written 2026-12-07 (Opus 5.5) against `dev` at `63cb97f4`.

Spec, in order of authority:

1. The mockup board, ratified by Ken: https://claude.ai/artifact/2WbyiT5WWsewLXYbfVqYfX (slug
   `0c3b438b-9bfa-40f7-bfc6-e998f703f116`). Boards `InfoSettingsNumbers`, `InfoSystem`,
   `InfoPower` (interactive), `InfoGuest`, and the canvas note beside them.
2. `plans/info-restyle-decisions.md`: Ken's rulings. Nothing under "Ruled by Ken" or "Consistency
   pass" is reopened here. Where the board and that file differ, the board wins.
3. The Phone UI reference canvas (https://claude.ai/artifact/RLxbcwiEeprw1MfaspcMkL) and the
   2026-11-18 phone-page rulings (`git show 833f5931^:plans/open-issues.md`, section "Phone pages:
   one look", items 1-16: colour meanings, the `#434d4e` grey fill, the disabled look).

Ken's answers to the plan's open questions go in section 0 before the first code commit.

## 0. Before building

**Rebased onto `dev` `1aa2a1eb` (2026-12-08), clean: the branch adds only `plans/`.** The 20
`dev` commits since the cut changed exactly the files commit 1 edits: `processing.html`,
`song_info.html`, `playlist.html` (its v2 restyle and Find official) and `phone-rows.css` (the
state strip); read them as they are now, not as the cut had them. `info.html`, `info_tip.html`,
`info-tip.css`, `library-pages.css`, `routes/info.py` and `tests/unit/test_info_routes.py` are
unchanged since the cut. Push `dev` before force-pushing this branch
(`git push --force-with-lease gh-ssh info_restyle`), or the branch carries unpushed `dev` commits.

**The config-key fixes are on `dev`** (ruled 2026-12-08; landed as `48164821` and `1aa2a1eb`), so
the rebase brings them in: Processing's title comes from `get_site_name()`, and quitting deletes only a temp folder
PiKaraoke owns (a custom Temporary files folder gets a `pikaraoke-tmp` subfolder). C7's Quit,
Reboot and Shut down run that cleanup (`admin.delayed_halt`), so C7 must not be built without it.

**Open questions (answered 2026-12-08):**

| # | Question | Recommendation | Ken's answer |
|---|---|---|---|
| Q1 | Share button: the app is served over plain `http://<LAN IP>`, and browsers offer `navigator.share` only on secure origins (HTTPS or localhost). Over the LAN it would be hidden on every phone. Keep it (hidden unless supported) or drop it? | Drop it; Copy link takes the full width. A long press on the teal link already gives the phone's own Share menu. | Drop (2026-12-08). |
| Q2 | Sharing Song Info's tiles and key/value card with Info: Song Info draws them in the page box's own grey (`#343c3d` on `#343c3d`), so they vanish into the box, and labels them in `#8c9b9d`. The board uses `#282f2f` cards and `#b5bfc0` labels. Shared, Song Info takes the board's values. | Share them; Song Info's cards and labels change with Info (the same contrast reasons apply there). | Share (2026-12-08). |
| Q3 | System tiles need numbers, but `/info/stats` returns finished sentences ("412.3GB free / 500GB total ( 61% )"). Change its answer to numbers (a route change). And measure the song folder's disk instead of `/`? | Yes to both: the disk tile is about the songs, and the song folder may be on another disk. | Yes to both (2026-12-08). |
| Q4 | Clear preferences deletes the whole `[USERPREFERENCES]` section of `config.ini`, which also holds `admin_password` and `download_path` (`PreferenceManager.clear`). After the next restart every guest is admin, and a song folder set in the config falls back to the default. Already on `dev`. Fix here, or log it? | Fix here as its own commit, before the Power tab, so that the Preferences (i) ("Puts every setting back to its default") is true. | Fix here (C6). First answered "log"; reversed 2026-12-08, since an honest confirm without C6 would have to explain a password loss that waits for a restart. |

If Ken reverses an answer, change the affected commit before building it: Q1 "keep Share" adds
the button in C2 (hidden unless `window.isSecureContext && navigator.share`; ignore `AbortError`);
Q2 "keep Song Info" means Info copies the tile and card rules instead (a second copy); Q3 "no"
keeps the route and parses nothing (tiles show the old sentences); Q4 "log" drops C6 and adds an
`open-issues.md` entry.

## 1. Scope and success criteria

Restyle and regroup `/info` (`pikaraoke/templates/info.html`) to the board. Delete the QR image
and the server code that only it used. Extract the styles Info shares with other pages into the
shared stylesheets. Regenerate the catalogs once, at the end.

Not in scope: the TV overlay's own QR (`mpv_controller._generate_qr`), the nav bar, any new
setting, the `/logo` and `/info/audio_devices` routes (both have no page user; see "Seen, not
touched").

### Done, on a phone (390 and 360 px wide, Chrome on Android)

- **Everyone** sees the v2 frame (nav bar, page box, 32 px "Information") and the share card:
  "Join <site name> at", the URL large and teal, Copy link (full width per Q1). Copy works over the
  LAN address, not only on localhost, and says so in a toast.
- **A guest** (admin password set, not logged in) sees only that and the Admin card: "Admin
  password", the field, a grey Log in. No tabs, no settings markup in the page source.
- **The admin** sees three tabs under the share card: Settings (open on load), System, Power.
- **Settings:** five pills (Audio, Subtitles, Display, Queue, Advanced), Audio chosen on load. Each
  setting is one row: a short label, an (i) for the long explanation, the control on the right
  (44 px number box, select, or checkbox in the number boxes' column; text fields stacked under
  their label). Target loudness sits under Normalize audio volume, indented, faded and disabled
  while Normalize is off. Saving is unchanged: one second after the last change, with the success
  or failure toast; checkboxes save at once.
- **System:** CPU, Disk (with free space) and Memory tiles, filled when the tab first opens; a
  versions card; Update yt-dlp as a run card whose grey line is the installed version; on a Pi, an
  Expand filesystem card.
- **Power:** Quit, Reboot, Shut down in one row of red outline buttons (Reboot and Shut down on
  Linux and Pi only, as today); Clear preferences, one full-width red outline button; Admin with
  Log out (only when a password is set). Every destructive action confirms inside its card (red
  action first, then Cancel). No browser confirm box anywhere on the page.
- No horizontal scroll at 360 px. Every control at least 44 px tall.

### Done, at a desk (1280 px wide)

- The same page in `base.html`'s 900 px container; no separate desktop layout. Rows stretch,
  label left and control right; tiles stay three across; pills fit on one line.
- (i) notes open on hover. Tab reaches the tabs, pills and every control in order; Enter in a
  number box saves (it fires `change`).

### Done, in the code

- No `/qrcode` route, no `Karaoke.qr_code_path` or `generate_qr_code`.
- No `window.confirm` in `info.html`. No inline `<style>` inside `{% block content %}`.
- Each style Info shares with another page has one source.
- Every visible string goes through gettext with a `MSG:` comment, the Genius token, temp folder
  and FFmpeg notes included. Catalogs regenerated in the last commit.
- Tests pass: `/home/ken/miniconda3/envs/pik/bin/python -m pytest`. Pre-commit clean on the
  changed files.

### Route changes (the decisions file expected none)

| Route | Change | Commit |
|---|---|---|
| `/qrcode` (`routes/images.py`) | Deleted, with `Karaoke.qr_code_path` and `generate_qr_code` | C2 |
| `/info/stats` (`routes/info.py`) | Answers numbers, not sentences; disk of the song folder (Q3); specific exceptions in place of the bare `except:` | C5 |
| `/info` (`routes/info.py`) | Drops the unused `cpu=None, memory=None, disk=None` | C5 |
| `/clear_preferences` | No change to the route; `PreferenceManager.clear` keeps the hidden settings (Q4) | C6 |

The admin routes (`/quit`, `/reboot`, `/shutdown`, `/update_ytdl`, `/expand_fs`, `/logout`,
`/auth`) and `/change_preferences` stay as they are. All are GETs (`/auth` a POST form);
`spa-navigation.js` already excludes them from SPA moves by path.

## 2. What the code shows (the plan rests on these)

- **`rp-card` is not part of this.** It is already in `library-pages.css` and is Repair's notice
  card; Info draws nothing like it.
- **What Info borrows comes from two pages**, not only Song Info:
  - From Song Info (`song_info.html`, inline): tabs `.si-tabs`, tiles `.si-tiles/.si-tile/
    .si-value`, key/value card `.si-card/.si-row/.si-key/.si-val`. One copy today; Info makes two.
  - From Processing (`processing.html`, inline): section label `.pr-sec` (Add playlist's `.pl-sec`
    is a second copy, so Info makes three), pills `.pr-pill` (rule shared with `.pr-chip`), run card
    `.pr-run` (`.pr-run-line`, `.is-stacked`, `.pr-confirm`, `.pr-buttons`), action buttons `.pr-btn`
    with `.is-outline` and `.is-delete`. The run card's text is phone-rows.css's
    `.sr-main/.sr-title/.sr-sub`, already shared.
  - Processing loads `phone-rows.css`, not `library-pages.css`; Song Info loads
    `library-pages.css`, not `phone-rows.css`; Add playlist loads both.
  - Processing's Force sync card (`#pr-force`, `#pr-force-confirm`) is exactly the Power tab's
    pattern: run card, red outline button, a confirm that opens in the card.
- **SPA navigation keeps a stylesheet loaded once fetched** (`loadExternalResources`), so a shared
  rule must only match markup its own pages carry. The page's inline `<style>` is swapped per page.
  The current `<style>` sits in `{% block content %}`; it moves to `{% block styles %}`.
- **The page script re-runs on every SPA visit.** Handlers bound on elements inside `.box` are
  cleared by `cleanupOldPage` (`$('.box').off()`). A `window` listener would stack up: don't add one.
- **The QR image's only user is `info.html:144`.** `Karaoke.generate_qr_code` (called once in
  `__init__`) writes `qrcode.png` for that route alone. The TV overlay draws its own
  (`mpv_controller._generate_qr`, `qrcode_mpv.png`). The test file stubs `images.qrcode`.
- **Restart notes are still true.** The audio device is read at mpv start, the Genius client is
  built in `Karaoke.__init__`, the temp folder is resolved there, and the language is read at
  start. Each keeps "Takes effect after a restart" in its (i).
- **Three strings are untranslated today**, not two: the Genius token label, the temp folder label,
  and the FFmpeg "(missing lib-rubberband, pitch shift is not supported)" note.
- **`is_admin()` is true for everyone when no password is set**, so then the full admin page shows
  to all and there is no Log out. Deployments always set one (the Now Playing ruling).
- **The disabled look** (2026-11-18 item 16): no fill, a faded border, a `#8c9b9d` label, no
  opacity fade. Queue's faded rows (`.sr-row.is-faded .sr-main`) fade the text to 40%.

## 3. Commit sequence

| # | Commit | Complex? |
|---|---|---|
| C1 | `refactor(css)`: the styles Info shares move to the shared stylesheets | No: a move; ui-check screenshots |
| C2 | `feat(info)`: the v2 frame and the share card; the QR code goes | Small |
| C3 | `feat(info)`: Settings, System and Power tabs | Small |
| C4 | `feat(info)`: settings regrouped behind five pills, in the v2 rows | Yes: autosave, sub-row |
| C5 | `feat(info)`: the System tab, with tiles from a numbers-only stats route | Some: route change |
| C6 | `fix(preferences)`: Clear preferences keeps the admin password and song folder (Q4) | Small |
| C7 | `feat(info)`: the Power tab, with inline confirms | Some: confirm state |
| C8 | `i18n`: regenerate translation catalogs for the Info restyle | No |

Each commit deletes what it supersedes (old markup, its JS and its rules in the old inline
`<style>`), so no separate cleanup commit is needed; the old `<style>` block's last rule goes in
C7. Each commit leaves the page working: until C4-C7, the admin's old sections keep their old look
inside the new frame and tabs.

Stop after every commit (log row written) for Ken's `/clear` or `/compact`.

## 4. Commits in detail

Naming: Info's own classes take an `ip-` prefix (Song Info is `si-`, Processing `pr-`). Moved
rules keep their names (`pr-*`, `si-*`): renaming means about 70 edits in Processing's markup and
the JS that builds its rows, for a name only. The shared files' comments list each block's users.

### C1 refactor(css): the styles Info shares move to the shared stylesheets

Files:

- `pikaraoke/static/phone-rows.css`: gains, with a comment naming Processing, Add playlist and Info
  as users: `.pr-sec` (and `.is-first`); the pill look (`.pr-pills` as a flex row with wrap and 4 px
  gap; `.pr-chip, .pr-pill` and their `aria-pressed` fill); the run card (`.pr-runs`, `.pr-run`,
  `.pr-run .pr-btn`, `.pr-run.is-stacked`, `.pr-run-line`, `.pr-run.is-stacked .pr-confirm`,
  `.pr-confirm`, `.pr-buttons`); `.pr-btn` with `.is-outline` and `.is-delete`. Update the file's
  header comment (it now holds the phone pages' shared controls, not only rows).
- `pikaraoke/templates/processing.html`: those rules leave its `<style>`. Page-only rules stay: the
  pinned group's show/hide (`.pr-pills, .pin-top.is-tools .pr-chips { display: none }` and its
  counterpart), the chips' 20 px side inset, `.pr-go`, sync status, `.pr-box`. Update the comment
  "a second copy of Browse's .bp-letter values (a third user extracts them)": Browse's letter strip
  is a different control (scrolling links with a disabled state) and keeps its own rule.
- `pikaraoke/templates/playlist.html`: `.pl-sec` goes; its two uses (one in the script's `el(...)`)
  become `pr-sec`.
- `pikaraoke/static/library-pages.css`: gains Song Info's tabs (`.si-tabs` and its `ul`, `li`, `a`,
  `.is-active` rules), tiles (`.si-tiles`, `.si-tile`, `.si-tile.is-warn`, `.si-value`) and
  key/value card (`.si-card`, `.si-row`, `.si-row:first-child`, `.si-key`, `.si-val`), with a
  comment naming Song Info and Info. Per Q2 (shared): `.si-tile` and `.si-card` backgrounds become
  `--dark-bg-secondary`, and `.si-key` and a tile's label (`.si-tile .si-muted`, in the moved
  block) become `--dark-text-sub`. Song Info does not load `phone-rows.css`, so its markup keeps
  `.si-muted`. This is the only visible change outside Info (Q2).
- `pikaraoke/templates/song_info.html`: those rules leave its `<style>`.

Tests: no test changes. `git grep` the moved class names in `tests/` first to confirm nothing
asserts on the inline `<style>`.

Check: ui-check before/after at phone and desktop (section 8). Only Song Info's tiles, cards and
their labels change (Q2).

### C2 feat(info): the v2 frame and the share card; the QR code goes

Files:

- `pikaraoke/templates/info.html`:
  - `{% block styles %}`: links `phone-rows.css` and `library-pages.css`, then an inline `<style>`
    for the `ip-*` rules. (Both stylesheets are needed from C3 on; link them now.)
  - The URL card and QR image go. In their place, for everyone, the share card (`.ip-share` on a
    `#282f2f` card, 14 px padding, 10 px gap): label `{% trans %}Join {{ site_title }} at{% endtrans %}`
    (`.sr-sub`), `<a class="ip-url" href="{{ url }}">{{ url }}</a>` (20 px bold teal,
    `word-break: break-all`), then the buttons row with Copy link (grey `.button`, full width per
    Q1).
  - Guest (`not admin and admin_password != none`): `.pr-sec` "Admin", then a `.pr-box`-style card
    (Info's own `ip-login`, since `.pr-box` stayed in Processing): `<label for>` "Admin password",
    a row with the password field (44 px, flex 1) and a grey `Log in` submit. Keep the hidden `next`
    input, `name="admin_password"`, `action=admin.auth`.
  - Admin: the old sections stay below, unchanged, for now.
  - Script: `copyLink()`. If `window.isSecureContext && navigator.clipboard`, use
    `navigator.clipboard.writeText`; otherwise put the URL in a temporary off-screen `<textarea>`,
    `select()` plus `setSelectionRange(0, length)` (iOS), `document.execCommand('copy')`, remove it.
    Toasts: success "Link copied"; failure "Could not copy. Press and hold the link to copy it."
  - No Share button (Q1): the app is served over plain `http` on the LAN, where `navigator.share`
    is never offered.
- `pikaraoke/routes/images.py`: delete `/qrcode`; module docstring says logo only.
- `pikaraoke/karaoke.py`: delete `qr_code_path`, `generate_qr_code()` and its call in `__init__`,
  `import qrcode` and the `PyPNGImage` import.
- `.gitignore`: drop `qrcode.png` (the file has been written to the data folder, not the checkout,
  for a long time).
- `tests/unit/test_info_routes.py`: drop the `images.qrcode` stub.

Keep the `qrcode[png]` dependency: `mpv_controller` imports `qrcode`. Its `[png]` extra (pypng)
then has no user; dropping it means a `uv lock` on Windows, so it is left (see "Seen, not touched").

New tests (`tests/unit/test_info_routes.py`). Factor the five-`@patch` stack the file repeats into
one fixture with `admin` and `password` parameters while you are here (it is about to reach a
tenth copy):

- `test_info_guest_sees_only_the_share_card_and_login`: password set, `admin.is_admin` False. The
  URL is in the body; a form posts to `/auth` with `name="admin_password"`; no `data-pref`, no
  `role="tablist"`, no `admin.quit` URL.
- `test_info_admin_has_no_login_form`: admin True; the URL is in the body, no `admin_password`
  field.
- `test_info_has_no_qr_image`: no `<img` and no `qrcode` in the body.

### C3 feat(info): Settings, System and Power tabs

Files: `info.html`.

- Admin only: under the share card, Song Info's tab markup (`tabs is-fullwidth si-tabs`,
  `role="tablist"`, `li[data-tab]`, `a role="tab" aria-selected`): Settings, System, Power.
- Three panels `<div class="ip-panel" id="tab-settings|system|power">`, the last two
  `is-hidden`. The old sections move in as they are: Settings holds the preferences card (Clear
  preferences included, until C4); System holds System Data, Updates and the Pi card; Power holds
  Admin (Log out) and Shutdown.
- Script: Song Info's tab handler (skip clicks inside `.info-tip`). Opens on Settings every load;
  no hash or storage (Song Info does the same; the redirects back to `/info` land on Settings).

Tests:

- `test_info_admin_tabs_hold_their_sections`: the tablist has Settings, System, Power in that
  order; `data-pref` inputs sit in `#tab-settings`, the `admin.update_ytdl` link in `#tab-system`,
  the `admin.quit` link in `#tab-power`. Add a small helper that returns one panel's HTML (with
  `html.parser`, or a regex from `id="tab-x"` to the next panel); C4-C7 reuse it.

### C4 feat(info): settings regrouped behind five pills, in the v2 rows

Files: `info.html`, `tests/unit/test_info_routes.py`.

Markup:

- In `#tab-settings`: `<div class="pr-pills" role="group" aria-label="Settings group">` with five
  `<button type="button" class="pr-pill" data-pill="audio" aria-pressed="true|false">`, then five
  group cards `<div class="si-card ip-group" data-pill="…">`, all but Audio `is-hidden`.
- Rows, in Info's own styles (the board's `.row`): `.ip-row` (flex, 8 px gap, min-height 56 px,
  padding 6px 12px, top border `#3d4647`, none on the first). Kinds:
  - number: `<label for>` short label, the (i) (`info_tip()` macro), then
    `<input type="number" class="input ip-num">` 88 x 44.
  - select: label, (i) if any, `<div class="select"><select class="ip-sel">` with max-width 180 px.
  - checkbox: the row is `<div class="ip-row ip-check">`; `<label for>` takes the text and
    stretches (flex 1); the (i) sits outside the label; the 22 px checkbox is last, in the number
    boxes' column (right margin so its centre lines up with theirs). The (i) must not be inside the
    `<label>`: a button is a labelable element, so nesting is invalid, and a tap could tick the box.
  - sub-row: `.ip-row.ip-sub` (no top border, label padded 20 px left, min-height 52). While
    Normalize is off: the input `disabled` and the row `is-off`. The board fades the whole row to
    40%. The disabled look (2026-11-18 item 16) says controls take no opacity fade. Ken ruled 2026-12-08: the disabled look, no fade.
  - text (Advanced): `.ip-row.ip-stack` (column): label and (i) on the first line, the 44 px field
    full width under it.
- Ids and `data-pref` values stay exactly as today (section 6). Tests and the save code use them.
- Settings and their labels: section 6. The old long labels become the (i) text; the three
  untranslated strings get `{% trans %}` and `MSG:` comments.
- Clear preferences leaves Advanced; until C7 it sits, old look, at the top of `#tab-power`.
- Delete: the collapsible headers and their JS, the `.user-preference-*` and `.collapsible-*`
  rules, the `textarea::placeholder` rule (no textarea left).

Script (rewrite for clarity, same behaviour):

- One `savePreference(pref, val)` that GETs `preferences.change_preferences` and toasts
  `data[1]` with `is-success` or `is-danger`. Volume and vocal volume divide by 100 as today.
- Number, select and text inputs: on `change`, clear that input's pending timer and start a new
  one for 1000 ms; when it fires, save if the value differs from the last saved one
  (`data-start-value`), then record it. Keep the timer per input (a `data-` id or a closure map),
  not the current `$(this).one('change', clearTimeout)` trick.
- Checkboxes: on `change` (not `click`), save at once as `"True"`/`"False"`. If the request fails or
  answers `[false, …]`, put the box back and re-sync the sub-row (new: today a failed save leaves
  the box showing a state the server does not have).
- Normalize: on `change`, set the Target loudness input's `disabled` and the row's `is-off` at
  once, before the save answers.
- Pills: like the tabs, `aria-pressed` and `is-hidden` on the group cards.

Tests:

- `test_info_every_preference_appears_once_in_its_group`: table-driven, group to `data-pref` list
  (section 6). Each group card holds exactly its prefs; the whole page holds each of the 25 once.
  This guards the regroup against a lost or doubled setting.
- `test_info_target_loudness_is_disabled_while_normalize_is_off`: parametrized on
  `normalize_audio` True/False. The `loudness_target` input has `disabled` and its row `is-off`
  only when False; the Normalize checkbox is `checked` only when True.
- Rewrite the two range tests (`overlay_*`, `loudness_target`) to read the input's attributes by
  `data-pref` with `html.parser`, not a regex on attribute order. Same assertions.
- The two dropdown tests stay (their ids are kept).

### C5 feat(info): the System tab, with tiles from a numbers-only stats route

Files: `info.html`, `pikaraoke/routes/info.py`, `tests/unit/test_info_routes.py`.

Route (`/info/stats`, still admin-only with 403):

- Answer `{"cpu": float | null, "memory": float, "disk": float, "disk_free_gb": float}`: percents
  and free space as numbers; the page formats them.
- Disk: `psutil.disk_usage(k.download_path)` (Q3), not `"/"`.
- CPU: catch `(psutil.Error, OSError)` (not a bare `except:`), log at debug, answer `null`.
  Drop the now unused "CPU usage query unsupported" string.
- `info()`: drop `cpu=None, memory=None, disk=None`.

Markup (`#tab-system`):

- Tiles: `.si-tiles` with three `.si-tile`: label (`.sr-sub`), value (`.si-value`, "—" until
  filled), and on Disk a third `.sr-sub` line "412 GB free".
- Versions: `.si-card` with `.si-row`s: Platform, OS, yt-dlp, FFmpeg, PiKaraoke (`.si-key` /
  `.si-val`). yt-dlp, FFmpeg and PiKaraoke are names, not translated. When `not
  is_transpose_enabled`, the FFmpeg value gets an amber 13 px line under it: "No pitch shift:
  FFmpeg has no rubberband." (translated; amber means a warning).
- `.pr-sec` "Updates" with an (i) holding the two old explanation lines (two `.info-tip-line`s:
  "If downloads or searches stop working, updating yt-dlp usually fixes it." and "The update can
  fail without file permissions; the log says why.").
- Run card `.pr-run.is-stacked`: `.pr-run-line` with `.sr-main` (`.sr-title` "Update yt-dlp",
  `.sr-sub` "Installed {{ youtubedl_version }}") and a grey `.pr-btn` "Update", which opens a
  `.pr-confirm`: "Update yt-dlp now? Downloads in progress may fail.", then a grey `Update` link to
  `admin.update_ytdl` and an outline Cancel. Grey, not red: nothing is lost.
- Pi only (`is_pi`): `.pr-sec` "Raspberry Pi" with an (i) holding the old explanation, then a
  run card "Expand filesystem" with a red outline "Expand" (it reboots), and a confirm with a red
  `Expand` link to `admin.expand_fs` and Cancel.
- The yt-dlp version shows twice (versions card and Update's grey line), as the board draws it.

Script: fetch `info.get_system_stats` the first time System opens, not on page load (the route
blocks for a second in `cpu_percent(interval=1)`). Format `Math.round(n) + '%'`, free space with a
translated `"%(n)s GB free"` string passed in through `tojson`. On failure, leave "—" and log to the
console. The confirms use C7's helper; build that helper here (two users in this commit already).

Tests:

- `test_info_stats_answers_numbers` (psutil mocked: `cpu_percent`, `virtual_memory`,
  `disk_usage`): the keys and values; `disk_usage` called with `k.download_path`.
- `test_info_stats_cpu_unreadable_answers_null`: `cpu_percent` raises `psutil.AccessDenied`.
- `test_info_stats_refuses_a_guest`: 403.
- `test_info_system_notes_missing_rubberband`: parametrized on `is_transpose_enabled`.
- `test_info_expand_card_only_on_a_pi`: parametrized on `is_raspberry_pi`.
- `test_info_update_confirms_inside_its_card`: the `admin.update_ytdl` link sits inside a hidden
  `.pr-confirm`.

### C6 fix(preferences): Clear preferences keeps the admin password and song folder (Q4)

Files: `pikaraoke/lib/preference_manager.py`, its tests (`tests/unit/test_preference_manager.py`).

- `clear()` removes every key of `[USERPREFERENCES]` except `HIDDEN_SETTINGS`, and keeps the
  section; `reset_all()` skips `HIDDEN_SETTINGS` when it resets the target's attributes.
- Docstrings say why: those keys have no field in the page, so the page must not erase them.

Tests (real `PreferenceManager` on a `tmp_path` config):

- After `set` of a few prefs plus `admin_password` and `download_path` in the file, `reset_all()`
  leaves both hidden keys and their values, removes the rest, and the target's `admin_password`
  is unchanged.
- A config with no section stays cleared without error (the existing path).

Self-review covers it.

### C7 feat(info): the Power tab, with inline confirms

Files: `info.html`, `tests/unit/test_info_routes.py`.

Markup (`#tab-power`):

- `.pr-sec` "Shut down" + (i): "Quit closes PiKaraoke but leaves the machine on. Shut down before
  you unplug it, or files can be damaged."
- `.pr-run.is-stacked`: a row (`.ip-power`, flex, 8 px gap, each button flex 1, 8 px side padding)
  of red outline `.pr-btn.is-delete` buttons: Quit, then `{% if is_pi or is_linux %}` Reboot and
  Shut down. Each has `aria-expanded` and `aria-controls` naming the card's one `.pr-confirm`.
  The confirm holds the question and `.pr-buttons`: a red filled `.pr-btn.is-danger` link to the
  route first, then an outline Cancel.
  - Quit: "Quit PiKaraoke? The TV goes dark and every phone disconnects." / Quit / `admin.quit`
  - Reboot: "Reboot the machine? The TV and every phone disconnect until it is back." / Reboot /
    `admin.reboot`
  - Shut down: "Shut down the machine? Someone has to switch it back on." / Shut down /
    `admin.shutdown`
- `.pr-sec` "Preferences" + (i) "Puts every setting back to its default." Then a run card with
  one full-width red outline "Clear preferences" and its confirm: "Clear every preference? All
  settings go back to their defaults." / Clear / `preferences.clear_preferences`.
- `{% if admin_password != none %}`: `.pr-sec` "Admin", then a run card: `.sr-title` "Signed in as
  admin" and a grey outline `Log out` link (`admin.logout`). No confirm.
- Delete: the old Shutdown and Admin cards, all five `window.confirm` handlers (the Update and
  Expand ones went in C5), the last of the old inline `<style>`.

Needs the temp-folder fix on `dev` (section 0): the three confirms run its cleanup.

Script (the helper from C5): one confirm per card. A tap on a button fills the card's confirm with
that button's question, action label and URL (from `data-` attributes), shows it, and sets
`aria-expanded`; a tap on the open button or Cancel closes it; opening one closes any other open
confirm on the page. The action stays a plain link to the GET route.

Tests:

- `test_info_power_buttons_follow_the_platform`: parametrized (linux; windows, not Pi; Pi): Quit
  always, Reboot and Shut down only on Linux or a Pi.
- `test_info_power_confirms_point_at_their_routes`: each button's `data-` URL is the right route's
  URL; Clear preferences' is `preferences.clear_preferences`.
- `test_info_has_no_browser_confirm`: `window.confirm` not in the body.
- `test_info_log_out_only_with_a_password`: `get_admin_password` None (everyone admin): no
  `admin.logout` link; "secret": present.

### C8 i18n: regenerate translation catalogs for the Info restyle

From `pikaraoke/`, per `_TRANSLATION.md`:

```bash
pybabel extract -F babel.cfg -o messages.pot --add-comments="MSG:" --strip-comment-tags --sort-by-file .
pybabel update -i messages.pot -d translations
pre-commit run --config code_quality/.pre-commit-config.yaml --files <the .pot and .po files>
/home/ken/miniconda3/envs/pik/bin/python ../scripts/compile_translations.py
```

Never `pybabel compile`. The commit message gives the counts of new and obsolete msgids and names
them in groups, as `44ee2a98` and `612fa0cf` did. Check the three formerly untranslated strings
are in `messages.pot`.

## 5. The decisions file's "Not yet decided" list, resolved

1. **`/qrcode` and `qr_code_path`: delete** (C2). `git grep` on `dev`: the route's only user is
   `info.html:144` plus the test stub; `qr_code_path` and `generate_qr_code` serve only the route.
   The TV overlay makes its own QR in `mpv_controller`, which keeps the `qrcode` package.
2. **Share: dropped (Q1).** `navigator.share` is secure-origin only, so it would never show over
   the LAN address; a long press on the teal link gives the phone's own Share menu. Copy link
   needs the same care: `navigator.clipboard` is also secure-origin only, hence C2's fallback.
3. **The untranslated labels get `trans` blocks** (C4, C5): Genius token, temp folder, and also the
   FFmpeg note, which the decisions file missed.
4. **Shared styles: extract, but not as written.** `rp-card` is already shared and unused here.
   The pieces Info needs are Song Info's tabs, tiles and key/value card (to `library-pages.css`)
   and Processing's section label, pills, run card, confirm and buttons (to `phone-rows.css`, which
   Processing loads). C1.
5. **Catalogs regenerated once, at the end** (C8).
6. **`download_path` stays config-only: no field, still in `HIDDEN_SETTINGS`** (ruled 2026-12-08).
   It is read once at startup and `--download-path` overrides it, so a field could show a value
   not in effect, and a typo would swap the library after the next restart. No read-only song
   folder line on the Disk tile either.
7. **`site_name`: Processing uses `get_site_name()`**, the one source every other page uses
   (ruled 2026-12-08; fixed on `dev`, see section 0). No new preference.

## 6. Settings: groups, labels, (i) notes

Board order for Audio; the rest keep today's order within their group. Labels and (i) text are
draft wording; Ken can change them at the C4 check. Every control keeps its id, `data-pref`,
`min`, `max` and `step`.

| Group | `data-pref` (id) | Label | (i) | Control |
|---|---|---|---|---|
| Audio | `volume` (`pref-volume`) | Default volume (0-100) | The volume each song starts at. | number |
| Audio | `vocal_volume` (`pref-vocal-volume`) | Original vocals (0-100%) | How loud the recording's singer is at first, on songs with separated vocals. Each guest can change their own. | number |
| Audio | `normalize_audio` (`pref-normalize`) | Normalize audio volume | (none, as drawn) | checkbox |
| Audio, sub-row | `loudness_target` (`pref-loudness-target`) | Target loudness (LUFS) | How loud normalized songs play. Higher is louder: raise it for a quiet TV. From -30 to -20. | number |
| Audio | `audio_delay` (`pref-audio-delay`) | Audio delay (seconds) | Negative plays the audio earlier, for an external audio loop such as an SPDIF mixer. | number |
| Audio | `audio_device` (`pref-audio-device`) | Audio output | Takes effect after a restart. (The board draws no (i); the restart note is real.) | select |
| Subtitles | `subtitle_delay` (`pref-subtitle-delay`) | Subtitle delay (seconds) | Negative shows the words earlier, positive later. | number |
| Subtitles | `subtitle_scale` (`pref-subtitle-scale`) | Subtitle size | Karaoke and subtitles. 1.0 is the default, 2.0 double. | number |
| Subtitles | `subtitle_pos_offset` (`pref-subtitle-pos`) | Subtitle height | 0 is the default. Higher numbers move the words up. | number |
| Display | `hide_notifications` (`pref-notifications`) | Hide notifications | | checkbox |
| Display | `hide_clock` (`pref-hide-clock`) | Hide clock | | checkbox |
| Display | `hide_url` (`pref-qr-code`) | Hide the URL and QR code | | checkbox |
| Display | `hide_now_playing_overlay` (`pref-overlay`) | Hide now playing and up next | | checkbox |
| Display | `overlay_scale` (`pref-overlay-scale`) | Overlay size | Includes the QR code. 1.0 is the default, 2.0 double. | number |
| Display | `overlay_margin` (`pref-overlay-margin`) | Overlay margin (px) | How far the TV overlays sit from the screen's edges. | number |
| Queue | `song_countdown` (`pref-song-countdown`) | Countdown (seconds) | What the TV counts down before the next song starts. | number |
| Queue | `enable_fair_queue` (`pref-fair-queue`) | Fair queue | Singers take turns (round robin). | checkbox |
| Queue | `limit_user_songs_by` (`pref-limit-user-songs-by`) | Songs per guest | The most songs one guest can have in the queue. 0 is no limit. | number |
| Queue | `random_min_views` (`pref-random-min-views`) | Random songs come from | | select (options unchanged) |
| Queue | `random_hide` (`pref-random-hide`) | Random songs | | select (options unchanged) |
| Advanced | `high_quality` (`pref-high-quality`) | Download high quality videos | | checkbox |
| Advanced | `preferred_language` (`pref-language`) | Language | Takes effect after a restart. | select |
| Advanced | `temp_dir` (`pref-temp-dir`) | Temporary files folder | Blank uses ~/.pikaraoke/tmp. PiKaraoke works in a pikaraoke-tmp folder inside the one you pick and empties it when it quits. Takes effect after a restart. | text, stacked |
| Advanced | `blocked_processing_words` (`pref-blocked-processing-words`) | Skip processing for titles with | Words separated by commas. Blank skips none. | text, stacked |
| Advanced | `genius_token` (`pref-genius-token`) | Genius API token | Blank turns Genius lyrics off. Takes effect after a restart. | password, stacked, with a teal "Get a token" link (`genius.com/api-clients`, new tab) beside the label |

The Genius token moves from Playback to Advanced: the board's Audio group doesn't have it, and it
is a lyrics key, not an audio setting.

## 7. Risks

- **Autosave.** Behaviour must not change: a 1 s debounce per input on `change` (blur, Enter, a
  select pick), checkboxes at once, the server's message as the toast, the /100 for the two volume
  settings. A value typed and then left through a full page load within the second is lost; that
  is so today. C4's rewrite is checked by counting `/change_preferences` requests in ui-check, not
  only by eye.
- **Sub-row state.** Rendered from the server's `normalize_audio`; flipped in the page before the
  save answers; put back if the save fails (C4). A disabled input fires no `change`, but a timer
  already running for Target loudness still saves; that is harmless. Disabled look, not the board's fade (Ken, 2026-12-08).
- **(i) inside a label.** Keep every (i) outside its `<label>`, or a tap on it can tick a checkbox
  and the markup is invalid.
- **Guest versus admin.** Gate with `{% if admin %}` in the template, never by hiding with CSS: the
  guest's page source must hold no settings. With no password set, everyone is admin and there is
  no Log out. `/info/stats` stays 403 for guests. Tests cover both views (C2, C7).
- **Translation.** "Join {{ site_title }} at" keeps the site name a variable. Every relabelled
  setting is a new msgid, so the translated locales lose those labels until translated
  (`pybabel update` may mark guesses fuzzy; the compile leaves them out). Every new string carries a
  `MSG:` comment.
- **Catalogs once.** Only C8 runs `pybabel`. A mid-branch extract would churn the catalogs twice.
- **Non-secure origin.** Copy link falls back to `execCommand('copy')`, which needs the tap's user
  gesture: call it synchronously in the click handler, not after a promise.
- **SPA.** The page script re-runs per visit: bind inside `.box`, add no `window` listeners. Info's
  own classes are `ip-*`, so its inline rules never meet another page's markup. The known flash
  (open issue "On an SPA move the new page shows before its own styles arrive") applies here too;
  not this branch's to fix.
- **Shared CSS moves.** C1 can shift Processing, Song Info or Add playlist. Screenshot each before
  and after.
- **Narrow selects.** Long option text ("Very well known songs (300M+ views)", a long audio device
  name) is cut in a 180 px select. The open list shows it whole; check it reads at 360 px.
- **Red actions in checks.** Never tap the confirm's Quit, Reboot or Shut down in ui-check: Quit
  stops the app, and the other two run real system commands on the VM. Never confirm Update yt-dlp:
  it upgrades the conda env. Check their `href` instead. Clear preferences is safe on the scratch
  `HOME` (after C6 it keeps the password; before C6 it erases it, so do it last).

## 8. ui-check checklist

Setup (the `ui-check` skill; read its gotchas and the memory notes on ports and the join form):

- Launch on an unusual port, e.g. `.claude/skills/ui-check/launch.sh 5647
  /tmp/claude-1000/s/<session>/scratchpad`. Check `lsof -ti:5647` is empty first. Relaunch after
  every commit that changes a template or route (the app caches them).
- Guest checks need a password: after the first launch, add `admin_password = pik` under
  `[USERPREFERENCES]` in `<scratchpad>/home5647/config.ini` and relaunch. Admin context: cookie
  `admin=pik`. Guest context: no `admin` cookie.
- Join each context through `POST /singer` and set the `user` and `singer_token` cookies, or every
  tap waits behind the join form.
- Viewports: a 390 x 844 phone context with `has_touch` and `is_mobile`, a 360 x 780 one, and a
  1280 x 900 desktop context.
- Origins: `http://localhost:5647` (secure) and `http://<VM LAN address>:5647` (not secure) for
  Copy link.
- Reach Info both ways: `page.goto(BASE + "/info")` (full load) and `spa(page, "info")` from
  another page (the script re-run). Collect `page.errors` on every run; there should be none.
- Before/after comparisons: export the previous commit with `git worktree add` and launch it on a
  second port.

| Commit | Check |
|---|---|
| C1 | Processing: Jobs, then Library tools on each of Songs / Files / Regenerate, with Force sync's Preview opened (its confirm showing). Song Info: each tab. Add playlist after a Check (section labels). Phone and desktop screenshots, before and after; expect a difference only in Song Info's tiles, cards and labels (Q2). |
| C2 | Info as guest and as admin, phone (both widths) and desktop: frame, share card, login card. Copy link on both origins: the toast says copied, and the clipboard holds the URL (read it back on the localhost origin with the clipboard permissions granted). Guest page source has no `data-pref`. |
| C3 | Tabs switch on tap, one panel shown; Settings on load; after an SPA move away and back, one tap still switches once (no doubled handlers) and no console errors. |
| C4 | Each pill shows its group alone. Change a number box twice within a second: exactly one `/change_preferences` request, about 1 s after the last change, and a success toast. A select saves the same way. A checkbox saves at once. Toggle Normalize: Target loudness disables and fades at once, enables again. Tap the label text of a checkbox row: it toggles. Tap an (i) on a checkbox row: the note opens and the box does not change. Force a failed save (stop the app or route the request to a 500): the checkbox goes back. 360 px: no horizontal scroll, select text readable. Desktop: Tab order runs pills, then rows; Enter in a number box saves. |
| C5 | Open System: one `/info/stats` request, not before. Tiles show whole percents and "N GB free". Versions card. Update's Update opens its confirm, Cancel closes it (don't tap the confirm's Update). The Pi card can't show on the VM; the render test covers it. |
| C6 | None beyond the tests (no page change). |
| C7 | Quit, Reboot, Shut down: each opens the one confirm with its own question; opening another replaces it; tapping the open button or Cancel closes it; `aria-expanded` follows. Check each confirm link's `href`, never tap it. Clear preferences: confirm, then tap Clear on the scratch config: toast, settings back to defaults, the password still in `config.ini` (C6). Log out: lands on the guest page. 360 px: the three red buttons fit on one row. |
| C8 | Set `preferred_language` to `de_DE` in the scratch config, relaunch, open Info: it renders, unchanged strings still show in German, no errors. |

## 9. Checkpoints

- **After the plan commit:** `/clear`. Resume with:
  ```
  Execute plans/info-restyle.md on branch info_restyle (rebased onto dev; check `git log --oneline dev..HEAD` shows only plan commits).
  Section 0 has Ken's answers. Start at C1. Stop after each commit with its log row written.
  ```
- **After C1, C2, C3, C6, C8:** Self-Review covers each (a style move, markup, a small fix). Stop
  for `/clear`; the log row and git carry the state.
- **After C4:** the riskiest commit (autosave rewrite, sub-row state, the regroup). Stop for
  `/clear`. If something in C4 was left open (a wording or layout question for Ken), offer
  `/compact Keep: ...` instead.
- **Review due after C7** (C2-C7 build one page; C4, C5 and C7 add logic). Production profile goes
  in the prompt. The line, with the hashes from the log:
  ```
  /code-review high <C2 hash>^..<C7 hash> -- pikaraoke/templates/info.html pikaraoke/routes/info.py pikaraoke/routes/images.py pikaraoke/karaoke.py pikaraoke/lib/preference_manager.py tests/unit/test_info_routes.py tests/unit/test_preference_manager.py
  Production profile: one admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a drive root.
  Angles: (1) Correctness: autosave fires once per settled change with the right value and toast; the sub-row matches the saved Normalize state; each confirm's link is the route it names; stats numbers and the disk path. (2) Simplicity: one source per shared style, no dead markup or JS left from the old page, no duplicated confirm or copy logic. (3) Robustness: copy on a non-secure origin, SPA re-runs, guest page holding no admin markup, specific exceptions, Clear preferences keeping the hidden settings.
  ```
  Fix what survives before C8, so the catalogs see the final strings.
- **Model handoff:** none planned; Sonnet executes throughout. If the review raises a design
  question (a ruling, not a bug), stop and hand it to Ken.

## 10. Landing

Copy C1-C7, the review fix (`790978bc`) and C8 onto `dev` one by one, in order, with their
messages; no plan commits. Retire the
branch as `archive/info_restyle` per CLAUDE.md.

Landed on `dev` 2026-12-08 (`1e6b4913`..`dce402f6`; 5869 tests passed). Follow-ups, done the same
day: the four Info boards moved onto the Phone UI reference canvas (Share button removed from
them, as built), and the "Not yet decided" list dropped from `plans/info-restyle-decisions.md`
(section 5 above holds how each item was resolved).

## Seen, not touched

- `/logo` (`routes/images.py`) and `/info/audio_devices` (`routes/info.py`) have no page user.
- The `qrcode[png]` extra's pypng has no user after C2; dropping it needs `uv lock` on Windows.
- Four copies of the same 13 px muted-text rule (`.si-muted`, `.pr-muted`, `.pl-muted`,
  `.rp-muted`). Info uses `.sr-sub` and adds no fifth.

## Log

| Commit | Hash | Tests | ui-check | Notes |
|---|---|---|---|---|
| plan | | | | |
| C1 | a85ca393 | 5845 passed; pre-commit clean | Before/after on 5647/5648, phone 390 and desktop 1280: Processing (Jobs; Songs, Files with Force sync's confirm forced open, Regenerate) and Add playlist's section label have identical computed styles, and phone screenshots are pixel-identical (one corner pixel off by 1); Queue to Processing by SPA keeps the pills and chips per tab. Song Info (Picks, History) differs only as Q2 says: tiles and cards `#343c3d` to `#282f2f`, tile labels and keys `#8c9b9d` to `#b5bfc0`. No console errors. The test song has no Alignment tab, so that panel was not shot (same card rules). | `.si-block` stays in Song Info's markup but shares the card's row rule (padding, divider) in library-pages.css, so the row rule has one source. Add playlist's section label was checked on a probe element: Check needs YouTube, so the real result groups were not rendered. |
| C2 | f441c650 | 5848 passed (5845 + 3 new); pre-commit clean | Port 5647, admin password `pik`; guest and admin at 390, 360 and 1280 px: no horizontal scroll, h1 32px, guest source has no `data-pref="` and one `admin_password` field, admin has none; screenshots read. Copy link: on `localhost` the toast says "Link copied" and the clipboard holds the URL; on `http://172.22.16.206:5647` (`isSecureContext` false, no `navigator.clipboard`) the toast says copied via the `execCommand` path (clipboard not readable there, so the text itself was not read back). Three SPA moves Queue to Info: one jQuery click handler, one `writeText` per tap. | The old preference script still ships to guests (it mentions `data-pref`) and its stats fetch answers 403 for a guest, so a guest's console shows two errors; C4 and C5 rewrite that script, so the test asserts on the `data-pref="` attribute only. The admin's old sections still sit under the new frame, unchanged. Test file: the five-`@patch` stack is now the `get_info` fixture (`admin`, `password`, `karaoke`). |
| C3 | bf94c610 | 5849 passed (5848 + 1 new); pre-commit clean | Port 5647, admin with a joined singer; 390, 360 and 1280 px: Settings shows on load, each tab tap shows exactly one panel and sets `aria-selected`, no horizontal scroll, no console errors (the stats fetch answers for an admin). Two SPA round trips Queue to Info: one jQuery click handler per tab, one tap on Power then System switches once. Phone Power screenshot read. | The old section headings (User Preferences, System Data, Updates, Admin, Shutdown) stay inside the panels as they were; C4-C7 replace them. `spa()` in `uihelpers.py` has no `info` route, so the check script adds it to `ROUTE` itself. A second `POST /singer` with the same name answers 409: use a fresh name per context. |
| C4 | de5aec42 | 5852 passed (5849 + 3 new); pre-commit clean | Port 5647, joined singer; 390, 360 and 1280 px. Each pill shows its group alone; no horizontal scroll at 390 or 360; pills on one line at all three (padding trimmed to 4 px so 360 fits). A number box changed twice in 0.3 s sent no request at 0.7 s and exactly one at 1.7 s (`volume=0.65`) with the success toast; a select left on its saved value sent none; Normalize toggled by its label sent one request, and Target loudness disabled and faded at once, both ways; the (i) on Fair queue opened its note and left the box and the request count alone; with the route forced to 500 the box went back. Two SPA round trips Queue to Info: one request per settled change. At 1280 px Enter in a number box saved once, Tab runs pills then rows (each (i) before its control), hover opens a note. At 360 px no visible control under 44 px; Language and Audio output labels readable, long select text is cut at the field's edge. | Section 6's labels with two changes: the ranges leave the labels (`(0-100)` wrapped mid-number at 360) and go into the (i) text, and the percent sign is gone from Original vocals (a literal one in a Jinja `_()` string breaks the render). The `.collapsible-*` rules and click handler stay: the System tab's Update and Pi cards still use them; C5 deletes them. The sub-row first faded to 40 percent as the board draws it; Ken ruled the 2026-11-18 disabled look instead (muted label, no fill, faded border, no fade), folded into C4. Autosave records the saved value only when the server accepts it (it recorded it before the request). Settings rows are Jinja macros (`ip_num`, `ip_check`, `ip_select`, `ip_text`); a tip needs its own `{# MSG #}` line, so a row with a tip is a call block. New string: "Could not save the setting." The old "Requires restart to take effect" and the long labels are gone from the template; C8 drops them from the catalogs. |
| C5 | 31127819 | 5861 passed (5852 + 9 new); pre-commit clean | Port 5647, joined singer; 390, 360 and 1280 px: no `/info/stats` request on load, exactly one when System first opens (none on re-opening it), tiles read whole percents and "60 GB free", no horizontal scroll, screenshots read (phone with the Update confirm open, desktop). Update opens its confirm, its link is `/update_ytdl` (not tapped), Cancel closes it, the Update button toggles it, `aria-expanded` follows. Two SPA round trips Queue to Info: one tap opens the confirm, one stats request per visit, no console errors. | Disk tile reads the song folder's disk (Q3). Confirm helper is `setConfirm` plus `[data-ask]` and `[data-cancel]` handlers bound on the cards; C7 extends it to close a sibling confirm when another opens. The `.collapsible-*` rules, their click handler and the old `confirm()` calls for Update and Expand are gone; Quit, Reboot, Shut down and Clear preferences keep theirs until C7. The Updates (i) button beside the section label is 36 px tall (the shared `.info-tip-btn` size, as on Processing); the settings rows override it to 44. The Pi card is covered by the render test only. Strings new: CPU, Disk, Memory, Platform, OS, the rubberband warning, Updates (i) lines, Update yt-dlp card and confirm, Raspberry Pi card and confirm, "%(n)s GB free". C8 drops the old System Data strings. |
| C6 | 6c53e86b | 5862 passed (5861 + 1 new); pre-commit clean | None (no page change, per section 8). | `clear()` deletes every `[USERPREFERENCES]` key except `HIDDEN_SETTINGS` and keeps the section (and still writes the file only when the section exists); `reset_all()` skips `HIDDEN_SETTINGS` when it resets the target, so the running app keeps its admin password. The `preferences_reset` socket event still sends all of `DEFAULTS` (nothing in the code listens for it). The new test checks the file, the get values and the target's `admin_password`; the existing no-file test covers the missing-section path. Two older test comments said "section removed" and now say "keys removed". |
| C7 | 84a92023 | 5869 passed (5862 + 7 new); pre-commit clean | Port 5647, admin password `pik`, joined singer; 390 and 360 px: the three red buttons fit one row (100 and 90 px wide), no horizontal scroll. Each of Quit, Reboot and Shut down opens the one confirm with its own question, label and link (`/quit`, `/reboot`, `/shutdown`, never tapped); opening another replaces it; tapping the open button or Cancel closes it; `aria-expanded` follows; opening Clear preferences closes the power confirm and the reverse. Two SPA round trips Queue to Info: one tap opens the confirm each time. Clear preferences confirmed on the scratch config: success toast, `volume` gone, `admin_password = pik` and `download_path` still in `config.ini`. Log out landed on the guest page (login field, no tabs). No console errors. Phone screenshot read. | `setConfirm(card, open, button)` now closes every other card's confirm when it opens, and fills the confirm from `data-ask-url`, `data-ask-text` and `data-ask-label` when the button has them (Update and Expand have none and keep their static confirm). Strings sit in the button's attributes through `{% filter forceescape %}{% trans %}`; a scratch `pybabel extract` (not committed) kept every `MSG:` comment. `get_info` fixture takes a `platform` argument (it patched Linux itself). Strings new: Shut down, Quit PiKaraoke? question, Quit, Reboot, the Reboot and Shut down questions, Preferences, the Clear preferences note and question, Clear, Signed in as admin. C8 drops the old Shutdown, Admin and window.confirm strings. |
| Review fix | 790978bc | 5869 passed (one System confirm test replaced, one live-values test added); pre-commit clean | Port 5741 over `http://172.22.16.206:5741` (`isSecureContext` false, no `navigator.clipboard`), joined singer: emptied Default volume and blurred: box back to its saved value, no `/change_preferences` request; 70 then blur: one request `val=0.7`; restored after. Normalize toggled both ways: Target loudness disabled, enabled, disabled. Update opens `#ytdl-confirm` with its question, label Update, link `/update_ytdl`, go button without `is-danger`; switching to Power hides it and resets `aria-expanded`; Quit's confirm links `/quit` and closes Update's; Clear's links `/clear_preferences` and closes Quit's; Cancel closes. Copy link: success toast via `execCommand`. Disk tile "60 GB free". No console errors. | `/code-review high f441c650^..84a92023`: 10 findings, all fixed (Ken: fix all, one commit). Clear preferences reset `k.volume` (the system sink) mid-song: `reset_all` now skips `LIVE_OVERRIDES` (volume, subtitle_delay, vocal_volume), the list `set()` already skipped; three older tests asserted the reset volume and now check a non-live pref. Refused save: a non-admin answer is the /info HTML, now caught by `Array.isArray`. Update and Expand moved to `data-ask-*` and the `ask_confirm(id, danger)` macro (4 confirm copies to 1). Not done: the `.ip-row` divider stays `#3d4647` (the board's value, section C4), not `--dark-border`. MSG comments changed (no msgid change): "Could not save the setting.", Update and Expand labels. |
| C8 | 614fae47 | 5869 passed (no code change); pre-commit clean after its whitespace fix | Port 5763, `preferred_language = de_DE` in the scratch config: `/info` renders, no console errors; unchanged strings show in German (Startseite, Warteschlange, Erweitert, Audio-Lautstärke normalisieren, Speichern), new ones show in English. The app log has one traceback in the startup sync thread, `PopularityFiller._enqueue_missing()` takes 1 positional argument but 3 were given: `popularity.py:81` registers it on `sync_finished`, which `karaoke.py:424` emits with `(problem, changes)`. Not from the catalogs or Info; out of scope here. | 75 msgids new, 54 obsolete (names in the commit message). The three formerly untranslated strings are in `messages.pot`: Genius API token, Temporary files folder, No pitch shift: FFmpeg has no rubberband. New strings are untranslated in every locale; compile left 14 untranslated plurals out per locale. Ran `pybabel extract` and `update` once, then pre-commit, then `compile_translations.py`. |
