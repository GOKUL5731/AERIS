from pathlib import Path

import pytest
from fastapi import HTTPException
from backend import live_skills,live_projects,live_workbench,presence,project_memory
from backend.ide import project_guide as guide


@pytest.fixture
def project(tmp_path,monkeypatch):
    root=tmp_path/"Mixed"
    root.mkdir()
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"guides")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"private.db")
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(live_workbench,"picker",lambda mode:root)
    for name,text in {
        "logic.py":"def price(): return 'hidden-value'\nraise SystemExit()",
        "cart.py":"import logic\nclass Cart:\n    def total(self): return logic.price()",
        "test_cart.py":"import cart",
        "tax.ts":"export const rate = 5",
        "view.ts":"import {rate} from './tax.js'",
        "view.test.ts":"import './view'",
        "package.json":'{"dependencies":{"example":"hidden-value"}}',
        "README.md":"original", ".env":"hidden-value"}.items():
        (root/name).write_text(text)
    project_memory.manage(root,"Start",lambda:None)
    return root


def ask(text,remote=False,**opts):
    route=next(r for r in presence.routes(remote=remote).routes if r.path.endswith("/turn"))
    return route.endpoint(presence.Conversation(text=text,**opts))


def test_mixed_guide(project):
    (project/"logic.py").write_text("def price(): return 42")
    result=ask("Kai, document my previous project.")
    assert result["verified"] and result["test_recent"] and result["private"],result
    assert "1 change since checkpoint" in result["reply"] and "test_cart.py" in result["reply"]
    path=next(live_projects.ROOT.glob("*.md"))
    text=path.read_text("utf8")
    for token in ["Cart.total L3","price L1","rate L1","example","test_cart.py","view.test.ts"]:
        assert token in text,text
    assert "hidden-value" not in text and ".env" not in text
    assert (project/"README.md").read_text()=="original"
    assert ask("Generate a README for my project")["verified"]
    assert len(list(live_projects.ROOT.glob("*.md")))==2


@pytest.mark.parametrize("name,direct,related",[("logic.py","cart.py","test_cart.py"),("tax.ts","view.ts","view.test.ts")])
def test_impact(project,name,direct,related):
    reply=ask(f"What depends on {name} in my previous project?")["reply"]
    assert "Direct imports by "+direct in reply and "Indirect users · "+related in reply,reply
    assert not live_projects.ROOT.exists()


def test_ambiguous_and_missing(project):
    (project/"other").mkdir()
    (project/"other/logic.py").write_text("pass")
    assert not ask("What depends on logic.py in my project?")["verified"]
    assert not ask("What depends on absent.py in my project?")["verified"]
    assert ask("Which files use other/logic.py in my project?")["verified"]


def test_impact_since_checkpoint(project):
    same=ask("What should I test?")
    assert same["private"] and "No tracked changes" in same["reply"]
    (project/"logic.py").unlink()
    (project/"tax.ts").write_text("export const rate = 9")
    (project/"unused.py").write_text("raise Exception('never run')")
    answer=ask("Which tests are affected since my last checkpoint?")
    assert answer["verified"] and answer["test_recent"] and answer["private"]
    text=answer["reply"]
    assert "test_cart.py L1 → cart.py L1 → logic.py (removed)" in text,text
    assert "view.test.ts L1 → view.ts L1 → tax.ts (modified)" in text
    assert "No static test link found · unused.py" in text
    assert "No tests or project code ran" in text
    assert not live_projects.ROOT.exists()


def test_impact_multiple_changes_and_cycles(project):
    (project/"logic.py").write_text("import cart")
    (project/"cart.py").write_text("import logic\n")
    (project/"test_cart.py").write_text("import cart\n")
    text=ask("What tests should I run for my previous project?")["reply"]
    assert "Related test files · 1" in text
    assert "test_cart.py (modified)" in text
    assert "test_cart.py L1 → cart.py L1 → logic.py (modified)" in text
    assert "test_cart.py L1 → cart.py (modified)" in text


