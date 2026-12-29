import zipfile
import pytest
from fastapi import HTTPException
from backend import live_files as files, live_workbench as work, live_skills as skills, presence


@pytest.fixture
def desk(tmp_path, monkeypatch):
    from backend import file_group
    monkeypatch.setattr(file_group, "explorer_selection", lambda: None)
    monkeypatch.setattr(files, "TRASH", tmp_path / "trash")
    monkeypatch.setattr(skills, "DB", tmp_path / "history.db")
    monkeypatch.setattr(presence, "DATA", tmp_path)

    def ask(text, *paths, allow=True):
        choices = iter(paths)
        prompts = []
        monkeypatch.setattr(work, "picker", lambda mode: next(choices))

        def answer(source, description):
            prompts.append(description)
            assert source == "the local dashboard"
            assert len(prompts) == 1
            return allow() if callable(allow) else allow

        monkeypatch.setattr(presence, "confirm", answer)
        result = presence.routes().routes[0].endpoint(presence.Conversation(text=text))
        assert result["silent"]
        return result["reply"]

    return ask


@pytest.mark.parametrize(
    "cmd",
    [
        "Copy this file",
        "Move this file",
        "Create a new folder and move these files.",
        "Delete file",
        "Undo last file move",
        "Rename file to Test.txt",
        "Extract this ZIP",
        "Read this file",
        "Append to file: Hello",
    ],
)
def test_remote(cmd):
    with pytest.raises(HTTPException) as exc:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=cmd))
    assert exc.value.status_code == 403


@pytest.fixture
def pair(tmp_path):
    paths = [tmp_path/"semester.pdf", tmp_path/"நன்றி.txt"]
    for path in paths:
        path.write_bytes(path.name.encode())
    return paths


def test_group(desk, tmp_path, pair):
    cmd = "Create a new folder and move these files."
    assert "cancelled" in desk(cmd, pair, allow=False)
    assert "Verified move of 2" in desk(cmd, pair)
    target = tmp_path/"New folder"
    assert all(not p.exists() and (target/p.name).read_bytes()==p.name.encode() for p in pair)
    extra = target/"later.txt"
    extra.write_text("keep")
    assert "cancelled" in desk("Undo last file move", allow=False)
    assert "Verified restoration of 2" in desk("Undo last file move")
    assert all(p.read_bytes()==p.name.encode() for p in pair)
    assert extra.read_text()=="keep"
    assert "No file moves" in desk("Undo last file move")


def test_multi_picker(pair, monkeypatch):
    import subprocess
    # Feed the real Qt selection widget two files offscreen, without a user dialog.
    run = subprocess.run
    def offscreen(args, **kwargs):
        script = """
import sys,runpy
from PySide6.QtWidgets import QFileDialog,QLineEdit
def select(dialog):
    assert dialog.fileMode()==QFileDialog.ExistingFiles
    dialog.setOption(QFileDialog.DontUseNativeDialog)
    dialog.setDirectory(sys.argv[3])
    dialog.findChild(QLineEdit,'fileNameEdit').setText('"semester.pdf" "நன்றி.txt"')
    return True
QFileDialog.exec=select
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name='__main__')
"""
        return run([args[0],"-c",script,args[1],args[2],"unused",str(pair[0].parent)], **kwargs)
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    monkeypatch.setattr(subprocess,"run",offscreen)
    assert work.picker("move_group")==pair


def test_group_active_explorer(desk, tmp_path, pair, monkeypatch):
    from backend import file_group
    monkeypatch.setattr(file_group, "explorer_selection", lambda: pair)
    cmd = "Create a new folder called College and move these files"
    assert "Verified" in desk(cmd)
    target = tmp_path/"College"
    pair[0].write_text("conflict")
    assert "conflict" in desk("Undo last file move")
    assert pair[0].read_text()=="conflict" and (target/pair[1].name).exists()
    pair[0].unlink()
    assert "Verified" in desk("Undo last file move")
    assert not target.exists()


