import asyncio
import os
from types import SimpleNamespace as Box

import pytest
from PIL import Image
from backend import movie_companion as movie, movie_session as sessions, desktop_context, presence


@pytest.mark.parametrize("kind,reported,status,count,title,expected", [
    (2, 2, 4, 1, "Film", True),
    (2, None, 5, 1, "Film", False),
    (None, 2, 4, 1, "Film", True),
    (1, 1, 4, 1, "Film.mp4", None),
    (2, 1, 4, 1, "Film", None),
    (2, 2, 3, 1, "Film", None),
    (2, 2, 4, 2, "Film", None),
    (2, 2, 4, 1, " ", None),
    (None, None, 4, 1, "Film", None),
])
def test_session(kind, reported, status, count, title, expected):
    async def props():
        return Box(title=title, playback_type=reported)

    item = Box(source_app_user_model_id=sessions.MEDIA_PLAYER,
               get_playback_info=lambda: Box(playback_status=status, playback_type=kind),
               try_get_media_properties_async=props)
    manager = Box(get_sessions=lambda: [item]*count)
    result = asyncio.run(sessions.video_session(manager, sessions.MEDIA_PLAYER))
    assert (result.playing if result else None) is expected
    assert asyncio.run(sessions.video_session(manager, "other")) is None


def test_requires_verified_session_and_motion(monkeypatch, tmp_path):
    import win32gui

    monkeypatch.setattr(presence, "DATA", tmp_path)
    app = movie.Companion()
    state = Box(video=None, level=10, exe="microsoft.media.player", reads=0)
    monkeypatch.setattr(desktop_context, "target_for",
                        lambda h: desktop_context.Target(h, os.getpid(), state.exe))
    monkeypatch.setattr(sessions.monitor, "lookup", lambda target: state.video)
    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 11)
    monkeypatch.setattr(win32gui, "GetWindowText", lambda h: "Media Player")
    monkeypatch.setattr(win32gui, "GetClientRect", lambda h: (0, 0, 900, 600))

    def frame(player):
        state.reads += 1
        return Image.new("RGB", (500, 300), (state.level,)*3)

    monkeypatch.setattr(movie, "capture", frame)
    monkeypatch.setattr(movie, "read_subtitle", lambda frame: None)
    monkeypatch.setattr(movie, "describe", lambda *args: "A bright sky.")
    assert movie.foreground() is None
    state.video = sessions.Video(b"first", False)
    app.sample(0)
    assert not state.reads
    state.video = sessions.Video(b"first", True)
    for i in range(5):
        state.level += 20
        app.sample(3+i*3)
    assert app.joined and app.comment
    assert app.sample(18) is None and app.sample(21) is None
    state.video = sessions.Video(b"first", False)
    assert app.sample(24) is None
    assert app.sample(27)[3]
    state.video = sessions.Video(b"second", True)
    app.sample(30)
    assert not app.joined and not app.history
    state.video = None
    app.sample(33)
    assert not app.player
    state.exe = "chrome"
    state.video = sessions.Video(b"second", True)
    assert movie.foreground() is None


def test_wrong_process_is_not_the_packaged_player():
    assert not sessions.packaged_player(os.getpid())


def test_worker_protocol_and_speech_isolation():
    import subprocess
    import sys

    result = subprocess.run([sys.executable, "-I", sessions.__file__, "--poll"],
                            input=b"?\n?\n", capture_output=True, timeout=8, check=True)
    lines = result.stdout.splitlines(keepends=True)
    assert len(lines) == 2
    for line in lines:
        sessions.decode(line)
    assert sessions.decode(b"1" + b"00"*32 + b"\n") == sessions.Video(bytes(32), True)
    with pytest.raises(ValueError):
        sessions.decode(b"1raw title\n")
    import onnxruntime
    assert onnxruntime.get_available_providers()
