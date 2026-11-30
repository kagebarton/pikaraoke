# UI tweaks

Model: Claude Opus 5.5 (plan and Phase 0 spec). Executor: Claude Sonnet 5.5 (Phases 1-6).

Branch `ui_tweaks`, worktree `.claude/worktrees/ui_tweaks`. A home for small phone-UI changes
found after the v2 revamp. The revamps it waited on (`browse_phone`, `processing_phone`,
`search_phone`) have landed; Phase 0 rebased the branch onto `dev` at `1507d29f` (2026-11-30).

Scope below is the summary. The Build spec holds each item's files, tests and checks; where the
two differ, the Build spec wins.

Visual reference: the canvas https://claude.ai/artifact/RLxbcwiEeprw1MfaspcMkL (private to Ken),
boards "Now Playing: current singer", "Now Playing: admin" and the four "Queue" boards, mocked
up 2026-11-23. Where this file and the canvas differ, this file wins.

## Scope

1. **Yellow now-playing bars on Now Playing and Queue; a pause freezes them.** Open-issues entry
   "Bring the yellow Now Playing animation back, and use it on Queue; pause stops it."

   - Now Playing: the animated bars (`static/images/now-playing.gif`) beside the heading, about
     40 px wide, as Home had them. Phase 0 found them still there, gif while playing and still
     frame while paused, but only for the admin and the singer whose song is playing: the image
     sits in the admin/singer controls (`control-box`). Ruled (Ken, 2026-11-30): every viewer
     sees them while a song plays.
   - Queue: the same bars replace the five still grey bars (`BARS` in `queue.html`) on the Now
     card, about 32 px wide above the "Now" label, in the 60 px slot as landed (`.qp-now-slot`).
     The canvas draws that slot at 52 px; the build is right.
   - The gif keeps its own yellow (Ken, 2026-11-23), not the palette amber `#f1b70e`.
   - While the song is paused, both show the still frame (`now-playing.png`). One shared helper
     picks gif or png from `is_paused`; Queue's `np` already carries it.

2. **The top nav bar stays on screen while scrolling, on every page.** Open-issues entry "Keep
   the top blue nav bar on screen while scrolling, on every page."

   - One change in `base.html`, which owns the navbar for every page, plus the pinned strips
     that must sit under it: `.pin-top` (Browse, Search and Processing) and the batch-rename
     page's letter bar.
   - Check: the SPA page swap keeps it; on Queue, the nav bar plus the fixed BRB bar leave
     enough room for the list on a phone; `.base-notification` and the mobile
     `body { min-height: 120vh }` still behave.

3. **A tap's flash takes the button's rounded shape, on every page.** Open-issues entry "The
   brief flash after a tap is square, not rounded like the button." Added by Ken 2026-11-23.

   - Probable cause, not confirmed: nothing sets `-webkit-tap-highlight-color`, so the phone
     browser paints its own rectangular highlight over every button.
   - Fix once for all pages in a stylesheet `base.html` loads everywhere (`custom.css`): turn the
     browser's highlight off, and add a pressed look (`:active` tint) so a tap still shows.
   - Confirm the cause on Ken's phone before calling it fixed.

4. **The burger menu becomes an (i) icon that opens the Info page.** Added by Ken 2026-11-23.

   - The menu's only entry is Info (`#info`, `/info`): the share URL and QR code for everyone,
     then the admin login for a guest (when a password is set) or the settings and Log out for
     the admin. One tap instead of two.
   - The (i) (`icon-info-circled-1`, as the menu uses today) takes the burger's place at the
     right end of the bar, after the name pill, pushed into the bar's right padding so its
     icon sits near the edge and the rest of the bar keeps the room (Ken, 2026-11-23). Its tap
     area stays 44 px. Not a gear: beside the sliders pill it would read as a second settings
     button.
   - Delete what the burger needed: the `.navbar-menu` block, the burger markup, the
     burger's open/close code and its two close calls in `spa-navigation.js`, and the phone
     dropdown CSS in `base.html`. The nav highlight for `/info` keeps working through `#info`.
   - Do it before item 2, so the sticky nav bar has no menu to account for.

5. **A link styled as a button keeps its own text colour after a tap.** Open-issues entry
   "Browse's Queue button label turns light blue after a tap and can't be read on the green."
   Added by Ken 2026-11-30.

   - Cause, confirmed in Phase 0: `bulma-dark.css` colours every `a:hover` with the link aqua,
     that rule outranks Bulma's single-class `.button` text colour on an anchor, and a phone
     keeps `:hover` on the tapped element. So Browse's green Queue (`a.add-song-link`) shows
     aqua on green after a tap.
   - Fix once in `bulma-dark.css`: the link colours skip buttons, written with `:where()` so the
     rules keep their old weight (`a:where(:not(.button))`). Not `a:not(.button)`: Phase 0
     measured that it turns the nav icons and the name pill teal.
   - Every anchor button is affected, not just Browse: Queue's "Add random songs" and "Clear
     the whole queue", the Info page's `is-primary` links, Processing's "Continue" and "Pick
     lyrics", the Cancel links on the playlist, edit-words and repair pages. Check them all.
   - Ruled out (Ken, 2026-11-30): marking songs already queued on Browse. The queue holds
     one copy of a song and already refuses a second with a toast.

6. **A page's own styles stop following the guest to the next page.** Open-issues entry "The
   first page's own styles stay on every page tapped to after it." Added by Ken 2026-11-30.

   - On an SPA move, `injectInlineStyles` (`spa-navigation.js`) removes only the `<style>`
     elements it added; the first full-loaded page's `{% block styles %}` stays until a
     reload. Seen: Home's title margin makes the gap under the title 8 px on Browse and Queue
     after a tap from Home, 24 px on a reload.
   - Ruled (Ken, 2026-11-30): `base.html`'s shared CSS moves into `custom.css`, so every inline
     style in the head is the page's own; the SPA marks the first page's styles at start-up the
     way it marks the ones it injects, and the next move removes them.
   - Shares `spa-navigation.js` with item 4, so it runs after it.

7. **One dark field style for every page.** Open-issues entry "One dark field style for every
   page." Added by Ken 2026-11-30.

   - `bulma-dark.css`'s `.input` and `.textarea` stay white, so the admin edit, info and
     batch-rename pages and Processing's playlist box show white fields on the dark theme.
     Search has its own dark-field rule (`search_phone` A8, in `search.html`).
   - Move that rule into the theme for `.input`, `.textarea` and `.select select`, then delete
     what Search's copy duplicates.
   - Ruled (Ken, 2026-11-30): the batch-rename page's green, amber and red field states keep
     the dark fill and show their colour as the border.
   - Check each page with a field, with focus, error and disabled states: the admin pages
     above, Processing's playlist box, Search, and the guest join and edit forms.

Ruled out (2026-11-23): putting the bars in the nav bar so they show on every page. The admin's
phone nav is already full, and every page would have to track pause state.

## Phase 0 findings (2026-11-30, Opus)

Read on the VM with the ui-check skill (port 5653, admin password set, one song playing),
scripts and screenshots in that session's scratchpad. Raw numbers in the Results log.

- **Bars on Now Playing.** Already animated while playing and still while paused, on a full
  load and after an SPA move, for the admin and the current singer. Another guest never sees
  them: the image carries `control-box`, which `handleNowPlaying` shows only to those two. It
  has been so since the page overhaul (`eaa6e871`), not lost in the rebuild. Queue's Now card
  still draws the grey SVG.
- **Item 5 cause.** Forcing `:hover` on Browse's Queue button turns its label from the dark
  green-on-green to aqua. Rewriting the theme's link rules as `a:not(.button)` fixes it but
  turns the nav icons and the name pill teal at rest; `a:where(:not(.button))` fixes it and
  leaves the nav as built.
