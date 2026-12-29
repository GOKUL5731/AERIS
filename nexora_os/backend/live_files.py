"""Local, picker-bound file actions. File contents are never treated as commands."""

from contextlib import closing
from pathlib import Path
import hashlib
import os
import re
import sqlite3
import stat
import tempfile
from uuid import uuid4
import zipfile

from backend import live_workbench as work

TRASH = Path.home() / "Aeris Trash"
TYPES = set(
    "txt md csv tsv json xml yaml yml log pdf docx xlsx pptx odt ods odp png jpg jpeg bmp gif webp heic mp3 wav flac aac ogg m4a mp4 mov avi mkv webm srt vtt zip".split()
)
LIMIT = 512 * 1024**2
LABELS = {
    "file_read": "Read a selected text document locally",
    "file_copy": "Copy a selected file to a chosen folder",
    "file_move": "Move a selected file to a chosen folder",
    "file_group": "Move selected files into a new folder",
    "file_rename": "Rename a selected file to",
    "file_trash": "Move a selected file to recoverable Aeris Trash",
    "file_undo": "Reverse the most recent move, rename or trash operation",
    "file_append": "Append a line to a selected text document with a backup",
    "file_extract": "Extract a selected data ZIP to a new folder",
}


class FileIssue(ValueError):
    pass


def parse(text):
    from backend.live_skills import Step

    selection = r"(?:these|the selected|my selected|selected|the) files"
    destination = r"(?:a |the )?new folder(?: (?:named |called )?(.+?))?"
    command = text.rstrip(".?!")
    group = (re.fullmatch(r"(?:make|create) " + destination + r" (?:and |and then |then )move "
                          + selection + r"(?: (?:there|into it|to it|inside|into that folder))?", command, re.I)
             or re.fullmatch(r"(?:move|put) " + selection + r" (?:in|into|to) " + destination, command, re.I))
    if group:
        return Step("file_group", (group[1] or "New folder").strip('"“”'))
    if text.lower() == "move file to trash":
        return Step("file_trash")
    m = re.fullmatch(
        r"(copy|move|read|delete|trash|rename) (?:(?:this|a|my|the|selected) )?(?:text )?file(?: to (.+))?",
        text,
        re.I,
    )
    if m:
        verb = m[1].lower()
        if verb == "rename" and m[2]:
            return Step("file_rename", m[2])
        if not m[2] and verb != "rename":
            return Step("file_" + ("trash" if verb == "delete" else verb))
    m = re.fullmatch(r"append (?:to )?(?:(?:this|a|my|the) )?(?:text )?file:\s*(.+)", text, re.I)
    if m:
        return Step("file_append", m[1])
    if re.fullmatch(r"(?:extract|unzip|unpack) (?:(?:this|a|my|the) )?(?:zip(?: file)?|archive)", text, re.I):
        return Step("file_extract")
    if re.fullmatch(r"undo (?:the )?(?:last )?file (?:change|moves?|operation)", text, re.I):
        return Step("file_undo")


def component(name):
    if (
        not name
        or not name.isprintable()
        or name.startswith((".", " ", "~"))
        or name.endswith((" ", "."))
        or len(name) > 150
        or re.search(r'[<>:"/\\|?*]', name)
        or re.fullmatch(
            r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])", name.split(".")[0].rstrip(), re.I
        )
    ):
        raise FileIssue("Choose a normal Windows filename without a path or reserved characters.")


def regular(path):
    component(path.name)
    if path.suffix.lower()[1:] not in TYPES:
        raise FileIssue("Choose a document, table, image, media file or ZIP.")
    folder(path.parent)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or work.reparse(path) or getattr(st, "st_file_attributes", 0) & 6:
        raise FileIssue("Use a regular local file without links or hidden attributes.")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def folder(path):
    if (
        not path.is_absolute()
        or path.drive.startswith("\\\\")
        or not path.is_dir()
        or not str(path).isprintable()
        or any(work.reparse(p) for p in (path, *path.parents))
    ):
        raise FileIssue("Choose a local folder without redirects or junctions.")
    st = path.stat()
    return st.st_dev, st.st_ino


def digest(path, stop):
    result = hashlib.sha256()
    with path.open("rb") as f:
        while data := f.read(1024**2):
            stop()
            result.update(data)
    return result.hexdigest()


def vacant(path):
    if os.path.lexists(path):
        raise FileIssue("That destination already exists. Nothing was overwritten.")


def publish(src, dst):
    vacant(dst)
    if os.name != "nt":
        raise FileIssue("Publishing files requires Windows.")
    # Windows rename fails if the destination appeared between inspection and publication.
    src.rename(dst)


