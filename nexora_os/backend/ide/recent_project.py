"""Test a selected checkpoint's current sources without running code from its directory."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from backend import live_skills, live_projects, project_memory as memory
from backend.personal_memory import seal, unseal
from . import project_suite as suite, project_tests as py
from .python_sandbox import VerificationError


class TestFailure(str):
    """The test engine attempted a run and the owner may request a repair copy."""


def selected():
    if not live_skills.DB.exists():
        raise VerificationError("Save a project checkpoint before running tests.")
    with closing(sqlite3.connect(live_skills.DB.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recent_project'").fetchone():
            raise VerificationError("No recent project is linked. Save a project checkpoint first.")
        row=db.execute("SELECT binding FROM recent_project WHERE slot=1").fetchone()
        if not row:
            raise VerificationError("No recent project is linked. Save a project checkpoint first.")
        binding=unseal(row[0])
        folder=Path(binding["folder"])
        if memory.identity(folder)!=binding["identity"]:
            raise VerificationError("The project folder was replaced. Save a new checkpoint first.")
        key=hashlib.sha256(str(folder).casefold().encode()).hexdigest()
        record=db.execute("SELECT id,stamp,note,snapshot FROM project_checkpoints WHERE project=? ORDER BY id DESC LIMIT 1",(key,)).fetchone()
        if not record or record[0]!=binding["id"] or not isinstance(record[2],bytes):
            raise VerificationError("The project checkpoint changed. Save a new checkpoint first.")
        _,baseline=memory.read_checkpoint(record,key)
    return folder,binding,baseline


def run(repair,stop,approve):
    stop()
    folder,binding,baseline=selected()
    root=live_projects.ROOT
    if root.resolve().is_relative_to(folder.resolve()):
        raise VerificationError("Choose an individual project outside the report destination.")
    files=suite.sources(folder,stop)
    digests=py.hashes(files)
    markers=suite.package_roots(folder,stop)
    units,missing=suite.layout(folder,files,stop)
    tests=sum(len(suite.ENGINES[engine].test_files(paths)) for engine,paths in units.values())
    changes=sum(digests.get(p)!=baseline.get(p) for p in set(digests)|{
        p for p in baseline if p.endswith((".py",*suite.js.SUFFIXES))})
    operation="Test and attempt repairs in a separate copy" if repair else "Run tests"
    prompt=(f"{operation} for the last project?\n{folder}\n"
            f"{len(files)} source files, {changes} changed since the checkpoint.\n"
            f"{tests} test {'file' if tests==1 else 'files'} across {len(units)} {'package' if len(units)==1 else 'packages'}. "
            f"{len(missing)} packages without tests.\n"
            "Run copied sources in the local Python or JS/TS test environment. "
            "Save the report under Aeris Projects. Originals stay unchanged.")
    if repair:
        prompt+=" Local AI may read relevant code and failures."
    stop()
    if not approve(prompt):
        return "Cancelled. No project code ran."

    def unchanged():
        stop()
        return (selected()[1]==binding and suite.sources(folder,stop)==files
                and suite.package_roots(folder,stop)==markers)

    if not unchanged():
        raise VerificationError("The project changed during approval. No tests ran. Review it again.")
    root.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="aeris-checkpoint-") as tmp:
        source=Path(tmp)/"input"
        py.write_tree(source,files)
        (source/suite.INDEX).write_text(json.dumps(markers),encoding="utf8")
        if suite.sources(source,stop)!=files or suite.layout(source,files,stop)!=(units,missing):
            raise VerificationError("The staged packages did not match the approved sources.")
        stop()
        try:
            reply,entry=suite.inspect_project(root,source,stop,repair=repair)
        except VerificationError as exc:
            if not repair and (isinstance(exc,py.ImportSyntaxError) or str(exc).startswith("Tests did not all pass.")):
                return TestFailure(str(exc))
            raise
    report_dir=Path(reply.splitlines()[-1])
    report_path=report_dir/"verification.json"
    if report_dir.resolve().parent!=root.resolve() or memory.reparse(report_dir) or memory.reparse(report_path):
        raise VerificationError("Could not verify the saved test report.")
    raw=report_path.read_bytes()
    report=json.loads(raw)
    if (not report["passed"] or not report["final"]["ran"] or not py.passed(report["final"])
            or report["source_sha256"]!=digests or bool(entry)!=bool(report["changed"])):
        raise VerificationError("The test report did not verify the approved project.")
    if entry and (not py.passed(report["readback_tests"]) or
                  py.hashes(suite.sources(report_dir/"source",stop))!=report["output_sha256"]):
        raise VerificationError("Could not verify the saved repair copy.")
    if not unchanged():
        raise VerificationError("The project changed during testing. The report covers only the earlier snapshot.\n"+str(report_dir))
    receipt=dict(checkpoint=binding["id"],hash=hashlib.sha256(raw).hexdigest(),
                 folder=report_dir.name,time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 tests=report["final"]["ran"],repaired=bool(entry),uncovered=len(missing),
                 packages=markers)
    with closing(sqlite3.connect(live_skills.DB)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS project_results(checkpoint INTEGER PRIMARY KEY, receipt BLOB NOT NULL)")
        db.execute("INSERT OR REPLACE INTO project_results VALUES(?,?)",(binding["id"],seal(receipt)))
        stop()
    if entry:
        return memory.RepairResult(reply,"Review last repair")
    return memory.ProjectResult(reply)


def last_result(db,checkpoint,current,folder,stop):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_results'").fetchone():
        return ""
    row=db.execute("SELECT receipt FROM project_results WHERE checkpoint=?",(checkpoint,)).fetchone()
    if not row:
        return ""
    receipt=unseal(row[0])
    base=live_projects.ROOT
    directory=base/receipt["folder"]
    report_path=directory/"verification.json"
    if (receipt["checkpoint"]!=checkpoint or directory.parent!=base or not report_path.is_file()
            or memory.reparse(directory) or memory.reparse(report_path)):
        return "The previous test report is unavailable."
    raw=report_path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=receipt["hash"]:
        return "The previous test report changed. Run tests again."
    data=json.loads(raw)
    active={k:v for k,v in current.items() if k.endswith((".py",*suite.js.SUFFIXES))}
    status=f"Last verified run · {receipt['time']} · {receipt['tests']} tests passed"
    if receipt["repaired"]:
        applied = receipt.get("applied")
        if applied and active == data["output_sha256"] and suite.package_roots(folder, stop) == receipt["packages"]:
            noun = "test" if applied["tests"] == 1 else "tests"
            status = f"Last verified run · {applied['time']} · {applied['tests']} {noun} passed on the updated project."
            if receipt["uncovered"]:
                status += f" Packages without tests · {receipt['uncovered']}."
            row = db.execute("SELECT data FROM repair_backup WHERE project=?", (str(folder),)).fetchone()
            if row:
                backup = unseal(row[0])
                targets = {file["name"]:file["after"] for file in backup.get("files", [])}
                if (backup.get("identity") == memory.identity(folder) and backup.get("folder")==str(folder)
                        and sorted(targets)==data["changed"] and all(active.get(p)==v for p,v in targets.items())):
                    return memory.RepairResult(status+"\n"+str(directory),"Undo last repair")
            return status+"\n"+str(directory)
        if applied:
            status+=" on the repair copy. The current project differs from the applied version."
        else:
            status+=" on the repaired copy only. Originals were unchanged."
        copy=directory/"source"
        if not copy.is_dir() or memory.reparse(copy) or py.hashes(suite.sources(copy,stop))!=data["output_sha256"]:
            return "The saved repair copy changed or is missing. Run verification again."
    unchanged = active==data["source_sha256"] and suite.package_roots(folder,stop)==receipt["packages"]
    if not unchanged:
        status+=" The project has changed since that run."
    if receipt["uncovered"]:
        status+=f" Packages without tests · {receipt['uncovered']}."
    if unchanged and receipt["repaired"]:
        return memory.RepairResult(status+"\n"+str(directory),"Review last repair")
    return status+"\n"+str(directory)
