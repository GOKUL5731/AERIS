"""Collect legacy scenarios without silently running hardware or desktop actions."""
from contextlib import nullcontext
import asyncio
import importlib
import inspect
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import pytest


SUITES = {
    "test_backend_integration": "TestBackendIntegration",
    "test_integration_automation": "TestAutomationIntegration",
    "test_integration_vision": "TestVisionIntegration",
    "test_integration_voice": "TestVoiceIntegration",
    "test_performance": "TestPerformance",
}

HARDWARE = {
    "test_camera_start_stop", "test_screen_capture", "test_screen_ocr",
    "test_mouse_control_toggle", "test_gesture_control_toggle",
    "test_screenshot_action", "test_tts_functionality",
}


@pytest.fixture(scope="module")
def local_backend(tmp_path_factory):
    # Own the listening socket before publishing its port to the test process.
    root = tmp_path_factory.mktemp("server")
    child = """
import os, socket, time, threading, uvicorn
from pathlib import Path
server = uvicorn.Server(uvicorn.Config("nexora_os.backend.api.app:app", log_level="warning"))
def shutdown():
    stop = Path(os.environ["AERIS_DATA_ROOT"], "stop")
    while not stop.exists():
        time.sleep(.1)
    server.should_exit = True
threading.Thread(target=shutdown, daemon=True).start()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    Path(os.environ["AERIS_DATA_ROOT"], "port").write_text(f"{sock.getsockname()[1]} {os.getpid()}")
    server.run(sockets=[sock])
"""
    import requests
    with subprocess.Popen([sys.executable, "-c", child], stdin=subprocess.DEVNULL,
                          cwd=Path(__file__).resolve().parents[2],
                          env=dict(os.environ, AERIS_DATA_ROOT=str(root))) as proc:
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    pytest.fail("Local API exited during startup")
                try:
                    port, pid = map(int, (root / "port").read_text().split())
                    url = f"http://127.0.0.1:{port}"
                    if requests.get(url + "/status", timeout=1).ok:
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(.2)
            else:
                pytest.fail("Local API failed readiness")
            yield url, pid
        finally:
            (root / "stop").touch()
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.terminate()


def scenarios():
    for module_name, class_name in SUITES.items():
        suite = getattr(importlib.import_module(f"nexora_os.tests.{module_name}"), class_name)
        for name, method in vars(suite).items():
            if name.startswith("test_") and callable(method):
                marks = []
                if name in HARDWARE and os.getenv("AERIS_TEST_HARDWARE") != "1":
                    reason = "Physical device access requires AERIS_TEST_HARDWARE=1"
                    marks = [pytest.mark.skip(reason=reason)]
                yield pytest.param(suite, name, id=f"{module_name}.{name}", marks=marks)


@pytest.mark.parametrize("suite,name", list(scenarios()))
def test_legacy_contract(suite, name, tmp_path, request, monkeypatch):
    runner = suite()
    if suite.__name__ == "TestBackendIntegration":
        runner.base_url, _ = request.getfixturevalue("local_backend")
    if name in {"test_cpu_usage", "test_memory_usage"}:
        # Measure the running app, excluding pytest and unrelated ML test fixtures.
        _, runner.server_pid = request.getfixturevalue("local_backend")
    opened = []
    if name == "test_browser_open_action":
        # Exercise dispatch without navigating a user's browser to an external site.
        monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    space = tempfile.TemporaryDirectory(dir=tmp_path) if name in HARDWARE else nullcontext(tmp_path)
    with space as root:
        runner.root = Path(root)
        result = getattr(runner, name)()
        if inspect.isawaitable(result):
            result = asyncio.run(result)
        assert result is True, runner.results
        assert runner.results and all(row["passed"] is True for row in runner.results)
        if name == "test_browser_open_action":
            assert opened == ["https://example.com"]
