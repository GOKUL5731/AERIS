"""Synthetic camera lifecycle tests. No desktop or camera access."""
import asyncio
import threading
from types import SimpleNamespace as NS

import numpy as np
import pytest

from backend.vision import engine


@pytest.fixture
def camera(tmp_path, monkeypatch):
    def unexpected_open(*args):
        pytest.fail("A test attempted to access a physical camera")

    monkeypatch.setattr(engine.cv2, "VideoCapture", unexpected_open)
    bus = NS(set_state=lambda *_: None, publish=lambda *_: None)
    obj = engine.VisionEngine(tmp_path, bus)
    obj._objects = obj._faces = obj._objects_throttled = lambda _: []
    obj._draw_overlays = lambda *_: None
    obj.camera = NS(isOpened=lambda: True, release=lambda: None,
                    read=lambda: (True, np.zeros((12, 10, 3), dtype=np.uint8)))
    return obj


@pytest.mark.parametrize("method", ["get_frame", "get_frame_with_mouse_control"])
def test_unusable_encoded_preview_is_not_a_success(camera, monkeypatch, method):
    monkeypatch.setattr(engine.cv2, "imencode", lambda *_: (False, None))
    result = asyncio.run(getattr(camera, method)())
    assert not result["ok"] and result.get("error")


def test_failed_live_read_replaces_stale_success(camera):
    camera._capture_latest()
    assert camera.last_result["ok"]
    camera.camera.read = lambda: (False, None)
    camera._capture_latest()
    assert not camera.last_result["ok"] and "path" not in camera.last_result


def test_stop_waits_for_pending_read_even_if_caller_cancelled(camera):
    entered, resume = threading.Event(), threading.Event()
    events = []

    def read():
        entered.set()
        assert resume.wait(3)
        events.append("read")
        return True, np.zeros((12, 10, 3), dtype=np.uint8)

    camera.camera.read = read
    camera.camera.release = lambda: events.append("released")

    async def run():
        request = asyncio.create_task(camera.capture())
        assert await asyncio.to_thread(entered.wait, 2)
        request.cancel()
        stop = asyncio.create_task(camera.stop())
        await asyncio.sleep(.08)
        resume.set()
        await asyncio.gather(request, return_exceptions=True)
        assert (await stop)["ok"]

    asyncio.run(run())
    assert events == ["read", "released"]
    assert camera.last_result.get("webcam") == "stopped"
    assert camera.camera is None


def test_closed_camera_reconnects_on_explicit_start(camera, monkeypatch):
    released = []
    current = camera.camera
    camera.camera = NS(isOpened=lambda: False, release=lambda: released.append(True))
    monkeypatch.setattr(camera, "_open_camera", lambda: (current, current.read()[1], "fake", 0))
    assert camera._start()["ok"]
    assert released == [True] and camera.camera is current

def test_pending_preview_is_discarded_when_session_stops(camera):
    entered, resume = threading.Event(), threading.Event()
    original = camera.camera.read
    reads = []

    def read():
        reads.append(True)
        entered.set()
        assert resume.wait(3)
        return original()

    camera.camera.read = read

    async def run():
        first = asyncio.create_task(camera.get_frame())
        assert await asyncio.to_thread(entered.wait, 2)
        pending = asyncio.create_task(camera.get_frame())
        await asyncio.sleep(0)
        stop = asyncio.create_task(camera.stop())
        await asyncio.sleep(0)
        resume.set()
        old, queued, stopped = await asyncio.gather(first, pending, stop)
        assert not old["ok"] and not queued["ok"] and stopped["ok"]
        assert reads == [True]

    asyncio.run(run())


def test_failed_publish_preserves_previous_frame(camera, monkeypatch):
    camera._capture_latest()
    previous = camera.captures / "latest.jpg"
    data = previous.read_bytes()

    def locked(*args):
        raise PermissionError("file busy")

    monkeypatch.setattr(type(previous), "replace", locked)
    asyncio.run(camera._camera_call(camera._capture_latest))
    assert not camera.last_result["ok"]
    assert previous.read_bytes() == data
    assert list(camera.captures.iterdir()) == [previous]


def test_late_poll_after_stop_cannot_reopen_camera(camera, monkeypatch):
    fake = camera.camera

    async def run():
        await camera.stop()
        for poll in (camera.get_frame, camera.get_frame_with_mouse_control):
            result = await poll()
            assert not result["ok"] and result["webcam"] == "stopped"
        monkeypatch.setattr(camera, "_open_camera", lambda: (fake, fake.read()[1], "fake", 0))
        assert (await camera.start())["ok"]
        assert (await camera.get_frame())["frame"]
        await camera.stop()

    asyncio.run(run())
