# Open issues: Future features

Part of `plans/open-issues.md`; the rules for entries are there.

## Future features

- **Genius-backed name refinement.** The rename suggester (`song_naming`) could
  fill in what a video title leaves out from the song's Genius pick: the
  featured artists (Genius's artist line usually names them; not checked
  across the library) and the release year. Today the bundle keeps only the
  pick's id, title and artist (`library_regen`), so the year Genius search
  returns (`GeniusHit.year`) is dropped, and the suggester reads the pick's
  artist only when the title names no artist at all. Open: a year on an
  ordinary song changes the naming convention (today only film songs carry
  one, `Movie (Year) - Title`), so Ken rules the form first. Last.fm was
  weighed and ruled out (Ken, 2026-12-04): its track search returns no year,
  lists features inconsistently, and cannot strip junk words, which the
  suggester already does. Raised 2026-12-04 scoping `song_info_fold`; not ruled.
  Triage 2026-12-15: parked (feature; Ken rules the name form first).
- **Flag finished-karaoke lines that are shifted, for an eyeball and a repair.**
  Raised by Ken 2026-11-12 after the Decision 30 listen (record:
  `plans/lrclib-shift-check.md` Results row 9 on tag `archive/lrclib_fit_pick`): on
  three LRCLIB-timed songs, lines that "come in early but end on time" and one late
  stretch. Tried once, scratch only, on those three songs' bundles: the finished
  lines (`output_line_timings` + `lyrics.lines`, as an SRT) put through
  `srt_slice_fit.fit_slice` against the bundle's `transcribe_words`, then each
  line's `offsets` at the bar's 1.5 s. It caught three of the five spots Ken heard:
  Crazy 1:51 (+4.6 s early), Quit Playing Games 2:32 (+3.2 s) and the first two lines
  of its late stretch (rest unheard by whisper). It missed Reflection 3:11 (line unheard)
  and Quit Playing Games 0:52 (0.7 s). It also flags lines nobody listened to
  (7 / 2 / 4); the false-alarm rate is unknown. A long first `\k` word is no signal: nearly
  every line has one. Possible shape: computed at the end of each run, a Tools-tab
  list beside "poor" and the flagged lines with time and direction on Song Info. Open:
  no tool fixes one line's time today (Edit words keeps times, Repair swaps the whole
  source), so the flag needs a nudge tool or an automatic fix; `onset_loud_start`
  (landed 2026-11-16, tag `archive/onset_loud_start`) fixes the early-start kind
  where the transcriber hears the first word at the rise, once a song is regenerated. Cheap
  next step: run the check over the whole library (VM, read-only) and have Ken
  listen to a sample of flagged lines.
  `cue_heard_rescue` (record: `plans/cue-heard-rescue.md` on tag
  `archive/cue_heard_rescue`) sized the kinds on the library's 177 cue-route
  bundles, 2026-11-13. Most far-off whole lines have only their first word early
  and the rest of the line agrees with the transcriber (about 250 caption lines
  and 40 LRCLIB lines); that large group is `onset_loud_start`'s. Whole lines
  displaced as a whole number about 27. Rule D re-aligned them where heard, and
  by ear 3 of its 6 kept lines went onto the wrong audio, so it was left out.
  Of Ken's five spots, Quit Playing Games 1:57 and Crazy 1:51 are fixed (rules
  A1 and B); Quit Playing Games 0:52 and 2:32 and Reflection 3:11 are not. The
  flag itself is still unbuilt. Not ruled; ask the CLAUDE.md design questions
  before any plan.
  Triage 2026-12-15: parked (feature; timing cluster's first step if it opens).
- **Repair's LRCLIB timing: the match on disk gets no verdict when the search doesn't list
  it.** Belle's disk match is refused (`unclaimed`) and sits first with no label above
  row 1's `best fit`; only the card the page loads for a `?source=lrclib` link says so.
  Fitting it with the rest raises whether the disk record joins the pick order and can take
  `best`. Not a regression. Raised 2026-11-26 (R4, `plans/repair-lrc-fit-list.md` on the branch).
  Triage 2026-12-15: parked.
- **Rename PiKaraoke to gpukaraoke.** Ken, 2026-11-23, "to better reflect what the
  project is now". Not decided, and the scope (package, repo, UI strings) not
  discussed. Moved out of `tv_screens` 2026-11-25: that branch only puts the new
  `gpukaraoke` wordmark logo on the inter-song screen. Record: `plans/tv-screens.md`
  on tag `archive/tv_screens`, Decisions 2026-11-23 item 1.
  Triage 2026-12-16: parked (future feature).
- **Translate the TV screens.** The phone pages go through gettext; the TV overlays
  (`overlay_manager.py`) never have, so their text is English whatever the language
  setting. Ken, 2026-11-25: the new inter-song and during-song screens stay English
  for now. Record: `plans/tv-screens.md` on branch `tv_screens`, Decisions 2026-11-25
  (inter-song screen).
  Triage 2026-12-15: parked (Ken: English for now).
- **An internet address for the phone remote, so Android 17 guests can connect.** Raised by
  Ken 2027-01-01: many guests had a hard time connecting at the session on 2026-12-31. Likely
  cause, not confirmed (no phone models or Chrome errors collected): Android 17 blocks Chrome
  from local addresses until it gets the "Nearby devices" permission
  (`ERR_TOO_MANY_RETRIES`, `ERR_LOCAL_NETWORK_PERMISSION_MISSING`). HTTPS on the local address
  does not help: the block is on the address (Android's docs count 192.168/16, 10/8, 172.16/12
  and 100.64/10 as local; internet access is unaffected). Proposed: a tunnel to this PC,
  Tailscale Funnel first choice (beta, unstated bandwidth cap, guests need no app; not
  installed on this PC), a Cloudflare named tunnel if Ken has a domain there. Not tried.
  To settle: with no admin password every visitor is an admin and can shut the PC down, so a
  public address needs one, and what non-admins can do needs a check; `--url` puts the address
  in the QR code but is also the only origin Socket.IO accepts (`app.py`), so phones on the
  local address would probably lose live updates; the local address stays on the TV as the
  fallback when the internet drops. First step: get the Android version and Chrome error from
  a guest whose phone failed. Stopgap: allow "Nearby devices" in Chrome's app permissions, or
  use Firefox. Size: Medium. Not ruled.
- **A QR code on the TV that joins guests to the host's Wi-Fi.** Ken, 2027-01-01: shown once
  the laptop is on that Wi-Fi. Its own feature, separate from the internet address above; it
  does not fix the Android 17 block. Settle the TV layout for both together (1. join the
  Wi-Fi, 2. open the remote, the local address in small print). Likely shape: the standard
  Wi-Fi QR text, built from the network name and password Linux has saved; not checked whether
  the app can read the password without a permission prompt. To settle: the code gives the
  password to anyone who sees the TV (suggested: an admin switch, off by default); the app
  works out its address once, at startup (`karaoke.py`, `self.url`), so joining a network later
  can leave the existing remote QR code wrong, and both codes should follow the network; guest
  networks that keep devices apart still block the local address; login-page and
  individual-login networks are not covered. Size: Medium, small. Not ruled.
