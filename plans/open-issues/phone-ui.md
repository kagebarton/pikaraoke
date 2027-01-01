# Open issues: Phone and admin web pages

Part of `plans/open-issues.md`; the rules for entries are there.

## Web pages (pre-existing on `Dev2027`)

- **On an SPA move the new page shows before its own styles arrive.** `navigateTo`
  (`static/spa-navigation.js`) swaps in the new page's markup first, then waits for
  `loadExternalResources` (which can fetch a stylesheet such as `phone-rows.css`), and only
  then injects the page's inline styles. Until then the new markup wears the old page's
  styles, so on a slow phone's first tap the page jumps once the styles land. Moving the
  style steps ahead of the swap is not two lines: `loadExternalResources` also loads the
  page's scripts, which must not run before the new markup is in. Found 2026-11-30 in the
  `ui_tweaks` review (`1507d29f..474a80d4`, on tag `archive/ui_tweaks`); pre-existing. Not ruled.
  Triage 2026-12-15: parked (cosmetic, and the fix reorders script loading).