def test_impact_restrictions(project):
    with pytest.raises(HTTPException) as exc:
        ask("Find affected tests",remote=True)
    assert exc.value.status_code==403
    assert not ask("Find affected tests",document="private content")["verified"]
    assert guide.parse("Find affected tests and delete them") is None


def test_partial_and_removed(project):
    (project/"logic.py").unlink()
    (project/"broken.py").write_text("def invalid(:")
    reply=ask("Document my previous project")["reply"]
    assert "broken.py" in reply and "test_cart.py" in reply,reply


def test_changed(project,monkeypatch):
    def change(*args,**kwargs):
        (project/"cart.py").write_text("pass")
    monkeypatch.setattr(guide.js_inspection,"syntax_report",change)
    assert not ask("Document my previous project")["verified"]
    assert not live_projects.ROOT.exists()


def test_scope(project,monkeypatch):
    with pytest.raises(HTTPException) as error:
        ask("Document my previous project",remote=True)
    assert error.value.status_code==403
    assert not ask("Document my previous project",document="attachment")["verified"]
    monkeypatch.setattr(live_workbench,"picker",lambda mode:None)
    assert not ask("Document my project")["verified"]
    assert not live_projects.ROOT.exists()


def test_cycle():
    assert guide.consumers({"a":{"b"},"b":{"a","c"}},{"a"})=={"b","c"}


def test_architecture_report(project):
    (project/"logic.py").write_text("import cart")
    (project/"run.py").write_text("import cart")
    (project/"other.py").write_text("import cart")
    result=ask("Could you explain the architecture of my previous project?")
    assert result["verified"] and result["private"]
    text=result["reply"]
    assert "Circular import groups · 1" in text and "cart.py → logic.py → cart.py" in text
    assert "cart.py (3 importers outside tests)" in text
    assert "test_cart.py" not in text
    assert not live_projects.ROOT.exists()
    assert ask("Document my project")["verified"]
    file,=live_projects.ROOT.glob("*.md")
    assert "## Architecture" in file.read_text(encoding="utf8")
    assert "cart.py → logic.py → cart.py" in file.read_text(encoding="utf8")


@pytest.mark.parametrize("question,path",[
    ("How does test_cart.py depend on logic.py in my last project?", "test_cart.py → cart.py → logic.py"),
    ("Trace imports from view.test.ts to tax.ts in my project", "view.test.ts → view.ts → tax.ts"),
    ("How does tax.ts import view.ts in my project?","no resolved import path")])
def test_trace(project,question,path):
    result=ask(question)
    assert result["verified"] and path in result["reply"],result
    assert "hidden-value" not in result["reply"] and not live_projects.ROOT.exists()


def test_stale_and_ambiguous(project):
    (project/"other").mkdir()
    (project/"other/logic.py").write_text("pass")
    assert not ask("How does cart.py depend on logic.py in my project?")["verified"]
    (project/"logic.py").unlink()
    result=ask("Trace imports from cart.py to logic.py in my last project")
    assert result["verified"] and "no resolved import path" in result["reply"]
    (project/"other/logic.py").write_text("broken(")
    result=ask("Find circular imports in my project")
    assert result["verified"] and "other/logic.py" in result["reply"] and "groups · 0" in result["reply"]


def test_architecture_deep():
    from backend.ide.project_architecture import overview,shortest
    graph={str(i):{str((i+1)%2500)} for i in range(2500)}
    assert "2500 files" in overview(graph,set(),lambda:None)
    assert len(shortest(graph,"0","2499",lambda:None))==2500
    def halt():
        raise InterruptedError()
    with pytest.raises(InterruptedError):
        overview(graph,set(),halt)


