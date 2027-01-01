# Open issues

Model: Claude Opus 5.5 (2026-10-26)

What is still open across the branches. Each entry says where its
full record is; the record stays there (raw detail, provenance), these files only
point. Delete an entry when it is fixed or ruled closed; the commit is in git and the
full record is on its tag. Plans live on their own branches, so a
"record" path names the branch.

Work is on `Dev2027`, cut from `master` on 2027-01-01. Every commit there ends with
`Feature: <name>`, and `Dev2027` is squashed onto `master` by feature at year end
(`CLAUDE.md`, Commits). Where an entry cites `dev` with a date or hashes, it means the old
branch, now tag `archive/dev2026`.

Sources gathered on 2026-10-26:

- `plans/web-library-tools.md` on tag `archive/web_library_tools` (its "Not fixed" sections
  3.1i, 5.1f, 6.1e, 7.1f, 8.1f, 8.2e, the "Seen, not changed" notes in the
  Results log, D9, and the Phase 7 / Phase 8 check rows).
- `plans/library-tools.md` on tag `archive/web_library_tools` (the 2026-10-20 real-world run).

## Working through the list

Agreed with Ken 2026-12-15.

1. **Clear the open branches first** (below): land or retire them before fixing entries,
   so fixes don't collide with them.
2. **Triage one area file at a time (Opus).** Mark every entry: drop (its scenario is
   outside the production profile in `CLAUDE.md`, or it is ruled, accepted, or only a
   note), its kind (a bug Ken hits, a latent bug, cleanup, research, feature) and its
   size (Small, Medium, Large). Ken approves the cuts before any entry changes. Kept
   entries get a `Triage:` line with their size and wave.
3. **Fix by area, not across the whole list.** One Sonnet session takes one area file's
   Small entries, a few commits on `Dev2027`; each commit deletes the entries it fixes.
4. **Order:** data loss first, whatever the area; then Small bugs Ken hits, by area;
   then cleanup a third copy has earned; then the research clusters, each as one themed
   Large plan (cue align, cue rescue, stacked lines, backing vocals, search ranking,
   Chinese timing; the first four are parked 2026-12-23 in `alignment-parked.md`, and the two
   backing-group parsing entries are parked in `alignment.md`),
   never entry by entry; `future.md`, ruled items and the Windows test notes stay parked.
5. **Entries waiting on Ken's decision** (marked "Ken waits on ...") are batched and put
   to him together, not built around.
6. **Sequence (Ken 2026-12-15):** triage every area file first; each triage ends with a
   ready Sonnet prompt for that area's Small entries. Then run all the Small prompts, wave 1
   before wave 2 within an area. Then the entries tagged "Ken's decision", put to him
   together. Medium and Large entries come after, each through `feature-process`.
7. **Park what no song shows (Ken 2026-12-23).** Before planning or fixing an entry,
   count the library for it. If no song shows it, park it with the count and date until a
   later review finds one.

### Next work (Ken 2026-12-22)

In this order. Each entry named here carries its ruling as a `Ken 2026-12-22` line.

1. **Done 2026-12-22.** Small run 10: a broken `config.ini` and the 30-a-second reels (tv.md).
2. **Done 2026-12-22.** **Medium:** failed downloads keep their queue row, and a refused slot is explained.
3. **Done 2026-12-22.** Medium: a hand-edited backing group always stays (alignment.md).
4. **Parked 2026-12-23.** Large: cue align, the late repeated words (`alignment-parked.md`).
   Ken's listen is read and the design questions are ruled (in the entry). No plan or branch.
   If it reopens, the first step is Ken's "dance, dance" listen. The last-line crawl was read
   and parked 2026-12-22; it moved to `alignment-parked.md` with the other cue-align entries.

Waiting for more songs, because the library shows each in one song or none: SexyBack's blocks,
Takedown's early line (both in `alignment-parked.md`), acts with a channel noise word (search.md).
Unplaced ("stacked") lines (`alignment-parked.md`) wait too: few songs still use the joint route.

Parked 2026-12-23: all of `alignment-parked.md` (cue align, cue rescue, the late repeats, the end
snap, LRCLIB timing picked at download, the backing echoes), the rest of search ranking, Chinese
timing, and the rename-during-sync race.

Counts behind this: Ken's Windows whole-library regen log of 2026-11-20 (songs 26-241 of 241, so
216 songs: 150 on the cue route, 66 joint), read 2026-12-22. 32 of the joint songs moved to
LRCLIB timing on 2026-11-26. Today's bundles were not read.

### Small runs (triage done 2026-12-15)

Each run is one Sonnet session on `Dev2027`, one commit per fix (entries tagged "one fix with" or
"folded into" share a commit), each commit deleting the entries it fixes. Run them in order;
tick a run here when it is done. Not in any run: entries tagged Medium, Large, a cluster,
parked, "Ken's decision", "Ken's chore", or "Small only if Ken waives the pipeline rule".

