"""Structural application observations, not inferred capabilities or executable skills."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

SHARED_HOST_PROCESSES = {"applicationframehost", "dllhost", "rundll32", "wscript", "cscript"}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def control_identity(control):
    return fingerprint({"role": str(control.get("role") or "")[:80],
                        "selector": str(control.get("automation_id") or control.get("name") or "")[:200]})


class ApplicationProfiles:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS application_profiles (
            id TEXT PRIMARY KEY, process TEXT NOT NULL, structure TEXT NOT NULL,
            observations INTEGER NOT NULL, updated REAL NOT NULL)""")
        self.db.commit()

    def observe(self, window, inspection):
        process = str(window.get("process") or "").strip().casefold()
        if window.get("ok") is not True or not re.fullmatch(r"[\w .-]{1,80}", process):
            raise ValueError("A verified process identity is required")
        if inspection.get("ok") is not True or inspection.get("truncated") is not False:
            raise ValueError("A complete accessibility inspection is required")
        # Full paths and file/version details are hashed, never retained in the profile.
        binary = window.get("binary_identity")
        if not isinstance(binary, str) or not re.fullmatch(r"[a-f0-9]{64}", binary):
            raise ValueError("Observed binary identity is unavailable")
        hosted_identity = window.get("hosted_application_id")
        if process.removesuffix(".exe") in SHARED_HOST_PROCESSES:
            if not isinstance(hosted_identity, str) or not 1 <= len(hosted_identity) <= 200:
                raise ValueError("Shared host needs an independently observed application identity")
        identity = {"process": process, "binary": binary,
                    "hosted_application": hosted_identity if isinstance(hosted_identity, str) else None}
        if window.get("hosted_binary_identity"):
            package = window["hosted_binary_identity"]
            if not isinstance(package, str) or not re.fullmatch(r"[a-f0-9]{64}", package):
                raise ValueError("Invalid package identity fingerprint")
            identity["hosted_binary"] = package
        app_id = fingerprint(identity)
        rows = inspection.get("controls")
        if not isinstance(rows, list) or len(rows) > 800:
            raise ValueError("Bounded control observations are required")
        controls = [row for row in rows if isinstance(row, dict) and not row.get("is_password")]
        roles = Counter(str(row.get("role") or "Unknown")[:80] for row in controls)
        selectors = sorted({control_identity(row) for row in controls})
        structure = {"roles": dict(roles), "control_count": len(controls), "selector_fingerprints": selectors,
                     "capabilities_verified": [], "shortcuts_verified": [], "version_verified": False}
        with self.db:
            self.db.execute("""INSERT INTO application_profiles VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET structure=excluded.structure,
                observations=observations+1, updated=excluded.updated""",
                (app_id, process, json.dumps(structure), 1, time.time()))
        return {"application_id": app_id, "status": "OBSERVED", "training_eligible": False}

    def list(self):
        return [{"application_id": row["id"], "process": row["process"],
                 "structure": json.loads(row["structure"]), "observations": row["observations"],
                 "updated": row["updated"], "status": "OBSERVED", "training_eligible": False}
                for row in self.db.execute("SELECT * FROM application_profiles ORDER BY updated DESC LIMIT 100")]

    def close(self):
        self.db.close()
