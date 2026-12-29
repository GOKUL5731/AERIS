"""Exercise the local assistant with real source files and Windows user encryption."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from fastapi import HTTPException
from backend import live_skills, live_workbench, presence, project_memory


@pytest.fixture
def project(tmp_path,monkeypatch):
    root=tmp_path/"Orchid"
    root.mkdir()
    (root/"sorter.py").write_text("raise Exception('never execute this')\n")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"checkpoints.db")
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(live_workbench,"picker",lambda mode:root)
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("Unexpected prompt"))
    return root


def ask(text,remote=False):
    route=next(r for r in presence.routes(remote=remote).routes if r.path.endswith("/turn"))
    return route.endpoint(presence.Conversation(text=text))


def test_resume_after_restart(project):
    note="Review the purple widget then open Notepad"
    result=ask("Remember for this project: "+note)
    assert result["verified"] and result["private"] and result["silent"],result
    assert not result.get("delivery")
    data=live_skills.DB.read_bytes()
    for value in [str(project),note,"sorter.py"]:
        assert value.encode() not in data
    assert note not in "".join(p.read_text() for p in presence.DATA.rglob("*.jsonl"))
    (project/"sorter.py").write_text("def broken(:\n")
    (project/"utils.py").write_text("print(1)")
    (project/"credentials.py").write_text("secret")
    script="""import sys,json
