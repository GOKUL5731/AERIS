"""Verify Aeris-created source snapshots before restoring to a separate directory."""
from contextlib import closing, nullcontext
from datetime import datetime
import hashlib
import os
import re
import sqlite3
import tempfile
import time
from uuid import uuid4
from pathlib import Path
from zipfile import ZipFile

from backend import live_files, live_workbench as work


class BackupIssue(ValueError):
    pass


def connection():
    from backend.live_skills import DB
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=5)
    db.execute("""CREATE TABLE IF NOT EXISTS project_archives(
        archive TEXT PRIMARY KEY, project TEXT NOT NULL, stamp REAL NOT NULL,
        digest TEXT NOT NULL, files INTEGER NOT NULL, bytes INTEGER NOT NULL)""")
    return db


def fingerprint(stream, stop):
    stream.seek(0)
    digest = hashlib.sha256()
    while block := stream.read(1024**2):
        stop()
        digest.update(block)
    return digest.hexdigest()


def record(archive, root, count, stop, source):
    digest = fingerprint(source, stop)
    size = source.tell()
    if not os.path.samestat(archive.lstat(),os.fstat(source.fileno())):
        raise BackupIssue("The archive changed during verification.")
    with closing(connection()) as db, db:
        stop()
        db.execute("INSERT INTO project_archives VALUES(?,?,?,?,?,?)",
                   (archive.name,root.name,time.time(),digest,count,size))


def member(name):
    parts = name.split("/")
    for part in parts:
        live_files.component(part)
    if not (parts[-1].lower() in work.MANIFESTS or
            any(parts[-1].lower().endswith(ext) for ext in work.SOURCE)):
        raise BackupIssue("Unexpected file type in source backup.")
    return parts


def recover(kind, stop, selection=""):
    from backend.live_projects import ROOT
    stop()
    with closing(connection()) as db:
        exact = selection if selection!="previous" else ""
        entries = db.execute("""SELECT archive,project,stamp,digest,files,bytes
            FROM project_archives WHERE (?='' OR archive=?)
            ORDER BY stamp DESC,rowid DESC LIMIT 10""",(exact,exact)).fetchall()
    if exact and not entries:
        raise BackupIssue("That ZIP is not in the local backup history. Say “List project backups”.")
    if selection=="previous":
        if len(entries)<2:
            raise BackupIssue("There is no previous project backup to select.")
        entries=entries[1:]
    if not entries:
        raise BackupIssue("No tracked project backups yet. Say “Back up my project files” to create one.")
    base = ROOT/"Backups"
    if kind=="backup_list":
        return "Recent project backups · newest first\n"+"\n".join(
            f"{datetime.fromtimestamp(stamp):%d %b %Y %H:%M} · {project} · {count} files · {name}"
            for name,project,stamp,_,count,_ in entries)
    if kind not in ("backup_verify","backup_restore"):
        raise BackupIssue("Unknown backup request.")
    name,project,stamp,expected,count,size = entries[0]
    if not re.fullmatch(r"source-[a-f0-9]{12}\.zip",name):
        raise BackupIssue("Invalid backup record.")
    path = base/name
    if not path.is_file():
        raise BackupIssue("The selected ZIP is missing. I left your project untouched.")
    identity = live_files.regular(path)
    if identity[2]!=size or size>110*1024**2 or path.stat().st_nlink!=1:
        raise BackupIssue("The backup changed. I stopped before restoring any files.")
    restore = kind=="backup_restore"
    parent = ROOT/"Recovered" if restore else base
    with path.open("rb") as source:
        if fingerprint(source,stop)!=expected:
            raise BackupIssue("The backup changed. I stopped before restoring any files.")
        if restore:
            parent.mkdir(exist_ok=True)
        parent_id = live_files.folder(parent)
        staging = tempfile.TemporaryDirectory(dir=parent) if restore else nullcontext()
        with staging as stage, ZipFile(source) as archive:
            if restore:
                target = Path(stage)/"source"
                target.mkdir()
            files = archive.infolist()
            if not 1<=len(files)<=3000 or len(files)!=count:
                raise BackupIssue("The source file count does not match the backup.")
            seen=set()
            total=0
            for entry in files:
                stop()
                parts=member(entry.orig_filename)
                total+=entry.file_size
                key=entry.orig_filename.casefold()
                if key in seen or entry.file_size>5*1024**2 or total>100*1024**2:
                    raise BackupIssue("Duplicate or oversized backup entry.")
                seen.add(key)
                with archive.open(entry) as reader:
                    if restore:
                        output=target.joinpath(*parts)
                        output.parent.mkdir(parents=True,exist_ok=True)
                        live_files.folder(output.parent)
                        live_files.stream_copy(reader,output,stop,entry.file_size)
                    elif len(reader.read(entry.file_size+1))!=entry.file_size:
                        raise BackupIssue("An archived file could not be verified.")
            if (fingerprint(source,stop)!=expected or live_files.regular(path)!=identity
                    or live_files.folder(parent)!=parent_id):
                raise BackupIssue("The archive or destination changed. Recovery cancelled.")
            stop()
            if restore:
                destination=parent/f"{path.stem}-{uuid4().hex[:8]}"
                live_files.publish(target,destination)
                return f"Verified and restored {count} source files for {project} to a new folder.\n{destination}\nThe original project was left untouched."
    return f"Verified {count} source files for {project} against the saved backup record.\n{path}"