def test_manager_template(tmp_path):
    import asyncio,json,subprocess
    from backend.ide.project_manager import ProjectManager
    from backend.core.event_bus import EventBus
    manager=ProjectManager(tmp_path,EventBus())
    for name in ("../outside","C:/outside","..",".ide"):
        assert not asyncio.run(manager.create_project(name,"node"))["ok"]
    root=tmp_path/"sample"
    assert asyncio.run(manager.create_project("sample","node"))["ok"]
    assert json.loads((root/"package.json").read_text())["scripts"]["test"]=="node --test"
    run=subprocess.run(["node","index.js"],cwd=root,timeout=10,capture_output=True,check=True)
    assert b"Hello, World!" in run.stdout
    assert not asyncio.run(manager.create_project("sample","node"))["ok"]
    assert not asyncio.run(manager.delete_project("sample"))["ok"]
    assert (root/"package.json").exists()


def test_bundled_runtime(project):
    runtime=project/"runtime/lib/python3.15"
    runtime.mkdir(parents=True)
    for name in ("os.py","site.py"):
        (runtime/name).write_text("invalid(")
    report=ask("How is my project structured?")
    assert report["verified"] and "Architecture excludes 2 files" in report["reply"]
    assert "Syntax errors" not in report["reply"]
    assert "6 modules" in report["reply"]


def test_profile_exclusion(project):
    browser=project/"cache"
    folder=browser/"Default"/"Extensions"
    folder.mkdir(parents=True)
    (browser/"Local State").write_text("{}")
    (folder/"background.js").write_text("not project code")
    assert all(browser not in path.parents for path in live_workbench.project_files(project,lambda:None))
    assert "background.js" not in ask("Show my project architecture")["reply"]


def test_nested_import_cycle_classification(project):
    (project/"logic.py").write_text("def run():\n    import cart\n")
    result=ask("Find circular imports in my project")
    assert "Groups with module-level cycles · 0" in result["reply"]
    assert "logic.py L2 (function)" in result["reply"]
    (project/"logic.py").write_text("def run():\n    import cart\nimport engine\n")
    (project/"engine.py").write_text("import logic\n")
    result=ask("Find circular imports in my project")
    assert "Groups with module-level cycles · 1" in result["reply"]
    assert "Check initialization order · engine.py → logic.py → engine.py" in result["reply"]
    assert "logic.py L3 (module)" in result["reply"]


@pytest.mark.parametrize("source,scope,line",[
    ("from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import logic","type guard",3),
    ("try:\n    import logic\nexcept ImportError:\n    pass","conditional",2),
    ("async def load():\n    import logic\nimport logic","module",3),
    ("class Loader:\n    import logic","module",2),
    ("class Loader:\n    def load(self):\n        import logic","function",3)])
def test_python_sites(project,source,scope,line):
    (project/"cart.py").write_text(source)
    result=ask("How does cart.py depend on logic.py in my project?")
    assert f"cart.py L{line} ({scope})" in result["reply"]


@pytest.mark.parametrize("source,scope",[
    ("import type {Rate} from './tax'","type guard"),
    ("async function load(){return import('./tax')}","dynamic"),
    ("function load(){return require('./tax')}","function"),
    ("if (enabled) require('./tax')","conditional"),
    ("export {rate} from './tax'","module")])
def test_script_sites(project,source,scope):
    (project/"view.ts").write_text(source)
    result=ask("Trace imports from view.ts to tax.ts in my project")
    assert f"view.ts L1 ({scope})" in result["reply"],result


def test_scan_limits_are_not_syntax_errors(project):
    (project/"large.ts").write_text(" "*512001)
    (project/"large.py").write_text(" "*512001)
    (project/"bad.ts").write_text("export const broken = ;")
    (project/"bad.py").write_text("invalid(")
    (project/"binary.js").write_bytes(bytes([255,255,255]))
    reply=ask("Show me my project architecture")["reply"]
    assert "file over 500 KiB (2)" in reply
    assert "unreadable or not UTF-8 (1)" in reply
    assert "syntax error (2)" in reply and "Syntax errors · bad.py, bad.ts" in reply
    assert ask("Document my project")["verified"]
    path,=live_projects.ROOT.glob("*.md")
    report=path.read_text("utf8")
    assert "`large.ts` — file over 500 KiB" in report
    assert "`bad.ts` — syntax error" in report