def test_dashboard_selection_expires_and_rechecks_focus(monkeypatch):
    from types import SimpleNamespace
    from backend import file_group, desktop_context
    import win32gui
    monkeypatch.setattr(file_group, "_handoff", None)
    target = SimpleNamespace(hwnd=17,exe="explorer")
    monkeypatch.setattr(desktop_context,"current_target",lambda:target)
    monkeypatch.setattr(win32gui,"GetForegroundWindow",lambda:11)
    monkeypatch.setattr(win32gui,"GetClassName",lambda h:"CabinetWClass" if h==17 else "Qt")
    clock = SimpleNamespace(monotonic=lambda:100)
    monkeypatch.setattr(file_group,"time",clock)
    file_group.dashboard_activation(11)
    assert file_group.selection_window()==17
    target.hwnd=18
    assert file_group.selection_window() is None
    target.hwnd=17
    clock.monotonic=lambda:221
    assert file_group.selection_window() is None
    file_group.dashboard_activation(11)
    file_group.dashboard_activation(None)
    assert file_group.selection_window() is None


def test_ambiguous_tabs_and_over_limit(monkeypatch):
    from types import SimpleNamespace
    from backend import file_group
    import win32com.client
    window = SimpleNamespace(HWND=17)
    tabs = [window,window]
    monkeypatch.setattr(file_group,"selection_window",lambda:17)
    monkeypatch.setattr(win32com.client,"Dispatch",lambda _:SimpleNamespace(Windows=lambda:tabs))
    assert file_group.explorer_selection() is None
    tabs.pop()
    window.Document=SimpleNamespace(SelectedItems=lambda:SimpleNamespace(Count=21))
    with pytest.raises(files.FileIssue,match="20 files"):
        file_group.explorer_selection()


def test_group_review(desk, tmp_path, pair):
    cmd = "Move these files into a new folder named Notes"
    def change():
        pair[1].write_text("updated")
        return True
    assert "changed" in desk(cmd, pair, allow=change)
    assert not (tmp_path/"Notes").exists()
    (tmp_path/"Notes").mkdir()
    assert "already exists" in desk(cmd, pair)
    assert "normal Windows" in desk("Move these files into a new folder named ../unsafe", pair)
    assert all(p.exists() for p in pair)


def test_group_rollback(desk, tmp_path, pair, monkeypatch):
    publish = files.publish
    def fail(src, dst):
        if src == pair[1]:
            raise OSError("busy")
        publish(src,dst)
    monkeypatch.setattr(files,"publish",fail)
    assert "back in their original" in desk("Move these files into a new folder", pair)
    assert all(p.exists() for p in pair)
    assert not (tmp_path/"New folder").exists()
    assert "No file moves" in desk("Undo last file move")


def test_group_interrupted(desk, tmp_path, pair, monkeypatch):
    publish = files.publish
    def interrupt(src,dst):
        publish(src,dst)
        raise SystemExit()
    monkeypatch.setattr(files,"publish",interrupt)
    with pytest.raises(SystemExit):
        desk("Move these files into a new folder",pair)
    assert not pair[0].exists() and pair[1].exists()
    monkeypatch.setattr(files,"publish",publish)
    assert "Verified restoration" in desk("Undo last file move")
    assert all(p.exists() for p in pair)
    assert not (tmp_path/"New folder").exists()


def test_moves(desk, tmp_path):
    a = tmp_path / "source.txt"
    a.write_text("private sample", encoding="utf8")
    dest = tmp_path / "destination"
    dest.mkdir()
    assert "cancelled" in desk("Move this file", a, dest, allow=False)
    assert a.is_file() and not list(dest.iterdir())
    assert "Verified" in desk("Copy file", a, dest)
    assert a.read_bytes() == (dest / a.name).read_bytes()
    assert "already exists" in desk("Move this file", a, dest)
    assert "Verified" in desk("Rename this file to நன்றி", a)
    b = tmp_path / "நன்றி.txt"
    assert b.exists() and not a.exists()
    assert "Verified" in desk("Move file", b, dest)
    c = dest / b.name
    assert "Verified" in desk("Move file to trash", c)
    assert not c.exists() and len(list(files.TRASH.iterdir())) == 1
    for expected in (c, b, a):
        assert "Verified" in desk("Undo last file move")
        assert expected.read_text() == "private sample"
    assert "No file moves" in desk("Undo last file move")
    assert "source.txt" not in (tmp_path / "security_audit.jsonl").read_text()


