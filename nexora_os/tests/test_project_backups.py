from pathlib import Path
import pytest
from fastapi import HTTPException
from backend import live_skills, live_workbench as work, live_projects, presence, project_backups as backups


@pytest.fixture
def project(tmp_path,monkeypatch):
    root=tmp_path/"demo"
    (root/"src").mkdir(parents=True)
    (root/"src"/"main.py").write_bytes(b"print(42)")
    (root/"requirements.txt").write_bytes(b"example")
    (root/"token.py").write_bytes(b"excluded")
    (root/".env").write_bytes(b"excluded")
    (root/"node_modules").mkdir()
    (root/"node_modules"/"ignore.js").write_bytes(b"excluded")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"data"/"aeris.db")
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"projects")
    monkeypatch.setattr(work,"picker",lambda mode:root)
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("unexpected model answer"))
    return root


def test_chat_roundtrip(project,monkeypatch):
    requests=[]
    monkeypatch.setattr(presence,"confirm",lambda *args:requests.append(args) or True)
    handler=presence.routes().routes[0].endpoint
    def turn(command):
        result=handler(presence.Conversation(text=command))
        assert result["verified"] and result["private"] and result["silent"],result
        return result["reply"]
    assert "Verified 2" in turn("Back up my important project files")
    (project/"src"/"main.py").write_bytes(b"changed")
    (project/"requirements.txt").unlink()
    assert "demo" in turn("List my project backups")
    assert "Verified 2" in turn("Verify my latest project backup")
    text=turn("Restore my project from the latest backup")
    restored=Path(text.splitlines()[1])
    assert restored.parent==live_projects.ROOT/"Recovered"
    assert (restored/"src"/"main.py").read_bytes()==b"print(42)"
    assert (restored/"requirements.txt").read_bytes()==b"example"
    assert len(list(restored.rglob("*")))==3
    assert (project/"src"/"main.py").read_bytes()==b"changed"
    assert not (project/"requirements.txt").exists()
    assert len(requests)==2
    assert str(restored) not in turn("Recover my last project backup")


def test_damaged_archive(project):
    work.backup(project,lambda:None)
    archive,=(live_projects.ROOT/"Backups").glob("*.zip")
    data=bytearray(archive.read_bytes())
    data[42]^=1
    archive.write_bytes(data)
    for action in ("backup_verify","backup_restore"):
        with pytest.raises(backups.BackupIssue,match="changed"):
            backups.recover(action,lambda:None)
    assert not (live_projects.ROOT/"Recovered").exists()


def test_cancel(project):
    work.backup(project,lambda:None)
    def stop():
        if list((live_projects.ROOT/"Recovered").rglob("*.py")):
            raise InterruptedError()
    with pytest.raises(InterruptedError):
        backups.recover("backup_restore",stop)
    assert not list((live_projects.ROOT/"Recovered").iterdir())


@pytest.mark.parametrize("text",["Verify my project backup","Restore my last project backup","List project backups"])
def test_local_only(project,text):
    with pytest.raises(HTTPException) as err:
        presence.routes(remote=True,registered=True).routes[0].endpoint(presence.Conversation(text=text))
    assert err.value.status_code==403

def test_older_recovery(project,monkeypatch):
    monkeypatch.setattr(presence,"confirm",lambda *args:True)
    handler=presence.routes().routes[0].endpoint
    def ask(text):
        return handler(presence.Conversation(text=text))
    assert ask("Back up my project")["verified"]
    first,=(live_projects.ROOT/"Backups").glob("*.zip")
    (project/"src"/"main.py").write_text("v2")
    assert ask("Back up my project")["verified"]
    second,=set((live_projects.ROOT/"Backups").glob("*.zip"))-{first}
    second.write_bytes(b"broken")
    assert not ask("Verify latest project backup")["verified"]
    assert ask("Verify "+first.name)["verified"]
    for text in ("Restore my previous project backup","Restore "+first.name):
        result=ask(text)
        assert result["verified"]
        assert (Path(result["reply"].splitlines()[1])/"src"/"main.py").read_bytes()==b"print(42)"
    assert (project/"src"/"main.py").read_text()=="v2"
    assert not ask("Restore source-000000000000.zip")["verified"]
