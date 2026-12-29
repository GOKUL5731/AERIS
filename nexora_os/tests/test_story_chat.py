import json
from io import BytesIO
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from backend import presence, story_chat, recovery_help
from backend.model_budget import STORY_MODEL, story_only


@pytest.fixture
def turn(monkeypatch, tmp_path):
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(presence, "answer", lambda *a, **kw: pytest.fail("unexpected planner"))
    return presence.routes().routes[0].endpoint


def fake_server(monkeypatch, message, remote=False):
    calls = []
    def send(request, timeout):
        if isinstance(request, str):
            assert request == "http://127.0.0.1:11434/api/tags"
            model = dict(name=STORY_MODEL, size=2220000000, remote_host=remote)
            return BytesIO(json.dumps({"models": [model]}).encode())
        assert request.full_url == "http://127.0.0.1:11434/api/chat"
        calls.append(json.loads(request.data))
        return BytesIO(json.dumps(dict(message=message, done=True)).encode())
    monkeypatch.setattr(story_chat.gpu_runtime, "local_opener", lambda: SimpleNamespace(open=send))
    return calls


@pytest.mark.parametrize("request_text", ["Entertainment: a poem", "Mira, tell me a joke",
                                          "Roleplay as a wizard", "oru kadhai sollu"])
def test_only_current_prompt(turn, monkeypatch, request_text):
    calls = fake_server(monkeypatch, {"content":"Once upon a time."})
    result = turn(presence.Conversation(text=request_text, history=[dict(role="user", content="PRIVATE")]))
    assert result["reply"] == "Once upon a time."
    assert len(calls) == 1 and "tools" not in calls[0]
    assert len(calls[0]["messages"]) == 2 and "PRIVATE" not in str(calls)
    assert calls[0]["model"] == STORY_MODEL


@pytest.mark.parametrize("remote", [False, True])
def test_no_action_or_remote_fallback(turn, monkeypatch, remote):
    calls = fake_server(monkeypatch, {"content":"bad", "tool_calls":[{}]}, remote)
    with pytest.raises(HTTPException) as error:
        turn(presence.Conversation(text="Entertainment: open Notepad"))
    assert error.value.status_code == 503 and len(calls) == int(not remote)


def test_reserved_model_is_not_in_planner():
    assert story_only(STORY_MODEL.split("/")[-1].lower())
    models = [dict(name=n, size=1000000000) for n in (STORY_MODEL, "qwen3.5:4b")]
    opener = SimpleNamespace(open=lambda *a, **kw: BytesIO(json.dumps(dict(models=models)).encode()))
    for role in ("fast", "chat", "reasoning", "vision"):
        assert presence.local_models(opener, role) == models[1:]


def test_recovery_only_returns_official_help(turn):
    r = turn(presence.Conversation(text="I forgot my iPhone 11 passcode"))
    assert recovery_help.PREVIOUS in r["reply"] and recovery_help.IPHONE in r["reply"]
    assert recovery_help.ANDROID not in r["reply"]
    assert "erase" in r["spoken_summary"] and "verified" not in r
    assert recovery_help.respond("open phone link") is None
