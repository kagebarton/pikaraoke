# Info page restyle: decisions so far

Model: Claude Sonnet 5.5 (decisions only; the build plan is not written yet)

Restyle `/info` (`pikaraoke/templates/info.html`) to match the revamped phone pages. Branch
`info_restyle`, cut from `dev` 2026-12-04.

Mockup board (standalone canvas, not yet moved onto the Phone UI reference):
https://claude.ai/artifact/2WbyiT5WWsewLXYbfVqYfX (slug `0c3b438b-9bfa-40f7-bfc6-e998f703f116`).
Boards: `InfoSettingsNumbers` (Settings, Audio group), `InfoSystem`, `InfoPower`.

## Ruled by Ken, 2026-12-04

- **Both devices.** The admin side is used on a phone and at a desk.
- **Numbers are plain number boxes.** Every numeric setting is a 44px number box in its row, beside a
  short label with an (i) note for the long explanation. No steppers (the board compared both).
- **Autosave stays.** One second after the last change, with the success or failure toast.
- **Regroup, not only restyle.**
  - Three tabs: Settings, System, Power.
  - Settings picks its group with pills: Audio, Subtitles, Display, Queue, Advanced. Playback is
    split into Audio and Subtitles.
  - System: CPU, disk and memory tiles, a key/value card of versions, Update yt-dlp, and the Pi
    filesystem expand on a Pi.
  - Power: Quit, Reboot, Shut down, Clear preferences, Log out.
- **No QR on the page.** The URL shows large with Copy link and Share buttons. The TV overlay keeps
  drawing its own QR.
- **Destructive actions confirm inline**, not with `window.confirm`.

## Consistency pass, ruled by Ken 2026-12-04

The boards were checked against the live CSS and the Phone UI reference, then redrawn:

- **URL teal** (a link), **Copy link and Share both grey**: blue means chosen, amber means a warning.
- **On/off settings are a checkbox**, not a switch: the app has no switch, and green means Queue/success.
  The checkbox sits on the right, in the number boxes' column, and the whole row toggles it.
- **A setting that only applies when another is on is its sub-row.** Normalize audio volume, then
  Target loudness (LUFS) under it: no divider, label indented, faded and disabled while Normalize is
  off. "Normalized loudness" is renamed "Target loudness".
- Share card above the tabs on every tab; it and the admin password are the guest's whole page
  (new `InfoGuest` board). Log in is grey.
- The v2 frame (nav bar, `#343c3d` page box, 32 px regular title); inner cards `#282f2f`, since
  `#343c3d` cards vanish into the box. 13 px secondary text `#b5bfc0`, not `#8c9b9d` (contrast).
- Tabs as Song Info's (bold, active white over a teal underline); pills as Library tools'; (i) is the
  plain 16 px icon of `info-tip.css`; section labels as Processing's (13 px, normal case).
- Update yt-dlp uses Processing's run card (title, grey line, button on the right): its grey line
  carries data (the installed version).
- **Power has no explanation lines** (Ken): a grey line is for data, an explanation goes in an (i).
  What Quit vs Shut down means, and "shut down before you unplug it", sits in the Shut down
  heading's (i); Clear preferences' meaning in the Preferences (i). Quit / Reboot / Shut down are
  one row of red outline buttons; Clear preferences one full-width red outline button. The confirm
  opens under the row in the same card, red action first, then Cancel, as Force sync does.

## Not yet decided or checked

- Whether the `/qrcode` route (`routes/images.py`) and `qr_code_path` (`karaoke.py`) have any user
  left once the page drops the image; delete them if not.
- Share button: Web Share API where the browser has it, hidden otherwise.
- The two untranslated labels (Genius token, temp dir) get `trans` blocks.
- The `si-*` and `rp-card` styles would be a third copy on this page: extract into
  `library-pages.css` rather than copy.
- Translation catalogs are regenerated once, at the end.

## Next

Ratify the mockup, move it onto the Phone UI reference canvas, then write the build plan. No route
changes expected.
