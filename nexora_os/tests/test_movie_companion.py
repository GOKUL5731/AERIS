import os
from types import SimpleNamespace
import pytest
from PIL import Image
from backend import movie_companion as movie, presence


@pytest.fixture
def player(monkeypatch, tmp_path):
    state = SimpleNamespace(
        player=movie.Player(7, os.getpid(), 1, b"first"), color=10, reads=0
    )

    def frame(target):
        state.reads += 1
        return Image.new("RGB", (350, 240), (state.color,) * 3)

    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(movie, "foreground", lambda: state.player)
    monkeypatch.setattr(movie, "identify", lambda hwnd: state.player)
    monkeypatch.setattr(movie, "capture", frame)
    monkeypatch.setattr(movie, "describe", lambda *a: "That yellow square stands out.")
    monkeypatch.setattr(movie, "companion", movie.Companion())
    return movie.companion, state


def play(companion, state):
    for i in range(4):
        state.color += 12
        event = companion.sample(i * 3)
    assert event and not event[-1]
    assert companion.joined
    state.color += 12
    return companion.sample(12)


def test_joins_after_motion_and_speaks_once_on_still_frame(player):
    companion, state = player
    for i in range(5):
        assert not companion.sample(i - 10)
    assert not companion.joined
    state.color -= 12
    result = play(companion, state)
    assert result[2].startswith("That yellow") and not result[3]
    assert not companion.sample(15)
    assert companion.sample(18)[3]
    assert not companion.sample(21)


def test_stop_persists_across_focus_changes(player):
    companion, state = player
    play(companion, state)
    asked = presence.routes().routes[0].endpoint
    assert "yellow" in asked(presence.Conversation(text="What just happened?"))["reply"]
    asked(presence.Conversation(text="Mira, stop watching"))
    assert not companion.history
    before = state.reads
    first = state.player
    state.player = None
    companion.sample(30)
    state.player = first
    assert not companion.sample(33)
    assert state.reads == before
    asked(presence.Conversation(text="watch with me"))
    companion.sample(36)
    assert state.reads == before + 1


def test_ignore_stale_results(player, monkeypatch):
    companion, state = player

    def switch(*a):
        state.player = None
        return "stale"

    monkeypatch.setattr(movie, "describe", switch)
    assert not play(companion, state)
    assert not companion.history
    assert not companion.sample(16)
    assert not companion.joined


def test_disabled_and_ordinary_chat(player):
    companion, state = player
    companion.enable(False)
    assert not companion.sample(0) and not state.reads
    assert (
        companion.respond(
            presence.Conversation(text="What do you think about science?")
        )
        is None
    )
    assert "switched off" in companion.respond(
        presence.Conversation(text="watch with me")
    )
    assert movie.intent("open Chrome", True) is None
    assert movie.intent("enna nadakuthu?", True) == "question"


def test_capture_never_uses_background_window(monkeypatch):
    monkeypatch.setattr(movie, "foreground", lambda: None)
    monkeypatch.setattr(
        movie.ImageGrab, "grab", lambda **kwargs: pytest.fail("background capture")
    )
    assert movie.capture(movie.Player(7, 1, 1, b"a")) is None


def test_native_vlc_video_without_extension(monkeypatch):
    from backend import desktop_context
    import win32gui
    import win32process

    monkeypatch.setattr(
        desktop_context,
        "target_for",
        lambda h: desktop_context.Target(h, os.getpid(), "vlc"),
    )
    monkeypatch.setattr(
        win32gui, "GetWindowText", lambda _: "A scene - VLC media player"
    )
    monkeypatch.setattr(win32gui, "GetClientRect", lambda _: (0, 0, 1280, 720))
    monkeypatch.setattr(win32gui, "EnumChildWindows", lambda h, fn, arg: fn(44, arg))
    monkeypatch.setattr(win32gui, "IsWindowVisible", lambda h: True)
    monkeypatch.setattr(
        win32process, "GetWindowThreadProcessId", lambda h: (0, os.getpid())
    )
    monkeypatch.setattr(win32gui, "GetClassName", lambda h: "Qt5QWindowIcon")
    assert movie.identify(3) is None
    monkeypatch.setattr(win32gui, "GetClassName", lambda h: "VLC video output 12345")
    assert movie.identify(3).hwnd == 3
    monkeypatch.setattr(
        win32process, "GetWindowThreadProcessId", lambda h: (0, os.getpid() + (h == 44))
    )
    assert movie.identify(3) is None