def inspect_zip(z):
    rows = []
    names = set()
    total = 0
    if len(z.infolist()) > 1000:
        raise FileIssue("Choose a ZIP with at most 1,000 entries.")
    for entry in z.infolist():
        name = entry.orig_filename
        if (
            name != entry.filename
            or entry.flag_bits & 1
            or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)
            or entry.external_attr & 0x400
        ):
            raise FileIssue("Encrypted, redirected and special ZIP entries are unsupported.")
        pieces = name.removesuffix("/").split("/")
        for piece in pieces:
            component(piece)
        if len(pieces) > 12 or name.rstrip("/").casefold() in names:
            raise FileIssue("Duplicate or deeply nested ZIP entries.")
        names.add(name.rstrip("/").casefold())
        if entry.is_dir():
            continue
        path = Path(*pieces)
        if path.suffix.lower()[1:] not in TYPES:
            raise FileIssue(
                "ZIP contains unsupported file types. Only documents, data and media are extracted."
            )
        total += entry.file_size
        if total > LIMIT:
            raise FileIssue("Expanded ZIP exceeds 512 MiB.")
        rows.append((entry, path))
    if not rows:
        raise FileIssue("The ZIP has no supported files.")
    return rows, total


def stream_copy(reader, target, stop, limit):
    sha = hashlib.sha256()
    count = 0
    with target.open("xb") as writer:
        while data := reader.read(1024**2):
            stop()
            count += len(data)
            if count > limit:
                raise FileIssue("Source size changed while copying.")
            writer.write(data)
            sha.update(data)
    if count != limit or sha.hexdigest() != digest(target, stop):
        raise FileIssue("File verification failed before publication.")


def extract(src, dst, key, stop, approve):
    if src.suffix.lower() != ".zip" or key[2] > LIMIT:
        raise FileIssue("Choose a ZIP up to 512 MiB.")
    parent = folder(dst.parent)
    with zipfile.ZipFile(src) as z:
        rows, total = inspect_zip(z)
        if not approve(f"Extract {len(rows)} files ({total:,} bytes) from\n{src}\nto a new folder\n{dst}"):
            return
        if regular(src) != key or folder(dst.parent) != parent:
            raise FileIssue("The file or destination changed.")
        with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
            stage = Path(tmp) / "contents"
            for entry, relative in rows:
                stop()
                target = stage / relative
                target.parent.mkdir(exist_ok=True, parents=True)
                with z.open(entry) as reader:
                    stream_copy(reader, target, stop, entry.file_size)
            stop()
            if regular(src) != key or folder(dst.parent) != parent:
                raise FileIssue("Source or destination changed during extraction.")
            publish(stage, dst)
    return f"Verified {len(rows)} extracted files ({total:,} bytes).\n{dst}"


def document(src, key, line, stop, approve):
    if src.suffix.lower() not in {".txt", ".md", ".log"} or key[2] > 2 * 1024**2:
        raise FileIssue("Choose a UTF-8 text, Markdown or log document up to 2 MiB.")
    if not line:
        if not approve(f"Display up to 4,000 characters in local conversation history from\n{src}"):
            return
        if regular(src) != key:
            raise FileIssue("The file changed.")
        body = src.read_text(encoding="utf-8-sig")
        return (
            "Local text preview\n"
            + (body[:4000] or "(empty)")
            + ("\n… preview truncated" if len(body) > 4000 else "")
        )
    backup = src.with_name(f"{src.stem[:90]}-before-{uuid4().hex[:10]}{src.suffix}")
    if not approve(f"Append this line to\n{src}\n\n{line}\n\nSave the original beside it in\n{backup}"):
        return
    if regular(src) != key or src.stat().st_nlink != 1:
        raise FileIssue("The file changed or has multiple links.")
    old = src.read_bytes()
    old.decode("utf-8-sig")
    newline = b"\r\n" if b"\r\n" in old else b"\n"
    new = old + (newline if old and not old.endswith((b"\n", b"\r")) else b"") + line.encode() + newline
    stop()
    if regular(src) != key or src.read_bytes() != old:
        raise FileIssue("The document changed. Nothing applied.")
    with backup.open("xb") as out:
        out.write(old)
    stop()
    if backup.read_bytes() != old or regular(src) != key:
        raise FileIssue("Document changed. The backup was kept.")
    # Append through one handle, leaving the original file identity and permissions intact.
    with src.open("a+b") as out:
        out.seek(0)
        if out.read() != old or regular(src) != key:
            raise FileIssue("The document changed. The backup was kept.")
        stop()
        out.seek(0, os.SEEK_END)
        if out.tell() != len(old):
            raise FileIssue("The document changed. The backup was kept.")
        out.write(new[len(old) :])
    if src.read_bytes() != new:
        raise FileIssue("The edit could not be verified. The backup was kept.")
    return f"Verified the appended line in\n{src}\nOriginal saved in\n{backup}"


