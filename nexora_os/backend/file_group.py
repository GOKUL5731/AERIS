"""One Windows selection, one review and one recoverable move."""
from pathlib import Path
import os
import sqlite3
import time

from backend import live_files as files


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS file_groups(
        first_id INTEGER PRIMARY KEY, last_id INTEGER UNIQUE, folder_key TEXT, parent_key TEXT)""")


_handoff = None


def dashboard_activation(hwnd):
    """Retain a short-lived Explorer window identity, never the selected paths."""
    import win32gui
    from backend.desktop_context import current_target
    global _handoff
    _handoff = None
    try:
        if hwnd and hwnd == win32gui.GetForegroundWindow():
            target = current_target()
            if target and target.exe == "explorer" and win32gui.GetClassName(target.hwnd) == "CabinetWClass":
                _handoff = hwnd, target.hwnd, time.monotonic() + 120
    except win32gui.error:
        # Explorer closed while the dashboard was taking focus.
        return


def selection_window():
    import win32gui
    from backend.desktop_context import current_target

    active = win32gui.GetForegroundWindow()
    if not active:
        return None
    if win32gui.GetClassName(active) == "CabinetWClass":
        return active
    handoff = _handoff
    if handoff and active == handoff[0] and time.monotonic() < handoff[2]:
        target = current_target()
        if target and target.exe == "explorer" and target.hwnd == handoff[1]:
            return target.hwnd
    return None


def explorer_selection():
    """Read only the focused Explorer window or its immediate handoff to Aeris."""
    import pythoncom
    import win32gui
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        hwnd = selection_window()
        if not hwnd:
            return None
        windows = [w for w in Dispatch("Shell.Application").Windows() if int(w.HWND) == hwnd]
        if len(windows) == 1:
            selected = windows[0].Document.SelectedItems()
            if selected.Count > 20:
                raise files.FileIssue("Choose up to 20 files for one move.")
            paths = [Path(item.Path) for item in selected]
            if paths and len(paths) == selected.Count and selection_window() == hwnd:
                return paths
    except files.FileIssue:
        raise
    except (pythoncom.com_error, win32gui.error, AttributeError, TypeError, ValueError):
        return None
    finally:
        pythoncom.CoUninitialize()


def matches(path, stamp, sha, stop):
    return (repr(files.regular(path)) == stamp and files.digest(path, stop) == sha
            and repr(files.regular(path)) == stamp)


def check_folders(parent, dest, keys):
    if (repr(files.folder(parent)), repr(files.folder(dest))) != keys:
        raise files.FileIssue("Folder changed. Check both locations before continuing.")


def finish(db, first, last, parent, dest, keys):
    check_folders(parent, dest, keys)
    with db:
        db.execute("UPDATE file_history SET restored=1 WHERE id BETWEEN ? AND ?", (first, last))
    try:
        dest.rmdir()  # Never remove unrelated files added after the move.
        return ""
    except OSError:
        return "\nI left the folder in place."


def move(db, name, stop, approve):
    files.component(name)
    paths = explorer_selection() or files.work.picker("move_group")
    if not paths:
        return
    if len(paths) > 20 or len(set(paths)) != len(paths):
        raise files.FileIssue("Choose up to 20 different files.")
    parent = paths[0].parent
    parent_key = repr(files.folder(parent))
    dest = parent / name
    files.vacant(dest)
    plan = []
    total = 0
    for path in paths:
        stop()
        if path.parent != parent:
            raise files.FileIssue("Choose files from one folder.")
        stamp = files.regular(path)
        total += stamp[2]
        if total > files.LIMIT:
            raise files.FileIssue("Choose up to 512 MB per move for content verification.")
        plan.append((path, dest / path.name, repr(stamp), files.digest(path, stop)))
    names = "\n".join(path.name for path in paths)
    if not approve(f"Create {dest}\nMove {len(paths)} files from {parent}\n{names}\nUndo with “Undo last file move”"):
        return
    stop()
    if repr(files.folder(parent)) != parent_key or not all(matches(src, stamp, sha, stop) for src, _, stamp, sha in plan):
        raise files.FileIssue("Selection changed during review. Nothing moved.")
    files.vacant(dest)
    dest.mkdir()
    keys = parent_key, repr(files.folder(dest))
    try:
        # Commit the entire plan before any rename. Undo can resume after process loss.
        with db:
            ids = [db.execute("INSERT INTO file_history(src,dst,stamp,sha) VALUES(?,?,?,?)",
                              (str(src), str(dst), stamp, sha)).lastrowid for src, dst, stamp, sha in plan]
            db.execute("INSERT INTO file_groups VALUES(?,?,?,?)", (ids[0], ids[-1], keys[1], keys[0]))
    except sqlite3.Error as exc:
        check_folders(parent, dest, keys)
        dest.rmdir()
        raise files.FileIssue("Couldn't save the undo plan. Nothing moved.") from exc
    try:
        for src, dst, stamp, sha in plan:
            stop()
            check_folders(parent, dest, keys)
            if repr(files.regular(src)) != stamp:
                raise files.FileIssue("A selected file changed.")
            files.publish(src, dst)
        for src, dst, stamp, sha in plan:
            stop()
            check_folders(parent, dest, keys)
            if os.path.lexists(src) or not matches(dst, stamp, sha, stop):
                raise files.FileIssue("Could not verify the selection.")
    except Exception as exc:
        try:
            restore(db, (ids[0], ids[-1], keys[1], keys[0]), lambda: None, lambda _: True)
        except (OSError, files.FileIssue, sqlite3.Error) as rollback:
            raise files.FileIssue(f"Move interrupted. Check {parent} and {dest}. The undo plan is saved. "
                                  "Resolve any conflicts and say Undo last file move.") from rollback
        if isinstance(exc, (OSError, files.FileIssue)):
            raise files.FileIssue("Move interrupted. All selected files are back in their original folder.") from exc
        raise
    return f"Verified move of {len(plan)} files to\n{dest}\nSay “Undo last file move” to restore them."


def restore(db, batch, stop, approve):
    first, last, folder_key, parent_key = batch
    rows = db.execute("SELECT src,dst,stamp,sha FROM file_history WHERE id BETWEEN ? AND ? ORDER BY id DESC",
                      (first, last)).fetchall()
    if len(rows) != last-first+1:
        raise files.FileIssue("The undo history is incomplete.")
    plan = [(Path(src), Path(dst), stamp, sha) for src, dst, stamp, sha in rows]
    parent, dest = plan[0][0].parent, plan[0][1].parent
    keys = parent_key, folder_key
    check_folders(parent, dest, keys)
    pending = []
    for src, dst, stamp, sha in plan:
        stop()
        if src.parent != parent or dest.parent != parent or dst != dest/src.name:
            raise files.FileIssue("Unexpected undo paths.")
        original, moved = os.path.lexists(src), os.path.lexists(dst)
        if original == moved or not matches(src if original else dst, stamp, sha, stop):
            raise files.FileIssue("Files changed, missing or in conflict. Check both folders. Nothing overwritten.")
        if moved:
            pending.append((src, dst, stamp, sha))
    names = "\n".join(src.name for src, *_ in pending)
    if not approve(f"Restore {len(pending)} files from {dest}\nto {parent}\n{names}\nRemove the new folder if empty"):
        return
    try:
        for src, dst, stamp, sha in pending:
            stop()
            check_folders(parent, dest, keys)
            if not matches(dst, stamp, sha, stop):
                raise files.FileIssue("The file changed.")
            files.publish(dst, src)
        for src, dst, stamp, sha in plan:
            stop()
            check_folders(parent, dest, keys)
            if os.path.lexists(dst) or not matches(src, stamp, sha, stop):
                raise files.FileIssue("Restoration could not be verified.")
        note = finish(db, first, last, parent, dest, keys)
    except (OSError, files.FileIssue, sqlite3.Error) as exc:
        raise files.FileIssue("Restoration interrupted. Check both folders and repeat Undo last file move to resume.") from exc
    return f"Verified restoration of {len(plan)} files to\n{parent}{note}"
