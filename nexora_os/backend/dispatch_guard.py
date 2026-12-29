"""Single-use Windows worker helper. Loaded by path from the isolated worker."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

import psutil


def commit(data):
    record = data["recovery"]
    owner = psutil.Process(record["owner"])

    def ready():
        if (not owner.is_running() or owner.create_time() != record["born"]
                or time.monotonic() >= data["deadline"] or time.time() >= record["expires"]):
            return False
        try:
            return json.loads(Path(data["stop_file"]).read_text(encoding="utf8"))["active"] is False
        except FileNotFoundError:
            return True

    if not ready():
        return False
    with closing(sqlite3.connect(record["path"],timeout=.5)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if not ready():
            return False
        db.execute("INSERT OR REPLACE INTO choices VALUES (?,?,?)",
                   (record["id"],record["expires"],bytes.fromhex(record["body"])))
    return ready()