- **Nav bar.** 52 px tall, 5 px below the top (the container's padding), `position: relative`
  with Bulma's z-index 30. The burger is 40 x 40 and ends 6 px short of the bar's right edge;
  the Home icon sits 19 px in from the left edge. Bulma sets `--bulma-navbar-height` (3.25 rem)
  on `:root`, so other rules can read it.
- **Item 6 mechanics.** `base.html`'s `<style>` sits between `</head>` and `<body>`, so the
  parser puts it at the end of the head, after the page's own styles. Each SPA move copies it
  in again with the new page's styles. Page stylesheets (`<link>`) are fetched once and never
  removed; their selectors only match their own pages' markup today, so that leaks nothing.
  The SPA script starts on DOM ready, when every head style already exists.
- **More to pin under the bar.** The batch-rename page's letter bar is sticky at 3 px on a
  desktop and fixed at 15 px down the right edge on a phone (z-index 20); a pinned nav bar
  would cover its first letters.
- **Field surfaces.** Page fields sit on the `#343c3d` card; Search's dialog is on the same
  colour. Bulma's dialog body (`.modal-card-body`, the join/settings form on every page) is
  `#282f2f`, the colour a dark field would take, so a field there would show only as its
  border.

## Build spec

Written 2026-11-30 by Opus for Sonnet. One phase per session; stop after each phase's relay so
Ken can `/compact` or `/clear`.

### How to work

- Each phase is one code commit (code and its tests together), then a plan-only commit with
  the plan-log row and the phase's Results-log entries. Keep the two apart: landing copies only
  the code commits.
- Before each code commit: run the test files you touched
  (`/home/ken/miniconda3/envs/pik/bin/python -m pytest tests/unit/<file>.py`), run
  `pre-commit run --config code_quality/.pre-commit-config.yaml --files <files>`, and read
  `git diff --cached` against this spec. Run the full suite once, at the end of Phase 6, and
  log the count.
- ui-check (the local skill): launch from this worktree
  (`launch.sh <port> <scratchpad> /home/ken/pikaraoke/.claude/worktrees/ui_tweaks`) on an
  unusual port you have checked is free. Before the first launch put
  `[USERPREFERENCES]` / `admin_password = pw` in `<scratchpad>/home<port>/config.ini`, so a
  guest and the admin differ (no password makes everyone the admin). Join each page through
  `POST /singer` and set the `user` and `singer_token` cookies from its reply; the admin also
  gets `admin=pw`. Processing retry is admin-only: send it with the `admin=pw` cookie. Use a
  phone context (`is_mobile`, `has_touch`, 412 x 915 and 360 x 640). Relaunch after any commit
  that changes a template or route.
- A tap's sticky `:hover` and `:active` don't reproduce under emulated taps: force them through
  CDP (`DOM.enable`, `CSS.enable`, `CSS.forcePseudoState`) and read computed styles.
- Results log: raw numbers and paths only, no verdicts. Opus or Ken judges.
- No new translatable strings are expected. If one appears, regenerate the catalogs with
  `scripts/compile_translations.py` in its own commit, never `pybabel compile`.

### Phase 1: bars (item 1)

Files: `templates/base.html`, `templates/home.html`, `templates/queue.html`,
`tests/unit/test_home_page.py`, `tests/unit/test_singer_page.py`.

- `base.html` head script: a function declaration (the head script re-runs on every SPA move,
  like `setGuestCookie`) `nowPlayingBarsSrc(paused)` that returns the `url_for` of
  `images/now-playing.png` when `paused`, else `images/now-playing.gif`.
- `home.html`: the heading's image drops `playing_gif` and `control-box` and becomes
  `id="np-bars"`, `alt=""`, `width="40"`, hidden at first. `handleNowPlaying` shows it while
  `np.now_playing` is set and hides it otherwise. `showPaused` sets its `src` from the helper in
  place of its if/else. The tap's optimistic `showPaused(!_paused)` path stays.
- `queue.html`: delete `BARS`; `generateNowCard` draws
  `<img class="qp-now-bars" src="..." width="32" alt="">` from `nowPlayingBarsSrc(np.is_paused)`
  above the "Now" label. Queue already redraws when the now-playing reply changes, pause
  included.
- Tests: a guest's Home page carries `id="np-bars"` without `control-box`
  (`test_home_page.py`); every page defines `nowPlayingBarsSrc` naming both images
  (`test_singer_page.py`, its bare `/page`). The pick itself is JavaScript with no runner here,
  so the ui-check below is its test.
- ui-check: three viewers (the singer whose song plays, another guest, the admin). For each,
  Home on a full load and after an SPA move, and Queue's Now card: playing, then paused by the
  admin (`/pause` with the admin cookie), then resumed, then nothing playing. Log visibility
  and `src` per viewer and state. Also: queue a second song while the first plays and watch
  whether Queue's gif visibly restarts on the redraw (log what you see).
- Phone check (Phase 7): a guest who isn't singing sees the bars move on Now Playing and Queue,
  and freeze when another phone pauses.

### Phase 2: the (i) replaces the burger (item 4)

Files: `templates/base.html`, `static/spa-navigation.js`, `static/custom.css`,
`static/bulma-dark.css`, `tests/unit/test_singer_page.py`.

- Markup, after `#current-user` inside `#brand`:
  `<a id="info" class="navbar-item" href="{{ url_for('info.info') }}">` with
  `<i class="icon icon-info-circled-1" title="Info"></i>` and `<span>Pikaraoke</span>`. The
  label shows at desktop width like the other nav labels and hides below 1088 px through the
  existing rule.
- CSS in `base.html`'s `<style>`: `#info` centres its icon in a `min-width: 44px` box and has
  no right margin, so its tap area reaches the bar's right edge and the icon lands about 10 px
  from it (the canvas pulls it 10 px into the bar's padding; the live bar has none on the right,
  where the burger kept a 6 px margin). When the pill is hidden (a phone not joined yet, seen
  behind the join form), `.singer-pill.is-hidden + #info` takes `margin-left: auto`.
- Delete: the burger markup and its comment; the `.navbar-menu` `#menu` block; in `base.html`'s
  CSS, `.singer-pill:not(.is-hidden) + .navbar-burger`, the desktop `.navbar-menu` rule and the
  phone `.navbar-menu.is-active` rule; the head script's "Navbar burger menu is handled by
  spa-navigation.js" line; `#menu` in `custom.css`; `.navbar-burger` and the max-width-1023
  `.navbar-menu` rule in `bulma-dark.css`; `initHamburgerMenu` (and its call and comment in
  `init`), `closeBurgerMenu` and its two calls (`navigateTo`, the `#current-user` click with its
  comment) in `spa-navigation.js`.
- Reword what named the burger or the menu: the `.singer-pill` comments and the desktop media
  comment. The desktop `.navbar-brand { flex-grow: 1 }` rule stays: the brand must fill the bar
  for the pill's auto margin to park the pill and the (i) at the right end.
- Tests: rewrite `test_the_name_sits_in_the_bar_outside_the_burger_menu` as `id="brand"`, then
  `id="current-user"`, then `id="info"`, with no `navbar-burger` and no `navbar-menu`; update
  the module docstring.
- ui-check at 412 x 915 and 360 x 640, guest and admin (the admin has the Processing icon),
  each with a 30-character name: the (i)'s box (44 px wide, right edge against the bar's), the
  pill's width and ellipsis, nothing wrapping or overflowing the bar. A tap on the (i) moves to
  `/info` by SPA and marks `#info` active; the guest sees the login, the admin the settings.
- Phone check (Phase 7): the (i) as guest and as admin.

### Phase 3: sticky nav bar (item 2)

Files: `templates/base.html`, `static/phone-rows.css`, `templates/batch-song-renamer.html`.

- `base.html`'s `<style>`: `.navbar { position: sticky; top: 0; }`. Bulma's z-index 30 stays:
  above `.pin-top` and Queue's BRB bar (10) and the notifications (20), below modals and
  info-tip notes (40).
- `phone-rows.css`: `.pin-top { top: var(--bulma-navbar-height); }`, which serves Browse, Search
  and Processing; reword its comment.
- `batch-song-renamer.html` `#alpha-bar`: the desktop sticky `top: 3px` and the phone fixed
  `top: 15px` move below the bar (`var(--bulma-navbar-height)` plus the old gap), and the phone
  `height: 95vh` shrinks by the bar's height so Z still shows. That page is a full load
  (excluded from SPA).
- Unchanged: `.base-notification`, the phone `body { min-height: 120vh }`, the SPA move's
  scroll to the top.
- Tests: none (CSS only).
- ui-check at 412 x 915 and 360 x 640: Home, Queue (the guest has a song queued, so BRB shows),
  Search, Browse, Processing (admin) and Info scrolled to the bottom: the bar's top and bottom.
  On Browse, Search and Processing, the pin's top against the bar's bottom while both are
  stuck. Queue at 360 x 640: the height between the bar and the BRB bar. The join/settings form
  and an info tip near the top: both above the bar. A toast still shows at the bottom. An SPA
  move from a scrolled page: lands at the top with the bar in place. Batch rename at 360 wide:
  A and Z both visible, no letter under the bar.
- Phone check (Phase 7): rows scrolling under the bar's rounded top corners; if Ken minds,
  squaring the corners while stuck is a follow-up, not designed here.

### Phase 4: tap flash (item 3) and link colour on buttons (item 5)

Files: `static/custom.css`, `static/bulma-dark.css`.

