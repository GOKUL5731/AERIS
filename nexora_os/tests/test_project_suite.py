import json
from pathlib import Path

import pytest

from backend import live_projects, live_skills, live_workbench, presence
from backend.ide import project_suite as suite, editor_project
from backend.ide.python_sandbox import VerificationError


def stop():
    pass


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path/"shop"
    server = folder/"server"
    web = folder/"web"
    (server/"src").mkdir(parents=True)
    (server/"tests").mkdir()
    web.mkdir()
    (server/"pyproject.toml").write_text("[project]\nname='shop'\n")
    (server/"src/bill.py").write_text("def total(p, n):\n    return p * n\n")
    (server/"tests/test_bill.py").write_text("from bill import total\ndef test_total(): assert total(10,3)==30")
    (web/"package.json").write_text('{"scripts":{"test":"exit 1"}}')
    (web/"bill.ts").write_text("export function total(p:number,n:number):number {return p*n}")
    (web/"bill.test.ts").write_text(
        "import {total} from './bill';test('sale',()=>expect(total(10,3)).toBe(30));")
    return folder


def test_detect_and_run(shop,tmp_path):
    message,entry=suite.inspect_project(tmp_path,shop,stop)
    assert entry is None and "All 2 discovered tests passed" in message
    path=Path(message.splitlines()[-1])
    report=json.loads((path/"verification.json").read_text())
    assert set(report["packages"])=={"Python (server)","JS/TS (web)"}
    assert report["passed"] and not report["changed"]
    assert not (path/"source").exists()


def test_partial_failure_cannot_publish(shop,tmp_path):
    (shop/"server/src/bill.py").write_text("def total(p,n)\n    return p*n\n")
    (shop/"web/bill.test.ts").write_text("import 'missing-module';")
    before=suite.sources(shop,stop)
    with pytest.raises(VerificationError,match="No changes published"):
        suite.inspect_project(tmp_path,shop,stop,repair=True)
    out,=tmp_path.glob("project-review-*")
    raw=json.loads((out/"verification.json").read_text())
    assert not raw["passed"] and raw["changed"]==[]
    assert not (out/"source").exists() and not (out/"changes.diff").exists()
    assert raw["packages"]["Python (server)"]["changed"]==["src/bill.py"]
    assert suite.sources(shop,stop)==before


def test_conversation_combined_saved_copy(shop,tmp_path,monkeypatch):
    (shop/"server/src/bill.py").write_text("def total(p,n)\n    return p*n\n")
    before=suite.sources(shop,stop)
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"reviews")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"memory.sqlite")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:shop)
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    turn=presence.routes().routes[0].endpoint
    result=turn(presence.Conversation(text="Run my project and fix the errors."))
    assert "repaired copy" in result["spoken_summary"]
    out=Path(result["reply"].splitlines()[-1])
    report=json.loads((out/"verification.json").read_text())
    assert report["changed"]==["server/src/bill.py"]
    assert report["readback_tests"]["ran"]==2
    assert not (out/"source/web/package.json").exists()
    reopened, entry = suite.inspect_project(tmp_path,out/"source",stop)
    assert "All 2 discovered tests passed" in reopened and entry is None
    assert suite.sources(shop,stop)==before
    for key,data in before.items():
        if key not in report["changed"]:
            assert (out/"source"/key).read_bytes()==data


def test_generic_scope(monkeypatch, tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("picker not expected"))
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    for command in ("Debug this repository", "Test my project", "Run tests in my project",
                    "Run my project and fix the errors", "Fix my codebase"):
        steps=live_skills.plan(command)
        assert len(steps)==1 and steps[0].kind.startswith("auto_project_")
        assert "declined" in presence.perform(steps,"the local dashboard")
        with pytest.raises(presence.HTTPException) as exc:
            presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=command))
        assert exc.value.status_code==403
    assert editor_project.request("Open VS Code and fix my project")[1].kind=="auto_project_repair"


def test_absent_tests(shop,tmp_path):
    (shop/"web/bill.test.ts").unlink()
    (shop/"server/tests/test_bill.py").unlink()
    with pytest.raises(VerificationError,match="No supported test suites"):
        suite.inspect_project(tmp_path,shop,stop)


def test_inspection_reports_dependencies_without_scripts_or_urls(shop):
    (shop/"web/package.json").write_text(json.dumps({
        "dependencies":{"react":"^18","@org/cart":"file:./local"},
        "devDependencies":{"vitest":"latest"},
        "scripts":{"test":"never-execute-this"}}))
    (shop/"server/requirements.txt").write_text("fastapi>=1\nshop-lib @ https://hidden.example/sample\n")
    (shop/"server/pyproject.toml").write_text('[project]\ndependencies=["numpy>=2"]')
    report=live_workbench.source_report(shop,stop)
    for name in ("react","@org/cart","vitest","numpy","shop-lib","fastapi","Python (server) · 1 test file","JS/TS (web) · 1 test file"):
        assert name in report
    assert "never-execute" not in report and "hidden.example" not in report
    (shop/"web/package.json").write_text("{")
    assert "Could not inspect dependencies" in live_workbench.source_report(shop,stop)
