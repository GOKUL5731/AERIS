"""Audio lifetime, player scoping and actual local recognition without speaker playback."""

import io
import subprocess
import time
from types import SimpleNamespace

import pytest
from backend import movie_companion as movie, movie_sound, live_listen, presence


@pytest.fixture
def session(monkeypatch, tmp_path):
    player = movie.Player(7, 55, 9, b"example")
    instance = movie.Companion()
    instance.reset(player)
    instance.joined = True
    monkeypatch.setattr(movie, "companion", instance)
    monkeypatch.setattr(movie, "window_reader", lambda _: None)
    monkeypatch.setattr(movie, "identify", lambda hwnd: player)
    monkeypatch.setattr(movie, "foreground", lambda: None)
    monkeypatch.setattr(presence, "DATA", tmp_path)
    turn = presence.routes().routes[0].endpoint

    def ask(text, **kwargs):
        return turn(presence.Conversation(text=text, **kwargs))["reply"]

    return instance, player, ask


def feed(sound, raw):
    child = SimpleNamespace(stdout=io.BytesIO(raw), poll=lambda: 0, returncode=0)
    sound.child = child
    sound._read(child)


def test_native_audio_boundary():
    helper = str(movie_sound.HELPER)
    assert subprocess.run([helper, "--self-test"], timeout=10).returncode == 0
    assert subprocess.run([helper, "0", "0"], timeout=10).returncode == 2


def test_audio_only_requested_scoped_and_bounded(session, monkeypatch):
    instance, player, ask = session
    sound = instance.sound
    monkeypatch.setattr(
        subprocess, "Popen", lambda *a, **kw: pytest.fail("unexpected process")
    )
    sound.refresh(player, True)
    assert not sound.player
    assert "twelve seconds" in ask("Mira, listen to this movie.")
    assert sound.player == player
    feed(sound, b"".join(bytes([n]) * 3200 for n in range(140)))
    assert len(sound.data) == 120 and sound.data[0][1][0] == 20
    stopped = []
    sound.child = SimpleNamespace(
        poll=lambda: None, terminate=lambda: stopped.append(True)
    )
    sound.refresh(player, False)
    assert stopped == [True] and sound.child is None
    assert sound.data
    sound.refresh(movie.Player(7, 55, 9, b"changed"), True)
    assert not sound.data and not sound.player


@pytest.mark.parametrize(
    "command", ["stop watching", "stop movie audio", "stop listening to the movie"]
)
def test_stop_clears_sound_even_during_another_choice(session, command):
    instance, player, ask = session
    ask("listen to the movie")
    feed(instance.sound, b"a" * 32000)
    ask(command, choice="chrome")
    assert not instance.sound.player and not instance.sound.data


def test_silence_expiry_and_cancel_while_decoding(session, monkeypatch):
    instance, player, ask = session
    sound = instance.sound
    sound.allow(player)
    feed(sound, bytes(64000))
    monkeypatch.setattr(
        live_listen, "transcribe", lambda *_: pytest.fail("unexpected transcript")
    )
    assert not sound.latest(player, lambda: None)
    sound.data.extend([(time.monotonic() - 15, b"A" * 3200)] * 12)
    assert not sound.latest(player, lambda: None)

    def decode(samples):
        sound.clear()
        return "stale"

    monkeypatch.setattr(live_listen, "transcribe", decode)
    feed(sound, b"Q" * 64000)
    assert not sound.latest(player, lambda: None)


def test_local_speech_to_dialogue(session):
    from backend.live_voice import Speech, render
    import imageio_ffmpeg

    instance, player, ask = session
    audio, kind = render(
        Speech(
            text="Meet me at the train station tomorrow morning.",
            person="woman",
            language="english",
        ),
        True,
    )
    raw = subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=audio,
        capture_output=True,
        check=True,
        timeout=15,
    ).stdout
    ask("listen to this movie")
    feed(instance.sound, bytes(16000) + raw + bytes(16000))
    result = ask("What did she just say?")
    assert "station" in result.lower() and "morning" in result.lower(), result
    assert instance.history == []


def test_scene_questions_use_audio_only_during_consent(session, monkeypatch):
    instance, player, ask = session
    ask("listen to the movie")
    monkeypatch.setattr(instance.sound, "latest", lambda *args: "Train to Paris")

    def describe(frame, text, history, *args):
        assert "Train to Paris" in history[-1]
        return "That explains the platform."

    monkeypatch.setattr(movie, "describe", describe)
    assert "platform" in ask("What just happened?")
    assert instance.history == []

    def changed(*args):
        instance.sound.clear()
        return "outdated"

    monkeypatch.setattr(movie, "describe", changed)
    assert "discarded" in ask("What just happened?")


def test_dialogue_blocks_speech_on_still_image(session, monkeypatch):
    from PIL import Image

    instance, player, ask = session
    ask("listen to this movie")
    monkeypatch.setattr(movie, "foreground", lambda: player)
    monkeypatch.setattr(
        movie, "capture", lambda _: Image.new("RGB", (320, 180), "gray")
    )
    instance.comment = "This is a comment"
    instance.next_comment = 90
    feed(instance.sound, b"Q" * 64000)
    assert instance.sound.recently_audible()
    for now in [1, 4, 7, 10]:
        assert not instance.sample(now)
    assert instance.still == 0
    instance.sound.clear()
    assert not instance.sample(13)
    assert instance.sample(16)[-1]
