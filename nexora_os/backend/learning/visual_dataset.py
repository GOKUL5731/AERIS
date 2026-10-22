from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any


# Public datasets are useful for distinct jobs.  Keep benchmarks out of the
# training set so a score cannot be mistaken for a learned capability.
PUBLIC_GUI_DATASETS: tuple[dict[str, Any], ...] = (
    {
        "id": "screenspot",
        "name": "ScreenSpot",
        "url": "https://huggingface.co/datasets/bevaya/ScreenSpot",
        "license": "Apache-2.0",
        "platforms": ["Windows", "macOS", "web", "Android", "iOS"],
        "role": "evaluation_only",
        "purpose": "Instruction-to-control grounding benchmark.",
        "automatic_download": False,
    },
    {
        "id": "screenspot_v2",
        "name": "ScreenSpot-v2",
        "url": "https://huggingface.co/datasets/Voxel51/ScreenSpot-v2",
        "license": "See dataset card",
        "platforms": ["Windows", "macOS", "web", "Android", "iOS"],
        "role": "evaluation_only",
        "purpose": "Harder cross-platform GUI grounding evaluation.",
        "automatic_download": False,
    },
    {
        "id": "mind2web",
        "name": "Mind2Web",
        "url": "https://osu-nlp-group.github.io/Mind2Web/",
        "license": "See dataset terms",
        "platforms": ["web"],
        "role": "training_candidate",
        "purpose": "Browser task planning and DOM-grounded actions; not desktop control.",
        "automatic_download": False,
    },
    {
        "id": "gui_odyssey",
        "name": "GUI Odyssey",
        "url": "https://huggingface.co/datasets/OpenGVLab/GUI-Odyssey",
        "license": "CC-BY-4.0",
        "platforms": ["Android"],
        "role": "training_candidate",
        "purpose": "Cross-application mobile trajectories; use only after license and device-transfer review.",
        "automatic_download": False,
    },
    {
        "id": "osworld",
        "name": "OSWorld",
        "url": "https://github.com/xlang-ai/OSWorld",
        "license": "See repository terms",
        "platforms": ["desktop"],
        "role": "evaluation_only",
        "purpose": "Realistic desktop-agent tasks in controlled virtual machines.",
        "automatic_download": False,
    },
)


class VisualDatasetStore:
    """Private, metadata-only ledger for owner-approved visual control examples."""

    def __init__(self, database: Path) -> None:
        database.parent.mkdir(parents=True, exist_ok=True)
        self.database = database
        self._db = sqlite3.connect(database, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS visual_training_episodes(
                id INTEGER PRIMARY KEY,
                reference_sha256 TEXT NOT NULL,
                reference_kind TEXT NOT NULL,
                task TEXT NOT NULL,
                target_app TEXT NOT NULL,
                plan_json TEXT NOT NULL,
                observation_json TEXT NOT NULL,
                verification_json TEXT NOT NULL,
                human_approved INTEGER NOT NULL,
                quality_score REAL NOT NULL,
                created_at REAL NOT NULL
            )"""
        )
        self._db.commit()

    @staticmethod
    def catalog() -> list[dict[str, Any]]:
        return [dict(item) for item in PUBLIC_GUI_DATASETS]

    @staticmethod
    def reference_sha256(path: str | Path) -> str:
        source = Path(path)
        if not source.is_file():
            raise FileNotFoundError(f"Reference image not found: {source}")
        digest = hashlib.sha256()
        with source.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def record(self, payload: dict[str, Any]) -> dict[str, Any]:
        reference_path = payload.get("reference_path")
        reference_hash = str(payload.get("reference_sha256") or "")
        if reference_path:
            reference_hash = self.reference_sha256(reference_path)
        if len(reference_hash) != 64:
            return {"ok": False, "error": "reference_sha256_required"}
        verification = dict(payload.get("verification") or {})
        observation = dict(payload.get("observation") or {})
        # Screens and their pixels stay outside training metadata.  Only a
        # hash/window identity/evidence reference can be stored here.
        observation.pop("screenshot", None)
        observation.pop("image", None)
        now = time.time()
        cur = self._db.execute(
            """INSERT INTO visual_training_episodes(
                reference_sha256, reference_kind, task, target_app, plan_json,
                observation_json, verification_json, human_approved, quality_score, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                reference_hash,
                str(payload.get("reference_kind") or "owner_reference"),
                str(payload.get("task") or ""),
                str(payload.get("target_app") or ""),
                json.dumps(payload.get("plan") or {}, sort_keys=True),
                json.dumps(observation, sort_keys=True),
                json.dumps(verification, sort_keys=True),
                int(bool(payload.get("human_approved", False))),
                max(0.0, min(1.0, float(payload.get("quality_score") or 0.0))),
                now,
            ),
        )
        self._db.commit()
        return {"ok": True, "episode": self.get(int(cur.lastrowid))}

    def get(self, episode_id: int) -> dict[str, Any] | None:
        row = self._db.execute("SELECT * FROM visual_training_episodes WHERE id=?", (episode_id,)).fetchone()
        return self._row(row) if row else None

    def list_verified(self, *, limit: int = 500) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT * FROM visual_training_episodes ORDER BY created_at ASC LIMIT ?", (max(1, min(limit, 5000)),)
        ).fetchall()
        return [self._row(row) for row in rows if self._eligible(self._row(row))]

    def export_manifest(self, destination: str | Path) -> dict[str, Any]:
        entries = self.list_verified()
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, sort_keys=True) + "\n")
        return {"ok": True, "manifest": str(target), "eligible_examples": len(entries)}

    def status(self) -> dict[str, Any]:
        count = self._db.execute("SELECT COUNT(*) AS count FROM visual_training_episodes").fetchone()["count"]
        verified = len(self.list_verified())
        return {
            "database": str(self.database),
            "recorded_examples": count,
            "eligible_examples": verified,
            "minimum_for_visual_finetune": 500,
            "training_status": "READY_FOR_CURATED_REVIEW" if verified >= 500 else "COLLECTING_VERIFIED_EXAMPLES",
            "stores_raw_screenshots": False,
        }

    @staticmethod
    def _eligible(entry: dict[str, Any]) -> bool:
        verification = entry["verification"]
        return bool(entry["human_approved"] and verification.get("verified") is True
                    and verification.get("independent_evidence") is True
                    and entry["quality_score"] >= 0.8)

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "reference_sha256": row["reference_sha256"],
            "reference_kind": row["reference_kind"],
            "task": row["task"],
            "target_app": row["target_app"],
            "plan": json.loads(row["plan_json"]),
            "observation": json.loads(row["observation_json"]),
            "verification": json.loads(row["verification_json"]),
            "human_approved": bool(row["human_approved"]),
            "quality_score": row["quality_score"],
            "created_at": row["created_at"],
        }
