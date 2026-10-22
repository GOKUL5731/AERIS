from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any


class NeuralRegistry:
    """Versioned production/candidate model registry with rollback snapshots."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.production = root / "production"
        self.candidates = root / "candidates"
        self.archive = root / "archive"
        for path in (self.production, self.candidates, self.archive):
            path.mkdir(parents=True, exist_ok=True)

    def save_candidate(self, name: str, state: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
        version = f"{int(time.time() * 1000)}"
        path = self.candidates / f"{name}-{version}.json"
        payload = {"name": name, "version": version, "state": state, "report": report, "created_at": time.time()}
        path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        return {"ok": True, "name": name, "version": version, "path": str(path), "report": report}

    def production_path(self, name: str) -> Path:
        return self.production / f"{name}.json"

    def load_production(self, name: str) -> dict[str, Any] | None:
        path = self.production_path(name)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def promote(self, candidate_path: str | Path) -> dict[str, Any]:
        source = Path(candidate_path)
        payload = json.loads(source.read_text(encoding="utf-8"))
        name = str(payload["name"])
        target = self.production_path(name)
        if target.exists():
            archived = self.archive / f"{name}-{int(time.time() * 1000)}.json"
            shutil.copy2(target, archived)
        payload["promoted_at"] = time.time()
        target.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        return {"ok": True, "name": name, "production_path": str(target), "version": payload.get("version")}

    def rollback(self, name: str) -> dict[str, Any]:
        candidates = sorted(self.archive.glob(f"{name}-*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        if not candidates:
            return {"ok": False, "error": "no_archived_model", "name": name}
        target = self.production_path(name)
        shutil.copy2(candidates[0], target)
        return {"ok": True, "name": name, "restored": str(candidates[0]), "production_path": str(target)}

    def status(self) -> dict[str, Any]:
        production = {}
        for path in self.production.glob("*.json"):
            payload = json.loads(path.read_text(encoding="utf-8"))
            production[path.stem] = {
                "version": payload.get("version"),
                "report": payload.get("report", {}),
                "promoted_at": payload.get("promoted_at"),
            }
        return {
            "root": str(self.root),
            "production": production,
            "candidates": len(list(self.candidates.glob("*.json"))),
            "rollback_snapshots": len(list(self.archive.glob("*.json"))),
        }

    def quarantine_production(self, reason: str) -> dict[str, Any]:
        """Remove legacy promoted artifacts from the active shadow registry.

        Older builds could persist a checkpoint before the current holdout and
        safety gates existed.  Preserve it for audit, but never expose it as a
        current production candidate.
        """
        moved: list[str] = []
        for path in self.production.glob("*.json"):
            target = self.archive / f"quarantined-{path.stem}-{int(time.time() * 1000)}.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["quarantined_at"] = time.time()
            payload["quarantine_reason"] = reason
            target.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
            path.unlink()
            moved.append(str(target))
        return {"ok": True, "quarantined": moved, "reason": reason}

