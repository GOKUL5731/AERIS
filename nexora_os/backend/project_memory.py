"""Local project checkpoints. Explicit saves and named resumes update the last-project pointer."""
import ast
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import os
import re

from backend import live_skills
from backend.live_workbench import project_files, reparse
from backend.personal_memory import seal, unseal, SECRET


class ProjectResult(str):
    """Only actual saves and completed comparisons return this type."""


class ProjectChoices(ProjectResult):
    def __new__(cls, message, choices):
        result = super().__new__(cls, message)
        result.choices = choices
        return result


class RepairResult(ProjectResult):
    def __new__(cls, message, followup):
        result = super().__new__(cls, message)
        result.followup = followup
        return result


def identity(root):
    if (not root.is_absolute() or root.drive.startswith("\\\\") or root == Path.home()
            or root == Path(root.anchor) or any(reparse(p) for p in (*reversed(root.parents),root))
            or not root.is_dir()):
        raise ValueError("Choose a local project folder without redirects.")
    stat = root.stat()
    if not stat.st_ino:
        raise ValueError("Folder identity unavailable.")
    return [stat.st_dev, stat.st_ino, getattr(stat,"st_birthtime_ns", None)]


def signature(root, stop, *, compare=None, issues=None):
    result = {}
    for path in project_files(root, stop):
        stop()
        if reparse(path) or not path.resolve(strict=True).is_relative_to(root):
            raise ValueError("A source path changed.")
        before = path.stat()
        with path.open("rb") as stream:
            data = stream.read(5 * 1024**2 + 1)
        after = path.stat()
        if (before.st_ino != after.st_ino or before.st_mtime_ns != after.st_mtime_ns
                or len(data) != after.st_size or len(data) > 5 * 1024**2):
            raise ValueError("A source changed during inspection.")
        name = path.relative_to(root).as_posix()
        result[name] = hashlib.sha256(data).hexdigest()
        if (compare is not None and result[name] != compare.get(name)
                and path.suffix.lower()==".py" and len(data)<=512000 and issues is not None):
            try:
                ast.parse(data)
            except (SyntaxError, ValueError, RecursionError) as exc:
                issues.append(f"{name} · line {getattr(exc,'lineno',None) or '?'}")
    return result


def read_checkpoint(row,key):
    seq, stamp, note, hashes = row
    if isinstance(note, str):  # Existing notebooks predate protected entries.
        return note, json.loads(hashes)
    entry = unseal(note)
    if entry["project"] != key or entry["stamp"] != stamp or entry["id"] != seq:
        raise ValueError("Checkpoint identity mismatch.")
    return entry["note"], entry["snapshot"]


def project_key(root):
    return hashlib.sha256(str(root).casefold().encode()).hexdigest()


def catalog(db):
    db.execute("CREATE TABLE IF NOT EXISTS project_links(project TEXT PRIMARY KEY, binding BLOB NOT NULL)")
    # Preserve the one shortcut saved by earlier versions before switching projects.
    row = db.execute("SELECT binding FROM recent_project WHERE slot=1").fetchone()
    if row:
        import pywintypes
        try:
            old = unseal(row[0])
            key = project_key(Path(old["folder"]))
        except (ValueError, TypeError, KeyError, pywintypes.error):
            return
        db.execute("INSERT OR IGNORE INTO project_links VALUES(?,?)", (key,row[0]))


def select_link(db, query, stop):
    import pywintypes
    matches = []
    skipped = 0
    for key, blob, seq, stamp in db.execute("""
        SELECT l.project,l.binding,c.id,c.stamp FROM project_links l JOIN project_checkpoints c
        ON c.id=(SELECT max(id) FROM project_checkpoints WHERE project=l.project)
        ORDER BY c.id DESC"""):
        stop()
        try:
            binding = unseal(blob)
            folder = Path(binding["folder"])
            if (project_key(folder)!=key or binding["id"]!=seq or
                    not folder.is_absolute() or not folder.name.isprintable()):
                raise ValueError
            if query and query not in (folder.name.casefold(), "#"+str(seq)):
                continue
            if identity(folder)!=binding["identity"]:
                raise ValueError
            matches.append((binding, f"#{seq}  {folder.parent.name}/{folder.name}  ({stamp[:10]})"))
        except (ValueError, TypeError, KeyError, OSError, pywintypes.error):
            skipped += 1
    if not matches:
        return "No matching saved project is available. Choose its folder with Resume my project or save a new project note."
    if query and len(matches)==1:
        return matches[0][0]
    lines = ["Several projects share that name." if query else "Saved projects"]
    lines.extend(label for _,label in matches[:30])
    if len(matches)>30:
        lines.append(f"Showing the latest 30 of {len(matches)}. You can also resume a project by name.")
    if skipped:
        lines.append(f"Unavailable shortcuts skipped: {skipped}")
    lines.append(f"Choose a project or say Resume saved project number {matches[0][0]['id']}.")
    return ProjectChoices("\n".join(lines), [str(binding["id"]) for binding,_ in matches[:30]])