def test_no_reaction_from_screen_text_after_emergency_stop(player, monkeypatch):
    from fastapi import HTTPException

    companion, state = player
    play(companion, state)
    reads = state.reads

    def stop():
        raise HTTPException(409, "Stopped")

    monkeypatch.setattr(presence, "check_stop", stop)
    with pytest.raises(HTTPException):
        companion.sample(16)
    assert state.reads == reads


def test_disable_while_thinking_rejects_caption(player, monkeypatch):
    companion, state = player

    def disable(*args):
        companion.enable(False)
        return "Old scene"

    monkeypatch.setattr(movie, "describe", disable)
    assert play(companion, state) is None
    assert not companion.history and not companion.joined


def test_recent_subtitles_are_private_and_expire(player, monkeypatch):
    companion, state = player
    monkeypatch.setattr(movie, "read_subtitle", lambda frame: "Meet me at the station.")
    play(companion, state)
    monkeypatch.setattr(movie, "read_subtitle", lambda frame: None)
    monkeypatch.setattr(movie.time, "monotonic", lambda: 15)
    assert "station" in companion.respond(
        presence.Conversation(text="What did she just say?")
    )
    assert "station" in companion.respond(
        presence.Conversation(text="Avan enna sonnan?", language="tanglish")
    )
    monkeypatch.setattr(movie.time, "monotonic", lambda: 48)
    assert "station" not in companion.respond(
        presence.Conversation(text="Read the subtitles")
    )
    companion.respond(presence.Conversation(text="stop watching"))
    assert not companion.subtitles


def test_subtitle_ocr_real_windows():
    from PIL import ImageDraw, ImageFont
    from pathlib import Path

    if not Path("C:/Windows/Fonts/arial.ttf").exists():
        pytest.skip("Windows OCR fixture")
    image = Image.new("RGB", (640, 360), "#303040")
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 23)
    ImageDraw.Draw(image).text(
        (320, 310),
        "Meet me at the station.",
        font=font,
        anchor="mm",
        fill="white",
        stroke_width=1,
        stroke_fill="black",
    )
    assert movie.read_subtitle(image) == "Meet me at the station."


@pytest.mark.parametrize(
    "line,box",
    [
        ("00:15 / 02:12", (250, 30, 390, 55)),
        ("Volume level", (220, 44, 420, 77)),
        ("Corner badge", (0, 10, 170, 45)),
    ],
)
def test_player_labels_are_excluded(line, box):
    assert not movie.subtitle_lines([(line, box)], 640, 120)


def test_stale_reaction_never_spoken(player):
    companion, state = player
    play(companion, state)
    assert not companion.sample(75)
    assert not companion.sample(78)


def test_qt_resume_cancels_only_once():
    # The installed host starts Qt before WinRT. Keep the same native library order.
    import subprocess
    import sys
    from pathlib import Path
    from textwrap import dedent

    program = dedent("""
    from types import SimpleNamespace
    from backend import movie_companion as movie

    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    from aeris_movie import FrameReader

    app = QApplication.instance() or QApplication([])
    reader = FrameReader()
    signals = []
    reader.resumed.connect(lambda: signals.append("stop"))
    reader.validate = lambda: True
    reader.voice_until = movie.time.monotonic() + 20
    image = QImage(128, 72, QImage.Format_RGB32)
    video = SimpleNamespace(toImage=lambda: image)
    for color in [0xFF123456, 0xFF123456, 0xFF99BBDD, 0xFF112233]:
        image.fill(color)
        reader.last_check = 0
        reader.frame(video)
    assert signals == ["stop"]
    reader.end()
    reader.deleteLater()
    app.processEvents()
    """)
    subprocess.run(
        [sys.executable, "-c", program],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
        timeout=20,
    )


