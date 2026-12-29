import json
from pathlib import Path
import pytest
from fastapi import HTTPException
from backend import live_projects,live_skills,presence
from backend.ide import python_project as projects, editor_project,console_program
from backend.ide.python_sandbox import RUNTIME,VerificationError

requires=pytest.mark.skipif(not (RUNTIME/"python.wasm").is_file(),reason="WASI unavailable")


@pytest.mark.parametrize("text",[
    "Open VS Code and create a Python program that converts Celsius to Fahrenheit.",
    "Write a Python script to count words in a sentence in Visual Studio Code",
    "Launch Antigravity then make a simple Python program for sorting integers",
])
def test_editor(text):
    step,=live_skills.plan(text)
    assert step.kind=="editor_project"
    assert editor_project.request(step.value)[1].kind=="python_program"


def test_limits():
    for text in ["Write a Python script to open files", "Make a Python program to launch Chrome",
                 "Build a Python program for a web server"]:
        assert not any(s.kind=="python_program" for s in live_skills.plan(text))
    text="Create a Python program to reverse a string"
    with pytest.raises(HTTPException) as exc:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=text))
    assert exc.value.status_code==403


@requires
def test_fractional_repair(tmp_path):
    responses=iter(["def solve(x):return int(x*9/5+32)", "def solve(x):return x*9/5+32"])
    def propose(task,system,key):
        assert key=="code"
        return next(responses)
    result,file=projects.build_artifact(tmp_path,"convert Celsius to Fahrenheit",lambda:None,propose,program=True)
    assert file.name=="main.py" and isinstance(result,console_program.VerifiedProgram)
    receipt=json.loads(file.with_name("verification.json").read_text())
    assert receipt["attempts"]==2 and receipt["tests"]=="reference"
    assert receipt["console_results"]==[32,212,-40,33.8,36.5,18.5]
    assert file.with_name("test_solution.py").is_file()


@requires
def test_isolated_cli_does_not_publish_failures(tmp_path,monkeypatch):
    monkeypatch.setattr(console_program,"isolated",lambda *a:{"results":[-1]})
    with pytest.raises(VerificationError,match="command-line program"):
        projects.build_artifact(tmp_path,"double | tests: [[2,4]]",lambda:None,
                                lambda *a:"def solve(value):return value*2",program=True)
    assert not list(tmp_path.iterdir())


@requires
def test_chat_proof_and_approval(tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"projects")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(presence,"confirm",lambda *a:False)
    turn=presence.routes().routes[0].endpoint
    command="Write a Python script to count words in a sentence"
    declined=turn(presence.Conversation(text=command))
    assert not declined["verified"] and not live_projects.ROOT.exists()
    monkeypatch.setattr(presence,"confirm",lambda *a:True)
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:json.dumps({"code":"def solve(v): return len(v.split())"}))
    response=turn(presence.Conversation(text=command))
    assert response["private"] and response["verified"]
    entry=Path(response["reply"].splitlines()[-1])
    assert entry.is_file() and entry.name=="main.py"
    receipt=json.loads(entry.with_name("verification.json").read_text())
    assert receipt["console_results"]==[2,0,3,1,0,3]