1. **Done 2026-12-15** (the `admin=` entry stayed: no fix touched `home.py`'s route).
   phone-ui.md: every `Small, wave 1` entry (BRB and timed-out Pause are one fix: the pause
   route sets paused or playing). The `admin=` entry rides along if `home.py` is touched.
2. **Done 2026-12-15.** search.md: "A video asked for again" with "A lyric choice can be left", then the m:ss clock.
3. **Done 2026-12-16.** library.md wave 1, failed-regen `.lrc` first; the `youtu.be` entry reuses run 2's check.
4. **Done 2026-12-16.** library.md wave 2.
5. **Done 2026-12-16.** tv.md: the AFTER THAT list (wave 1), then the overlay send retry (wave 2).
6. **Done 2026-12-16.** Small, wave 2 in pipeline.md, alignment.md and future.md: Song Info's download-check note,
   History's version names, Song Info's added-line count, Repair's step 2 LRCLIB order.
7. **Done 2026-12-16.** Small, wave 3 (Ken's rulings of 2026-12-16): library.md's movie label (the sheet on disk wins);
   alignment.md's empty Movie subtitles box (the edited sheet fills it); the failed-vs-refused
   re-align with pipeline.md's `stable_whisper.align` traceback (one fix); the LRCLIB origin
   names module.
8. **Done 2026-12-18.** search.md: the bare-page retry recheck with yt-dlp 2026.12.12 saw no bare page in 48 fetches,
   so the retry stays and the entry is parked until a bare page shows in the log or the next bump.
9. **Done 2026-12-18.** library.md's `add_songs` title column and the search page's Genius-outage message;
   phone-ui.md's `admin=` on the `home.py` route. No entry was moot.

## Area files

Entries live in one file per area under `plans/open-issues/`. Read only the files for the code you touch; add a new entry under its area's heading, or a new heading in the area file that fits.

- [`library.md`](open-issues/library.md) — Library tools, files, renames and downloads: Library tools: small, unruled; Library tools: rare races and timing windows; Movie splits; Bilibili downloads; Downloads: extra YouTube calls
- [`search.md`](open-issues/search.md) — Search: Search results
- [`pipeline.md`](open-issues/pipeline.md) — Pipeline and lyric sources: Pipeline and Chinese lyrics (the cancel entry); Film subtitles; Chinese timing
- [`alignment.md`](open-issues/alignment.md) — Lyric alignment and timing: Edit words; Backing vocal lines (the two group-parsing entries); First words on a held note
- [`alignment-parked.md`](open-issues/alignment-parked.md) — Alignment issues, parked 2026-12-23 (Large; reopen only when Ken says): late repeats; words before a pause; last line and endings; missing or stacked lines; lines early, late or re-paced; echoes
- [`phone-ui.md`](open-issues/phone-ui.md) — Phone and admin web pages: Web pages
- [`tv.md`](open-issues/tv.md) — TV screens: TV screens
- [`future.md`](open-issues/future.md) — Future features: Future features

## Ruled: own branch or plan

(none)

## Out of scope by design (web plan D9)

Regenerating non-video songs (`.mp3`, CDG `.zip`);
regenerating the translation catalogue for the new strings; keeping the
processing queue across a restart (queued regen jobs are lost, and the bulk run
that queued them is already closed; 7.1f).

## Open branches (on origin)

- `chinese_second_pass` (`879bb693`): Large, specified 2026-12-27, nothing built; next is Phase 0.
  Times Chinese songs inside LRCLIB line windows: `plans/chinese-line-windows.md` on the branch.
- `pipeline_rebuild` (`028509b3`): findings only, a likely 2027 item (Ken 2026-12-30). How the
  processing pipeline would be built today, with questions for Ken before any plan:
  `plans/pipeline-rebuild.md` on the branch. Includes a probe of pasted choruses the app times
  differently (`plans/pipeline-rebuild/repeats-probe.md`), and the faults and methods from the
  overnight hand-timing run of 2026-12-30 (`plans/pipeline-rebuild/overnight-run.md`; measured, not
  heard, except two songs). No app code, nothing ruled.
- `app_redesign` (`b545a440`): findings only (2026-12-30). What outside karaoke processing could use
  a redesign (song progress, phone page loading, title reading), with questions for Ken before
  any plan: `plans/app-redesign.md` on the branch. No code, nothing ruled.

## Test suite (Windows box)

Checked 2026-12-01 on the Linux box: all four tests below pass here (10 passed), so the failures, if still there, are Windows-only.

- Three known failures: `test_pipeline_stem_worker.py` (two
  `TestStemWorkerSeparate` tests) and `test_whisper_worker.py::TestStart::test_start_raises_worker_died_on_pipe_close`.
- One-off on 2026-10-26: `test_library_regen.py::TestApplyLrclibChoice::test_skip_writes_the_marker`
  failed once in a full run and passed alone, with its neighbours and in the
  next full run. Cause not found.
