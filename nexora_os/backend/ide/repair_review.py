"""Local, explicitly approved batch changes from verified repair copies."""
import base64
from contextlib import closing
import ctypes
from datetime import datetime, timezone
import difflib
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from backend import live_skills, live_projects, project_memory as memory
from backend.personal_memory import seal, unseal
from .recent_project import selected, suite, py, VerificationError


def digest(data):
    return hashlib.sha256(data).hexdigest()


def plan(undo, stop):
    stop()
    folder, binding, _ = selected()
    current = suite.sources(folder, stop)
    with closing(sqlite3.connect(live_skills.DB)) as db:
        table = "repair_backup" if undo else "project_results"
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            raise VerificationError("No saved repair available for this project.")
        if undo:
            row = db.execute("SELECT data FROM repair_backup WHERE project=?", (str(folder),)).fetchone()
            backup = unseal(row[0]) if row else {}
            if backup.get("folder") != str(folder) or backup.get("identity") != binding["identity"]:
                raise VerificationError("No matching repair to undo.")
            changes = {}
            # Original single-file receipts held the fields directly in backup.
            for item in backup.get("files", [backup]):
                name = item["name"]
                before = base64.b64decode(item["before"], validate=True)
                if current.get(name) == before:
                    continue  # Already restored or never written during an interrupted apply.
                if name not in current or digest(current[name]) != item["after"]:
                    raise VerificationError("A repaired file changed or was removed. Later edits are preserved.")
                changes[name] = (current[name], before)
            if not changes:
                raise VerificationError("No remaining changes to undo.")
            return binding, changes, None
        row = db.execute("SELECT receipt FROM project_results WHERE checkpoint=?", (binding["id"],)).fetchone()
        receipt = unseal(row[0]) if row else {}
    if receipt.get("checkpoint") != binding["id"] or not receipt["repaired"]:
        raise VerificationError("Run a repair on this checkpoint first.")
    directory = live_projects.ROOT / receipt["folder"]
    if directory.parent != live_projects.ROOT:
        raise VerificationError("Invalid report location.")
    memory.identity(directory / "source")
    report = directory / "verification.json"
    if memory.reparse(report) or not report.is_file() or report.stat().st_size > 8000000:
        raise VerificationError("Invalid repair report.")
    raw = report.read_bytes()
    if digest(raw) != receipt["hash"]:
        raise VerificationError("The report changed. Run verification again.")
    data = json.loads(raw)
    copy = suite.sources(directory / "source", stop)
    if (py.hashes(current) != data["source_sha256"] or suite.package_roots(folder, stop) != receipt["packages"]
            or current.keys() != copy.keys() or py.hashes(copy) != data["output_sha256"]):
        raise VerificationError("The project or repair copy changed. Run verification again.")
    names = sorted(n for n in current if current[n] != copy[n])
    if not names or names != data["changed"]:
        raise VerificationError("The repair and report disagree. Run verification again.")
    if any(engine.test_files(names) for engine in suite.ENGINES.values()):
        raise VerificationError("Test changes must be reviewed separately.")
    expected = (data["output_sha256"], receipt, data["readback_tests"]["discovered"])
    return binding, {n: (current[n], copy[n]) for n in names}, expected


def preview_pages(folder, changes, undo):
    def lines(blob):
        return [json.dumps(line) + "\n" for line in blob.decode("utf8").splitlines(True)]

    pages = []
    for name, (before, after) in changes.items():
        diff = "".join(difflib.unified_diff(lines(before), lines(after), "Current",
                                             "Restored" if undo else "Repaired", n=2))
        page = f"{folder / name}\n{diff}"
        if len(page) > 1600 or page.count("\n") > 24 or any(len(line)>160 for line in diff.splitlines()):
            raise VerificationError("A file change is too large for the approval window. Inspect the saved files manually.")
        combined = pages[-1] + "\n" + page if pages else ""
        if combined and len(combined) <= 1600 and combined.count("\n") <= 24:
            pages[-1] = combined
        else:
            pages.append(page)
    return pages


