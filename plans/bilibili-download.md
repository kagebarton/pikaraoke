# Bilibili links in the Advanced download box

Model: Claude Sonnet 5.5 executes every phase. (Explored and specified 2026-12-13 by Opus 5.5,
with Ken's rulings from the same conversation.)

**Status: Phases 1-4 built and walked; code commits `317f5f78`, `7dc50078`, `2452192d`, `d97bac34`, review fixes `fe928fbc`, Phase 4 `68f277b4` and `375f78a0`. Phase 4 reviewed, fixes in `44301938`; Windows GPU checks fine; landing waits for Ken.**

Branch `bilibili_download` (off local `dev` `91be5747`, which is one docs-only commit ahead of
`origin/dev`). Phases 1-3 ran in the worktree `.claude/worktrees/bilibili_download`; since
2026-12-14 the branch is checked out in the main checkout (`/home/ken/pikaraoke`) and that
worktree is gone. Read "the worktree" below as wherever the branch is checked out.

## Goal

Paste a Bilibili link into the search page's Advanced box and get the video downloaded like a
YouTube direct download. The song then waits on the Processing page as "needs a pick" (no
caption), and its lyrics are picked there through the existing needs-a-pick page. Picking it in
a download dialog is out. Nothing new is built on the pick side: the work is teaching the app
that a song's ID can be Bilibili's.

## Rulings (Ken, 2026-12-13)

1. **Lyrics are picked from the Processing page** (the existing needs-a-pick flow), never in a
   download popup.
2. **Full mix only.** Many entries hold two parts, 原唱 (full mix) and 伴奏 (instrumental). The
   app downloads one part and separates it as usual; the instrumental part is not used.
3. **The linked part, else p1.** A link with `?p=3` downloads part 3; a bare link downloads p1.
   Compilations exist (77 and 99 parts seen), so the part matters.
4. **Filename ID:** `Title---BV1Jj411c7zG.mp4` for p1, `Title---BV1Jj411c7zG_p3.mp4` for part
   N > 1. The `---` separator, like YouTube downloads; the parser reads the `[ID]` form too.
5. **Always overlay lyrics**, even on uploads with lyrics burned into the picture.
6. **Link forms: BV links and b23.tv share links.** `av` links are refused with a message.
7. **Logged-out downloads; cookies decided later.**

## Rulings: custom lyrics on the pick page (Ken, 2026-12-13, after Phase 3)

Found after Phase 3: a Chinese song with no suitable Genius match is stuck on the pick page,
since a Chinese pick takes Genius only and transcribe can't time Chinese. This amends the Goal's
"nothing new is built on the pick side". Specified as Phase 4 (S13-S20).

8. **The pick page offers custom lyrics on every row**, Chinese or not. Transcribe is closed as
   a lyric route (see 9), so custom lyrics is the way out for any song with no usable caption
   and no Genius match. A Chinese row still takes Mandarin or Cantonese with it. The pick
   page's Transcribe button goes in the same change.
9. **Transcribe is closed everywhere**, not only in the download dialog (`1faa8b5c`, 11-17,
   which kept it in the pick pass, Song Repair and the library tools). Song Repair's "No
   lyrics (transcribe)" goes too.
10. **Library songs whose lyrics were transcribed go to the pick pass** in a bulk regenerate,
    like songs with no caption, instead of being transcribed again. Ken expects there are none
    in the song folder.
11. **Scope:** custom lyrics on the pick page (8) is built on this branch. Closing transcribe
    elsewhere (9's Song Repair, 10, and the pipeline's own fall-back) is its own small branch,
    after this one lands.

## Spec decisions (Opus 5.5, while specifying)

Each fills in the rulings; Ken can overrule any of them.

- **S1. Two ID functions, split by what the caller does with the ID.** `extract_video_id`
  returns a YouTube or a Bilibili ID; it serves every caller that uses the ID as the song's
  identity (finding a download's file, matching its Processing row and queue hold, the
  in-library check, lyric-choice files, the needs-a-pick check, stripping the ID off a name).
  `extract_youtube_id` keeps returning YouTube IDs only; it serves every caller that builds a
  YouTube link or calls YouTube (caption check and fetch, thumbnails, popularity, the
  `youtube_id` database column, playlist comparison). The callers are listed one by one in
  Phase 1.
- **S2. The filename ID comes from the link, not from yt-dlp.** yt-dlp names a single-part video
  `BV1fP4y1V77G` but any part of a multi-part entry `BV…_pN`, p1 included, so `%(id)s` cannot
  give ruling 4. The app writes the ID into the output template itself.
- **S3. Always `--no-playlist`.** Without it a bare multi-part link downloads every part
  (checked: the example gave `_p1` and `_p2`).
- **S4. One canonical link, `https://www.bilibili.com/video/<BV>?p=<N>`.** yt-dlp's Bilibili
  extractor reads only `www.bilibili.com/video/` (and the bare host). A `/en/video/` link fell
  through to the generic extractor and "downloaded" the HTML page in a dry run; `m.` links do
  not match either.
- **S5. No caption arguments and no ASR caption fetch for Bilibili.** Both are YouTube's. A
  Bilibili download therefore always reaches the needs-a-pick check with no caption, which lists
  it, as ruling 1 wants.
- **S6. The server finds the link inside whatever was pasted.** The Bilibili app's Share button
  copies text like `【「官方港版KARAOKE」陈小春 - 献世-哔哩哔哩】 https://b23.tv/AbCdEf`, and a
  phone paste into the Advanced box lands after its prefilled `https://www.youtube.com/watch?v=`.
  Both still work.
- **S7. b23.tv is resolved in the `/download` route**, before the in-library check, by following
  its redirect: at most 3 hops, each to `b23.tv` or a `bilibili.com` host, so the route never
  fetches anywhere else. Checked: `https://b23.tv/BV1Jj411c7zG` answers 302 to
  `https://www.bilibili.com/video/BV1Jj411c7zG`.
- **S8. Partial-file cleanup matches the ID only at its end.** Today it globs `*<id>*`, so
  cancelling the p1 download of an entry would delete the finished p2 song
  (`…---BV1Jj411c7zG_p2.mp4` contains `BV1Jj411c7zG`), and cancelling p2 would delete p20.
- **S9. Song Info's rename note says "video ID".** It now reads "The YouTube ID and the file type
  stay on the end" only for YouTube songs, and "The file type stays on the end" otherwise, which
  would be wrong for a Bilibili song: the rename keeps its ID too.
- **S10. `youtube_id_suffix` is renamed `video_id_suffix`**, because what it returns changes. The
  keyword `remove_youtube_id` of `SongManager.filename_from_path` keeps its name: it is threaded
  through `PlaybackController`'s `filename_fn` and about 15 test lambdas, and only its docstring
  changes.
- **S11. Known gaps, logged at landing, not fixed.** The library scanner pairs a renamed file
  with its row by YouTube ID only, so a Bilibili song renamed outside the app (not through the
  app's rename) loses its row and its language. Bilibili songs get no YouTube thumbnail and no
  view count, so random "well-known" picks never choose them. Song Repair and the needs-a-pick
  page say "no YouTube ID" for them, which is true and is why only Genius or transcription is
  offered.
- **S12. Quality varies per upload, logged out.** The example served at most 432p video and
  132 kbps audio; a 1080P MV upload (`BV1fP4y1V77G`) served 1080p and 192 kbps to the same
  logged-out yt-dlp. The app's existing 720p/1080p cap applies as for YouTube.

## Evidence (2026-12-13, yt-dlp 2026.12.12 in `pik`)

| Link | yt-dlp says |
| --- | --- |
| `bilibili.com/video/BV1Jj411c7zG` (`-J`) | playlist of 2: `BV1Jj411c7zG_p1` "… p01 原唱" 350.591 s, `BV1Jj411c7zG_p2` "… p02 伴奏" 350.591 s; no subtitles |
| same, `--no-playlist` | `BV1Jj411c7zG_p1` only |
| same `?p=2`, `--no-playlist` | `BV1Jj411c7zG_p2` |
| same, no flag | both parts |
| `bilibili.com/en/video/BV1Jj411c7zG?spm_id_from=333.788&p=1` | `[generic]` fallback, an `.html` "video" |
| `bilibili.com/video/av218419933` | `BV1u84114794_p1`, a 99-part KTV compilation |
| `bilibili.com/video/BV1fP4y1V77G` | `BV1fP4y1V77G` (single part, no `_p`) |
| app's `-f`/`-S`/`--impersonate chrome` on the example, `--no-playlist` | `30032+30232`, mp4, 432p; filename `「官方港版KARAOKE」陈小春 - 献世 p01 原唱---BV1Jj411c7zG.mp4` with `-o "%(title)s---BV1Jj411c7zG.%(ext)s"` |
| same flags (1080 cap) on `BV1fP4y1V77G` | `30080+30280` |
| `curl -I https://b23.tv/BV1Jj411c7zG` | `302`, `location: https://www.bilibili.com/video/BV1Jj411c7zG` |

`requests` 2.32.5 is a pinned dependency. Example titles keep the part label (`p01 原唱`); Ken
renames songs to his naming convention with the existing rename tools.

## Ground rules

- **Where:** this Linux box, in the worktree. Never stop, restart or write to Ken's running app,
  `~/.pikaraoke/` or the library (`~/pikaraoke-songs`). Live downloads go to the session
  scratchpad; the end-to-end check runs under the ui-check skill's fake `HOME`.
- **Tests:** `/home/ken/miniconda3/envs/pik/bin/python -m pytest` from the worktree root (the
  whole suite before each commit). Pre-commit on the files changed: `pre-commit run --config
  code_quality/.pre-commit-config.yaml --files <files>` (never `--all-files`).
- **Commits:** one per step as listed, tests with their code, Self-Review (CLAUDE.md) before each.
  Message endings as the session's attribution reminder gives them. Push the branch after each
  commit.
- **At each phase boundary:** a Results log row (date, model, commit, what ran, raw numbers, no
  verdicts), committed with the plan as `plan(bilibili_download): ...`, then a cold-resume prompt
  for Ken (CLAUDE.md Checkpoints). Carry on to the next phase; nothing here stops for Ken before
  landing.
- **Production profile** (write it into any `/code-review` prompt): one admin (Ken); songs on a
  local disk on the Linux box, in one library folder that is not a drive root.

## Phases

| # | What | Executor | Read by |
| --- | --- | --- | --- |
| 1 | `bilibili.py` link parsing; both ID functions; every caller moved to the right one | Sonnet | Self-Review |
| 2 | Download path: b23.tv, `/download` route, yt-dlp command, cleanup; live downloads | Sonnet | Self-Review |
| 3 | Search page box, Song Info note, catalogs; ui-check end to end | Sonnet | `/code-review` line offered |
| 4 | Custom lyrics on the pick page, its Transcribe button gone; regen row and queue slot follow the pick | Sonnet | `/code-review` line offered |

### Phase 1: song IDs know Bilibili

#### 1.1 `pikaraoke/lib/bilibili.py` (new): link parsing, no network yet

Module docstring: Bilibili links as the Advanced box takes them; turns any accepted form into
the one link yt-dlp reads and the ID the song's filename carries (see S2, S4).

```python
BV_RE = re.compile(r"[bB][vV]([0-9A-Za-z]{10})")  # BV prefix is case-insensitive, the rest is not
FILE_ID_PATTERN = r"BV[0-9A-Za-z]{10}(?:_p[1-9][0-9]*)?"  # metadata_parser builds on this

@dataclass(frozen=True)
class BiliLink:
    """One part of a Bilibili video."""
    bvid: str  # "BV" + 10 characters, prefix normalised to "BV"
    part: int = 1

    @property
    def file_id(self) -> str: ...  # bvid for part 1, f"{bvid}_p{part}" otherwise (ruling 4)

    @property
    def url(self) -> str: ...  # f"https://www.bilibili.com/video/{bvid}?p={part}" (S4)

def parse_link(url: str) -> BiliLink | None: ...
```

`parse_link`: `urlparse` (a scheme-less link gets `https://` first, as `library_links.classify_url`
does); host, lowercased, is `bilibili.com`, `www.bilibili.com` or `m.bilibili.com`; the path is
`/video/<BV>` with an optional two-letter language segment before it (`/en/video/…`) and an
optional trailing slash, the `<BV>` matched with `BV_RE.fullmatch`. `part` is the `p` query value
when it is all digits and at least 1, else 1. Anything else, `av` links, `space.bilibili.com`,
`bilibili.tv` and YouTube included, is None. Pure.

#### 1.2 `pikaraoke/lib/metadata_parser.py`

- `youtube_id_suffix` becomes `video_id_suffix` (S10). Same contract, both shapes: `---<id>` or
  ` [<id>]` at the end of the stem, `<id>` a YouTube ID (`[A-Za-z0-9_-]{11}`) or a Bilibili file
  ID (`bilibili.FILE_ID_PATTERN`). The two never overlap: a YouTube ID is 11 characters and a
  Bilibili one is 12 or more, and the `---` or `[` must sit right before the ID.
- `extract_video_id(file_path) -> str | None`: the current `extract_youtube_id` body, renamed,
  docstring saying it returns either source's ID.
- `extract_youtube_id(file_path) -> str | None`: `extract_video_id`'s answer when it has the
  YouTube shape (`youtube_dl.VIDEO_ID_RE`, or the same pattern if importing `youtube_dl` there
  makes a cycle), else None. Docstring: for callers that build a YouTube link or call YouTube.

#### 1.3 `pikaraoke/lib/youtube_dl.py`

- `video_id_from_url(url) -> str | None` replaces `get_youtube_id_from_url`: the YouTube ID as
  today (`_URL_VIDEO_ID_RE`), else `bilibili.parse_link(url).file_id`, else None. A b23.tv link
  gives None: the route resolves it before anything asks (S7). Delete `get_youtube_id_from_url`;
  move its tests to the new name.

#### 1.4 Callers

Move to `extract_video_id`, `video_id_suffix` or `video_id_from_url` (identity, S1):

| File | Where | Change |
| --- | --- | --- |
| `lib/song_manager.py` | `filename_from_path` | `video_id_suffix`; docstring of `remove_youtube_id`: strips the video ID (YouTube or Bilibili) |
| `lib/library_regen.py` | `file_title` | `video_id_suffix`; docstring "video ID" |
| `lib/library_regen.py` | the `plan.kind == "sidecar"` branch (`yt_id = extract_youtube_id(...)`) | `extract_video_id`, so a Bilibili song's Genius pick goes through `LyricsFetchStage` like a YouTube song's, Chinese check included |
| `routes/batch_song_renamer.py` | `_rename` | `video_id_suffix` |
| `lib/pipeline_tracker.py` | `_on_song_downloaded` | delete `_video_id_from_path` (a copy of `extract_youtube_id`); `extract_video_id(song_path)` and `video_id_from_url(item.url)` |
| `lib/queue_hold.py` | `_held_download` | `extract_video_id`, `video_id_from_url` |
| `lib/download_manager.py` | `_execute_download`, `cancel_active_download` | `video_id_from_url` |
| `routes/search.py` | `_library_ids`, `download` | `extract_video_id`; `video_id_from_url` |
| `lib/library_tools.py` | `on_song_downloaded`, `_check_download`, `_queue_pick`, `_load_needs_pick` | `extract_video_id` (all four of the module's uses) |
| `pipeline/stages/lyrics_fetch.py` | `_extract_yt_id` | rename `_video_id`, body `extract_video_id`; its three tests follow |

Stay on `extract_youtube_id` / YouTube-only, unchanged (each builds a YouTube link or calls
YouTube): `library_regen.fetch_or_prompt_plan`, `check_caption` and the caption `fetch` (a
Bilibili song gets the Genius prompt, as a song with no ID does today); `library_scanner`
(the `youtube_id` column feeds `popularity`; see S11); `library_links.library_files` (YouTube
playlist comparison); `library_status` (`youtube_id` drives the thumbnail and Song Repair's
caption source); `search._note_library_copies` (compares with YouTube results);
`library_tools.classify_url` uses. `search.py`'s `VIDEO_ID_RE` checks on `/caption_check` and
`/lyrics_select` stay: those serve the YouTube result dialog.

Update the docstrings that say "YouTube ID" where the caller now takes either (for example
`library_tools._pick_reason`'s `video_id`). Rename nothing else.

#### 1.5 `CLAUDE.md`, Filenames

```
Video IDs: YouTube's, exactly 11 chars (`Title---dQw4w9WgXcQ.mp4` or `Title [dQw4w9WgXcQ].mp4`),
or Bilibili's, `BV` + 10 chars with `_pN` for part N > 1 (`Title---BV1Jj411c7zG.mp4`,
`Title---BV1Jj411c7zG_p2.mp4`).
```

#### 1.6 Tests

- `tests/unit/test_bilibili.py` (new): `parse_link` on `www.`, bare and `m.` hosts, `/en/video/`,
  no scheme, trailing slash, `?p=2`, `?p=1`, `?p=0` and `?p=x` (part 1), tracking parameters
  (`spm_id_from`, `vd_source`) dropped, `#fragment`, a lowercase `bv` prefix normalised; None for
  `av218419933`, `space.bilibili.com/123`, `www.bilibili.tv/en/video/123`, a YouTube link, a
  12-character BV, a 9-character BV. `file_id` and `url` for parts 1 and 3.
- `test_metadata_parser.py`: `video_id_suffix` and `extract_video_id` on `---BV1Jj411c7zG`,
  `---BV1Jj411c7zG_p2`, ` [BV1Jj411c7zG]`, the YouTube forms (unchanged), `---BV1Jj411c7z`
  (11 characters: a YouTube ID), `---BV1Jj411c7zG_p0` (none); `extract_youtube_id` is None for
  the Bilibili names.
- `test_youtube_dl.py`: the moved `video_id_from_url` YouTube cases; the canonical Bilibili link
  for parts 1 and 2; `https://b23.tv/x` gives None.
- Callers, one test each where a module's tests already exist: `pipeline_tracker` matches a
  `?p=2` download row to `…---BV1Jj411c7zG_p2.mp4` and not to the p1 file; `queue_hold` hands a
  hold on a Bilibili link to its file; `library_tools`: a downloaded `---BV….mp4` with no caption
  is listed `no_caption` (today a file without a YouTube ID is queued straight away), its pick
  writes `BV1Jj411c7zG.json` (real `write_choice` into a patched `choices_dir`), and a saved
  needs-a-pick entry for it survives `_load_needs_pick`; `lyrics_fetch` reads a Bilibili song's
  Genius choice; `search._in_library_reply` answers for a Bilibili ID; `batch_song_renamer`
  keeps `---BV1Jj411c7zG_p2` on a rename; `filename_from_path` and `file_title` strip it;
  `library_regen`'s sidecar plan writes a Bilibili choice file; `fetch_or_prompt_plan` gives a
  Bilibili song the Genius prompt, not a caption fetch.

**Commit 1:** `feat(ids): a song's ID can be Bilibili's BV form`.

### Phase 2: the download path

#### 2.1 `bilibili.py`: finding and resolving a pasted link

```python
class BilibiliLinkError(Exception):
    """A pasted Bilibili link the app can't download; ``reason`` is "not_video" or "short_link"."""
    def __init__(self, reason: str, detail: str = "") -> None: ...

def find_link(text: str) -> str | None: ...
def resolve_short(url: str) -> str: ...
def link_from_text(text: str) -> BiliLink | None: ...
```

- `find_link`: the first URL in `text` on a `bilibili.com` host (any subdomain) or `b23.tv`, with
  or without a scheme, matched over URL characters only
  (`[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]`), so it stops at `】` and other CJK punctuation. None
  when there is none. Pure.
- `resolve_short`: follow the redirect by hand, at most 3 hops:
  `requests.get(url, allow_redirects=False, timeout=10, stream=True)` inside a `with`, a generic
  browser `User-Agent`; a 3xx `Location` (joined against the current URL) must be on `b23.tv` or
  a `bilibili.com` host (S7); return the first `bilibili.com` URL. Raises
  `BilibiliLinkError("short_link", ...)` on `requests.RequestException`, a non-redirect status,
  a foreign host, or a fourth hop.
- `link_from_text`: `find_link`; None when there is no Bilibili link (the caller treats the text
  as before). A `b23.tv` link goes through `resolve_short`. Then `parse_link`; None there raises
  `BilibiliLinkError("not_video")` (an `av` link, a space page, a festival page).

#### 2.2 `youtube_dl.build_ytdl_download_command`

When `bilibili.parse_link(video_url)` gives a link: the URL passed to yt-dlp is `link.url`, the
output template is `f"%(title)s---{link.file_id}.%(ext)s"` (the ID is letters, digits and `_p`,
nothing yt-dlp's template would expand), `--no-playlist` is added, and `_MANUAL_EN_SUB_ARGS` is
left out (S2, S3, S5). Everything else (format, `-S`, `--paths`, impersonation, proxy, extra
args) as for YouTube. A YouTube link's command is exactly as before. Docstring: one line on the
Bilibili branch.

#### 2.3 `lib/download_manager.py`

- `_execute_download`: `_fetch_asr_caption` only when `bilibili.parse_link(video_url)` is None
  (S5). `find_by_id` needs no change: it looks for `---<id>.`, which `---BV1Jj411c7zG.` matches
  and `---BV1Jj411c7zG_p2.` does not.
- `_cleanup_partial_downloads` (S8): keep a globbed file only when the ID in its name is followed
  by `.`, `]` or the end of the name (`re.search(re.escape(video_id) + r"(?=[.\]]|$)", f.name)`).
  The comment says why.

#### 2.4 `routes/search.py`, `download`

```python
text = form["song_url"]
try:
    link = link_from_text(text)
except BilibiliLinkError as e:
    logging.info("Refused Bilibili link %r: %s", text, e)
    return jsonify({"error": _BILIBILI_REFUSALS[e.reason]()}), 400
song = link.url if link else text
if (owned := _in_library_reply(video_id_from_url(song))) is not None:
    return owned
k.download_manager.queue_download(song, queue, user, title)
```

`_BILIBILI_REFUSALS` maps each reason to a translated message (lambdas or a function, since
`_()` needs a request context), each with a `# MSG:` comment:

- `not_video`: "That Bilibili link isn't a video. Copy the link that has BV in it."
- `short_link`: "Couldn't open that b23.tv link. Try the full Bilibili link."

`DownloadBody.song_url`'s description: "YouTube or Bilibili link to download". The docstring
says the Bilibili link is made canonical first, so the in-library check, the Processing row and
the queue hold all see one form.

#### 2.5 Tests

- `test_bilibili.py`: `find_link` in the share text above, after the YouTube prefix
  (`https://www.youtube.com/watch?v=https://www.bilibili.com/video/BV1Jj411c7zG?p=2`), scheme-less,
  none in a YouTube link; `resolve_short` with `requests.get` patched: one hop, two hops, a
  foreign host, four hops, a 200, a `ConnectionError`; `link_from_text`: None for YouTube text, a
  b23.tv share resolved to part 2, an `av` link raising `not_video`.
- `test_youtube_dl.py`: the Bilibili command for parts 1 and 2 (canonical URL last,
  `--no-playlist`, the `-o` value, no `--write-subs`), a `/en/video/` link giving the canonical
  URL, the YouTube command unchanged.
- `test_download_manager.py`: a Bilibili download (subprocess mocked, a `---BV1Jj411c7zG.mp4`
  in `tmp_path`) emits `song_downloaded` and never calls `download_auto_en_subs`; cleanup for
  `BV1Jj411c7zG` removes `T---BV1Jj411c7zG.f30032.mp4.part` and keeps `T---BV1Jj411c7zG_p2.mp4`;
  cleanup for `BV1Jj411c7zG_p2` keeps `T---BV1Jj411c7zG_p20.mp4`; the YouTube cleanup cases
  still pass.
- `test_search_routes.py`: a `/en/video/…?p=2&spm_id_from=…` link reaches `queue_download` as
  `https://www.bilibili.com/video/BV1Jj411c7zG?p=2`; a Bilibili video the library has is answered
  `in_library`; an `av` link and a failing b23.tv (`link_from_text` patched to raise) answer 400
  with the message; the existing "not a video still reaches the queue" test still passes.

**Commit 2:** `feat(download): download Bilibili links, one part, under the BV ID`.

#### 2.6 Live checks (scratchpad script, not committed)

From the worktree with the `pik` python, everything under the scratchpad:

1. `link_from_text("https://b23.tv/BV1Jj411c7zG")` gives `BiliLink("BV1Jj411c7zG", 1)`.
2. Run `build_ytdl_download_command(<the /en/ link with ?p=2 and spm_id_from>, <scratch dir>)`
   for real. Expect one file, `…p02 伴奏---BV1Jj411c7zG_p2.mp4`; `ffprobe` shows one avc1 video
   and one audio stream, about 350.6 s.
3. The same for `https://www.bilibili.com/video/BV1fP4y1V77G` (single part): `…---BV1fP4y1V77G.mp4`
   at 720p (the default cap).

Log the file names, sizes, resolutions and durations. A failure here that the tests did not
catch is a bug to fix before commit 2 is pushed, not a constant to tune.

### Phase 3: the box, the note, end to end

#### 3.1 `templates/search.html`

- `isYoutubeURL` becomes `isDownloadURL`: true when the text contains `http` and any of the
  YouTube forms it checks today, `bilibili.com/video/`, `bilibili.com/<two letters>/video/`
  or `b23.tv/` (case-insensitive). Its one caller follows.
- The label: `{# MSG: Label for an input which takes a YouTube or Bilibili link directly instead of
  searching titles. #}` `Direct download link (YouTube or Bilibili):`. The prefilled
  `https://www.youtube.com/watch?v=` value stays (S6 copes with a paste after it).
- `requestDownload`'s `error` handler rejects with the server's `error` text when the answer
  carries one, else `TEXT.downloadFailed`, the way `enqueueFile` reads it.

#### 3.2 Song Info's rename note (S9)

- `routes/song_info.py`: pass `name_keeps_id=extract_video_id(song) is not None` to the template.
- `templates/song_info.html`: the note's condition becomes `name_keeps_id`; its text `The video ID
  and the file type stay on the end.`, MSG comment "when the song's name ends in a YouTube or
  Bilibili ID". The other branch is unchanged.

#### 3.3 Tests

`test_search_render.py`: the new label renders. The Song Info route tests: a `---BV1Jj411c7zG`
song's page shows the video-ID note, a song without an ID the file-type note.

**Commit 3:** `feat(search): Bilibili links in the Advanced box`.

**Catalogs:** regenerate per `pikaraoke/_TRANSLATION.md` (built with
`scripts/compile_translations.py`), its own commit, **commit 4:** `i18n: regenerate translation
catalogs for Bilibili downloads` (4 new msgids: the label, the note, the two refusals;
untranslated in every locale).

#### 3.4 End-to-end check (ui-check)

Read `.claude/skills/ui-check/SKILL.md` in the main checkout first. Real downloads, fake
processing jobs, a fake `HOME`: Ken's app, `~/.pikaraoke/` and the library are never touched,
and choice files land in the fake home's `.pikaraoke/tmp/lyric_choices/`.

1. `FAKE_JOB_S=20 .claude/skills/ui-check/launch.sh 5592 <scratchpad> <worktree path>` from the
   main checkout.
2. Playwright as admin, 390 px viewport: the search page through the SPA, tick Advanced, leave
   "Add to queue after download" ticked, fill `#direct-download-url` with
   `【「官方港版KARAOKE」陈小春 - 献世-哔哩哔哩】 https://b23.tv/BV1Jj411c7zG`. The button
   enables; tap it. Screenshot the box with the new label.
3. Wait for `Downloaded:` in `app5592.log` (up to 5 minutes). Expect
   `lib5592/…p01 原唱---BV1Jj411c7zG.mp4`; `/processing/status` has its row with
   `processing_status` `needs_pick` and `pick_reason` `no_caption`; the Processing page shows
   "Pick lyrics"; the queue holds the song.
4. `POST /library/needs_pick/pick` with the song and `{"kind": "genius", "genius_id": 123,
   "language": "yue"}` as the pick (check the route for the exact body). Expect
   `BV1Jj411c7zG.json` with `genius_id` 123 in the fake home's `lyric_choices/`, the fake job to
   run, and the row to complete.
5. The same link again: the button answers in-library (or queued, with the box ticked), and no
   second download starts.
6. `https://www.bilibili.com/en/video/BV1Jj411c7zG?p=2&spm_id_from=333.788`: a second file
   `…---BV1Jj411c7zG_p2.mp4`; the p1 file is untouched.
7. `https://www.bilibili.com/video/av218419933`: the button shows the "isn't a video" message.
8. Stop the instance by its port (SKILL.md). Log every result, the screenshot path and the
   page's console errors.

Then the last Results log row and the hand-off to Ken (below).

**Review due** after commit 3 (an identity change across about a dozen files, a new network
call in a route, the download command). Offer Ken this line, filled in with the hashes; run it
only when he asks:

```
/code-review high <commit 1>^..<commit 3> files: pikaraoke/lib/bilibili.py pikaraoke/lib/metadata_parser.py pikaraoke/lib/youtube_dl.py pikaraoke/lib/download_manager.py pikaraoke/routes/search.py pikaraoke/lib/library_tools.py pikaraoke/lib/pipeline_tracker.py pikaraoke/lib/queue_hold.py pikaraoke/lib/library_regen.py. Angles: (1) correctness: every ID caller is on the right side of S1 (identity vs YouTube-link), a Bilibili download reaches needs-a-pick and its pick reaches the lyrics stage, parts never collide; (2) simplicity: duplicated ID parsing left behind, dead YouTube-only branches; (3) robustness: the b23.tv redirect stays on Bilibili hosts, pasted text with CJK punctuation, cleanup never deletes another song. Production profile: one admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a drive root.
```

### Phase 4: custom lyrics on the pick page (rulings 8, 11)

Specified 2026-12-14 by Opus 5.5 against `682584ce`. Executor: Sonnet 5.5.

#### Spec decisions for Phase 4

Each fills in rulings 8 and 11; Ken can overrule any of them.

- **S13. A custom pick is a custom repair, processed song or fresh download alike.**
  `pick_lyrics` queues it with `repair(song, "custom", text=...)`, the route Song Repair's
  custom lyrics already takes. That route writes the sheet when the run starts, puts the song's
  files back if the run fails, and adds the YouTube auto-caption as a third source. Sending a
  fresh download down the download path instead would need a new branch in
  `LyricsFetchStage` ahead of its Genius-only Chinese gate, a sheet written at pick time with no
  put-back, and cleanup of that sheet when a later pick is Genius. Checked: the regen route runs
  the same stages as a download (stems, loudness, align), except the LRCLIB timing check, which
  applies only to Genius lyrics, so a custom sheet never gets it either way. This branch has no
  crop check (`auto_crop_bars` has not landed); if it lands on the download path only, custom
  picks of fresh downloads skip it (note this in the hand-off).
- **S14. The regen row takes over the song's Processing row.** Today a repair queued from the
  pick list adds a second row: the song's `needs_pick` row stays, follows the job's live state,
  and is the one the complete or error event stamps, so an error's Retry on it would run the
  download path with no pick (transcription, or a Chinese stop). `_on_regen_queued` drops every
  row of the song, not only finished ones. That is safe because `enqueue_regen` refuses a song
  any job has, so a row left unfinished is one waiting for a pick. This also fixes the same
  two-row state for a processed Chinese song picked from the list today.
- **S15. The queue hold hears `regen_queued`.** A singer's held slot reads "waiting for a pick"
  until the run ends, because only `processing_queued` moves it to "processing". `QueueHold`
  subscribes to `regen_queued` and sets the slot to "processing". A processed song has no held
  slot, so nothing else changes.
- **S16. The row says "Process" for a song with no karaoke yet.** `repair` labels its job
  "Process" when `_is_processed` is false and "Repair" otherwise, so a fresh download's row does
  not read "Repair". "Process" is already a translated row label.
- **S17. The pick page only, not the bulk-regenerate pick pass.** `pick_pass.html` serves both.
  The Custom lyrics option and the Transcribe removal apply in list mode only. The run pass keeps
  Transcribe and gets no custom option; closing Transcribe there goes with ruling 10, which is
  part of the later branch (ruling 11).
- **S18. Chinese custom lyrics need a language.** A Chinese row needs Mandarin or Cantonese with
  either kind of pick, as it does now for Genius. On any other row, Chinese text in the custom
  box (`chinese_text.is_chinese_text` on its lyric lines) is refused without a language: "These
  lyrics are Chinese: pick Mandarin or Cantonese." Without this the run would stop for a Chinese
  pick and list the song again. On the page, the language buttons show on a Chinese row as now,
  and on any row whose custom text has a Han character. Only a Chinese row requires them, so a
  Japanese row with kanji can still be sent without a language.
- **S19. The box starts empty.** No prefill from the song's current lyrics. The box has the same
  Open file button as Song Repair. On the pick page, LRCLIB is left to the automatic rule
  (`repair` with no `lrclib_id` and no `lrclib_skip`); picking an LRCLIB match stays on Song
  Repair.
- **S20. `pick_lyrics` refuses a transcribe pick** as "Unknown pick." The page button was its
  only caller. `_choice_for` goes; the pipeline's `{"mode": "raw"}` branch stays until the later
  branch closes it (ruling 11).

#### 4.1 `pikaraoke/lib/library_tools.py`

- `pick_lyrics(song_path, pick)`: read `kind` and `language` from `pick` (a non-dict is
  "Unknown pick."). `genius`: the `genius_id` must be a whole number ("Pick a Genius song
  first."). `custom`: `lines = custom_sheet_lines(pick.get("text"))`, which raises its own
  messages, and `chinese_text = is_chinese_text("\n".join(lines))`. Any other kind: "Unknown
  pick.". All of these run before the lock. Under the lock, keep the listed, already picked and
  `picking` checks. `language is None` and (`_is_chinese_entry(entry)` or a Chinese custom text)
  is refused: "Pick Mandarin or Cantonese." for a Chinese row, S18's message for Chinese custom
  text on another row. "A Chinese song takes Genius lyrics." goes, since both remaining kinds
  are allowed. Keep the language set and put-back, and the `except (RegenError, OSError)`, as
  they are. Rewrite the docstring for the two kinds.
- `_queue_pick(song_path, pick)` takes the validated pick:
  - `custom`: `delete_choice(video_id)` when the song has an ID (a Genius pick whose fetch failed
    leaves its choice file; a later download of the same video would read it), then
    `self.repair(song_path, "custom", text=pick["text"])`.
  - `genius`: as now (processed songs: repair; otherwise write the choice and `enqueue`).
- Delete `_choice_for` (S20).
- `repair`: `label="Repair" if self._is_processed(song_path) else "Process"` passed to `_queue`
  (S16); one docstring line.
- Imports: `is_chinese_text` from `chinese_text`, `delete_choice` from `genius`.

#### 4.2 `pikaraoke/lib/pipeline_tracker.py` and `pikaraoke/lib/queue_hold.py`

- Tracker `_on_regen_queued`: drop every row whose `song_path` is the song, in place of
  `_drop_terminal_items` (S14). Say why in the docstring in one sentence. If
  `_drop_terminal_items` has no other caller after this, delete it.
- `QueueHold.__init__`: `events.on("regen_queued", self._on_regen_queued)`, a handler that calls
  `self._set_waiting(data["song_path"], "processing")` (S15).

#### 4.3 `pikaraoke/templates/pick_pass.html` (list mode only, S17)

- `picker` gains `mode: 'genius'` and `custom: ''`; `toggle()` resets both when it opens a
  song.
- In list mode, `pickerBox` puts a two-button `sr-toggle` row at the top ("Genius" / "Custom
  lyrics"), built like `languageChoice()`. Setting `picker.mode` re-renders.
- Genius mode: as now, without the Transcribe button. The `if (!LIST)` block keeps Transcribe
  and Skip for the run pass.
- Custom mode: one line of help ("One line of lyrics per row. Section headers like [Chorus] are
  ignored.", Song Repair's msgid), a `textarea` holding `picker.custom`, "Open file" (a hidden
  `.txt` file input that fills the textarea, as Song Repair's does), and "Use lyrics". The
  textarea's `input` event updates `picker.custom` with no render, as the search input does.
  Its `change` event re-renders, which shows or hides the language row (S18). "Use lyrics" is
  disabled while `$.trim(picker.custom) === ''`, while sending, or on a Chinese row with no
  language. It sends `{kind: 'custom', text: picker.custom}` plus `language` when one is
  pressed.
- `isChinese(song)` stays the rule for Genius mode. Add `needsLanguage(song)` (Genius mode:
  `isChinese(song)`; custom mode: `song.chinese`), which disables "Use lyrics", and
  `offersLanguage(song)` (`needsLanguage(song)`, or custom mode with `/[㐀-鿿]/` in
  `picker.custom`), which shows the language row.
- Remove `T.transcribe` only if the run pass no longer uses it (it does: keep it).
- New strings: "Genius", "Custom lyrics", "Use lyrics", "Open file"; reuse an existing msgid
  wherever the same English already has one (`git grep -n "_('Custom lyrics')\|trans %}Open
  file" pikaraoke/templates`).

#### 4.4 Tests

`tests/unit/test_library_tools.py`, with the real `EventSystem` and `PreferenceManager` the
suite already uses:

- `TestPickLyrics`: a custom pick on a fresh download queues a regen job whose plan is a seed
  plan with `custom_text` equal to the text, label "Process", with no choice file written. A
  custom pick on a processed song queues it as "Repair". A custom pick deletes a stale choice
  file. A blank text or one with only `[Chorus]` is refused with `custom_sheet_lines`'s message,
  and nothing is queued or stored. Delete `test_transcribing_writes_the_raw_choice`. Add
  `{"kind": "transcribe"}` to the "changes nothing" parametrize.
- `TestChinesePick`: a custom pick with a language on a Chinese row sets the language and queues
  the custom repair. The parametrize gets a custom pick with no language on a Chinese row ("Pick
  Mandarin or Cantonese."). The transcribe row now expects "Unknown pick.". Rename the test to
  drop "and a genius pick". Add: Chinese custom text on a non-Chinese row is refused without a
  language (S18's message), and accepted with one. Japanese text (kana and kanji) on a
  non-Chinese row is accepted without one.
- `TestWhenAListedSongLeaves`: a custom-picked fresh download leaves the list when its regen
  completes, and is pickable again after a regen error.

`tests/unit/test_pipeline_tracker.py`: a `needs_pick` download row is replaced by the regen row
when a regen is queued for its song. Its complete event then stamps the regen row, and only one
row remains. A finished row of another song stays.

`tests/unit/test_queue_hold.py`: a slot held as "pick" becomes "processing" on `regen_queued`,
and a song with no held slot is untouched.

Full suite, pre-commit on the changed files, then
`feat(pick): custom lyrics on the pick page; its Transcribe button goes`. Catalogs are their
own commit, as in Phase 3: `i18n: regenerate translation catalogs for custom lyrics on the pick
page`, built with `compile_translations.py` after pre-commit's whitespace fix. Its message lists
the new msgids.

#### 4.5 End-to-end check (ui-check)

`run_app.py` in the ui-check skill fakes `_process_song` only, so a regen job would really run.
The skill is untracked and local to this box. Edit it in place:

- Fake `ProcessingManager._process_regen(self, regen, song_path)`: log `FAKE regen <label>
  <plan kind> custom_text_lines=<n>`, sleep `JOB_S`, and emit `processing_complete`, as the
  `_process_song` fake does. Add it to the rename guard list.
- Stub `chinese_models.request_download` to log and return False. A Cantonese pick under the
  fake `HOME` would otherwise start a real model download from Hugging Face.

Walk (`FAKE_JOB_S=20`, a fresh port, 390 px, as in 3.4):

1. Download `https://www.bilibili.com/video/BV1Jj411c7zG` from the Advanced box with "Add to
   queue after download" ticked; wait for the `needs_pick` row.
2. Open the pick page from the Processing page. Screenshot the picker in Genius mode (no
   Transcribe button) and in Custom mode.
3. Custom mode, with Chinese lines (e.g. four lines of 献世's opening, typed by hand; nothing
   copied from Genius). Before a language is pressed, "Use lyrics" is disabled. Press Cantonese,
   then Use lyrics. Expect: the log's `FAKE regen Process seed custom_text_lines=4`; the
   Processing page has one row for the song, which completes; the singer queue's slot goes from
   "pick" to "processing", then playable; the song leaves the pick list; the song's language
   reads `yue` (Song Info).
4. Download the `?p=2` part. In Genius mode, pick a hit with Mandarin: the choice file is
   written and the `_process_song` fake runs, as before Phase 4. Both walk songs have Chinese
   titles, so S18 on a non-Chinese row is left to the unit tests.
5. Log every result, the screenshot paths and the console errors; stop the instance by its
   port.

Then a Results log row, and the hand-off below.

**Review due** after the Phase 4 code commit: it changes a core path (picks now queue regen
jobs for fresh downloads) across three modules and the page. Offer Ken this line, filled in;
run it only when he asks:

```
/code-review high <phase 4 commit>^..<phase 4 commit> files: pikaraoke/lib/library_tools.py pikaraoke/lib/pipeline_tracker.py pikaraoke/lib/queue_hold.py pikaraoke/templates/pick_pass.html. Angles: (1) correctness: a custom pick on a fresh download and on a processed song, Chinese and not, reaches a seed-custom regen with the right language and leaves the pick list on finish; the Processing row and the held queue slot follow the regen; (2) simplicity: the pick validation has one path per kind, no leftover transcribe handling, no duplicated custom-sheet checks; (3) robustness: a failed or cancelled regen leaves the song pickable with no stale sheet or choice file, and the tracker's row drop never removes a row of a job that is running. Production profile: one admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a drive root.
```

## Hand-off to Ken

Phase 3 done; the review line if it hasn't run; and one check only Ken can make, in his own app
after landing: download the example (`https://www.bilibili.com/en/video/BV1Jj411c7zG`) from the
Advanced box, pick its lyrics from the Processing page (Cantonese, Genius), and sing it.
After Phase 4, a second song with custom lyrics from the pick page (Cantonese), sung the same
way. If `auto_crop_bars` lands first with its check on the download path only, say that a
custom pick of a fresh download skips it (S13).

## Landing (Ken's go, after Phase 3)

Copy the code commits (1-4, then the review fixes `fe928fbc`, then Phase 4's code and catalog commits and any review fixes) onto `dev` one by one, in order, with their messages; no plan file.
`plans/open-issues.md` on `dev` gets one "Bilibili downloads" entry: the S11 gaps (outside
renames lose the row; no thumbnail or view count; "no YouTube ID" wording), quality varies per
upload logged out (S12, cookies undecided), a link to an instrumental part is processed as
linked (ruling 3), titles keep the part label. Retire the branch as `archive/bilibili_download`
(CLAUDE.md).

## Not in scope

- Using the instrumental part as the backing track (ruling 2).
- Login cookies (ruling 7).
- Bilibili search, Bilibili playlists or collections on the Processing page's playlist add, the
  `add_songs` CLI, `bilibili.tv` (the international site), `av` links (ruling 6).
- Cleaning titles at download time; skipping the overlay on burned-in lyrics (ruling 5).
- Thumbnails or view counts for Bilibili songs (S11).

## Production profile (for any review)

One admin (Ken); songs on a local disk on the Linux box, in one library folder that is not a
drive root.

## Results log

### 2026-12-13: specified for Sonnet (Opus 5.5)

Read against `dev` `91be5747`. Checked on this box (yt-dlp 2026.12.12): the Evidence table above;
every caller of `extract_youtube_id`, `youtube_id_suffix`, `get_youtube_id_from_url`,
`VIDEO_ID_RE`, `_video_id_from_path`, `classify_url` and `find_by_id`, sorted into S1's two
sides; `library_tools._pick_reason` returns None for a file without a YouTube ID, so such a
download is queued with no pick today; the needs-a-pick page treats a Chinese-titled song as a
Chinese pick (`_is_chinese_entry` reads the file name); `choices_dir()` sits under
`get_temp_directory()`, which the ui-check fake `HOME` moves. Not run: any download through the
app, the ui-check walk.

### 2026-12-13: Phase 1 built (Sonnet 5.5)

Commit `317f5f78` `feat(ids): a song's ID can be Bilibili's BV form`, pushed. Suite before the
commit: 6205 passed (6188 before the phase). Pre-commit on the changed files: pass (Black
reformatted `queue_hold.py`'s one condition; isort fixed `test_youtube_dl.py`).

Ran: the full suite; import smoke of the changed modules. New: `bilibili.py`, `test_bilibili.py`,
`test_pipeline_tracker.py` (the tracker had no test file). One caller beyond the spec's table:
`scripts/song_select.py` `_is_exact_match` (a song's ID as identity) moved to `extract_video_id`.
`metadata_parser` keeps its own `_YOUTUBE_ID` pattern rather than importing `youtube_dl.VIDEO_ID_RE`
(it is a pure file-name module; a cycle was not tested for). Nothing run against
Bilibili itself yet.

### 2026-12-13: Phase 2 built, live checks run (Sonnet 5.5)

Commit `7dc50078` `feat(download): download Bilibili links, one part, under the BV ID`, pushed.
Suite before the commit: 6240 passed (6205 after Phase 1). Pre-commit on the changed files: pass
(Black and isort fixed two files on the first run).

Live checks (2.6), pik python with `PYTHONPATH` at the worktree (a plain run imported the main
checkout's `pikaraoke`), output under the scratchpad:

| Check | Result |
| --- | --- |
| `link_from_text("https://b23.tv/BV1Jj411c7zG")`, and the same behind `【x】 ` | `BiliLink(bvid='BV1Jj411c7zG', part=1)` both |
| `/en/video/BV1Jj411c7zG?spm_id_from=333.788&p=2`, 720 cap | rc 0; `「官方港版KARAOKE」陈小春 - 献世 p02 伴奏---BV1Jj411c7zG_p2.mp4`, 10 425 650 bytes; h264 648x432 + aac; format duration 350.592 s; the `.f30032.mp4` and `.f30216.m4a` intermediates deleted by the merge |
| `video/BV1fP4y1V77G`, 720 cap | rc 0; `《献世》陈小春 MV 1080P 60FPS(音质优化)---BV1fP4y1V77G.mp4`, 51 928 530 bytes; h264 960x720 + aac; 350.293 s |

The command line for the second: `... -o %(title)s---BV1fP4y1V77G.%(ext)s ... --no-playlist
--impersonate chrome https://www.bilibili.com/video/BV1fP4y1V77G?p=1`. No `--write-subs`.
No bug found by the live run. Not run: a download through the app (Phase 3 walk).

### 2026-12-13: Phase 3 built, ui-check walk run (Sonnet 5.5)

Commits `2452192d` `feat(search): Bilibili links in the Advanced box` and `d97bac34` `i18n:
regenerate translation catalogs for Bilibili downloads`, pushed. Suite after both: 6241 passed.
Catalog diff: 4 new msgids (the label, the rename note, the two refusals); two old ones gone
(`Direct download YouTube url:`, `The YouTube ID and the file type stay on the end.`).
`pybabel update` matched the new label and note to the old ones as `#, fuzzy` in 11 locales; the
compile script leaves fuzzy entries out, so those locales show English for both until a
translator reviews them (the old label was translated in those locales).

Walk (3.4): `FAKE_JOB_S=20 launch.sh 5592 <scratchpad> <worktree>`, Playwright at 390 px as
`walker`, Advanced ticked, "Add to queue after download" ticked. Script
`scratchpad/scripts/walk.py`; log `scratchpad/app5592.log`; screenshots
`scratchpad/shot_box.png` (label), `shot_processing.png`, `shot_av.png`.

| Step | Result |
| --- | --- |
| 2. share text `【…哔哩哔哩】 https://b23.tv/BV1Jj411c7zG` | label `Direct download link (YouTube or Bilibili):`; button enabled; log `Download starting: https://www.bilibili.com/video/BV1Jj411c7zG?p=1` |
| 3. file and row | `Downloaded:` 5 s after the tap; `lib5592/「官方港版KARAOKE」陈小春 - 献世 p01 原唱---BV1Jj411c7zG.mp4`; `/processing/status` row `processing_status` `needs_pick`, `pick_reason` `no_caption`, `download_status` `complete`; queue holds it with `waiting: "pick"`; log `needs a lyrics pick (no_caption)`. The Processing page row reads "No usable caption: pick lyrics"; the "Pick lyrics" button shows after the row is expanded |
| 4. `POST /library/needs_pick/pick` `{"kind": "genius", "genius_id": 123, "language": "yue"}` | 200, `picked: 1`; `home5592/.pikaraoke/tmp/lyric_choices/BV1Jj411c7zG.json` = `{"genius_id": 123, "yt_id": "BV1Jj411c7zG"}`; fake job ran, row `complete` |
| 5. same link (`/en/video/BV1Jj411c7zG`) again | no second `Download starting` in the log; the page went on to `/enqueue`, which answered 409 and the button showed `!`. `/enqueue` answers `Cannot enqueue: song is pending` for p1 now: the fake job makes no karaoke files, so the song stays "pending" with nothing to finish it |
| 6. `?p=2&spm_id_from=333.788` | second file `…p02 伴奏---BV1Jj411c7zG_p2.mp4` after 16 s, listed `needs_pick` `no_caption`; the p1 file untouched |
| 7. `video/av218419933` | `POST /download` 400; notification "That Bilibili link isn't a video. Copy the link that has BV in it."; button `!` |

Console errors on the page: two resource errors, the 409 (step 5) and the 400 (step 7), both
expected. Instance stopped by its port. Not run: a real stem or lyric job (the fake job), which
is Ken's check in the hand-off below. Ken's app, `~/.pikaraoke/` and the library were not touched
(the walk copied four songs out of `~/pikaraoke-songs` into its own folder, as the skill does).

### 2026-12-13: review of `317f5f78^..2452192d`, fixes (Opus 5.5)

`/code-review high`, three angles (S1 sides and the pick path; duplicated parsing; redirect,
CJK punctuation, cleanup). No `important` findings; S1 callers, the needs-a-pick path to
`LyricsFetchStage`, part collisions, the b23.tv host check and CJK cut-off all verified. S11
scanner pairing not re-raised. Open-issues entries in the reviewed files: none became Easy.

| # | Finding | Severity | Done |
| --- | --- | --- | --- |
| 1 | `%(title)s` untrimmed: a long CJK title plus part title passes 255 bytes (errno 36) | pre_existing | `%(title).150B`; checked with yt-dlp 2026.12.12 `prepare_filename`, 80 CJK chars + part title -> 172 bytes, ID intact |
| 2 | cancel cleanup anchored on the right only: YouTube `V1Jj411c7zG` deletes `---BV1Jj411c7zG.mp4` | pre_existing | left anchor `(?:---\|\[)` + test |
| 3 | `FILE_ID_PATTERN` accepts `_p1`: part 1 has two identities | nit | `extract_video_id` maps `BV…_p1` to the bare BV ID + tests (incl. an 11-char YouTube ID ending `_p1` kept) |
| 4 | scheme prefix written three times in `bilibili.py` | nit | `_with_scheme`; `parse_link` uses `_host`. `library_links.classify_url`'s copy left (YouTube-only module) |
| 5 | YouTube / BV ID shapes written twice | nit | `metadata_parser.YOUTUBE_ID_PATTERN` used by `youtube_dl` (no import cycle: `metadata_parser` imports only `bilibili`); `bilibili.BV_PATTERN` |
| 6 | "YouTube id" wording in `library_regen`, `DownloadManager`, `find_by_id` | nit | reworded |
| 7 | `www.b23.tv/x` found but not resolved -> "isn't a video" | nit | any `*.b23.tv` is a short host (narrowing the regex would have sent it down the YouTube path) + test |

Commit `fe928fbc`. Suite: 6246 passed.

### 2026-12-14: Phase 4 specified (Opus 5.5)

Read against `682584ce`. Checked in the code: `enqueue_regen` emits `regen_queued`, not
`processing_queued`, so `QueueHold` leaves a held slot at "pick" during a regen. The tracker's
`_on_regen_queued` drops only finished rows, so a `needs_pick` row stays, follows the regen's
live state, and is the one its complete or error event stamps. `build_stages` (regen) and the
download path's stage list differ by `LyricsFetchStage` and `auto_lrc_timing`. `_check_lrclib`
runs only for `lyrics_origin == "genius"`. No crop check exists on this branch. A reset keeps
the ASR json3, the `.lrc` and custom sheets. `LyricAlignStage._check_language` times Chinese
lines with a language by the Chinese route whatever their origin
(`TestSetLanguage.test_a_custom_sheet_song_is_queued_too` already queues a custom sheet with a
language). The ui-check `run_app.py` fakes `_process_song` only, and `chinese_models.request_download`
fetches from Hugging Face. Not run: anything.

### 2026-12-14: Phase 4 built, ui-check walk run (Sonnet 5.5)

Commits `68f277b4` `feat(pick): custom lyrics on the pick page; its Transcribe button goes` and
`375f78a0` `i18n: regenerate translation catalogs for custom lyrics on the pick page`, pushed (the
code commit; the catalog commit not yet). Suite after the code commit: 6264 passed (6246 before
the phase). Pre-commit on the changed files: pass (Black reformatted two test files on the first
run). Catalog diff: 1 new msgid, "Use lyrics"; `pybabel update` matched it to "Now Playing" as
`#, fuzzy` in 10 locales, which the compile script leaves out. The other new page strings reuse
Song Repair's msgids (gain a location only).

Built as specified, with these differences from the spec's wording:

- The page's textarea `change` event re-renders only when the language row would appear or go,
  not on every change. A render on every blur rebuilds "Use lyrics" under the finger that blurred
  the box and loses the tap. The `input` event sets the button's disabled state directly.
- `pick_lyrics` validates Chinese custom text before the lock and refuses it without a language
  under the lock (S18), with a Chinese row's own message first.
- Existing tests that used `{"kind": "transcribe"}` only as a generic pick (about a dozen in
  `test_library_tools.py`, two in `test_library_routes.py`) now use a Genius pick; the route test
  `test_transcribe_is_a_pick_too` became `test_transcribe_is_no_longer_a_pick` (400, "Unknown
  pick").
- `_drop_terminal_items` kept: `_on_processing_queued` still calls it.

ui-check walk (4.5): `run_app.py` (untracked, local) edited to fake `_process_regen` and stub
`chinese_models.request_download`, both logging `FAKE ...`; the private-name guard lists
`_process_regen`. `FAKE_JOB_S=20 launch.sh 5643 <scratchpad> /home/ken/pikaraoke`, Ken's
`genius_token` copied into the fake HOME's config; Playwright at 390 px, joined through
`POST /singer`. Scripts `scratchpad/scripts/walk4.py` (steps 1-3) and `walk4b.py` (step 4); log
`scratchpad/app5643.log`; screenshots `shot4_genius.png`, `shot4_custom.png`,
`shot4_custom_chinese.png`, `shot4_p2_genius.png`, `shot4_processing.png`.

| Step | Result |
| --- | --- |
| 1. `POST /download` the example, `queue: true` | `needs_pick` row "Bili p1", `no_caption`; queue slot `waiting: pick` |
| 2. pick page, Genius mode | buttons `Close, Genius, Custom lyrics, Mandarin, Cantonese, (search), Use pick`; no Transcribe; the auto-filled query (the long title) gave 0 hits, "No Genius results." |
| 2. Custom mode | buttons `..., Open file, Use lyrics`; "Use lyrics" disabled with an empty box |
| 3. four Chinese lines typed, box blurred | language row present; "Use lyrics" disabled until Cantonese pressed, enabled after |
| 3. Use lyrics | log `FAKE chinese_models.request_download yue`, `FAKE regen Process seed custom_text_lines=4`; one row for the song: `regen`, `Process`, `active`; queue slot `processing`; after 20 s row `complete`, slot `waiting: None`; pick list 0 rows; Song Info page text names `yue` |
| 4. `?p=2` download, Genius mode, search typed `Jacky Cheung` | 8 hits; hit 1 + Mandarin + Use pick: log `request_download zh`; `lyric_choices/BV1Jj411c7zG_p2.json` = `{"genius_id": 1010591, "yt_id": "BV1Jj411c7zG_p2"}`; row `download`, `pending` then `complete` (the `_process_song` fake) |

Console errors on the page: none in steps 1-3 or 4. Instance stopped by its port. Not run: a real
stem or lyric job (the fake), a Japanese or non-Chinese-row custom pick through the page (unit
tests only, S18), Open file through a real file chooser, the bulk pick pass page (unchanged in
list-mode-off paths, not opened). Ken's app, `~/.pikaraoke/` and the library were not touched.

### 2026-12-14: review of `68f277b4`, fixes (Opus 5.5)

`/code-review high`, three angles (custom pick to a seed-custom regen with its language, the
row and slot following it; one validation path per kind; a failed or cancelled regen leaves
the song pickable, the row drop spares running jobs). Open-issues entries in the reviewed files:
none became Easy.

| # | Finding | Severity | Done |
| --- | --- | --- | --- |
| 1 | `_queue_pick` deletes the choice file before `repair`, which can raise: a refused custom pick loses a Genius choice | important | `delete_choice` after `repair` returns (the custom run never reads the choice) + test |
| 2 | the regen takes over a download's row as `regen`: cancel keeps the song but `QueueHold` drops the slot; a Genius pick's cancel deletes both | important | `_on_regen_queued` keeps `kind="download"`, `url` and `user` from an unfinished download row, or from a failed one carrying a regen job (its retry); a completed download's later Repair stays `regen` + 3 tests |
| 3 | the takeover drops the requester and Remove | nit | fixed by 2 |
| 4 | a Genius search answering in Custom mode re-renders and drops the textarea's focus | nit | search callbacks render only outside Custom mode |
| 5 | three parses of one custom sheet per pick | nit | logged in `plans/open-issues.md` under "Custom-sheet review leftovers" |
| 6 | page Han range `[㐀-鿿]` vs server `HAN_CHARS` | nit | `picks_page` passes `HAN_CHARS`; the page builds a `u`-flag RegExp. Checked in headless Chromium: 愛, U+20000, U+F900 match; kana-only and the empty run-page class do not |
| 7 | a language sent with custom lyrics that are not Chinese is stored | nit | ignored when neither the entry nor the text is Chinese (custom only; a Genius pick's language is the hit's) + test |
| 8 | Open file reads GBK/Big5 as U+FFFD with no warning | nit | a result with U+FFFD shows `fileFailed` and leaves the box |
| 9 | a 101-char comment | nit | rewritten with fix 1 |

Not covered: an active cancel of a download-kind regen deletes the song when
`processing_cancelled` fires, before `_process_regen`'s `finally` puts back its lyric-file
snapshot; a fresh download that had an `.lrc` before the pick would get it written back as an
orphan. Not checked: whether a needs-a-pick download can have an `.lrc`. Not run: ui-check.

Suite: 6269 passed.

### 2026-12-14: Windows GPU checks (Ken)

Ken ran the Windows GPU test procedure for `bilibili_download` at `9e251676` (Bilibili download from the Advanced box, custom lyrics from the pick page, Genius pick) and reported the checks fine. No per-step results, timings or artifacts were recorded. Landing waits for Ken's go.
