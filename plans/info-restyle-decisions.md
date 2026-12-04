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