- Tap flash, `custom.css`: `html { -webkit-tap-highlight-color: transparent; }` (inherited, so
  every element on every page). A pressed look for everything tappable that Bulma doesn't
  already shade: `:is(a, button, [role="button"]):not(.button):not(:disabled):active` gets
  `filter: brightness(1.2)`. Bulma's `.button` already lightens while pressed on the dark theme
  (its dark scheme's active delta is +10% lightness), so it is left out. A filter makes the
  pressed element the box its fixed children position against; nothing fixed sits inside a link
  or button today (an info tip's note is its button's sibling).
- Link colour, `bulma-dark.css`: `a` becomes `a:where(:not(.button))` and `a:hover` becomes
  `a:where(:not(.button)):hover`. `:where()` adds no weight, so every rule that beat the bare
  `a` still does.
- Tests: none (CSS only).
- ui-check. Forced `:hover`: each anchor button's label keeps its resting colour: Browse's
  Queue (`a.add-song-link`), Queue's "Add random songs" and "Clear the whole queue", the Info
  page's `is-primary` and `is-danger is-outlined` links, the edit page's `is-light` link,
  Processing's `#pr-run-continue` and its two `pr-btn` links, the Cancel links on the playlist,
  edit-words and repair pages. Unchanged: nav icons white at rest and teal on hover, the pill
  white, the (i) as the nav icons. Forced `:active`: a transport button, a stepper button, a nav
  icon and a queue row button get the filter; a Bulma `.button` doesn't. Computed
  `-webkit-tap-highlight-color` on a button: `rgba(0, 0, 0, 0)`.
- Phone check (Phase 7): tap and hold a stepper button, a transport button, a nav icon and a
  Bulma button: no square flash, a lighter look while held (if text-only taps read too faint,
  say so). Tap Browse's Queue: its label stays dark on the green. The headless browser paints
  no tap highlight, so only the phone confirms item 3's cause.

### Phase 5: page styles on SPA moves (item 6)

Files: `templates/base.html`, `static/custom.css`, `static/spa-navigation.js`,
`tests/unit/test_singer_page.py`.

- Move `base.html`'s whole `<style>` block (between `</head>` and `<body>`) to the end of
  `custom.css` as it stands, comments included. Where it was, leave a one-line Jinja comment:
  shared CSS lives in `custom.css`; an inline style here would be dropped on the first tap to
  another page.
- Order: those rules now load before the page's own styles instead of after. Phase 0 found no
  page style, nor `info-tip.css` or `stepper.css` (which load after `custom.css`), setting
  their selectors, so nothing should change; grep again for the rules Phases 2 and 3 added.
- `spa-navigation.js`: in `init`, mark every `<style>` in `document.head` as the page's, with the
  attribute `injectInlineStyles` puts on what it adds. Rename that attribute from
  `data-spa-injected` to `data-page-style`, since it now covers the first page's too.
  `injectInlineStyles` otherwise stays: remove the marked ones, add the new page's.
- Stylesheets stay loaded once fetched (removing them would fetch again and flash on every
  move). Say so in the comment above `loadExternalResources`, with the rule that keeps it safe:
  a page stylesheet's selectors match only its own pages' markup.
- Tests: the bare `/page` in `test_singer_page.py` renders no `<style>`.
- ui-check: each of Home, Queue, Search, Browse, Processing (admin) and Info as the full-loaded
  first page, then an SPA move to each of the others; after each move, the head's `<style>`
  texts against the set that page has on a full load (log any difference). And the original
  symptom: the gap under the title on Browse and on Queue after a tap from a full-loaded Home,
  against the same pages reloaded.
- Phone check (Phase 7): the title gap on Browse after a tap from Home.

### Phase 6: dark fields (item 7)

Files: `static/bulma-dark.css`, `templates/search.html`; the pages below are checked, and
edited only if one needs it.

- `bulma-dark.css` FORMS: `.input`, `.textarea` and `.select select` fill with
  `var(--dark-bg-secondary)` and write in `var(--dark-text-primary)`; the border, hover and
  focus rules stay. A field is one step darker than what it sits on, so inside
  `.modal-card-body` (itself `--dark-bg-secondary`) the three take `var(--dark-bg-primary)`.
- The coloured states (`.input.is-success`, `.is-warning`, `.is-danger`) drop their pale
  `background` and dark `color` and keep the 2 px border in their colour.
- Disabled: if any `.input`, `.textarea` or `.select select` can be disabled (look at
  `song_repair.html`'s `card.find('input').prop('disabled', ...)`), it takes the disabled look
  ruled for buttons: no fill, `var(--dark-border-faded)` border, `var(--dark-text-muted)` text.
  If none can, add no rule.
- `search.html`: drop the fill and text colour from its dark-field rule (`#search-input`,
  `#direct-download-url`, `#lyrics-custom-input`, `#lyrics-select-wrap select`), and its 6 px
  radius if Bulma's computed radius is already 6 px; its height, padding and flex rules stay.
  The lyrics list is a `.select select`, so the theme covers it.
- Placeholder text must stay readable on the dark fill; log its computed colour.
- Not in scope: the edit-words (`.ew-box`) and repair (`.rp-text`) textareas, which style
  themselves without `.textarea`.
- Tests: none (CSS only).
- ui-check at 412 wide, a screenshot per page and each field's computed fill, text and border,
  at rest and focused: the join/settings form, Queue's "How many" (admin), Processing's
  playlist box, Search (the box, Advanced's link field, the dialog's typed search and list),
  Info (the preferences, both selects, the login field), the edit page, batch rename (each
  colour state, set by script if typing won't trigger it), the playlist page, the pick-pass
  page and the repair page.
- Then the full suite, and the review checkpoint below.
- Phone check (Phase 7): one admin page with a field.

### Phase 7: Ken's phone check (Chrome, Android)

All seven on Now Playing, Queue and one other page: the stepper buttons where the square flash
was first seen, the (i) as guest and as admin, a Queue tap on Browse, the title gap on Browse
after a tap from Home, one admin page with a field, and the bars as a guest who isn't singing.
Before it, `/code-review` of the Phases 1-6 code commits (Ken runs it).

### Phase 7 follow-up: a still bar and no spare scroll (Ken, 2026-11-30)

Ken's phone checks passed (desktop Firefox in mobile mode; the square-flash cause of item 3 is
not checkable there). Two changes, ruled by Ken after them; they supersede Phase 3's `top: 0`
and the phone page's scroll past its content:

- The nav bar sticks at its resting offset, not at the screen's top edge, so a scroll doesn't move
  it. The offset is one variable, `--page-gap` (5 px, the container's padding), which the bar's
  `top` and `.pin-top`'s `top` read. The gap above the stuck bar is page colour (a `::before`),
  because rows otherwise show in it.
- The phone page's extra scroll is gone. `body { min-height: 120vh }` came from upstream's
  2021 "More tweaks to search bar" commit with no comment; Phase 3 moved it to the container as
  `100vh + --phone-overscroll`. Deleted with it: `--phone-overscroll`, the container's
  `min-height` and `.pin-parent`'s (the class too). A page that fits the screen no longer scrolls.

### Phase 8: land

Land on `dev` per CLAUDE.md (code commits only, in order). Drop the six shipped entries from
`plans/open-issues.md`. Retire the branch as `archive/ui_tweaks`.

## Results log

### Phase 0 (2026-11-30, Opus)

Bars on Now Playing, one song playing, singer "Singer", 412 x 915 phone context:

| Viewer      | Path        | Visible | Size    | src (playing) | src (paused) | src (resumed) |
| ----------- | ----------- | ------- | ------- | ------------- | ------------ | ------------- |
| singer      | SPA to Home | yes     | 40 x 23 | gif           | -            | -             |
| singer      | full load   | yes     | 40 x 23 | gif           | png          | gif           |
| other guest | SPA to Home | no      | 0 x 0   | gif           | -            | -             |
| other guest | full load   | no      | 0 x 0   | gif           | png          | gif           |
| admin       | SPA to Home | yes     | 40 x 23 | gif           | -            | -             |
| admin       | full load   | yes     | 40 x 23 | gif           | png          | gif           |

Pause and resume were read on the full-loaded pages. Paused tag shown to all three while paused. Queue's Now card slot: the SVG (`<svg width="26"
height="18" ...`). No page errors.

Link colour on Browse (computed `color`, at rest / forced `:hover`):

| Element             | As built                   | `a:not(.button)`          | `a:where(:not(.button))` |
| ------------------- | -------------------------- | ------------------------- | ------------------------ |
| `a.add-song-link`   | rgb(8,33,18) / rgb(29,210,175) | rgb(8,33,18) / rgb(8,33,18) | rgb(8,33,18) / rgb(8,33,18) |
| `a#queue` nav icon  | rgb(255,255,255) / rgb(26,188,156) | rgb(26,188,156) / rgb(29,210,175) | rgb(255,255,255) / rgb(26,188,156) |
| `a#current-user`    | rgb(255,255,255) / rgb(255,255,255) | rgb(26,188,156) / rgb(29,210,175) | rgb(255,255,255) / rgb(255,255,255) |
| `a#info` (menu)     | rgb(255,255,255) / rgb(26,188,156) | rgb(26,188,156) / rgb(29,210,175) | rgb(255,255,255) / rgb(26,188,156) |

Nav bar boxes on Queue (left, top, width, height in px):

| Viewport  | Viewer | Bar            | Home item     | Home icon      | Pill          | Burger         | z / position |
| --------- | ------ | -------------- | ------------- | -------------- | ------------- | -------------- | ------------ |
| 412 x 915 | guest  | 5, 5, 402, 52  | 15, 5, 44, 52 | 24, 19, 24, 24 | 276, 5, 85, 52 | 361, 11, 40, 40 | 30 / relative |
| 412 x 915 | admin  | 5, 5, 402, 52  | 15, 5, 44, 52 | 24, 19, 24, 24 | 276, 5, 85, 52 | 361, 11, 40, 40 | 30 / relative |
| 360 x 640 | guest  | 5, 5, 350, 52  | 15, 5, 44, 52 | 24, 19, 24, 24 | 224, 5, 85, 52 | 309, 11, 40, 40 | 30 / relative |
| 360 x 640 | admin  | 5, 5, 350, 52  | 15, 5, 44, 52 | 24, 19, 24, 24 | 235, 5, 74, 52 | 309, 11, 40, 40 | 30 / relative |

### Phase 1 (2026-11-30, Sonnet; code `9f437935`)

Tests: `tests/unit/test_home_page.py` + `tests/unit/test_singer_page.py`, 13 passed. Pre-commit
clean on the five files. Not run: the full suite (Phase 6).

ui-check: instance on port 5671 from this worktree (`FAKE_JOB_S=5`, `admin_password = pw`),
412 x 915 phone context (`is_mobile`, `has_touch`, scale 2). Three guests joined through
`POST /singer` ("Singer", "Other", "Admin" with the `admin=pw` cookie); "Singer" queued the song
that played. The admin paused and resumed through `/pause` with the `admin=pw` cookie.
Scripts and raw output: `/tmp/claude-1000/-home-ken-pikaraoke/52552acf-2a19-401a-a1cb-d49c743d234c/scratchpad/`
(`check_bars.py` and `check_bars.out`, `check_empty.py` and `check_empty.out`, `check_restart.py`
and `check_restart.out`).

One song playing; the same reading for all three viewers (singer, other guest, admin) on every
path. Home: `#np-bars`, 40 x 23, no class. Queue: `.qp-now-bars` inside the Now card, 32 x 18.

| State                    | Home full load | Home after SPA move | Queue after SPA move |
| ------------------------ | -------------- | ------------------- | -------------------- |
| playing                  | gif            | gif                 | gif                  |
| paused by admin          | png            | png                 | png                  |
| resumed by admin         | gif            | gif                 | gif                  |

Live push, "Other" guest's page left open (no reload):

| Page  | Playing | After admin pause | After admin resume |
| ----- | ------- | ----------------- | ------------------ |
| Home  | gif     | png               | gif                |
| Queue | gif     | png               | gif                |

Nothing playing (queue cleared, song skipped, 3 s of no `now_playing`), three fresh guests
("Singer2", "Other2", "Admin2"): Home `#np-bars` hidden (0 x 0, `src` still the gif) on a full
load and after an SPA move; Queue has no Now card. Live, "Live" on Home: hidden before a song,
visible 40 x 23 gif once it played, Queue's card present (gif) while it played and gone 2.5 s
after `/skip`, Home hidden again after. Page errors, all pages: none.

First run of the nothing-playing step raced the next song's countdown: after the skips
`now_playing` was empty on the server, then song 2 started between the singer's and the admin's
readings (admin: visible, Queue gif). Redone above with the queue cleared first.

Gif across a redraw (Chrome headless, element screenshots; frame = md5 prefix of the shot).
Headless paints the animation only when a screenshot forces a frame, so canvas sampling saw one
frame in 575 samples and was dropped. The probe redrew at 14 random points in the gif's 1 s loop
(10 frames of 100 ms), by `window.queuePage_render()` on Queue and `showPaused(false)` on Home
(which sets `src` to the URL it already has):

| Page  | Frames seen before the redraw | Distinct frames right after | Right after equals before |
| ----- | ----------------------------- | --------------------------- | ------------------------- |
| Queue | 5                             | 1 (`1eee50`)                | 1 of 14                   |
| Home  | 6                             | 1 (`f7555c`)                | 3 of 14                   |

A real second enqueue while a song played (Queue page open, 9 s watched): one `MutationObserver`
record on `#queue-now`, at page ms 11610, against an enqueue sent just after page ms 11572.
What pushes `now_playing` (grep, then the function names read): `update_now_playing_socket()` from
`transpose_current`, `volume_change`, `set_subtitle_delay`, `set_vocal_volume`, `set_sub_mode`,
`restart`, `reset_now_playing` and the preferences reset; `now_playing_update` events at
`playback_controller.py` 376, 492, 509, 519, 531 (functions not read); a connect
(`socket_events.py` 24). How often they fire during a song was not measured.

Follow-up (same day, Ken asked whether the restart is easy to fix; code `384211e7`): Home's
`showPaused` sets `src` only when it differs. Same probe, 14 random points, Home: distinct frames
right after the redraw 6 of 14 (was 1 of 14); right after equals before 3 of 14. Pause and resume
matrix and live push rerun, same readings as above (`check_bars_guard.out`,
`check_restart_guarded.out` in the same scratchpad). Queue tried and reverted: a redraw that put
the old `<img>` element back in place of the new one (`replaceWith`) left 1 distinct frame right
after, 14 of 14, so re-inserting the element restarts the gif; keeping it running there would mean
patching the Now card in place instead of rebuilding it, not built.

### Phase 2 (2026-11-30, Sonnet; code `4df6beda`)

Tests: `tests/unit/test_singer_page.py`, 7 passed (the burger test is now
`test_the_name_and_the_info_link_sit_in_the_bar_with_no_menu`: order brand, name, `#info`; no
`navbar-burger`, no `navbar-menu`). Pre-commit clean on the five files. Not run: the full suite
(Phase 6); `node` is not installed here, so no JS syntax check beyond the page loading.

ui-check: instance on port 5683 from this worktree (`FAKE_JOB_S=5`, `admin_password = pw`), phone
context (`is_mobile`, `has_touch`, scale 2), joined through `POST /singer`; the admin also has the
`admin=pw` cookie. Guest name "Abcdefghij Klmnopqrst Uvwxyz12", admin name "Wwwwwwwwww Mmmmmmmmmm
Wwwwwww1" (30 characters each). Queue, full load. Scripts, output and screenshots:
`/tmp/claude-1000/-home-ken-pikaraoke/1a9107b7-0f13-4750-a0d4-bdec0af6e191/scratchpad/`
(`check_info.py`/`.out`, `check_info_wide.py`/`.out`, `info_*.png`).

Boxes (left, top, width, height in px):

| Viewport  | Viewer | Bar           | (i)            | (i) icon       | Pill            | Name shown / full (px) | Items past the bar's right | Page scroll width |
| --------- | ------ | ------------- | -------------- | -------------- | --------------- | ---------------------- | -------------------------- | ----------------- |
| 412 x 915 | guest  | 5, 5, 402, 52 | 363, 5, 44, 52 | 372, 19, 24, 24 | 191, 5, 172, 52 | 131 / 213              | none                       | 412               |
| 412 x 915 | admin  | 5, 5, 402, 52 | 363, 5, 44, 52 | 372, 19, 24, 24 | 235, 5, 128, 52 | 87 / 328               | none                       | 412               |
| 360 x 640 | guest  | 5, 5, 350, 52 | 311, 5, 44, 52 | 320, 19, 24, 24 | 191, 5, 120, 52 | 79 / 213               | none                       | 360               |
| 360 x 640 | admin  | 5, 5, 350, 52 | 311, 5, 44, 52 | 320, 19, 24, 24 | 235, 5, 76, 52  | 35 / 328               | none                       | 360               |

Bar right edge is 407 (412) and 355 (360): the (i)'s right edge. Icon right edge to bar right
edge: 11 px. The label span is `display: none` at both. Phase 0's bar for comparison (360 admin):
pill 235, 5, 74, 52, burger 309, 11, 40, 40. The bar's height is 52 throughout; the Home item and
icon boxes are as in Phase 0 (15, 5, 44, 52 and 24, 19, 24, 24).

Not joined (no cookies, join form open, pill `display: none`): (i) at the same boxes as the
guest's (363 and 311, 44 x 52), no item past the bar's right, bar 402 and 350 wide.

Tap on the (i), touchscreen tap at its centre, all four viewer/viewport cells: lands on `/info`
with the document marker kept (SPA move, no full load); `#info` has `is-active`, colour
rgb(26, 188, 156) against rgb(255, 255, 255) at rest; the active nav items are `['info']`; the
pill stays rgb(255, 255, 255). Info page text: guest: "URL of PiKaraoke", the QR line, then
"Admin", "Enter the administrator password", "Login"; admin: "Song Library", "User Preferences"
with its tabs (Playback, Display, Queue, Advanced), "System Data", "System Info", and a "Log out"
string; no "settings" string in either. Console: admin, none; guest, on `/info` only, two
"Failed to load resource ... 403 (FORBIDDEN)" and "Failed to fetch system stats" (`info.html`
fetches `info.get_system_stats` at line 106 and `admin.library_stats` at 119 on load); Queue
loads, none. Not compared against the burger-era build.

Wide, admin cookie, name "Zyxwvutsrq Ponmlkjihg Fedcba12", Queue:

| Width | Bar            | (i)              | (i) label                 | Pill             | Bar right | Items past it |
| ----- | -------------- | ---------------- | ------------------------- | ---------------- | --------- | ------------- |
| 1280  | 195, 5, 890, 52 | 954, 5, 131, 52 | 1004, 19, 69, 24 (block)  | 777, 5, 177, 52  | 1085      | none          |
| 1100  | 105, 5, 890, 52 | 864, 5, 131, 52 | 914, 19, 69, 24 (block)   | 687, 5, 177, 52  | 995       | none          |
| 1050  | 80, 5, 890, 52  | 926, 5, 44, 52  | none                      | 693, 5, 233, 52  | 970       | none          |
| 800   | 5, 5, 790, 52   | 751, 5, 44, 52  | none                      | 499, 5, 252, 52  | 795       | none          |

Page errors on the wide runs: none. Leftover grep after the edits for `burger`, `navbar-menu`,
`#menu`, `closeBurger`, `initHamburger` over `pikaraoke/` and `tests/` (vendored Bulma aside):
only the test's two negative assertions.

Differences from the spec text: the old label's trailing `&nbsp;&nbsp;` (the menu's padding) is
not carried over; no rule zeroes the `.navbar-item > i` 2 px right margin on `#info`, so the icon
sits 11 px from the edge, not 10.

### Phase 3 (2026-11-30, Sonnet; code `570c7a51`)

Tests: `tests/unit/test_singer_page.py` + `tests/unit/test_home_page.py` (the two that render
`base.html`), 13 passed; the phase has no test of its own (CSS only). Pre-commit clean on the three
files. Not run: the full suite (Phase 6).

Differences from the spec text: the batch-rename page's `#alpha-bar` was deleted, not moved. The
live page (`/batch-song-renamer`, admin cookie, 360 x 640) has no `#alpha-bar` element; its HTML
holds "alpha" twice, both the two CSS rules (lines 167 and 189 before the edit), and the
`get-all-songs/1` fragment holds none. The markup was never in that template (`git log
-S'id="alpha-bar"'` over it finds no commit; the rules arrived with upstream `405dc4fe`, and the
element lived in `files.html` until `df3febaf` removed it). `.mobile-hide`, whose only rule sat in
the same 500 px block, is used nowhere else in `pikaraoke/` (grep). Both rules and the block are
gone; `phone-rows.css` and `base.html` are as specced.

ui-check: instance on port 5697 from this worktree (`FAKE_JOB_S=600`, `admin_password = pw`), phone
context (`is_mobile`, `has_touch`, scale 2), 412 x 915 and 360 x 640, joined through `POST
/singer`, the admin with the `admin=pw` cookie. 30 copies of one library song were added to the
instance's library (`Filler Artist NN`) so Browse and Processing have rows, and 12 songs were
queued for processing (jobs wait, 600 s each). Queue: the guest had four songs queued. Scripts,
output and screenshots: `/tmp/claude-1000/-home-ken-pikaraoke/525571b7-eb9b-488d-a7d1-337e940ee7eb/scratchpad/`
(`check_sticky.py`/`.out`, `check_sticky2.py`/`.out`, `check_sticky3.py`/`.out`,
`check_sticky4.py`/`.out`, `check_sticky5.py`/`.out` (port 5698, no jobs), `sticky_*.png`). The
first script's BRB reading was wrong (it tested `offsetParent` on a fixed element); the Queue rows
below are from the second script. Page scroll width equals the window width in every reading of
the first two scripts (the later three did not read it).

The bar, every page, both viewports, full load: at scrollY 0 it is at 5-57 px (top, bottom); at
scrollY 150 and at the page's end it is at 0-52 px. Computed `position: sticky`, `top: 0px`,
z-index 30 in every reading, and the element at the bar's centre is inside `.navbar` in every
reading. Scroll range on pages with short content (Home, Queue, Search, Info): 183 px at 412 x 915
and 128 px at 360 x 640 (the phone `min-height: 120vh`); Browse 1200 / 1475 (30 filler rows),
Processing 232 / 507 (12 jobs), Queue 428 / 703 (16 queued songs).

The pinned strip (`.pin-top`, computed `top: 52px` on all three pages), its top against the bar's
bottom (52 px):

| Page (viewport)               | scrollY 0 (bar 57) | scrollY 150       | scrollY 400     | page's end        |
| ----------------------------- | ------------------ | ----------------- | --------------- | ----------------- |
| Browse (412)                  | 130                | 52                | 52              | 52 (at 1200)      |
| Browse (360)                  | 130                | 52                | 52              | 52 (at 1475)      |
| Processing, 12 jobs (412)     | 130                | 52                | 52 (232 max)    | 52 (at 232)       |
| Processing, 12 jobs (360)     | 130                | 52                | 52              | 52 (at 507)       |
| Search, 25 synthetic rows (412) | 130              | 52                | 52              | 52 (at 972)       |
| Search, 25 synthetic rows (360) | 130              | 52                | 52              | 52 (at 1247)      |
| Browse letter with 2 songs (412 / 360) | 130       | -                 | -               | 52 / 52 (at 183 / 128) |

The synthetic Search rows are 25 `li.sr-row` of 64 px appended to the pin's parent from the script
(live search needs the network). The element just below the bar is inside `.pin-top` in every
stuck reading.

Pages whose pinned strip has a short parent (the strip sticks only inside its parent's box), pin
top and the element at the strip's centre, 412 x 915 / 360 x 640:

| Page, no rows                  | scrollY (412) | pin top (412) | box hidden at centre (412) | scrollY (360) | pin top (360) | box hidden at centre (360) |
| ------------------------------ | ------------- | ------------- | -------------------------- | ------------- | ------------- | -------------------------- |
| Search, no results (input 44 px)  | 100        | 52            | no                         | 100           | 52            | no                         |
| Search, no results             | 150           | 24            | no                         | 128 (max)     | 46            | no                         |
| Search, no results             | 183 (max)     | -9            | yes: navbar (input 3-47)   | -             | -             | -                          |
| Processing, no jobs (toggle 48 px) | 100       | 52            | no                         | 100           | 52            | no                         |
| Processing, no jobs            | 150           | 4             | yes: navbar (toggle 16-64) | 128 (max)     | 26            | no (toggle 38-86)          |
| Processing, no jobs            | 183 (max)     | -29           | yes: navbar (toggle -17-31) | -            | -             | -                          |

Browse with a 2-song letter does not do this (pin 52 at the page's end, both viewports).

Queue, the guest has songs queued (BRB visible): 412 x 915: BRB top 826, room between the bar's
bottom and the BRB bar 769 px at scrollY 0 (bar 57) and 774 px scrolled (bar 52). 360 x 640: BRB
top 551, room 494 px at scrollY 0 and 499 px scrolled. Screenshots `sticky_360_queue_brb.png`,
`sticky_412_browse_400.png`.

Overlays, Processing (admin), scrolled to 300 (412 x 915 / 360 x 640):

| Overlay                                  | 412 x 915                                           | 360 x 640                                          |
| ---------------------------------------- | --------------------------------------------------- | -------------------------------------------------- |
| Name pill tapped: settings form, z-index | 40; card 173.5-741.5; element at the bar's centre and at (20, 20) is inside `#singer-modal` | 40; card 36-604; element at the bar's centre and at (20, 20) is inside `#singer-modal` |
| Info-tip note forced open over the bar   | note at 20, 20 (300 x 147), z-index 40; element at (60, 30) is the note | same |
| `showNotification('toast probe')`        | display block, 818-886, 29 px above the window's bottom; element at its centre is the toast | 543-611, 29 px above the bottom; same |

The tip was forced: the Library tools tab (3 visible tips; the Jobs tab has none) with one note's
`is-open` class set and its `left` and `top` written, not placed by `info-tip.js`.

SPA moves from a scrolled page, 412 x 915 guest, a `window.__marker` set on the first load: Browse
(scrollY 400) to Search, Queue, Home, Browse, Info, each tapped from the end of the page just left
(400 or 183). After each: the marker is still set, scrollY 0, bar at top 5, computed `sticky`;
scrolled to 150 again: bar at 0-52 each time, Browse's pin at 52.

Batch rename, 360 x 640 admin, after the edit: no `#alpha-bar`; the bar at 5-57 at scrollY 0 and
0-52 at 128 (the end); no page errors. Console errors elsewhere: none, except the guest's Info page
(two 403s, "Failed to fetch system stats"), as logged in Phase 2.

Follow-up (Ken ruled option 1, same day; code below): `.pin-parent { min-height: 30vh }` under
`max-width: 1088px` in `phone-rows.css`, on Search's content div, `#pr-root` and `#browse-page`.
Same probes rerun on the empty pages (`check_sticky3.py`, `check_sticky5.py`, port 5698): Search,
no results, 412 / 360: pin top 52 at scrollY 100, 150 and the end (183 / 128), input 64-108, element
at the input is the input. Processing, no jobs: pin top 52 at 100, 150 and the end, toggle 64-112,
element at it is the pin. Tests (`test_files_routes`, `test_singer_page`, `test_home_page`) and
pre-commit clean on the four files (53 passed).

### Phase 4 (2026-11-30, Sonnet; code `2af877d1`)

Tests: none (CSS only), as specced. Pre-commit on the two files: every hook skipped ("no files to
check"; none covers CSS), so only "No Commit to master" ran. Not run: the full suite (Phase 6).

ui-check: two instances, `admin_password = pw`, `FAKE_JOB_S=600`, phone context (`is_mobile`,
`has_touch`, scale 2), 412 x 915 and 360 x 640, a guest and an admin joined through `POST
/singer` (the admin with the `admin=pw` cookie), the guest with two songs queued. New tree: this
worktree at `2af877d1`, port 5731. Old tree for the comparison: `git archive 68bc3548`, port 5732.
`:hover` and `:active` forced through CDP (`CSS.forcePseudoState`), computed styles read 700 ms
later (the theme's `a` rule has `transition: all 200ms`; a first run read straight after forcing
and caught the start of the transition, its numbers are discarded). Scripts and output in
`/tmp/claude-1000/-home-ken-pikaraoke/1d8d14c8-258f-4307-9078-480a7919e6ca/scratchpad/`:
`check_phase4.py`, `phase4_new.out`, `phase4_old.out`, `check_stepper.py`, `check_pr.py`,
`check_transition.py`. No page errors on the new tree at either viewport.

Forced `:hover`, label colour (rest, then hover on the old tree, then hover on the new tree), 412
x 915. The new tree's 360 x 640 reading is identical, line for line. The old tree's 360 x 640 run
stopped at its last reading (CDP lost the node when the Queue redrew); its hover rows had printed
and equal the 412 x 915 ones.

| Anchor button                                       | rest              | hover, old        | hover, new        |
| --------------------------------------------------- | ----------------- | ----------------- | ----------------- |
| Browse Queue (`a.add-song-link`)                    | rgb(8, 33, 18)    | rgb(29, 210, 175) | rgb(8, 33, 18)    |
| Queue "Add random songs" (`a.add-random`)           | rgb(8, 33, 18)    | rgb(29, 210, 175) | rgb(8, 33, 18)    |
| Queue "Clear the whole queue" (`a.qp-clear`)        | rgb(241, 122, 107) | rgb(29, 210, 175) | rgb(241, 122, 107) |
| Info `is-primary` x5 (Update youtube-dl, Log out, Quit, Reboot, Shutdown) | rgb(255, 255, 255) | rgb(29, 210, 175) | rgb(255, 255, 255) |
| Info "Clear preferences" (`is-danger is-outlined`)  | rgb(231, 76, 60)  | rgb(231, 76, 60)  | rgb(231, 76, 60)  |
| Edit page Cancel (`is-light`)                       | rgb(46, 51, 61)   | rgb(29, 210, 175) | rgb(46, 51, 61)   |
| Processing Continue (`#pr-run-continue`, banner unhidden) | rgb(255, 255, 255) | rgb(29, 210, 175) | rgb(255, 255, 255) |
| Processing "Pick lyrics" (`pr-btn`, injected)       | rgb(255, 255, 255) | rgb(29, 210, 175) | rgb(255, 255, 255) |
| Processing "Song Info" (`pr-btn is-outline`, injected) | rgb(219, 222, 224) | rgb(219, 222, 224) | rgb(219, 222, 224) |
| Playlist page Cancel (`button no-spa`)              | rgb(236, 238, 239) | rgb(29, 210, 175) | rgb(236, 238, 239) |
| Repair page Cancel (`button no-spa`)                | rgb(236, 238, 239) | rgb(29, 210, 175) | rgb(236, 238, 239) |
| Edit-words page Cancel (`button no-spa`, injected)  | rgb(236, 238, 239) | rgb(29, 210, 175) | rgb(236, 238, 239) |

Injected means the anchor was not on the page in the VM, so its markup (class list as in the
template or in `processing.html`'s row script) was added to the page and read there: Processing's
two row links (no job offers them here) and the edit-words Cancel (the song is not cue-timed, so
the route redirects to Song Info). The Continue banner was unhidden by removing `is-hidden`.

Nav, forced `:hover`, rest then hover, identical on both trees: Home, Queue and (i) icons white
then rgb(26, 188, 156); the name pill (`a.singer-pill`) white then white.

Forced `:active`, filter and background (rest, then pressed), new tree, 412 x 915 (360 x 640
identical). The old tree's filter is `none` on every row; its computed
`-webkit-tap-highlight-color` is rgba(51, 181, 229, 0.4), the new tree's rgba(0, 0, 0, 0) on every
element read.

| Element                                              | filter                 | background            |
| ---------------------------------------------------- | ---------------------- | --------------------- |
| Home transport `#pause-resume` (box unhidden)        | none -> brightness(1.2) | rgb(67, 77, 78), same |
| Home `.stepper-btn` (first match: disabled, no song) | none -> none           | transparent, same     |
| Guest form `.stepper-btn` (enabled)                  | none -> brightness(1.2) | rgb(67, 77, 78), same |
| Nav icon `a#queue`                                   | none -> brightness(1.2) | rgba(20, 22, 26, 0) -> rgb(42, 46, 55) |
| Name pill `a.singer-pill`                            | none -> brightness(1.2) | transparent, same     |
| Queue modal close (`button.delete`, no `.button`)    | none -> brightness(1.2) | rgba(0, 0, 0, 0.5), same |
| Queue row gear (`button.button.sr-gear`)             | none -> none           | rgb(67, 77, 78) -> rgb(91, 104, 105) |
| Queue now-card gear (`.button.now-playing-options-btn`) | none -> none        | rgb(67, 77, 78) -> rgb(91, 104, 105) |
| Queue own-row remove (`button.button.sr-del`, guest) | none -> none           | rgb(67, 77, 78) -> rgb(91, 104, 105) |
| Queue Add random (`a.button.add-random`)             | none -> none           | rgb(46, 204, 113) -> rgb(84, 217, 140) |
| Browse Queue (`a.button.add-song-link`)              | none -> none           | rgb(46, 204, 113) -> rgb(84, 217, 140) |

Differences from the spec text:

- The spec expects "a queue row button" to get the filter. Every button in a queue row, the Now
  card's gear and the row remove button carry Bulma's `.button` (`generateQueueRow`,
  `generateNowCard`), so the `:not(.button)` rule leaves them out; they show Bulma's pressed
  background (table above), same as on the old tree. The Queue control read for the filter is the
  modal's close button. The first Home `.stepper-btn` is disabled while no song plays, which the
  rule excludes by design; the enabled one was read in the guest form.
- `a:where(:not(.button))` also takes the theme's `transition: all 200ms ease` off anchor buttons.
  Their computed `transition` is the same on both trees: `background-color 0.294s, border-color
  0.294s, box-shadow 0.294s, color 0.294s` (Bulma's); the nav icon `a#home`, 0.2s on both.

Not checked here: item 3's cause (the headless browser paints no tap highlight), the held look on
a real tap, and whether text-only taps read too faint: Phase 7, Ken's phone.

### Phase 5 (2026-11-30, Sonnet; code `dabf032e`)

Tests: `tests/unit/test_singer_page.py` + `tests/unit/test_home_page.py`, 14 passed (new:
`test_the_bare_page_holds_no_inline_style`, asserts `<style` is absent from the bare `/page`).
Pre-commit clean on the four files. Not run: the full suite (Phase 6); `node` is not installed
here, so no JS syntax check beyond the pages loading.

Differences from the spec text: the moved block is dedented by 2 spaces at the end of
`custom.css` (that file's rules start at column 0; the text is otherwise as it was, checked
against `git show HEAD:...base.html` with `str.endswith`). The Jinja comment in `base.html` reads
"Shared CSS lives in custom.css; an inline style here would be dropped on the first tap to
another page." Grep for other `<style>` creators (`createElement('style')`, `insertRule`,
`adoptedStyleSheets`) over `templates/` and `static/*.js`: only `injectInlineStyles`. Grep, before
the move, for selectors the block sets (`.navbar`, `.singer-pill`, `#info`, `.singer-name`,
`.sliders-icon`, `.base-notification`, `tr:nth-child(even)`, `body`) in `static/*.css` and the
templates: only `bulma-dark.css` (loads before `custom.css`), `phone-rows.css:217` (reads
`--bulma-navbar-height`, sets nothing on them), and `batch-song-renamer.html`'s
`.songs-table tr` (see the last table below).

ui-check: two instances, `admin_password = pw`, `FAKE_JOB_S=600`, phone context (`is_mobile`,
`has_touch`, scale 2, 412 x 915 unless said), admin cookie, joined through `POST /singer`. New
tree: this worktree with the Phase 5 edits (committed afterwards as `dabf032e`), port 5741. Old tree for the
comparison: `git archive fdc9aa6e`, port 5742. Scripts and output in
`/tmp/claude-1000/-home-ken-pikaraoke/c42617a2-36a6-4588-b20e-765ac649e292/scratchpad/`:
`p5common.py`, `check_matrix.py`, `matrix_new.out`, `matrix_old.out`, `check_gap.py`,
`gap_5741.out`, `gap_5742.out`, `check_computed.py`, `computed_5741.json`, `computed_5742.json`,
`check_tr.py`, `check_tr2.py`, `tr2_5741.out`, `tr2_5742.out`, `check_shared_after_move.py`,
`shared_after_move.out`.

Head `<style>` texts after a tap on the nav link (touch tap, a `window.__marker` set on the first
load and still set after, so every move is an SPA move), against the same page's head `<style>`
texts on a full load (compared as an ordered list and as a multiset):

| Tree | Rows | Equal to the full load | Differ |
| ---- | ---- | ---------------------- | ------ |
| New  | 30 single moves (each of Home, Queue, Search, Browse, Processing, Info full-loaded, then a tap to each other page) | 25 | 5 |
| New  | 11 rows in 5 chains (Home, Queue, Browse; Search, Processing, Home; Info, Browse, Search; Processing, Info, Queue; Browse, Home, Info, Home) | 9 | 2 |
| Old  | the same 30 | 0 | 30 |
| Old  | the same 11 | 0 | 11 |

New tree, the 7 that differ: every one is a move to Info (5 single, 2 in chains). Info's
`<style>` (`.user-preference-container { display: flex; ...`) sits inside `{% block content %}`,
so on a full load it is in the body, 0 head styles; after the move the head also holds a copy of
it (1 head style). It is marked `data-page-style`; the next move (to Home, Queue, Browse, Search or
Processing) leaves exactly the target page's head set. Head styles after every move: 1, marked 1;
on a full load: 1 on each of Home, Queue, Search, Browse and Processing, 0 on Info, none marked
(the first page's styles are marked by `init`: 1 marked on each of those five). Page errors: none
in any row. Old tree: the extra style in every row is the shared block (re-injected; also still
there from the first load) plus, when the first page was not Info, that page's own styles (Home's
`:root` block, Search's, Browse's, Processing's).

The original symptom, `.box header.title` computed `margin-bottom` and the gap from the title's
bottom to `.box .content`'s top (px), after a tap from a full-loaded Home and after a reload of the
same page; Home's `--time-text-size` read on `:root`. Identical at 412 x 915 and 360 x 640:

| Tree | Page   | After a tap from Home: margin / gap / `--time-text-size` | Reloaded: margin / gap / `--time-text-size` |
| ---- | ------ | ------------------------------------------------------- | -------------------------------------------- |
| Old  | Browse | 8px / -4 / 1.25rem                                      | 24px / 12 / unset                            |
| Old  | Queue  | 8px / 8 / 1.25rem                                       | 24px / 24 / unset                            |
| New  | Browse | 24px / 12 / unset                                       | 24px / 12 / unset                            |
| New  | Queue  | 24px / 24 / unset                                       | 24px / 24 / unset                            |

Computed styles of the moved block's elements, full load, every property of each element (`html`,
`body`, `.navbar`, `.navbar-brand`, `#home` and its `i` and `span`, `#queue`, `#info` and its `i`
and `span`, `#current-user`, `.singer-pill-outline`, `.singer-name`, `.sliders-icon`,
`#notification-alt`, `.help .sliders-icon`, `.navbar-brand > .navbar-item`; the admin name
"SameName"), all six pages at 412 x 915 and at 1280 x 800: 216 element readings compared old
against new, 0 differing properties. `tr:nth-child(even)` was absent on all 12 page readings (no
table on those pages in the VM).

Rows of a table, the two rules of equal weight (the page's `.songs-table tr` at 768 px and under,
the shared `tr:nth-child(even)`), batch-rename page full-loaded (it lists no rows in the VM's
library, so a 4-row `table.songs-table` was added to `.box .content` by script; a tap on a link
added by script to that page from Queue did a full load on both trees, so there is no SPA reading
for it). Row backgrounds, rows 1-4, `background-color | display`, identical on both trees:

| Viewport  | Rows 1-4                                                                 |
| --------- | ------------------------------------------------------------------------ |
| 412 x 915 | rgb(36, 36, 36) \| grid, the same four times                              |
| 1280 x 800 | rgba(0, 0, 0, 0), rgb(50, 55, 55), rgba(0, 0, 0, 0), rgb(50, 55, 55), all `table-row` |

The same table added to Info at 412 x 915 (no page rule): the same four values as 1280 x 800.

The shared rules after SPA moves, new tree, Home full-loaded then a tap to Queue, Search, Browse,
Processing, Info, Home in turn: `.navbar` computed `position: sticky; top: 0px`, `#info` `min-width:
44px`, `#current-user` margin-left non-zero, `body` `min-height: 1098px`, `#notification-alt`
`position: fixed`, `.navbar-brand > .navbar-item > span` `display: none`, the same after every
move and on the full load; `showNotification('probe', ...)` gave `display: block` after every
move. Marker kept, page errors none.

Not checked here: the phone check of the title gap on Browse after a tap from Home (Phase 7).

### Phase 6 (2026-11-30, Sonnet; code `474a80d4`)

Tests: none (CSS only), as specced. Pre-commit on the four files: every hook that covers them
skipped ("no files to check"; none covers CSS or templates), the generic ones passed. Full suite,
run once after the code commit (`pytest -q`, this worktree at `474a80d4`, conda `pik`): 5246 passed in 97.33 s, no failures, none skipped or deselected by flags (output in the scratchpad's `full_suite.out`).

Changes: `bulma-dark.css` FORMS fills `.input`, `.textarea` and `.select select` with
`--dark-bg-secondary` and writes in `--dark-text-primary`; `.modal-card-body` fields take
`--dark-bg-primary`; the three coloured states keep only their 2 px border. `search.html` lost its
dark-field rule (fill, text colour, 6 px radius); its height, padding and flex rules stay.

Differences from the spec text:

- Disabled: no rule added. The one `card.find('input').prop('disabled', ...)` in
  `song_repair.html` (line 213) reaches only the radio inputs of the source cards (`.rp-src input`,
  `type="radio"`), which carry no `.input`. Grep over `templates/` for an `.input`, `.textarea` or
  `.select select` with `disabled` or `readonly`, in markup or in a `.prop('disabled', ...)` call
  on one: none (the `disabled` hits are all buttons, radios or the edit-words/repair textareas
  that style themselves).
- Two page rules held copies of what the theme now gives, so their copies were deleted: Queue's
  `.qp-howmany .input` (fill `--dark-bg-secondary`, text colour, 6 px radius) and Processing's
  `.pr-box .input` (text colour, 6 px radius). Processing keeps its `--dark-bg-primary` fill, one
  step darker than its `.pr-box` card (`--dark-bg-secondary`); Search's
  `#advanced-settings #direct-download-url` keeps its `--dark-bg-primary` fill for the same
  reason (the inset is `--dark-bg-secondary`). Bulma's computed radius on a field is 6 px at 412
  and at 360 wide, so the radius copies went with the rest. Not in the spec's file list; found by
  grepping `templates/` and `static/` for `.input`, `.textarea` and `select select` rules.
- Search's lyrics dialog is not a `.modal-card-body`: its fields sit on `.modal-content`
  (rgb(52, 60, 61), the card colour), so they take the default step-darker fill. Only the join and
  settings form is in a `.modal-card-body`.

ui-check: two instances, `admin_password = pw`, `FAKE_JOB_S=600`, phone context (`is_mobile`,
`has_touch`, scale 2), admin and guest joined through `POST /singer` (admin with `admin=pw`), 412
x 915 and 360 x 915 (the script's second viewport kept the height; the spec's 360 x 640 was not
used). New tree: this worktree with the edits (committed afterwards as `474a80d4`), port 5763. Old
tree for the comparison: `git archive 53b1a7f1`, port 5764. Scripts, outputs and screenshots in
`/tmp/claude-1000/-home-ken-pikaraoke/2ecb942c-7ce5-41f4-961a-8cd632dab68e/scratchpad/`: `check_phase6.py`,
`p6_new_412.out`, `p6_old_412.out`, `p6_new_360.out`, `shots/` (`new_412_*.png`, `old_412_*.png`,
plus `new_412_info_prefs.png` and `new_412_processing_tools.png` from `shot_info.py`),
`dbg_pr.py`. Page errors: none on either tree. App log of the new tree: no traceback, no 500.

Reached by script, not by taps: Processing's field is on the Library tools tab (clicked); Info's
cards were expanded (`.collapsible-header.is-collapsed` clicked); the Search dialog's lyric
sections were un-hidden and its `.modal` given `is-active`, with two options put in the list; the
Advanced box was opened by checking `#show-advanced`. Injected, because the VM's library offers
none: the pick-pass page lists no songs (0 rows), so an `<input class="input" type="search">` was
put in a `.pp-search` div; the batch-rename page lists no rows (0), so a
`<input class="input new-name">` in a `table.songs-table` stood in, its state classes set by
script with a 500 ms wait for the border transition; no page uses `.textarea`, so one was added to
Info as a probe. Focus was by `page.focus`; a field not visible reads as unfocused, so Processing
and Info were read after the reveals above.

Computed style per field, new tree, 412 wide. Fill and text are the same at rest and focused on
every row; border colour at rest, then focused (all 1 px, radius 6 px unless noted):

| Field | fill | text | border rest | border focused |
| ----- | ---- | ---- | ----------- | -------------- |
| Join form, then settings form `#singer-name` (`.modal-card-body`) | rgb(31, 36, 36) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Queue `#randomNumberInput` (admin) | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Processing `#pr-playlist-url` | rgb(31, 36, 36) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Search `#search-input` | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Search Advanced `#direct-download-url` | rgb(31, 36, 36) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Search dialog `#lyrics-custom-input` | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Search dialog list `#lyrics-dropdown` (select) | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Info `#pref-volume`, `#pref-genius-token`, `#pref-temp-dir`, `#pref-blocked-processing-words` | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Info selects `#pref-audio-device`, `#pref-language` | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Info guest login `input[name=admin_password]` | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Info probe `.textarea` (injected) | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Edit `#new_file_name` | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Playlist `#pl-url` | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Pick page `.pp-search .input` (injected) | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |
| Repair `#genius-q`, `#lt-q`, `#lrclib-q` | rgb(40, 47, 47) | rgb(255, 255, 255) | rgb(94, 109, 111) | rgb(26, 188, 156) |

Batch-rename field (injected `.input.new-name`), read 500 ms after each class change, 2 px border
on the three states, fill rgb(40, 47, 47) and text rgb(255, 255, 255) in all four:

| State | border rest | border focused |
| ----- | ----------- | -------------- |
| none | rgb(94, 109, 111), 1 px | rgb(26, 188, 156), 1 px |
| `is-success` | rgb(43, 167, 111) | rgb(43, 167, 111) |
| `is-warning` | rgb(241, 183, 14) | rgb(241, 183, 14) |
| `is-danger` | rgb(231, 76, 60) | rgb(231, 76, 60) |

Old tree, same fields: fill rgb(255, 255, 255) and text rgb(40, 47, 47) on every row above except
Queue, Processing and Search, which were already as the new tree reads them (rest and focused,
including the dialog list). Old batch-rename fills and texts: none white / rgb(40, 47, 47);
`is-success` rgb(222, 255, 240) / rgb(3, 85, 48); `is-warning` rgb(255, 243, 216) / rgb(103, 73, 5);
`is-danger` rgb(255, 213, 222) / rgb(77, 2, 18); borders as the new tree.

Geometry, old against new at 412: height, width, left padding, border width and radius on all 53
rest and focused readings are equal, including Search's four fields, Queue's field and Processing's
(the three whose rules were trimmed). New tree 360 against 412: the same except widths; every
fill, text and border colour equal.

Placeholder, `::placeholder` read with a temporary `placeholder` attribute on fields that have
none: rgba(235, 236, 240, 0.3) on every `.input`, on both trees (Bulma's). Only Processing's field
has a real placeholder in the markup. Blended on the new fills: rgb(92, 96, 97) on
rgb(31, 36, 36), contrast 2.47; rgb(99, 104, 105) on rgb(40, 47, 47), contrast 2.40. The same
colour on the old white fill: contrast 1.05. White text on the same two fills: 15.72 and 13.66.
Info's `.textarea` probe reads rgb(187, 187, 187) from Info's own `textarea::placeholder` rule. A
`select` has no placeholder.

Screenshots looked at (new tree, 412): `new_412_join.png`, `new_412_search_dialog.png`,
`new_412_info_admin.png` (scrolled to the bottom, no fields in view), `new_412_info_prefs.png`,
`new_412_processing_tools.png`; the others are saved, not opened.

Not checked here: the phone check of one admin page with a field (Phase 7); the pick-pass
page's picker and the batch-rename page's real rows (the VM has none: the pick page and
batch-rename page read through injected markup, as above).

### Phase 7 follow-up (2026-11-30, Sonnet; code `d2b2e43d`)

Tests: none added (CSS and template only). Full suite at `d2b2e43d`'s tree, `pytest -q`, conda
`pik`: 5246 passed in 93.32 s. Pre-commit on the six files: generic hooks passed, none covers CSS
or templates.

ui-check, this worktree on port 5683 (`admin_password = pw`, 66 songs: Browse B 30 rows, P 25, M
8, Z 3; Processing 25 jobs; Search live, 30 results), phone context (`is_mobile`, `has_touch`),
guest and admin joined through `POST /singer`. Scripts and outputs in
`/tmp/claude-1000/-home-ken-pikaraoke/cbc272fc-469c-4414-b0a8-c0d4145291ec/scratchpad/`:
`measure.py`, `measure_before.out`, `measure_after.out`, `shot_top.py`, `regress.py`,
`queue_guest.py`, `shots/`. Page errors: none.

Bar top (px) at scroll 0 / 40, before and after; strip top at the end of the scroll after:

| Viewport  | Bar before | Bar after | Strip top at end, after (Browse B, M, Z; Processing; Search) |
| --------- | ---------- | --------- | ------------------------------------------------------------ |
| 412 x 915 | 5 / 0      | 5 / 5     | 57 (B); 130 (M, Z: no scroll); 57; 57                         |
| 360 x 640 | 5 / 0      | 5 / 5     | 57 (B, M); 130 (Z: no scroll); 57; 57                         |

The bar's bottom is 57 px with it stuck. Before, the strip's top at the end was 52.

Scroll left past the content (`scrollHeight - innerHeight`), before and after:

| Viewport  | Home, Queue (no song), Browse M, Browse Z before | after            |
| --------- | ------------------------------------------------ | ---------------- |
| 412 x 915 | 183, 183, 183, 183                               | 0, 0, 0, 0       |
| 360 x 640 | 128, 128, 155, 128                               | 0, 0, 155, 0     |

Browse M at 360 x 640 has 155 px left after because its 8 rows are taller than the screen (page
height 795). Also 0 on Home, Queue, Browse Z and M at 411 x 914 @2.625, 393 x 851 @2.75,
390 x 844 @3 and 360 x 800 @3. Info, Browse B, Processing and Search scroll for their content
as before (Info 1480 / 1861 px).

Screenshots of the top 150 px of Browse B at scroll 300, 412 wide at 3x: with only `top: 5px` the
previous row's green Queue button and title showed in the 5 px above the bar
(`shots/browse_after_y300.png`); with the `::before` the band is page colour
(`shots/browse_masked_y300.png`).

Other readings: desktop 1280 x 800, Browse B: bar top 5 at rest and at scroll 400, strip top 57.
SPA move from Browse at scroll 900 to Processing: scroll 0, bar top 5. Queue as a guest at
360 x 640 with songs queued, scrolled to the end: last row bottom 507, BRB bar top 551, page
height 1103. (The same at 412 x 915 had no BRB bar: the queue refused the songs a second guest
sent, so that guest had none of its own.)

Not checked here: the new bar on a real phone or in Firefox's mobile mode.

## Plan log

| Date       | Commit     | Step                                                                  |
| ---------- | ---------- | --------------------------------------------------------------------- |
| 2026-11-23 | `573802ac` | Plan recorded; waiting on the revamps.                                |
| 2026-11-23 | `25aeda8f` | Ken: keep the gif's yellow, add the tap flash; slot is 60 px.         |
| 2026-11-23 | `50bdab19` | Ken: burger menu becomes an (i) icon to the Info page.                |
| 2026-11-23 | `d0b13a34` | Ken: the (i) sits near the bar's right edge.                          |
| 2026-11-30 | `754da251` | Ken: adds items 5-7 from open issues; no "in queue" marker.           |
| 2026-11-30 | -          | Phase 0: rebased onto `dev` `1507d29f`; bars checked; spec written.   |
| 2026-11-30 | `9f437935` | Phase 1 (item 1): bars for every viewer on Home and on Queue's card.  |
| 2026-11-30 | `384211e7` | Home's bars no longer restart on a push; Queue's restart left as is. |
| 2026-11-30 | `4df6beda` | Phase 2 (item 4): the (i) replaces the burger menu in the nav bar.    |
| 2026-11-30 | `570c7a51` | Phase 3 (item 2): the nav bar sticks on every page; dead letter-bar CSS gone. |
| 2026-11-30 | `ac3d972c` | Ken ruled option 1: a 30vh parent keeps strips under the bar on short pages. |
| 2026-11-30 | `2af877d1` | Phase 4 (items 3, 5): tap highlight off with a pressed tint; link colours skip `.button`. |
| 2026-11-30 | `dabf032e` | Phase 5 (item 6): base.html's shared CSS moves to custom.css; the SPA marks and drops the first page's styles. |
| 2026-11-30 | `474a80d4` | Phase 6 (item 7): every text field is dark on every page; state colours show as the border. |
| 2026-11-30 | `22312a84` | Review fixes: the bar's parent covers the scroll (rode up 15 px on Home at 820x1180); overscroll one variable; Processing rows pressed look; dead navbar CSS. SPA style order logged on `dev` `4ec96066`. |
| 2026-11-30 | `d2b2e43d` | Ken: the bar stays where it sits at rest (`--page-gap`), the phone page's extra scroll is gone. |