LANGUAGES = {
    "discover": ("Python", (".py",)),
    "discover_js": ("JavaScript", (".js",".mjs",".cjs",".jsx")),
    "discover_ts": ("TypeScript", (".ts",".tsx",".mts",".cts")),
}


def discover_projects(root, stop, kind):
    """Search names and markers only. Do not read or run the candidate sources."""
    from backend.live_workbench import IGNORE
    before = identity(root)
    profiles = list(LANGUAGES.values()) if kind=="discover_all" else [LANGUAGES[kind]]
    language = "coding" if kind=="discover_all" else profiles[0][0]
    suffixes = tuple(ext for _,extensions in profiles for ext in extensions)
    markers = set()
    if ".py" in suffixes:
        markers.update({"setup.py","setup.cfg","pyproject.toml","requirements.txt","pipfile","poetry.lock"})
    if ".js" in suffixes or ".ts" in suffixes:
        markers.update({"package.json","tsconfig.json","jsconfig.json"})
    projects = {}
    walked = skipped = 0
    def skip(_):
        nonlocal skipped
        skipped += 1
    for folder, dirs, names in os.walk(root, onerror=skip):
        stop()
        base = Path(folder)
        walked += 1 + len(names) + len(dirs)
        if walked>40000:
            return f"That search is too large. Choose a smaller folder with Find my {language} projects."
        if reparse(base) or not base.resolve(strict=True).is_relative_to(root):
            raise ValueError
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in IGNORE
                         and not reparse(base/d))
        if any(name.lower()=="pyvenv.cfg" for name in names):
            dirs.clear()
            continue
        files = {n.lower() for n in names if not n.startswith(".") and
                 (n.lower().endswith(suffixes) or n.lower() in markers)
                 and not re.search(r"(secret|credential|password|private.?key|token)",n,re.I)
                 and not reparse(base/n) and (base/n).is_file()}
        counts = {lang:sum(n.endswith(exts) for n in files) for lang,exts in profiles}
        count = sum(counts.values())
        marker = sorted(files & markers)
        if marker or count:
            parent = next((p for p in base.parents if p in projects),None)
            target = base if marker or parent is None else parent
            stats = projects.setdefault(target,[0,marker,{}])
            stats[0] += count
            for lang,amount in counts.items():
                if amount:
                    stats[2][lang] = stats[2].get(lang,0)+amount
    if identity(root)!=before:
        raise ValueError
    found = [(p,n,m,counts) for p,(n,m,counts) in projects.items() if n]
    found.sort(key=lambda item:(not item[2],-item[1],str(item[0]).casefold()))
    lines=[f"Found {len(found)} possible {language} project folders under {root}."]
    candidates = []
    for path,n,m,counts in found[:20]:
        label = path.relative_to(root) if path!=root else root.name
        candidates.append((path,identity(path),str(label)))
        info = [f"{amount} {lang} file"+("s" if amount!=1 else "") for lang,amount in counts.items()]
        lines.append(f"{len(candidates)}. {label}  ("+", ".join(info+m[:1])+")")
    if len(found)>20:
        lines.append("Showing the first 20. Pick a smaller folder to narrow the search.")
    if skipped:
        lines.append(f"Skipped {skipped} inaccessible folders.")
    if found:
        from backend.project_search import SearchResults
        lines.append("Choose a project to inspect, or say Inspect project number 1.")
        return SearchResults("\n".join(lines), candidates, suffixes)
    return ProjectResult("\n".join(lines))


def unlink(stop):
    """Forget the convenience binding without deleting any saved notes."""
    stop()
    if not live_skills.DB.exists():
        return "No recent project is linked."
    with closing(sqlite3.connect(live_skills.DB)) as db, db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recent_project'").fetchone():
            return "No recent project is linked."
        catalog(db)
        db.execute("DELETE FROM project_links WHERE binding=(SELECT binding FROM recent_project WHERE slot=1)")
        if not db.execute("DELETE FROM recent_project WHERE slot=1").rowcount:
            return "No recent project is linked."
        stop()
        return ProjectResult("I removed the recent project shortcut. Your project files and saved notes are unchanged.")


