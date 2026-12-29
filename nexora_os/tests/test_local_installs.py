"""Installation boundaries and verification without writing to the Windows installation."""
from io import BytesIO
import json
from types import SimpleNamespace
import pytest

from backend import local_installs as installs, presence


@pytest.fixture
def turn(tmp_path, monkeypatch):
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(installs, "_status", "idle")
    monkeypatch.setattr(presence, "confirm", lambda *args: pytest.fail("unexpected approval"))
    monkeypatch.setattr(installs, "winget", lambda *args: pytest.fail("unexpected Windows call"))
    monkeypatch.setattr(installs, "inspect_model", lambda *args: pytest.fail("unexpected HTTP call"))
    monkeypatch.setattr(presence, "answer", lambda *args, **kw: pytest.fail("unexpected planner"))
    endpoint = presence.routes().routes[0].endpoint
    return lambda text: endpoint(presence.Conversation(text=text))["reply"]


@pytest.mark.parametrize("text", [
    "install vlc --override bad", "install app chrome & calc", "install https://example.org/file.exe",
    "pull https://huggingface.co.evil.example/a/b", "pull https://huggingface.co/a/b?token=private",
    "pull https://huggingface.co/a/b/resolve/main/file.gguf",
    "pull https://huggingface.co/a/..", "pull https://localhost/a/b",
])
def test_reject_arbitrary_arguments(turn, text):
    reply = turn(text)
    assert "private" not in reply and "Started" not in reply and not installs._busy.locked()


def test_remote_denied_before_io(turn, tmp_path):
    assert "Windows dashboard" in installs.handle("install Chrome", tmp_path, True, None, None)


def test_preview_and_decline(turn, monkeypatch):
    monkeypatch.setattr(installs, "inspect_model", lambda *args: 2200000000)
    url = "https://huggingface.co/author/my-model Q4_K_M"
    assert "2.20 GB" in turn(url)
    labels = []
    monkeypatch.setattr(presence, "confirm", lambda src, label: labels.append(label) or False)
    assert "declined" in turn("pull "+url)
    assert "2.20 GB" in labels[0] and "Q4_K_M" in labels[0]
    monkeypatch.setattr(installs, "inspect_model", lambda *args: 6200000000)
    assert "smaller" in turn("pull "+url) and len(labels) == 1


def test_approved_package_pinned_and_checked(turn, monkeypatch):
    calls = []
    def fake(*args):
        calls.append(args)
        if args[0] == "list":
            return SimpleNamespace(returncode=0, stdout="VLC    VideoLAN.VLC  3.2.0  winget\n")
        return SimpleNamespace(returncode=0, stdout="Found VLC [VideoLAN.VLC]\nVersion: 3.2.0\n")
    monkeypatch.setattr(installs, "winget", fake)
    monkeypatch.setattr(presence, "confirm", lambda src, label: "VideoLAN.VLC version 3.2.0" in label)
    assert "Started" in turn("Mira, install VLC")
    assert installs._busy.acquire(timeout=2)
    installs._busy.release()
    assert calls == [("show","VideoLAN.VLC"), ("install","VideoLAN.VLC","--version","3.2.0","--no-upgrade"),
                     ("list","VideoLAN.VLC")]
    assert "is installed" in turn("install status")


@pytest.mark.parametrize("failed", [True, False])
def test_switch_only_after_smoke_test(tmp_path, monkeypatch, failed):
    model = "hf.co/owner/example:Q4_K_M"
    initial = installs.active(tmp_path)
    responses = iter([{"status":"success"}, {"models":[dict(name=model, size=2100000000)]},
                      {"message":{"content":"" if failed else "A funny cat"}}])
    def call(request, timeout):
        assert getattr(request, "full_url", request).startswith("http://127.0.0.1:11434/api/")
        return BytesIO(json.dumps(next(responses)).encode())
    monkeypatch.setattr(installs.gpu_runtime, "local_opener", lambda: SimpleNamespace(open=call))
    if failed:
        with pytest.raises(ValueError):
            installs.pull(model, tmp_path, lambda:None)
        assert installs.active(tmp_path) == initial
    else:
        installs.pull(model, tmp_path, lambda:None)
        assert installs.active(tmp_path) == model
