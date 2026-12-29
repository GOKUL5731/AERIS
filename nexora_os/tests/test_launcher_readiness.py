import subprocess
import pytest
from pathlib import Path

from nexora_os import launcher


def test_local_port_probe():
    import socket
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0))
        port=listener.getsockname()[1]
        listener.listen()
        assert not launcher.port_available(port)
    assert launcher.port_available(port)


def test_optional_model_failure_does_not_break_startup(monkeypatch,capsys):
    monkeypatch.setenv("AERIS_START_OLLAMA","true")
    monkeypatch.setattr(launcher.shutil,"which",lambda _: "optional")
    monkeypatch.setattr(launcher,"port_available",lambda _:True)
    def missing(*args,**kwargs):
        raise FileNotFoundError()
    monkeypatch.setattr(launcher.subprocess,"Popen",missing)
    launcher.start_local_model()
    assert "Continuing" in capsys.readouterr().out


class Child:
    pid = 123
    def __init__(self, code=None):
        self.code = code
        self.calls = []
    def poll(self): return self.code
    def terminate(self):
        self.calls.append("terminate")
        self.code = 1
    def kill(self): self.calls.append("kill")
    def wait(self, timeout=None):
        self.calls.append(("wait", timeout))
        return self.code or 0


def test_readiness_requires_own_live_backend():
    child = Child()
    launcher.wait_until_ready(child, 8000, probe=lambda port: {
        "status": "MATCHES_IMPORT_SNAPSHOT", "process_id": child.pid})


def test_windows_child_server_is_accepted(monkeypatch):
    import psutil
    class Server:
        def parents(self):
            return [Child()]
    monkeypatch.setattr(psutil, "Process", lambda pid: Server())
    launcher.wait_until_ready(Child(), 8000, probe=lambda port: {
        "status": "MATCHES_IMPORT_SNAPSHOT", "process_id": 456})


@pytest.mark.parametrize("status", [
    {"status": "MATCHES_IMPORT_SNAPSHOT", "process_id": 999},
    {"status": "MATCHES_IMPORT_SNAPSHOT"},
    {"status": "SOURCE_CHANGED", "process_id": 123},
    {"status": "VERSION_UNVERIFIED"},
])
def test_wrong_or_unverified_service_never_satisfies_readiness(status, monkeypatch):
    clock = iter([0, 0, 2])
    monkeypatch.setattr(launcher.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(launcher.time, "sleep", lambda seconds: None)
    with pytest.raises(RuntimeError, match="timed out"):
        launcher.wait_until_ready(Child(), 8000, timeout=1, probe=lambda port: status)


def test_child_exit_is_not_readiness():
    with pytest.raises(RuntimeError, match="exit code 2"):
        launcher.wait_until_ready(Child(2), 8000, probe=lambda port: pytest.fail("Exited child must not be probed"))


def test_startup_failure_does_not_open_browser(monkeypatch):
    monkeypatch.setenv("AERIS_LOCAL_ONLY", "1")
    monkeypatch.setenv("AERIS_PRIVACY_MODE", "LOCAL_ONLY")
    monkeypatch.setenv("AERIS_START_OLLAMA", "false")
    monkeypatch.setattr(launcher, "port_available", lambda port: True)
    child = Child(2)
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *args, **kwargs: child)
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: pytest.fail("No browser before readiness"))
    assert launcher.main() == 1
    assert child.calls == []


def test_startup_timeout_cleans_up_only_owned_child(monkeypatch):
    monkeypatch.setenv("AERIS_LOCAL_ONLY", "1")
    monkeypatch.setenv("AERIS_PRIVACY_MODE", "LOCAL_ONLY")
    monkeypatch.setenv("AERIS_START_OLLAMA", "false")
    monkeypatch.setattr(launcher, "port_available", lambda port: True)
    child = Child()
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *args, **kwargs: child)
    def timeout(*args): raise RuntimeError("startup timeout")
    monkeypatch.setattr(launcher, "wait_until_ready", timeout)
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: pytest.fail("No browser before readiness"))
    assert launcher.main() == 1
    assert child.calls == ["terminate", ("wait", 5)]


def test_browser_opens_only_after_owned_backend_is_ready(monkeypatch):
    monkeypatch.setenv("AERIS_LOCAL_ONLY", "1")
    monkeypatch.setenv("AERIS_PRIVACY_MODE", "LOCAL_ONLY")
    monkeypatch.setenv("AERIS_START_OLLAMA", "false")
    monkeypatch.setattr(launcher, "port_available", lambda port: True)
    child = Child()
    events = []
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *args, **kwargs: child)
    monkeypatch.setattr(launcher, "wait_until_ready", lambda process, port: events.append("ready"))
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: events.append("browser"))
    def wait(timeout=None):
        events.append("wait")
        child.code = 0
        return 0
    child.wait = wait
    assert launcher.main() == 0
    assert events == ["ready", "browser", "wait"]
    assert child.calls == []


def test_owned_child_timeout_is_reaped():
    child = Child()
    def wait(timeout=None):
        child.calls.append(("wait", timeout))
        if timeout is not None:
            raise subprocess.TimeoutExpired("owned-backend", timeout)
        return 0
    child.wait = wait
    launcher.stop_owned_backend(child)
    assert child.calls == ["terminate", ("wait", 5), "kill", ("wait", None)]


def test_batch_entry_uses_existing_project_python_and_preserves_exit_code():
    source = (Path(__file__).resolve().parents[2] / "Launch Aeris.cmd").read_text(encoding="utf-8")
    assert 'set "AERIS_PYTHON=%ROOT%\\venv\\Scripts\\python.exe"' in source
    assert '"%AERIS_PYTHON%" launcher.py' in source
    assert "python --version" not in source
    assert "exit /b %AERIS_EXIT_CODE%" in source


def test_no_console_desktop_startup(tmp_path):
    import sys
    import os
    script = """
import sys
import aeris_desktop as app
sys.stdout = sys.stderr = None
app.configure_desktop_output()
assert sys.stdout.isatty() is False
config=app.uvicorn.Config(app.desktop_app(56789),access_log=False)
print('server logging ready')
"""
    subprocess.run([sys.executable,"-c",script],cwd=Path(__file__).resolve().parents[1],
                   env={**os.environ,"LOCALAPPDATA":str(tmp_path)},check=True,timeout=30)
    assert "server logging ready" in (tmp_path/"Aeris"/"desktop.log").read_text()


def test_floating_frame_replaces_old_pose(tmp_path):
    import sys
    script = """
from PySide6.QtGui import QImage, QColor
from aeris_desktop import floating_image
frame = QImage(3,1,QImage.Format_RGBA8888)
frame.fill(QColor(0,255,0))
frame.setPixelColor(0,0,QColor(250,240,235))
frame.setPixelColor(1,0,QColor(36,93,88))
standing = floating_image(frame)
frame.setPixelColor(0,0,QColor(0,255,0))
frame.setPixelColor(2,0,QColor(100,227,100))
sitting = floating_image(frame)
assert standing.pixelColor(0,0).alpha()==255
assert sitting.pixelColor(0,0).alpha()==0
assert sitting.pixelColor(1,0)==QColor(36,93,88)
assert sitting.pixelColor(2,0).alpha()==128
"""
    subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                   check=True, timeout=30)