def manage(root, note, stop, *, previous=False, review=False, selection=None, discovered=None):
    stop()
    if note and (SECRET.search(note) or not note.isprintable() or len(note)>500):
        return "Use a short project note without passwords, tokens or keys."
    live_skills.DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(live_skills.DB)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS project_checkpoints(
         id INTEGER PRIMARY KEY,project TEXT,stamp TEXT,note TEXT,snapshot TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS recent_project(
         slot INTEGER PRIMARY KEY CHECK(slot=1), binding BLOB NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS checkpoint_by_project ON project_checkpoints(project,id)")
        catalog(db)
        if discovered is not None:
            if identity(root)!=discovered[0]:
                raise ValueError
            # A previous checkpoint must stay the baseline when resuming from search.
            row = db.execute("SELECT binding FROM project_links WHERE project=?", (project_key(root),)).fetchone()
            if row:
                saved = unseal(row[0])
                if Path(saved["folder"])!=root or saved["identity"]!=discovered[0]:
                    raise ValueError
                selection = "#"+str(saved["id"])
            else:
                note = "Linked from project search."
        if selection is not None:
            binding = select_link(db, selection, stop)
            if isinstance(binding,str):
                return binding
            root = Path(binding["folder"])
        if previous:
            if note:
                raise ValueError("Choose a folder to save a checkpoint.")
            row = db.execute("SELECT binding FROM recent_project WHERE slot=1").fetchone()
            if not row:
                return "No recent project is linked. Say Remember for this project followed by a note and choose its folder."
            binding = unseal(row[0])
            root = Path(binding["folder"])
            try:
                if identity(root) != binding["identity"]:
                    raise ValueError()
            except (OSError, ValueError):
                return "The last project folder moved, changed or is unavailable. Say Resume my project to select a folder."
        folder_id = identity(root)
        key = project_key(root)
        if selection is not None and folder_id!=binding["identity"]:
            raise ValueError
        issues = []
        if not note:
            rows = db.execute(
                "SELECT id,stamp,note,snapshot FROM project_checkpoints WHERE project=? ORDER BY id DESC LIMIT 5",
                (key,),
            ).fetchall()
            if (previous or selection is not None) and (not rows or rows[0][0] != binding["id"]):
                return "The saved project reference is stale. Select the folder again with Resume my project."
            if not rows:
                return f"No checkpoint for {root.name}. Say Remember for this project followed by a note, then select the project."
            notes = [read_checkpoint(row,key) for row in rows]
        current = signature(root, stop, compare=None if note else notes[0][1], issues=issues)
        stop()
        if identity(root) != folder_id:
            raise ValueError("The project folder changed during inspection.")
        if discovered is not None and (folder_id,current)!=discovered:
            return "The project changed after inspection. Find and inspect it again before linking."
        if note:
            stamp = datetime.now().astimezone().isoformat(timespec="seconds")
            seq = db.execute(
                "INSERT INTO project_checkpoints(project,stamp,note,snapshot) VALUES(?,?,NULL,NULL)",
                (key, stamp),
            ).lastrowid
            raw = seal(dict(project=key,id=seq,stamp=stamp,note=note,snapshot=current))
            db.execute("UPDATE project_checkpoints SET note=? WHERE id=?", (raw,seq))
            binding = dict(folder=str(root),identity=folder_id,id=seq)
            blob = seal(binding)
            db.execute("INSERT OR REPLACE INTO project_links VALUES(?,?)",(key,blob))
            db.execute("INSERT OR REPLACE INTO recent_project VALUES(1,?)",(blob,))
            saved = db.execute("SELECT id,stamp,note,snapshot FROM project_checkpoints WHERE id=?",(seq,)).fetchone()
            if (read_checkpoint(saved,key)!=(note,current) or
                    unseal(db.execute("SELECT binding FROM recent_project WHERE slot=1").fetchone()[0])!=binding):
                raise ValueError("Checkpoint verification failed.")
            stop()
            return ProjectResult(f"Saved a checkpoint for {root.name} with {len(current)} source file hashes. Say Continue my previous project to check it later.")
        baseline = notes[0][1]
        changes = {
            "Added": current.keys() - baseline.keys(),
            "Removed": baseline.keys() - current.keys(),
            "Modified": {p for p in current.keys() & baseline.keys() if current[p] != baseline[p]},
        }
        lines = [f"{root.name} · changes since {rows[0][1]}"]
        for label, items in changes.items():
            if items:
                lines.append(f"{label} ({len(items)}) · " + ", ".join(sorted(items)[:8]))
        if len(lines)==1:
            lines.append("Tracked source files match the latest checkpoint.")
        if issues:
            lines.append("Review these Python parsing issues before continuing")
            lines.extend(issues[:8])
        if review:
            from backend.live_workbench import source_report
            lines.append(source_report(root,stop))
            if identity(root)!=folder_id or signature(root,stop)!=current:
                return "The project changed during review. Ask me to inspect it again."
        from backend.ide.recent_project import last_result
        prior=last_result(db,rows[0][0],current,root,stop)
        if prior:
            lines.append(prior)
        from backend.ide.react_history import summary
        browser_check,replay=summary(db,root,folder_id,current)
        if browser_check:
            lines.append(browser_check)
        lines.append("Saved project notes")
        lines.extend(f"{row[1]} · {entry[0]}" for row,entry in zip(rows,notes))
        if selection is not None:
            stop()
            if identity(root)!=folder_id:
                raise ValueError
            cursor = db.execute("""INSERT OR REPLACE INTO recent_project
                SELECT 1,binding FROM project_links WHERE project=? AND
                (SELECT max(id) FROM project_checkpoints WHERE project=?)=?""",(key,key,binding["id"]))
            if cursor.rowcount!=1 or unseal(db.execute("SELECT binding FROM recent_project").fetchone()[0])!=binding:
                raise ValueError
            lines.insert(0,"Resumed "+root.name+".")
        if (previous or selection is not None) and isinstance(prior,RepairResult):
            result=RepairResult("\n".join(lines),prior.followup)
        else:
            result=ProjectResult("\n".join(lines))
        if replay and (previous or selection is not None):
            result.replay=replay
        return result