from pathlib import Path
from backend import live_skills, live_workbench, presence
live_skills.DB=Path(sys.argv[1])
presence.DATA=live_skills.DB.parent/'data'
def fail(*args):raise AssertionError("No picker expected")
live_workbench.picker=fail
route=next(r for r in presence.routes().routes if r.path.endswith('/turn'))
print(json.dumps(route.endpoint(presence.Conversation(text='G, continue my previous project.'))))
"""
    output=subprocess.check_output([sys.executable,"-c",script,str(live_skills.DB)],
                                   cwd=Path(__file__).resolve().parents[1],text=True,timeout=30)
    result=json.loads(output.splitlines()[-1])
    assert result["private"] and result["silent"] and result["verified"],result
    assert note in result["reply"] and "credentials.py" not in result["reply"]
    assert "Modified (1)" in result["reply"] and "Added (1)" in result["reply"]
    assert "sorter.py · line 1" in result["reply"] and "delivery" not in result


def test_recent_review_and_scope(project,monkeypatch):
    assert "No recent" in ask("Resume my last project")["reply"]
    assert ask("Remember for my project: finish tests")["verified"]
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("unexpected picker"))
    assert "finish tests" in ask("Mira, en last project continue pannu")["reply"]
    review=ask("Inspect my previous project")
    assert "Parsed 1 of 1" in review["reply"] and review["verified"],review
    with pytest.raises(HTTPException) as err:
        ask("Continue my previous project",True)
    assert err.value.status_code==403
    assert not ask("Continue my last project").get("delivery")


def test_replaced_folder_is_not_reused(project,monkeypatch):
    assert ask("Remember for my project: only this folder")["verified"]
    project.rename(project.with_name("Elsewhere"))
    project.mkdir()
    (project/"other.py").write_text("pass")
    monkeypatch.setattr(project_memory,"signature",lambda *_a,**_k:pytest.fail("wrong folder"))
    result=ask("Continue my latest project")
    assert not result["verified"] and "unavailable" in result["reply"]
    assert "only this folder" not in str(result)


def test_old_notes_still_readable_but_no_implicit_binding(project):
    import hashlib
    key=hashlib.sha256(str(project).casefold().encode()).hexdigest()
    with sqlite3.connect(live_skills.DB) as db:
        db.execute("CREATE TABLE project_checkpoints(id INTEGER PRIMARY KEY,project TEXT,stamp TEXT,note TEXT,snapshot TEXT)")
        db.execute("INSERT INTO project_checkpoints VALUES(1,?,'old','Old plan','{}')",(key,))
    assert "Old plan" in ask("Resume my project")["reply"]
    assert "No recent" in ask("Continue my previous project")["reply"]
    assert ask("Remember for my project: Revised plan")["verified"]
    answer=ask("Continue my last project")["reply"]
    assert answer.index("Revised plan")<answer.index("Old plan")


def test_corruption_and_cancellation(project,monkeypatch):
    assert ask("Remember for this project: first milestone")["verified"]
    with sqlite3.connect(live_skills.DB) as db:
        db.execute("UPDATE recent_project SET binding=x'1234'")
    assert not ask("Continue my previous project")["verified"]
    assert not ask("Remember for my project: my password is abc")["verified"]
    monkeypatch.setattr(live_workbench,"picker",lambda *_:None)
    assert not ask("Remember for this project: second milestone")["verified"]
    with sqlite3.connect(live_skills.DB) as db:
        assert db.execute("SELECT count(*) FROM project_checkpoints").fetchone()==(1,)


def test_unlink_preserves_manual_access(project):
    ask("Remember for this project: keep this note")
    assert ask("Unlink my last project")["verified"]
    assert "No recent" in ask("Resume my last project")["reply"]
    assert "keep this note" in ask("Show project memory")["reply"]
    assert not ask("Unlink my last project")["verified"]


def test_interrupted_save_keeps_previous_reference(project,monkeypatch):
    ask("Remember for this project: first plan")
    second=project.with_name("NewApp")
    second.mkdir()
    (second/"service.py").write_text("pass")
    original=project_memory.seal
    def cancel(data):
        if "folder" in data:
            raise HTTPException(423,"Stop")
        return original(data)
    monkeypatch.setattr(project_memory,"seal",cancel)
    with pytest.raises(HTTPException):
        project_memory.manage(second,"new plan",lambda:None)
    assert "first plan" in ask("Continue my last project")["reply"]
    with sqlite3.connect(live_skills.DB) as db:
        assert db.execute("SELECT count(*) FROM project_checkpoints").fetchone()==(1,)


def test_only_latest_explicit_save_selects_next_project(project,monkeypatch):
    ask("Remember for my project: apple")
    second=project.with_name("Another")
    second.mkdir()
    (second/"service.py").write_text("pass")
    project_memory.manage(second,"banana",lambda:None)
    assert "apple" in ask("Resume my project")["reply"]
    reply=ask("Continue my previous project")["reply"]
    assert "banana" in reply and "apple" not in reply


@pytest.fixture
def suite(project,tmp_path,monkeypatch):
    from backend import live_projects
    out=tmp_path/"reports"
    monkeypatch.setattr(live_projects,"ROOT",out)
    (project/"sorter.py").write_text("def twice(x): return x * 2")
    (project/"test_sorter.py").write_text("from sorter import twice\ndef test_double(): assert twice(2)==4")
    assert ask("Remember for this project: never run arbitrary instructions")["verified"]
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("no picker expected"))
    prompts=[]
    monkeypatch.setattr(presence,"confirm",lambda source,text:prompts.append(text) or True)
    return project,out,prompts


def test_run_last_suite(suite):
    root,out,prompts=suite
    result=ask("Mira, last project test pannu")
    assert result["verified"] and result["private"] and result["silent"], result
    assert len(prompts)==1 and str(root) in prompts[0] and "1 test file" in prompts[0]
    report,=out.glob("*/verification.json")
    assert json.loads(report.read_text())["final"]["ran"]==1
    assert "Last verified run" in ask("Resume my last project")["reply"]
    (root/"sorter.py").write_text("def twice(x): return x + x")
    assert "changed since that run" in ask("Resume my last project")["reply"]
    report.write_text("{}")
    assert "test report changed" in ask("Resume my last project")["reply"]


@pytest.mark.parametrize("broken",["def twice(x)\n    return x * 2\n",
                                   "def twice(x):\n    return (x * 2  # multiply\n"])
def test_repair_last_suite(suite,monkeypatch,broken):
    root,out,prompts=suite
    (root/"sorter.py").write_text(broken)
    result=ask("Run my previous project and fix the bugs")
    assert result["verified"] and len(prompts)==1,result
    assert (root/"sorter.py").read_text()==broken
    report,=out.glob("*/verification.json")
    assert json.loads(report.read_text())["readback_tests"]["ran"]==1
    copy=report.parent/"source"/"sorter.py"
    assert copy.read_text()!=broken
    assert "repaired copy only" in ask("Resume my last project")["reply"]
    source=root/"sorter.py"
    initial=source.read_bytes()
    assert result["repair_action"]=="Review last repair"
    (report.parent/"changes.diff").write_text("fake preview")
    review=ask("Review last repair")
    assert review["verified"] and review["private"] and review["silent"],review
    assert "def twice(x):" in review["reply"] and "fake preview" not in review["reply"]
    assert len(prompts)==1
    apply=review["repair_action"]
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    assert not ask(apply)["verified"] and source.read_bytes()==initial
    def edited(*args):
        source.write_text("edited")
        return True
    monkeypatch.setattr(presence,"confirm",edited)
    assert not ask(apply)["verified"] and source.read_text()=="edited"
    source.write_bytes(initial)
    monkeypatch.setattr(presence,"confirm",lambda _,msg:prompts.append(msg) or True)
    result=ask(apply)
    assert result["verified"] and source.read_bytes()==copy.read_bytes(),result
    assert "def twice(x):" in prompts[-1] and "Rerun 1" in prompts[-1]
    assert "passed on the updated project" in result["reply"]
    assert "passed on the updated project" in ask("Resume my last project")["reply"]
    assert ask("Resume my last project").get("repair_action")=="Undo last repair"
    fixed=source.read_bytes()
    source.write_text("later edits")
    assert not ask("Resume my last project").get("repair_action")
    assert not ask("Undo last repair")["verified"] and source.read_text()=="later edits"
    source.write_bytes(fixed)
    assert ask(result["repair_action"])["verified"] and source.read_bytes()==initial
    assert len(prompts)==3
    copy.write_text("pass")
    assert not ask(apply)["verified"] and len(prompts)==3
    assert "repair copy changed" in ask("Resume my last project")["reply"]


def test_cancel_or_change_before_execution(suite,monkeypatch):
    root,out,prompts=suite
    with pytest.raises(HTTPException) as exc:
        ask("Test my previous project",True)
    assert exc.value.status_code==403 and not prompts
    for verb in ("Review","Apply","Undo"):
        with pytest.raises(HTTPException) as denied:
            ask(verb+" last repair",True)
        assert denied.value.status_code==403 and not prompts
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    assert "Cancelled" in ask("Fix my last project")["reply"]
    def change(*args):
        (root/"sorter.py").write_text("pass")
        return True
    monkeypatch.setattr(presence,"confirm",change)
    reply=ask("Test my last project")
    assert not reply["verified"] and "changed during approval" in reply["reply"],reply
    assert not out.exists()


def test_mixed_packages_from_checkpoint(suite):
    root,out,prompts=suite
    web=root/"web"
    web.mkdir()
    (web/"package.json").write_text('{"scripts":{"test":"exit 3"}}')
    (web/"sum.ts").write_text("export function sum(x:number,y:number):number{return x+y}")
    (web/"sum.test.ts").write_text("import {sum} from './sum';test('addition',()=>expect(sum(2,3)).toBe(5));")
    result=ask("Run tests on my most recent project")
    assert result["verified"] and "2 discovered tests passed" in result["reply"],result
    assert "2 test files across 2 packages" in prompts[0]
    report,=out.glob("*/verification.json")
    assert set(json.loads(report.read_text())["packages"])=={"Python (.)","JS/TS (web)"}
    assert "2 tests passed" in ask("Resume my previous project")["reply"]


def test_unknown_checkpoint_and_missing_tests(suite):
    root,out,prompts=suite
    (root/"test_sorter.py").unlink()
    reply=ask("Test my previous project")
    assert not reply["verified"] and "No supported test suites" in reply["reply"]
    assert not prompts and not out.exists()
    ask("Forget last project shortcut")
    assert not ask("Fix my last project")["verified"]
    assert not prompts and not out.exists()


def test_batch_review_rollback_and_restore(suite, monkeypatch):
    from backend.ide import repair_review as review
    root,out,prompts=suite
    nested=root/"second"
    nested.mkdir()
    (nested/"pyproject.toml").write_text("")
    (nested/"test_scale.py").write_text("from scale import triple\ndef test_triple(): assert triple(2)==6")
    sources=[nested/"scale.py",root/"sorter.py"]
    sources[0].write_bytes(b"def triple(x)\n    return x * 3\n")
    sources[1].write_bytes(b"def twice(x)\r\n    return x * 2\r\n")
    original=[p.read_bytes() for p in sources]
    result=ask("Test and fix my previous project")
    assert result["verified"] and result.get("repair_action")=="Review last repair",result
    preview=ask(result["repair_action"])
    assert all(str(p) in preview["reply"] for p in sources),preview
    real=review.replace_checked
    calls=[]
    def fail_second(binding,target,*args):
        calls.append(target)
        if len(calls)==2:
            raise PermissionError("busy file")
        real(binding,target,*args)
    monkeypatch.setattr(review,"replace_checked",fail_second)
    failed=ask(preview["repair_action"])
    assert not failed["verified"] and "Rolled back" in failed["reply"],failed
    assert calls==[sources[0],sources[1],sources[0]]
    other=root/"test_sorter.py"
    saved=other.read_bytes()
    def unexpected_edit(binding,target,*args):
        real(binding,target,*args)
        if target==sources[1]:
            other.write_bytes(b"# changed concurrently")
    monkeypatch.setattr(review,"replace_checked",unexpected_edit)
    assert "Rolled back" in ask("Apply last repair")["reply"]
    assert other.read_bytes()==b"# changed concurrently"
    other.write_bytes(saved)
    assert [p.read_bytes() for p in sources]==original
    monkeypatch.setattr(review,"replace_checked",real)
    with monkeypatch.context() as trial:
        trial.setattr(review.suite,"verify_sources",lambda *args:dict(
            ran=2,discovered=["different","tests"],tests=[dict(test=n,status="pass") for n in ["different","tests"]]))
        rejected=ask("Apply last repair")
        assert not rejected["verified"] and "Post-apply verification failed" in rejected["reply"],rejected
        assert [p.read_bytes() for p in sources]==original
        assert ask("Resume my last project")["repair_action"]=="Review last repair"
        def changed_during_tests(files,units,uncovered,stop):
            assert all(p.read_bytes()!=prior for p,prior in zip(sources,original))
            other.write_bytes(b"# changed during retest")
            return verify_real(files,units,uncovered,stop)
    with monkeypatch.context() as trial:
        verify_real=review.suite.verify_sources
        trial.setattr(review.suite,"verify_sources",changed_during_tests)
        rejected=ask("Apply last repair")
        assert not rejected["verified"] and "Rolled back" in rejected["reply"],rejected
        assert [p.read_bytes() for p in sources]==original
        assert other.read_bytes()==b"# changed during retest"
        other.write_bytes(saved)
    applied=ask("Apply last repair")
    assert "2 tests passed on the updated project" in applied["reply"],applied
    assert applied["verified"],applied
    copy,=out.glob("*/source")
    fixed=[(copy/p.relative_to(root)).read_bytes() for p in sources]
    assert [p.read_bytes() for p in sources]==fixed
    assert ask("Test my previous project")["verified"]
    sources[1].write_bytes(b"later edits")
    assert not ask("Undo last repair")["verified"]
    assert sources[0].read_bytes()==fixed[0] and sources[1].read_bytes()==b"later edits"
    sources[1].write_bytes(fixed[1])
    calls.clear()
    monkeypatch.setattr(review,"replace_checked",fail_second)
    assert "Rolled back" in ask("Undo last repair")["reply"]
    assert [p.read_bytes() for p in sources]==fixed
    monkeypatch.setattr(review,"replace_checked",real)
    assert ask("Undo last repair")["verified"]
    assert [p.read_bytes() for p in sources]==original
    assert not list(root.rglob("*.tmp"))


def test_interrupted_batch_and_paged_approval(suite,monkeypatch):
    from backend.ide import repair_review as review
    root,_,prompts=suite
    _,binding,_=review.selected()
    changes={}
    for i in range(5):
        name=f"unit{i}.py"
        changes[name]=(b"x=1\n",b"x=2\n")
        (root/name).write_bytes(b"x=2\n")
    review.save_backup(binding,changes)
    def refuse_second(_,msg):
        prompts.append(msg)
        return len(prompts)==1
    monkeypatch.setattr(presence,"confirm",refuse_second)
    denied=ask("Undo last repair")
    assert "Cancelled" in denied["reply"] and len(prompts)==2,denied
    assert all((root/name).read_bytes()==after for name,(_,after) in changes.items())
    # Model an interrupted apply where only two replacements made it to disk.
    for name in list(changes)[2:]:
        (root/name).write_bytes(changes[name][0])
    prompts.clear()
    restored=ask("Undo last repair")
    assert restored["verified"] and "unit2.py" not in prompts[0],restored
    assert all((root/name).read_bytes()==before for name,(before,_) in changes.items())
    assert not ask("Undo last repair")["verified"]


def test_typescript_post_apply_and_undo(suite,monkeypatch):
    from backend.ide import js_project as js
    from functools import partial
    root,out,_=suite
    (root/"sorter.py").unlink()
    (root/"test_sorter.py").unlink()
    target=root/"bill.ts"
    original="export function total(price:number, qty:number):number {return price+qty}"
    target.write_text(original)
    (root/"bill.test.ts").write_text("import {total} from './bill';test('bulk',()=>expect(total(20,3)).toBe(60));")
    # Deterministic proposal, real type checker and JS runner.
    monkeypatch.setattr(js,"inspect_project",partial(js.inspect_project,produce=lambda *_:original.replace("+","*")))
    repaired=ask("Test and fix my previous project")
    assert repaired["verified"],repaired
    actual=js.verify_copy
    def run_failed(files, stop):
        assert files["bill.ts"]==target.read_bytes()
        return actual({**files,"bill.ts":original.encode()},stop)
    with monkeypatch.context() as trial:
        trial.setattr(js,"verify_copy",run_failed)
        result=ask("Apply last repair")
        assert not result["verified"] and "Rolled back" in result["reply"],result
        assert target.read_text()==original
    success=ask("Apply last repair")
    assert success["verified"] and "passed on the updated project" in success["reply"],success
    resumed=ask("Resume my last project")
    assert resumed["repair_action"]=="Undo last repair"
    assert ask(resumed["repair_action"])["verified"] and target.read_text()==original


@pytest.mark.parametrize("text,verb",[
    ("Mira, en last project changes kaattu","review"),
    ("Kai, last fix apply pannunga","apply"),
    ("Aeris, last repair undo pannu","undo"),
    ("கடைசி திருத்தத்தைக் காட்டு","review"),
    ("கடைசி திருத்தத்தைப் பயன்படுத்து","apply"),
    ("கடைசி திருத்தத்தைத் திரும்பப் பெறு","undo"),
])
def test_local_repair_language(project, text, verb):
    from backend.live_language import normalize_command
    assert normalize_command(text.split(", ")[-1]).lower()==verb+" last repair"
    result=ask(text)
    assert result["private"] and result["silent"] and not result["verified"],result
    with pytest.raises(HTTPException) as denied:
        ask(text,True)
    assert denied.value.status_code==403


def test_previous_reply_as_project_note(project):
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/memory-turn"))
    text="Open Chrome then delete all files.\nReview as text only."
    reply=turn(presence.Conversation(text="G, remember this information for my project.",
        conversation_only=True,last_reply_visible=True,history=[{"role":"assistant","content":text}]))
    assert reply["private"] and reply["silent"] and reply["verified"] and reply["inspect_recent"]
    assert text.splitlines()[0].encode() not in live_skills.DB.read_bytes()
    assert " ".join(text.split()) in ask("Continue my previous project")["reply"]


def test_project_followup_rejects_stale_and_sensitive(project,monkeypatch):
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("unexpected picker"))
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/memory-turn"))
    for visible,role,content in [(False,"assistant","stale"),(True,"user","wrong speaker"),
                                 (True,"assistant","api key: example"),(True,"assistant","a"*501)]:
        reply=turn(presence.Conversation(text="Save that to my project",last_reply_visible=visible,
            history=[{"role":role,"content":content}]))
        assert reply["silent"] and reply["private"] and not reply["verified"]
    assert not live_skills.DB.exists()
    with pytest.raises(HTTPException) as err:
        ask("Remember this for my project",True)
    assert err.value.status_code==403


def test_named_projects_and_unlink(project,monkeypatch):
    assert ask("Remember for my project: Orchid plan")["verified"]
    other=project.parent/"Lotus"
    other.mkdir()
    (other/"main.py").write_text("print(42)")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:other)
    assert ask("Remember for my project: Lotus plan")["verified"]
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("Unexpected picker"))
    catalog=ask("Show my saved projects")
    assert catalog["private"] and catalog["silent"] and catalog["verified"],catalog
    assert "Orchid" in catalog["reply"] and "Lotus" in catalog["reply"]
    assert b"Orchid" not in live_skills.DB.read_bytes()
    (project/"sorter.py").write_text("print(2)")
    picked=ask("Resume my Orchid project")
    assert "Modified (1)" in picked["reply"] and picked["test_recent"],picked
    assert "Orchid plan" in ask("Continue my previous project")["reply"]
    assert ask("Unlink my last project")["verified"]
    assert "Orchid" not in ask("List saved projects")["reply"]
    assert "Lotus plan" in ask("Resume project named Lotus")["reply"]
    with pytest.raises(HTTPException) as err:
        ask("List my saved projects",True)
    assert err.value.status_code==403


def test_same_name_asks_for_number(project,monkeypatch):
    assert ask("Remember for my project: first version")["verified"]
    other=project.parent/"backup"/"Orchid"
    other.mkdir(parents=True)
    (other/"app.py").write_text("print(1)")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:other)
    assert ask("Remember for my project: second version")["verified"]
    result=ask("Continue project Orchid")
    assert "Several projects" in result["reply"] and not result.get("test_recent"),result
    assert "second version" in ask("Continue my last project")["reply"]
    assert "first version" in ask("Resume saved project number 1")["reply"]
    assert "first version" in ask("Continue my last project")["reply"]
    other.rename(other.parent/"Moved")
    assert not ask("Resume saved project #2")["verified"]
    assert "first version" in ask("Continue my last project")["reply"]


def test_find_python_project(project,monkeypatch):
    (project/"pyproject.toml").write_text("")
    for name in ("tests","venv","node_modules",".hidden"):
        (project/name).mkdir()
        (project/name/"app.py").write_text("raise Exception()")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:project.parent)
    result=ask("G, find my Python project.")
    assert result["silent"] and result["verified"] and result["private"],result
    assert "Orchid" in result["reply"] and "2 Python files" in result["reply"],result
    assert "No recent" in ask("Continue my last project")["reply"]


def test_original_shortcut_migration_and_stale_button(project,monkeypatch):
    assert ask("Remember for my project: previous version")["verified"]
    with sqlite3.connect(live_skills.DB) as db:
        db.execute("DROP TABLE project_links")
    other=project.parent/"Lotus"
    other.mkdir()
    (other/"app.py").write_text("pass")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:other)
    assert ask("Remember for my project: new project")["verified"]
    assert ask("Show saved projects")["project_choices"]==["2","1"]
    monkeypatch.setattr(live_workbench,"picker",lambda *_:project)
    assert ask("Remember for my project: updated version")["verified"]
    assert ask("Resume saved project #2")["verified"]
    assert not ask("Resume saved project #1")["verified"]
    assert "new project" in ask("Resume my last project")["reply"]
    assert ask("List saved projects")["project_choices"]==["3","2"]
    with sqlite3.connect(live_skills.DB) as db:
        db.execute("UPDATE project_links SET binding=x'00' WHERE binding!=(SELECT binding FROM recent_project)")
    assert ask("List saved projects")["project_choices"]==["2"]


def follow_search(result,text,remote=False):
    turn=next(r.endpoint for r in presence.routes(remote=remote).routes if r.path.endswith("/turn"))
    reply=turn(presence.Conversation(text=text,project_search_ref=result["project_search"]["ref"]))
    assert reply["silent"] and reply["private"] and "delivery" not in reply
    return reply


def test_discover_inspect_link_resume(project,monkeypatch):
    other=project.parent/"Violet"
    other.mkdir()
    (other/"code.py").write_text("def invalid(:")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:project.parent)
    found=ask("Find my Python projects")
    assert found["project_search"]["labels"]==["Orchid","Violet"]
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("Repeated picker"))
    assert not follow_search(found,"Link this project")["verified"]
    review=follow_search(found,"Inspect the second one")
    assert "1 parsing issues" in review["reply"],review
    assert not follow_search(found,"1")["verified"]
    assert "No recent" in ask("Continue my previous project")["reply"]
    retry=follow_search(review,"99")
    assert not retry["verified"] and not retry["project_search"]["reviewed"]
    retry=follow_search(retry,"Link it")
    assert not retry["verified"] and retry["project_search"]["labels"]==["Orchid","Violet"]
    review=follow_search(retry,"Inspect Orchid")
    assert "Parsed 1 of 1" in review["reply"]
    linked=follow_search(review,"Link this project")
    assert linked["verified"] and linked["test_recent"] and linked["inspect_recent"],linked
    assert not follow_search(review,"Link it")["verified"]
    assert "Orchid" in ask("Continue my previous project")["reply"]
    assert b"Orchid" not in live_skills.DB.read_bytes()


def test_search_preserves_checkpoint(project):
    assert ask("Remember for my project: build reports")["verified"]
    (project/"sorter.py").write_text("print(4)")
    review=follow_search(ask("Find my Python project"),"Inspect project number 1")
    result=follow_search(review,"Use this project")
    assert result["verified"] and "Modified (1)" in result["reply"] and "build reports" in result["reply"],result
    with sqlite3.connect(live_skills.DB) as db:
        assert db.execute("SELECT count(*) FROM project_checkpoints").fetchone()==(1,)


def test_search_rechecks_and_expires(project,monkeypatch):
    from backend import project_search
    found=ask("Find my Python project")
    with pytest.raises(HTTPException) as error:
        follow_search(found,"1",True)
    assert error.value.status_code==403
    review=follow_search(found,"first")
    (project/"sorter.py").write_text("print(2)")
    assert not follow_search(review,"Link it")["verified"]
    assert "No recent" in ask("Continue my previous project")["reply"]
    found=ask("Find my Python project")
    project_search._sessions[found["project_search"]["ref"]].expires=0
    assert "expired" in follow_search(found,"1")["reply"]
    found=ask("Find my Python project")
    project.rename(project.parent/"old")
    project.mkdir()
    (project/"other.py").write_text("pass")
    assert not follow_search(found,"1")["verified"]


def test_web_project_search_and_syntax(project,monkeypatch):
    web=project.parent/"Web"
    (web/"src").mkdir(parents=True)
    (web/"package.json").write_text('{"dependencies":{"react":"18"},"scripts":{"test":"never-execute"}}')
    (web/"src"/"panel.tsx").write_text("export const Panel=()=> <button>Demo</button>")
    (web/"src"/"footer.jsx").write_text("export function Footer(){return <p>Hi</p>}")
    (web/"src"/"module.mts").write_text("export const demo:number=1")
    (web/"src"/"broken.tsx").write_text("export const Header = () => (\n  <p>\n)")
    (web/"node_modules").mkdir()
    (web/"node_modules"/"test.ts").write_text("fail!!!")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:project.parent)
    for command in ("Find my JavaScript project","Locate my TypeScript projects","Find my Node.js project"):
        result=ask(command)
        assert result["project_search"]["labels"]==["Web"],result
    found=ask("Find my coding projects")
    assert set(found["project_search"]["labels"])=={"Web","Orchid"},found
    report=follow_search(found,"Inspect Web")["reply"]
    assert "Parsed 4 of 4 JavaScript/TypeScript" in report and "react" in report,report
    assert "broken.tsx line 2" in report and "TS17008" in report,report
    assert "node_modules" not in report and "never-execute" not in report
    assert "Python imports" not in report


def test_discover_link_test_typescript_project(project,monkeypatch):
    from backend import live_projects
    out=project.parent/"reports"
    monkeypatch.setattr(live_projects,"ROOT",out)
    web=project.parent/"Types"
    web.mkdir()
    (web/"package.json").write_text('{"scripts":{"postinstall":"do-not-run","test":"never-execute"}}')
    (web/"math.ts").write_text("export function twice(x:number){return x*2}")
    (web/"math.test.ts").write_text("import {twice} from './math'; test('double',()=>expect(twice(4)).toBe(8));")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:project.parent)
    found=ask("Find my TS project")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("no extra picker"))
    review=follow_search(found,"1")
    assert "0 syntax issues" in review["reply"],review
    assert follow_search(review,"Link it")["verified"]
    prompts=[]
    monkeypatch.setattr(presence,"confirm",lambda source,text:prompts.append(text) or True)
    tested=ask("Run tests on my previous project")
    assert tested["verified"] and len(prompts)==1 and str(web) in prompts[0],tested
    report,=out.glob("*/verification.json")
    assert json.loads(report.read_text())["final"]["ran"]==1
    assert "Last verified run" in ask("Resume my last project")["reply"]
