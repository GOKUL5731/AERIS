"""Verified UI procedures rebound to fresh controls; never stored coordinates."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import time

from ..providers.redaction import redact_text


def signature(control):
    selector = control.get('automation_id') or control.get('name') or ''
    return hashlib.sha256(json.dumps([control.get('role'), selector], sort_keys=True).encode()).hexdigest()


class ControlMemory:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS control_procedures (key TEXT PRIMARY KEY, payload TEXT NOT NULL, successes INTEGER NOT NULL, updated REAL NOT NULL)')

    @staticmethod
    def key(application, command):
        return hashlib.sha256(json.dumps([application, ' '.join(command.casefold().split())]).encode()).hexdigest()

    def recall(self, application, command, controls):
        row = self.db.execute('SELECT payload FROM control_procedures WHERE key=?', (self.key(application, command),)).fetchone()
        if not row:
            return None
        payload = json.loads(row[0])
        for field in ('control_id', 'expect_value', 'expect_label'):
            if field not in payload:
                continue
            stored = payload[field] if field == 'control_id' else payload[field]['control_id']
            matches = [i for i, control in enumerate(controls) if signature(control) == stored]
            if len(matches) != 1:
                return None
            if field == 'control_id':
                payload[field] = matches[0]
            else:
                payload[field]['control_id'] = matches[0]
        return payload

    def remember(self, application, command, payload, controls, *, verified):
        if verified is not True:
            return False
        stored = json.loads(json.dumps(payload))
        if redact_text(json.dumps(stored)) != json.dumps(stored):
            return False
        for field in ('control_id', 'expect_value', 'expect_label'):
            if field not in stored:
                continue
            index = stored[field] if field == 'control_id' else stored[field]['control_id']
            if type(index) is not int or not 0 <= index < len(controls):
                return False
            if field == 'control_id':
                stored[field] = signature(controls[index])
            else:
                stored[field]['control_id'] = signature(controls[index])
        with self.db:
            self.db.execute('INSERT INTO control_procedures VALUES(?,?,1,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload,successes=successes+1,updated=excluded.updated',
                            (self.key(application, command), json.dumps(stored), time.time()))
        return True

    def close(self):
        self.db.close()
