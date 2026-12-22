# Failed downloads keep their queue row, and a refused slot is explained

Model: Claude Opus 5.6 (spec 2026-12-22). Executor: Claude Sonnet 5.6. Size: Medium (Ken).

Branch `failed_downloads`, off `dev` at `743abed8`. Entry: `plans/open-issues/phone-ui.md`,
"Server messages never reach a screen".

## Rulings (Ken, 2026-12-22)

1. No toasts. The dead `notification` channel is deleted, with the "Hide notifications" checkbox
   and the `--hide-notifications` option.
2. A failed download keeps its queue row, marked failed. A cancelled one still loses it.
3. The Processing page's failed download row gets **Retry**: it downloads again and the queue row
   goes back to "downloading" in its place, under its singer. The queue's wording stays.
4. Asking for the same video again also revives the row in place, under its first singer. A
   different guest is told it is already in the queue.
5. Failed rows, of either kind, don't count toward the song limit. A retry may take a guest over.
6. Queue on a video already downloading without a slot gives the guest a slot.
7. Over the limit, the download still runs and the button says "Added" in amber, with the reason
   under it. The dialog stays open until the guest closes it, for every answer with a message.
8. Dismiss on Processing removes the queue row too. Dismissing only the queue row leaves the
   Processing row; a Retry then downloads for the library only.
9. Ken checks from screenshots of a VM run. No Windows run before landing.

## Commits

**1. Delete the channel.** Remove `send_notification`, `log_and_send`, `now_playing_notification`
and its reset, the `notification` listener, the `clear_notification` socket handler, the
preference, option and checkbox. Each emit becomes a plain `logging` call at its level, or goes
where a log line beside it already says the same. `flash()` and the pages' own
`showNotification()` stay.

**2. Failed downloads keep their row.**
- `QueueHold`: `download_error` sets the row to `failed`; `download_cancelled` drops it. Match by
  video ID, not link text (`youtu.be` and `watch?v=` are one video).
- `QueueHold._on_download_queued`: a failed row for the video goes back to `download` with the
  new link, keeping its title, whatever `enqueue` says. This one path serves rulings 3 and 4.
- `PipelineTracker.retry`: a failed download calls `queue_download(..., enqueue=False)` outside
  the tracker lock. `_on_download_queued` there drops the video's old failed row. `dismiss` of a
  failed download emits `download_cancelled`, which frees the queue row.
- `DownloadManager`: clear `active_url` before `download_error` goes out, or a fast Retry is
  refused as already downloading.
- `LibraryTools` forgets a playlist song's source and language on cancel only, so a Retry keeps them.
- `is_user_limited` skips failed rows. Processing's line reads "Download failed: retry or dismiss".

**3. The tap gets the real answer.**
- The slot moves out of the `download_queued` event into a `QueueHold` method the `/download`
  route calls after `queue_download`, when the box is ticked: the guest's own row for the video
  is a success; another guest's is "already in the queue"; otherwise a new `download` row, or the
  limit's refusal. The reply carries `queued`, `message` and `already_queued`.
- **Race:** the download can land or fail before the row exists, and its event then finds nothing.
  After adding the row, look for the video in the song list (not `find_by_id`, which can match a
  part-written file): found, give the row its path and `settle()` it; not found and no longer
  waiting, mark it failed. Do these reads outside the queue lock, which stays a leaf.
- `search.html`: a new amber "Added" answer; an answer with a message does not fade the dialog.
  Advanced's Download shows its reason in the page's notice, as a card's Queue does today.
- Delete the open-issues entry and tick item 2 of "Next work".

Limit text: "Added to the library only. You're at the limit of %s songs in the queue."

## Tests

Real `EventSystem` and `PreferenceManager`. Cover: fail, retry, land in the same place; asked again
by the same and by another guest, with the other link form; cancel; both dismisses; the limit with
a failed row; a slot on a running download; both orders of the race in commit 3.

## Check (gate: Ken looks at the screenshots)

`ui-check` on the VM at phone width, with a video ID that doesn't exist for the failure and a
stand-in downloader that fails once for the retry. Screenshots: the failed row as its singer, as
another guest and as admin; Processing with Retry; the row downloading again in its place; the
over-limit dialog; "Already queued"; the Info page's Display group.

Then one `/code-review medium 743abed8..HEAD` by Opus in a fresh session, then landing.

## Assumed (Ken can overrule)

- The TV keeps leaving failed rows out.
- With fair queue on, a failed row still counts as one of its singer's turns when their next song
  is placed, as a song that failed processing does today.
- A download that lands when its song is already queued under another row drops the held row and
  logs it: the tap is long answered.

## Build notes (Claude Sonnet 5.6, 2026-12-22)

Commits 1-3: `bd7166d6`, `d84deb73`, `5f631a21`. Check run on the VM, screenshots in
`.claude/ui-check/failed_downloads/` (untracked; the stand-in app and check script are in its
`scripts/`). Waiting on Ken. Full suite: 6635 passed with `opencc` supplied from a scratch folder;
the `pik` env lacks it, and 11 lyrics-search tests fail there without it.

**Guessed** (the plan was silent):

- Rows are matched by video ID, or by the link itself when it has none (a mistyped link is accepted
  by the page, and its failed row would otherwise stay "downloading").
- The reason under the dialog's button keeps the red line a refusal already used; Advanced's notice
  stays red too.
- With "Add to queue" unticked the reply stays `{"status": "ok"}`.
- A tap whose video has a failed row by then (it failed between the two calls) is answered by that
  row's singer, as for a downloading one.
- `queue_download` lost its `enqueue` argument (and the event its key): nothing read it any more.
  `DownloadManager.is_waiting` takes the same ID-or-link key.
- Former messages log at their old level ("Clear queue" at error); quit, shutdown and reboot, which
  logged nothing, log at info.

## Review (Claude Opus 5.6, `743abed8..HEAD`) and fixes (Claude Sonnet 5.6)

Screenshots accepted by Ken. Three findings, all fixed:

1. A failed playlist download's source and language, kept for Retry, also went to a later request for
   the video. A queued `/download` now forgets both, and a playlist add with no language clears the
   old one; Retry keeps both. (`03c3ff67`)
2. `register_download` listed the song before writing its row, so a queue slot catching up in between
   read no state and dropped the new queue row. The row is written first. (With 3.)
3. A tap whose new row `_catch_up` removed as a duplicate was answered as queued. It now says
   "already in the queue", or success when the queued row is the same guest's.
