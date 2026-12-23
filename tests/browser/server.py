"""The app the browser tests drive: real routes, pages and state, around fake hardware.

Run as ``python -m tests.browser.server <temp folder>``. It prints its port, serves until its
stdin closes, and refuses any outside connection or program.

Fakes are autospecs of the real classes, and a method with no body here raises, so a page that
starts calling something new fails a test instead of reading a mock.
"""

from __future__ import annotations

import inspect
import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable
from unittest.mock import create_autospec, patch

from flask import got_request_exception, jsonify, request

ADMIN_PASSWORD = "pw"
SONG_LENGTH_S = 200.0
# (video ID, title, channel) of what every YouTube search finds. The one Genius hit is the first
# video's song, so only that one has lyrics safe to preselect.
SEARCH_RESULTS = (
    ("waterloo001", "ABBA - Waterloo", "AbbaVEVO"),
    ("partymix001", "Summer party mix 2019", "DJ Somebody"),
)
STREAM_URL = "http://stream.test/video.mp4"  # no video: the browser cannot play it


def _refuse_the_outside(event: str, args: tuple) -> None:
    """Audit hook: a test that reaches the network or starts a program has missed a fake."""
    if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] != "127.0.0.1":
        raise RuntimeError(f"the test server may not connect to {args[1]}")
    if event == "subprocess.Popen":
        raise RuntimeError(f"the test server may not run {args[0]}")


def fake(cls: type, attributes: dict[str, Any], methods: dict[str, Callable]) -> Any:
    """An autospec of ``cls``: the attributes and method bodies given, and nothing silent."""
    mock = create_autospec(cls, instance=True)
    for name, member in inspect.getmembers_static(cls):
        if name.startswith("__"):
            continue
        if isinstance(member, property):
            delattr(mock, name)
        elif inspect.isfunction(member):
            getattr(mock, name).side_effect = AssertionError(f"{cls.__name__}.{name} has no fake")
    for name, value in attributes.items():
        setattr(mock, name, value)
    for name, body in methods.items():
        getattr(mock, name).side_effect = body
    return mock


def fake_mpv() -> Any:
    """A player that holds the state it is told and plays nothing."""
    from pikaraoke.lib.mpv_controller import MpvController

    def set_paused(paused: bool) -> bool:
        changed = mpv.is_paused != paused
        mpv.is_paused = paused
        return changed

    def seek(position: float) -> None:
        mpv.position = position

    def ignore(*_args: Any) -> None:
        pass

    mpv = fake(
        MpvController,
        {"is_running": True, "is_paused": False, "position": 0.0, "duration": SONG_LENGTH_S},
        {
            "set_paused": set_paused,
            "seek": seek,
            "restart": lambda: seek(0.0),
            **{
                name: ignore
                for name in (
                    "set_pitch",
                    "set_vocal_volume",
                    "set_sub_mode",
                    "set_subtitle_delay",
                    "set_system_volume",
                    "tick_overlays",
                )
            },
        },
    )
    return mpv


def fake_workers(k: Any) -> None:
    """Downloads, jobs and lyric sources that accept what they are asked and do nothing."""
    from pikaraoke.lib.download_manager import DownloadManager
    from pikaraoke.lib.genius import GeniusClient, GeniusHit
    from pikaraoke.lib.library_tools import LibraryTools
    from pikaraoke.lib.song_manager import SongManager

    k.song_manager = fake(SongManager, {"songs": []}, {})
    # Views make a hit well enough known to preselect
    hit = GeniusHit(1, "Waterloo", "ABBA", primary_artist="ABBA", views=1_000_000)
    k.genius_client = fake(GeniusClient, {}, {"search": lambda *_, **__: [hit]})
    k.download_manager = fake(
        DownloadManager,
        {},
        {"queue_download": lambda *_: True, "is_waiting": lambda *_: True},
    )
    k.library_tools = fake(LibraryTools, {}, {"forget_playlist": lambda *_: None})


def patch_youtube() -> None:
    """Search and the caption check answer at once, from the list above."""
    from pikaraoke.lib.library_regen import CaptionCheck
    from pikaraoke.lib.youtube_dl import SearchResult
    from pikaraoke.routes import search

    def results(_query: str, _count: int) -> list[SearchResult]:
        return [
            SearchResult(
                title,
                f"https://www.youtube.com/watch?v={video_id}",
                video_id,
                channel,
                "3:00",
                False,
                "",
            )
            for video_id, title, channel in SEARCH_RESULTS
        ]

    def no_captions(_video_id: str) -> tuple[CaptionCheck, str]:
        return CaptionCheck(found=False, wpm=None, passed=False), STREAM_URL

    patch.object(search, "get_search_results", autospec=True, side_effect=results).start()
    patch.object(search, "check_video_caption", autospec=True, side_effect=no_captions).start()