def test_stop_watching_takes_priority_over_profile_choice(player):
    companion, state = player
    play(companion, state)
    turn = presence.routes().routes[0].endpoint
    response = turn(presence.Conversation(text="Stop watching", choice="chrome"))
    assert response["movie"] and not companion.joined
    assert state.player in companion.muted


def test_guest_outlasts_caption_and_follows_player_focus():
    import os
    import subprocess
    import sys
    from pathlib import Path
    from textwrap import dedent

    program = dedent("""
    import faulthandler
    faulthandler.enable()
    from backend import movie_companion
    import time, threading, win32gui, win32api
    from pathlib import Path
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QMenu, QLabel
    import aeris_movie as movie

    app = QApplication([])
    closed = threading.Event()
    closed.set()
    menu = QMenu()
    guest = movie.MovieCaption(None, "", closed, Path("unused-flag"), menu, {})
    movie.companion.joined = True
    movie.companion.last_seen = time.monotonic()
    guest.reaction = (movie.companion.generation, SimpleNamespace(hwnd=123), "hello", False)
    guest.valid = lambda: True
    guest.avatar = QLabel()
    guest.avatar.setText("Mira")
    guest.layout().addWidget(guest.avatar)
    win32gui.GetWindowRect = lambda hwnd: (0, 0, 800, 500)
    win32api.MonitorFromWindow = lambda *args: 1
    win32api.GetMonitorInfo = lambda monitor: dict(Device="test", Monitor=(0,0,800,600))
    guest.place_guest()
    assert guest.label.isVisible() and guest.avatar.isVisible()
    guest.timeout.timeout.emit()
    guest.place_guest()
    assert not guest.label.isVisible() and guest.avatar.isVisible()
    guest.valid = lambda: False
    guest.place_guest()
    assert not guest.isVisible()
    guest.valid = lambda: True
    guest.place_guest()
    assert guest.avatar.isVisible() and not guest.label.isVisible()
    movie.companion.last_seen -= 20
    guest.place_guest()
    assert not guest.isVisible()
    movie.companion.last_seen = time.monotonic()
    movie.companion.joined = False
    guest.place_guest()
    assert not guest.isVisible()
    """)
    subprocess.run([sys.executable, "-c", program], check=True, timeout=20,
                   cwd=Path(__file__).resolve().parents[1],
                   env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))


@pytest.mark.parametrize("words", [
    "Wow, that was really intense!", "G, I didn't expect that!",
    "Mira, did you catch that?", "Indha scene semma!", "இப்போ என்ன ஆச்சு?",
])
def test_react_only_while_watching(words):
    assert movie.intent(words, False) is None
    assert movie.intent(words, True) == "question"
    assert movie.intent("I loved that photo", True) is None
    assert movie.intent("அவங்க என்ன சொன்னாங்க?", True) == "dialogue"


def test_scene_context_and_model_restart(player, monkeypatch):
    companion, state = player
    seen = []

    def offline(image, question, history, *rest):
        seen.append(history)
        raise ConnectionRefusedError()

    monkeypatch.setattr(movie, "read_subtitle", lambda frame: "We missed the train.")
    monkeypatch.setattr(movie, "describe", offline)
    assert play(companion, state) is None
    assert companion.joined and "missed the train" in seen[0][-1]
    monkeypatch.setattr(movie, "read_subtitle", lambda frame: None)
    monkeypatch.setattr(movie, "describe", lambda img, q, h, *a: seen.append(h) or "Nice light.")
    state.color += 20
    assert companion.sample(28)[2] == "Nice light."
    assert not seen[-1]
    turn = presence.routes().routes[0].endpoint
    result = turn(presence.Conversation(text="Wow, that was intense!"))
    assert result["movie"] and seen[-1] == ["Nice light."]
