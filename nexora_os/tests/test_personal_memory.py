from pathlib import Path
import sys
import pytest
from fastapi import HTTPException
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import personal_memory as memory, presence, live_skills
import aeris_devices


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "path", lambda: tmp_path/"memory.db")
    monkeypatch.setattr(memory, "embedding", lambda text:[.6,.8])
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(live_skills, "DB", tmp_path/"notes.db")
    monkeypatch.setattr(aeris_devices,"STORE",tmp_path/"browsers.bin")


def ask(text,remote=False,**kwargs):
    return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=text,**kwargs))


def test_saved_memory(monkeypatch):
    pytest.importorskip("win32crypt")
    assert "#1" in ask("Mira, remember that I prefer jasmine tea")["reply"]
    assert "Already" in ask("Remember I prefer jasmine tea")["reply"]
    assert "#2" in ask("Remember my favorite color is amber")["reply"]
    assert b"jasmine" not in memory.path().read_bytes()
    assert "amber" in ask("What is my favourite color?")["reply"]
    assert "jasmine" in ask("Search memories for tea")["reply"]
    assert ask("Show my memories")["silent"]
    monkeypatch.setattr(presence,"answer", lambda body: body.document)
    answer=ask("Using my preferences, suggest a hot drink")["reply"]
    assert "jasmine" in answer and "#1" in answer
    assert "Type" in ask("Forget memory #1",conversation_only=True)["reply"]
    assert "Forgot" in ask("Forget memory #1")["reply"]
    assert "jasmine" not in ask("Show my memories")["reply"]
    assert not live_skills.DB.exists()


def test_boundaries():
    for text in ["Remember that I like tea","Forget memory #1","show my memories","Using my preferences, choose a drink"]:
        with pytest.raises(HTTPException) as exc:
            ask(text,True)
        assert exc.value.status_code==403
    assert "without passwords" in ask("Remember my password is fake")["reply"]
    assert not memory.path().exists()
    with pytest.raises(ValueError):
        live_skills.plan("open paint then remember that I like tea")


def test_registration(monkeypatch):
    token=aeris_devices.register("Test device")
    assert aeris_devices.accepts(token)
    assert token.encode() not in aeris_devices.STORE.read_bytes()
    assert not aeris_devices.accepts("x"*43)
    aeris_devices.revoke(aeris_devices.fingerprint(token))
    assert not aeris_devices.accepts(token)
    assert not presence.needs_confirmation([presence.Step("media","volume down")],"a registered device")
    assert presence.needs_confirmation([presence.Step("media","volume down")],"a paired browser")
    assert presence.needs_confirmation([presence.Step("list notes")],"a registered device")


def test_view_commands_are_scoped_and_revocable():
    a, b = aeris_devices.register("phone"), aeris_devices.register("tablet")
    target = aeris_devices.fingerprint(b)[:16]
    command = {"target":target,"action":"mira"}
    assert aeris_devices.sync(a,command)[0]==403
    aeris_devices.sync(b,{"share":True})
    assert aeris_devices.sync(a,dict(command,action="run"))[0]==403
    assert aeris_devices.sync(a,command)[0]==200
    assert aeris_devices.sync(b,{"share":True})[1]["action"]=="mira"
    assert aeris_devices.sync(b,{"share":True})[1]["action"] is None
    assert aeris_devices.sync(a,command)[0]==200
    aeris_devices.revoke(aeris_devices.fingerprint(a))
    assert aeris_devices.sync(b,{"share":True})[1]["action"] is None
    assert aeris_devices.sync(a,command)[0]==401