def move_file(src, dst, key, db, stop, approve, undo=None):
    vacant(dst)
    trash = dst.parent == TRASH and undo is None
    if trash:
        parent = folder(TRASH.parent)
        description = f"Move to recoverable Aeris Trash\n{src}\nto\n{dst}\nUse Undo last file move to restore"
    else:
        parent = folder(dst.parent)
        description = f"{'Restore' if undo else 'Move'}\n{src}\nto\n{dst}"
    if key[0] != parent[0]:
        raise FileIssue("Moves need the same drive. Use Copy file for a different drive.")
    if not approve(description):
        return
    stop()
    if trash:
        if folder(TRASH.parent) != parent:
            raise FileIssue("Trash location changed.")
        TRASH.mkdir(exist_ok=True)
        parent = folder(TRASH)
    if regular(src) != key or folder(dst.parent) != parent:
        raise FileIssue("The file or destination changed. Nothing moved.")
    sha = digest(src, stop)
    if undo and sha != undo[4]:
        raise FileIssue("The contents have changed. Undo stopped.")
    stop()
    if regular(src) != key or folder(dst.parent) != parent:
        raise FileIssue("The selection changed. Nothing moved.")
    with db:
        if undo:
            db.execute("UPDATE file_history SET restored=1 WHERE id=?", (undo[0],))
        else:
            db.execute(
                "INSERT INTO file_history(src,dst,stamp,sha) VALUES (?,?,?,?)",
                (str(src), str(dst), repr(key), sha),
            )
        publish(src, dst)
        if os.path.lexists(src) or regular(dst) != key:
            raise FileIssue("Move could not be verified. Check both locations.")
    return ("Verified restoration to" if undo else "Verified move to") + f"\n{dst}"


def run(step, stop, approve):
    from backend.live_skills import DB

    kind = step.kind
    stop()
    if kind not in {"file_undo", "file_group"}:
        mode = {"file_extract": "archive", "file_append": "plain", "file_read": "plain"}.get(kind, "managed")
        src = work.picker(mode)
        if not src:
            return
        stop()
        key = regular(src)
        if kind in {"file_read", "file_append"}:
            return document(src, key, step.value, stop, approve)
        if kind in {"file_copy", "file_move", "file_extract"}:
            dest = work.picker("file_destination")
            if not dest:
                return
            stop()
            parent = folder(dest)
            dst = dest / src.name
            if kind == "file_extract":
                dst = dest / f"{src.stem[:90]}-extracted-{uuid4().hex[:8]}"
                return extract(src, dst, key, stop, approve)
            vacant(dst)
            if kind == "file_copy":
                if not approve(f"Copy\n{src}\nto\n{dst}"):
                    return
                stop()
                if regular(src) != key or folder(dest) != parent:
                    raise FileIssue("Source or destination changed.")
                with tempfile.TemporaryDirectory(dir=dest) as tmp:
                    staged = Path(tmp) / "copy"
                    with src.open("rb") as reader:
                        stream_copy(reader, staged, stop, key[2])
                    stop()
                    if regular(src) != key or folder(dest) != parent:
                        raise FileIssue("Source or destination changed during copy.")
                    publish(staged, dst)
                return f"Verified a copy of {key[2]:,} bytes in\n{dst}"
        elif kind == "file_rename":
            component(step.value)
            name = step.value if Path(step.value).suffix else step.value + src.suffix
            component(name)
            dst = src.with_name(name)
            if dst.suffix.lower() != src.suffix.lower():
                raise FileIssue("Keep the original file extension.")
        elif kind == "file_trash":
            dst = TRASH / f"{uuid4().hex[:12]}-{src.stem[:98]}{src.suffix}"
        else:
            raise FileIssue("Unknown file operation.")
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS file_history(
        id INTEGER PRIMARY KEY,src TEXT,dst TEXT,stamp TEXT,sha TEXT,restored INTEGER DEFAULT 0)""")
        from backend import file_group
        file_group.setup(db)
        if kind == "file_group":
            return file_group.move(db, step.value, stop, approve)
        if kind == "file_undo":
            undo = db.execute(
                "SELECT id,src,dst,stamp,sha FROM file_history WHERE restored=0 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not undo:
                raise FileIssue("No file moves to restore.")
            batch = db.execute("SELECT first_id, last_id, folder_key, parent_key FROM file_groups WHERE last_id=?",
                               (undo[0],)).fetchone()
            if batch:
                return file_group.restore(db, batch, stop, approve)
            src, dst = Path(undo[2]), Path(undo[1])
            component(dst.name)
            if (
                src.suffix.lower() != dst.suffix.lower()
                or not src.exists()
                or repr(key := regular(src)) != undo[3]
            ):
                raise FileIssue("The moved file changed or is missing. Undo stopped.")
            return move_file(src, dst, key, db, stop, approve, undo)
        return move_file(src, dst, key, db, stop, approve)