def test_changed(desk, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("hello")

    def change():
        a.write_text("updated after preview")
        return True

    assert "changed" in desk("Rename file to B", a, allow=change)
    assert a.exists()
    assert "Verified" in desk("Rename file to B", a)
    b = tmp_path / "B.txt"
    b.write_text("different")
    assert "changed" in desk("Undo last file move")
    assert not a.exists() and b.is_file()


def test_text(desk, tmp_path):
    a = tmp_path / "notes.md"
    a.write_bytes(b"hello\r\n")
    assert "hello" in desk("Read this file", a)
    assert "Verified" in desk("Append to file: test then check", a)
    assert a.read_bytes() == b"hello\r\ntest then check\r\n"
    assert next(tmp_path.glob("notes-before-*.md")).read_bytes() == b"hello\r\n"
    assert "cancelled" in desk("Append to file: test", None)


@pytest.mark.parametrize(
    "bad",
    [
        "../outside.txt",
        "X:/a.txt",
        "a\\b.txt",
        "a.txt:stream",
        "bad.exe",
        "CON.txt",
        "foo./hi.txt",
        "x /x.txt",
        "/bad.txt",
        ".a.txt",
        "nul .pdf",
    ],
)
def test_invalid_zip(desk, tmp_path, bad):
    src = tmp_path / "test.zip"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("ok.txt", "hello")
        z.writestr(bad, "bad")
    if "\\" in bad:
        # ZipFile normalizes backslashes on Windows. Supply the original bytes in both headers.
        src.write_bytes(src.read_bytes().replace(b"a/b.txt", bad.encode()))
    assert "Verified" not in desk("Extract this ZIP", src, tmp_path)
    assert not list(tmp_path.glob("test-extracted-*"))


def test_zip(desk, tmp_path):
    src = tmp_path / "test.zip"
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("docs/hello.txt", "hello")
        z.writestr("empty.csv", b"")
    assert "cancelled" in desk("Extract this ZIP", src, tmp_path, allow=False)
    assert "Verified 2" in desk("Extract this ZIP", src, tmp_path)
    out = next(tmp_path.glob("test-extracted-*"))
    assert (out / "docs/hello.txt").read_text() == "hello"
    assert (out / "empty.csv").read_bytes() == b""


def test_bad_archive_entries(tmp_path, desk):
    import stat

    src = tmp_path / "mixed.zip"
    entry = zipfile.ZipInfo("link.txt")
    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(src, "w") as z:
        z.writestr(entry, "target.txt")
    assert "special" in desk("Extract ZIP", src, tmp_path)
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Report.txt", "1")
        z.writestr("report.txt", "2")
    assert "Duplicate" in desk("Extract ZIP", src, tmp_path)
    assert not list(tmp_path.glob("mixed-extracted-*"))


def test_interrupted_copy(tmp_path, monkeypatch):
    a = tmp_path / "one.txt"
    a.write_bytes(b"A" * 2048)
    dest = tmp_path / "dest"
    dest.mkdir()
    choices = iter([a, dest])
    monkeypatch.setattr(work, "picker", lambda _: next(choices))

    def stop():
        if list(dest.glob("*/copy")):
            raise HTTPException(423, "Emergency stop")

    with pytest.raises(HTTPException):
        files.run(skills.Step("file_copy"), stop, lambda _: True)
    assert not list(dest.iterdir())
    assert a.read_bytes() == b"A" * 2048


def test_copy_collision_during_review(tmp_path, desk):
    a = tmp_path / "notes.txt"
    a.write_text("example")
    dest = tmp_path / "dest"
    dest.mkdir()

    def occupied():
        (dest / a.name).write_text("existing")
        return True

    assert "already exists" in desk("Copy file", a, dest, allow=occupied)
    assert (dest / a.name).read_text() == "existing"


def test_tanglish_file_commands():
    from backend.live_language import normalize_command

    for phrase, kind in [
        ("zip extract pannunga", "file_extract"),
        ("file move undo pannu", "file_undo"),
        ("file copy pannu", "file_copy"),
        ("indha files ah pudhu folder ku move pannunga", "file_group"),
        ("new folder create panni intha files move pannu", "file_group"),
    ]:
        assert skills.plan(normalize_command(phrase))[0].kind == kind