def build_karaoke(home: Path, socketio: Any) -> Any:
    """A Karaoke with a song playing for the guest Alice, whose token is ``alice_token``.

    Its ``__init__`` starts the player, the workers and a library scan, so it is skipped:
    an attribute a page reads that is not set here raises AttributeError.
    """
    from pikaraoke.karaoke import Karaoke
    from pikaraoke.lib.events import EventSystem
    from pikaraoke.lib.playback_controller import PlaybackController
    from pikaraoke.lib.preference_manager import PreferenceManager
    from pikaraoke.lib.queue_hold import QueueHold
    from pikaraoke.lib.queue_manager import QueueManager
    from pikaraoke.lib.singers import SingerRegistry
    from pikaraoke.lib.song_manager import SongManager

    k = Karaoke.__new__(Karaoke)
    config = home / "config.ini"
    config.unlink(missing_ok=True)
    k.socketio = socketio
    k.events = EventSystem()
    k.preferences = PreferenceManager(str(config), target=k)
    k.is_transpose_enabled = True
    k.mpv_controller = fake_mpv()
    k.volume = 0.8
    k.subtitle_delay = 0.0
    k.playback_controller = PlaybackController(
        k.preferences, k.events, SongManager.filename_from_path, k.mpv_controller
    )
    k.queue_manager = QueueManager(
        k.preferences,
        k.events,
        get_now_playing_user=lambda: k.playback_controller.now_playing_user,
        get_now_playing_file=lambda: k.playback_controller.now_playing_filename,
        filename_from_path=SongManager.filename_from_path,
    )
    k.singers = SingerRegistry(k.preferences, k.rename_singer)
    fake_workers(k)
    k.queue_hold = QueueHold(
        k.queue_manager, k.events, k.library_tools, k.song_manager, k.download_manager
    )
    k.events.on("now_playing_update", k.update_now_playing_socket)

    playing = k.playback_controller
    playing.reset_now_playing()
    playing.now_playing = "Test Artist - Test Song"
    playing.now_playing_filename = str(home / "songs" / "Test Artist - Test Song.mp4")
    playing.now_playing_user = "Alice"
    playing.now_playing_duration = int(SONG_LENGTH_S)
    playing.now_playing_sub_mode = "karaoke"
    playing.now_playing_subs_available = {"ass": True, "srt": True}
    playing.now_playing_dual_stem = True
    playing.now_playing_vocal_volume = 0.4
    playing.is_playing = True
    _, k.alice_token = k.singers.save(None, "Alice", k.singers.house_defaults())
    return k


def main(home: Path) -> None:
    # pikaraoke.app parses the command line on import
    sys.argv = ["pikaraoke"]
    from werkzeug.serving import make_server

    import pikaraoke.app as pikaraoke_app
    from pikaraoke.lib.song_manager import SongManager

    app, socketio = pikaraoke_app.app, pikaraoke_app.socketio
    app.config["ADMIN_PASSWORD"] = ADMIN_PASSWORD
    app.config["SITE_NAME"] = "PiKaraoke"
    app.jinja_env.globals.update(filename_from_path=SongManager.filename_from_path)
    patch_youtube()
    sys.addaudithook(_refuse_the_outside)

    errors: list[str] = []
    pushes = 0
    got_request_exception.connect(
        lambda _app, exception: errors.append(f"{request.path}: {exception!r}"), app, weak=False
    )

    def reset(_body: dict) -> dict:
        app.config["KARAOKE_INSTANCE"] = build_karaoke(home, socketio)
        errors.clear()
        return {"token": app.config["KARAOKE_INSTANCE"].alice_token}

    def push(body: dict) -> dict:
        """Set player and karaoke attributes, then push the state to every phone."""
        nonlocal pushes
        k = app.config["KARAOKE_INSTANCE"]
        for target, changes in (
            (k, body.get("karaoke", {})),
            (k.playback_controller, body.get("playback", {})),
            (k.mpv_controller, body.get("mpv", {})),
        ):
            for name, value in changes.items():
                getattr(target, name)  # a misspelt name fails instead of adding one
                setattr(target, name, value)
        k.update_now_playing_socket()
        # Sent after now_playing on the same socket, so a page that has this has both
        pushes += 1
        socketio.emit("test_pushed", pushes, namespace="/")
        return {"pushes": pushes}

    commands = {"reset": reset, "push": push, "errors": lambda _body: {"errors": errors}}

    @app.route("/__test/<command>", methods=["POST"])
    def test_command(command: str):
        return jsonify(commands[command](request.get_json()))

    server = make_server("127.0.0.1", 0, app, threaded=True)

    def stop_with_the_tests() -> None:
        sys.stdin.read()
        os._exit(0)

    threading.Thread(target=stop_with_the_tests, daemon=True).start()
    print(server.server_port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