def save_backup(binding, changes):
    files = [dict(name=name, before=base64.b64encode(before).decode(), after=digest(after))
             for name, (before, after) in changes.items()]
    backup = dict(folder=binding["folder"], identity=binding["identity"], files=files)
    with closing(sqlite3.connect(live_skills.DB)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS repair_backup(project TEXT PRIMARY KEY,data BLOB NOT NULL)")
        previous = db.execute("SELECT data FROM repair_backup WHERE project=?", (binding["folder"],)).fetchone()
        encoded = seal(backup)
        db.execute("INSERT OR REPLACE INTO repair_backup VALUES(?,?)", (binding["folder"], encoded))
    return previous, encoded


def revert_backup(binding, previous, encoded):
    with closing(sqlite3.connect(live_skills.DB)) as db, db:
        if previous:
            db.execute("UPDATE repair_backup SET data=? WHERE project=? AND data=?",
                       (previous[0], binding["folder"], encoded))
        else:
            db.execute("DELETE FROM repair_backup WHERE project=? AND data=?", (binding["folder"], encoded))


def replace_checked(binding, target, parent, before, after, stop, written):
    if memory.identity(target.parent) != parent:
        raise VerificationError("A project directory changed.")
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp") as staged:
        temp = Path(staged.name)
        try:
            staged.write(after)
            staged.flush()
            os.fsync(staged.fileno())
        except BaseException:
            staged.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        stop()
        if (selected()[1] != binding or memory.identity(target.parent) != parent
                or any(memory.reparse(p) or p.stat().st_nlink != 1 for p in (target,temp))
                or target.read_bytes() != before or temp.read_bytes() != after):
            raise VerificationError("File changed before replacement. Review again.")
        # Windows keeps the existing file's access controls.
        if not ctypes.windll.kernel32.ReplaceFileW(str(target), str(temp), None, 0, None, None):
            raise VerificationError("Windows could not replace the file. Check the project before retrying.")
        written.append(target)
    finally:
        if memory.identity(target.parent) == parent:
            temp.unlink(missing_ok=True)
    if target.read_bytes() != after:
        raise VerificationError("Replacement attempted but readback failed. Inspect the file.")


def verify_applied(binding, folder, files, expected, stop):
    hashes, receipt, discovered = expected
    units, missing = suite.layout(folder, files, stop)
    run = suite.verify_sources(files, units, missing, stop)
    if (not run["ran"] or not py.passed(run) or sorted(run["discovered"]) != sorted(discovered)
            or run["ran"] != receipt["tests"] or len(missing) != receipt["uncovered"]):
        raise VerificationError("The applied project did not pass the same test suite.")
    record = dict(receipt, applied=dict(time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                        tests=run["ran"], discovered=run["discovered"]))
    with closing(sqlite3.connect(live_skills.DB)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT receipt FROM project_results WHERE checkpoint=?", (binding["id"],)).fetchone()
        if (not row or unseal(row[0]) != receipt or selected()[1] != binding
                or py.hashes(suite.sources(folder, stop)) != hashes
                or suite.package_roots(folder, stop) != receipt["packages"]):
            raise VerificationError("The project or checkpoint changed during retesting.")
        db.execute("UPDATE project_results SET receipt=? WHERE checkpoint=?", (seal(record), binding["id"]))
        stop()
    return run["ran"], len(missing)


def execute(action, stop, approve):
    undo = action == "undo"
    binding, changes, expected = plan(undo, stop)
    folder = Path(binding["folder"])
    pages = preview_pages(folder, changes, undo)
    stop()
    if action == "review":
        return memory.RepairResult("Verified repair preview (escaped lines)\n" + "\n".join(pages),
                                   "Apply last repair")
    verb = "Undo" if undo else "Apply"
    note = "" if undo else (
        f"Replaces the previous undo point. Rerun {expected[1]['tests']} "
        f"{'test' if expected[1]['tests']==1 else 'tests'} in the local sandbox "
        "after writing. Roll back if verification fails.\n")
    for i, page in enumerate(pages, 1):
        stop()
        prompt = (f"{verb} this repair?\n{note}{len(changes)} file(s), page {i} of {len(pages)}. "
                  "All pages require approval before writing.\n" + page)
        if not approve(prompt):
            return "Cancelled. No project files changed."
    if plan(undo, stop) != (binding, changes, expected):
        raise VerificationError("The approved repair changed. Review again.")
    targets = {folder / n: (memory.identity((folder / n).parent), *pair)
               for n, pair in changes.items()}
    stop()
    if not undo:
        prior = save_backup(binding, changes)
    written = []
    retesting = False
    try:
        for target, (parent, before, after) in targets.items():
            stop()
            replace_checked(binding, target, parent, before, after, stop, written)
        final = suite.sources(folder, stop)
        if expected and (py.hashes(final), suite.package_roots(folder, stop)) != (expected[0], expected[1]["packages"]):
            raise VerificationError("Sources diverged from the tested copy.")
        if selected()[1] != binding or any(final.get(n) != after for n, (_, after) in changes.items()):
            raise VerificationError("Final project readback failed.")
        if expected:
            retesting = True
            count, uncovered = verify_applied(binding, folder, final, expected, stop)
    except Exception as error:
        # Roll back only our exact writes, even when the user stopped the batch.
        unresolved = []
        for target in reversed(written):
            parent, before, after = targets[target]
            try:
                replace_checked(binding, target, parent, after, before, lambda: None, [])
            except Exception:
                unresolved.append(str(target))
        if unresolved:
            raise VerificationError("Incomplete rollback. Inspect these files before continuing.\n" +
                                    "\n".join(unresolved)) from error
        if not undo:
            revert_backup(binding, *prior)
        if written and isinstance(error, (VerificationError, OSError)):
            reason = "Post-apply verification failed." if retesting else "Repair interrupted."
            raise VerificationError(reason + " Rolled back all completed writes.") from error
        raise
    names = ", ".join(changes)
    if undo:
        return memory.RepairResult("Restored and verified the original bytes of " + names, "")
    noun = "test" if count == 1 else "tests"
    summary = f"Applied and verified {names}. {count} {noun} passed on the updated project."
    if uncovered:
        summary += f" Packages without tests · {uncovered}."
    return memory.RepairResult(summary, "Undo last repair")
