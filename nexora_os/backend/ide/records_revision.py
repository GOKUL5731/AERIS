"""Extend a verified records project without changing its files or database."""
from contextlib import closing
from dataclasses import dataclass
import json
import re
import sqlite3
from pathlib import Path

from . import app_session
from .python_sandbox import VerificationError
from .records_service import validate


class VerifiedRevision(str):
    """Created after reopening the copy and registering its verified assets."""


@dataclass(frozen=True)
class Revision:
    source: Path
    manifest: dict
    original: dict
    fields: list[str]

    @property
    def spec(self):
        return {**self.original, "fields": self.original["fields"] + self.fields}


def prepare(value):
    subject, _, fields = value.partition("|")
    try:
        found = app_session._lookup(subject)
        if not found:
            raise VerificationError("No matching verified records app. Build a tracker first.")
        folder, manifest = found
        assets = app_session._snapshot(folder, manifest)
        spec = json.loads(assets["project.json"])
    except VerificationError:
        raise
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
        raise VerificationError("I couldn't verify the source app. No records were copied.") from exc
    extra = [field.strip().title() for field in re.split(r",\s*(?:and )?|\s+and\s+", fields)]
    if not extra or any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9 -]{0,29}", field) for field in extra):
        raise VerificationError("Use simple field names of up to 30 characters each.")
    existing = {name.casefold() for name in spec["fields"]} | {"status", "actions", "id"}
    for name in extra:
        if name.casefold() in existing:
            raise VerificationError(f"{name} already exists or is reserved. No copy was created.")
        existing.add(name.casefold())
    if len(spec["fields"])+len(extra)>8:
        raise VerificationError("This app supports eight fields including its ID. Choose fewer new fields.")
    return Revision(folder, manifest, spec, extra)


def migrate(revision, destination, schema, stop):
    # Only the trusted builder creates tables. Never import SQL from a user database.
    app_session._snapshot(revision.source, revision.manifest)
    source = app_session._database(revision.source)
    try:
        source.stat()
    except FileNotFoundError:
        if any(source.with_name(source.name+ext).exists() for ext in ("-wal","-shm","-journal")):
            raise VerificationError("The records database is missing but recovery files exist. No copy was created.")
        return {"rows": 0, "fields": revision.fields, "source": revision.source.name}
    target = destination / "records.sqlite3"
    if target.exists() or target.is_symlink():
        raise VerificationError("Expected a new database.")
    query = "SELECT id, code, content, state, revision FROM records ORDER BY id"
    count = 0
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro", uri=True, timeout=2)) as old:
        old.execute("PRAGMA trusted_schema=OFF")
        old.execute("BEGIN")
        if old.execute("SELECT type FROM sqlite_master WHERE name='records'").fetchone()!=("table",):
            raise VerificationError("I couldn't read the original records table.")
        columns = [row[1] for row in old.execute("PRAGMA table_xinfo(records)")]
        if columns!=["id","code","content","state","revision"] or old.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT IN ('records','sqlite_sequence','sqlite_stat1','sqlite_stat4')"
        ).fetchone():
            raise VerificationError("The original database has a custom schema. I stopped to avoid losing fields.")
        seq = old.execute("SELECT seq FROM sqlite_sequence WHERE name='records'").fetchone()
        with closing(sqlite3.connect(target)) as new, new:
            new.executescript(schema)
            for key, code, content, state, version in old.execute(query):
                if count%64==0:
                    stop()
                if not isinstance(content,str) or len(content)>20000:
                    raise VerificationError("Unexpected record format. The original app remains selected.")
                values = json.loads(content)
                data = {"values":values, "status":state}
                if (not isinstance(key,int) or key<1 or not isinstance(version,int) or version<1
                        or validate(data,revision.original)[0]!=code):
                    raise VerificationError("A source record failed validation.")
                data["values"] = values + [""]*len(revision.fields)
                _, encoded, _ = validate(data,revision.spec)
                if json.loads(encoded)!=data["values"]:
                    raise VerificationError("A source record would change during copying.")
                new.execute("INSERT INTO records VALUES(?,?,?,?,?)",(key,code,encoded,state,version))
                count += 1
            if seq:
                if type(seq[0]) is not int or seq[0]<new.execute("SELECT coalesce(max(id),0) FROM records").fetchone()[0]:
                    raise VerificationError("Invalid record sequence.")
                new.execute("DELETE FROM sqlite_sequence WHERE name='records'")
                new.execute("INSERT INTO sqlite_sequence VALUES('records',?)",seq)
        stop()
        # Reopen the committed copy and compare to the same read transaction.
        with closing(sqlite3.connect(target.as_uri()+"?mode=ro",uri=True)) as check:
            if check.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
                raise VerificationError("Database integrity check failed.")
            for index,(before,after) in enumerate(zip(old.execute(query),check.execute(query),strict=True)):
                if index%64==0:
                    stop()
                if (before[:2]!=after[:2] or before[3:]!=after[3:] or
                        json.loads(before[2])+[""]*len(revision.fields)!=json.loads(after[2])):
                    raise VerificationError("Record verification failed.")
            if check.execute("SELECT seq FROM sqlite_sequence WHERE name='records'").fetchone()!=seq:
                raise VerificationError("Record ID verification failed.")
    return {"rows":count, "fields":revision.fields, "source":revision.source.name}
