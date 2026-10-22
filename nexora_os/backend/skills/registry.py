from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


_SAFE_ID = re.compile(r"^[a-z][a-z0-9_-]{2,63}$")
_ALLOWED_STATUS = {"READY", "PARTIAL", "UNAVAILABLE"}
_ALLOWED_RISKS = {"low", "medium", "high"}


@dataclass(frozen=True, slots=True)
class SkillManifest:
    """A declarative procedure AERIS can retrieve during planning.

    Skill manifests deliberately cannot contain executable code, shell commands,
    URLs to run, or arbitrary prompt payloads. Desktop execution remains owned by
    the existing permissioned computer-use engine.
    """

    id: str
    name: str
    version: str
    description: str
    status: str
    triggers: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    risk_level: str = "low"
    procedure: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    source: str = "local_builtin"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SkillRegistry:
    """Loads local, reviewed skill manifests and exposes them to the planner."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._skills: dict[str, SkillManifest] = {}
        self._errors: list[dict[str, str]] = []

    def load(self) -> dict[str, Any]:
        self._skills.clear()
        self._errors.clear()
        if not self.root.exists():
            return self.status()

        for path in sorted(self.root.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                skill = self._parse(raw)
                if skill.id in self._skills:
                    raise ValueError(f"duplicate skill id: {skill.id}")
                self._skills[skill.id] = skill
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
                self._errors.append({"file": path.name, "error": str(exc)})
        return self.status()

    def list(self) -> list[dict[str, Any]]:
        return [self._skills[key].to_dict() for key in sorted(self._skills)]

    def search(self, goal: str, limit: int = 5) -> list[dict[str, Any]]:
        tokens = set(re.findall(r"[a-z0-9]+", goal.lower()))
        matches: list[tuple[int, SkillManifest]] = []
        for skill in self._skills.values():
            terms = " ".join(
                [skill.name, skill.description, *skill.triggers, *skill.capabilities]
            ).lower()
            score = sum(1 for token in tokens if token in terms)
            if score:
                matches.append((score, skill))
        matches.sort(key=lambda item: (item[0], item[1].status == "READY", item[1].id), reverse=True)
        return [skill.to_dict() for _, skill in matches[:max(1, min(limit, 20))]]

    def status(self) -> dict[str, Any]:
        skills = self.list()
        return {
            "loaded": len(skills),
            "ready": sum(skill["status"] == "READY" for skill in skills),
            "partial": sum(skill["status"] == "PARTIAL" for skill in skills),
            "unavailable": sum(skill["status"] == "UNAVAILABLE" for skill in skills),
            "errors": list(self._errors),
        }

    def register_capabilities(self, registry: Any) -> None:
        """Advertise only reviewed, currently-ready declarative knowledge."""
        for skill in self._skills.values():
            registry.register_capability(
                f"skill.{skill.id}",
                f"Skill: {skill.name}",
                "local_skill_registry",
                skill.capabilities,
                permissions=skill.permissions,
                risk_level=skill.risk_level,
                available=skill.status == "READY",
                health="healthy" if skill.status == "READY" else "degraded",
            )

    @staticmethod
    def _parse(raw: Any) -> SkillManifest:
        if not isinstance(raw, dict):
            raise ValueError("manifest must be a JSON object")
        forbidden = {"code", "command", "commands", "script", "prompt", "url", "urls"}
        present = forbidden.intersection(raw)
        if present:
            raise ValueError(f"manifest contains forbidden executable fields: {', '.join(sorted(present))}")

        required = ("id", "name", "version", "description", "status")
        missing = [key for key in required if not isinstance(raw.get(key), str) or not raw[key].strip()]
        if missing:
            raise ValueError(f"missing or invalid required fields: {', '.join(missing)}")
        skill_id = raw["id"].strip()
        if not _SAFE_ID.match(skill_id):
            raise ValueError("id must contain lowercase letters, digits, underscores, or hyphens")
        status = raw["status"].upper()
        if status not in _ALLOWED_STATUS:
            raise ValueError("status must be READY, PARTIAL, or UNAVAILABLE")
        risk_level = str(raw.get("risk_level", "low")).lower()
        if risk_level not in _ALLOWED_RISKS:
            raise ValueError("risk_level must be low, medium, or high")

        def string_list(key: str) -> list[str]:
            value = raw.get(key, [])
            if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
                raise ValueError(f"{key} must be a list of non-empty strings")
            return [item.strip() for item in value]

        return SkillManifest(
            id=skill_id,
            name=raw["name"].strip(),
            version=raw["version"].strip(),
            description=raw["description"].strip(),
            status=status,
            triggers=string_list("triggers"),
            capabilities=string_list("capabilities"),
            permissions=string_list("permissions"),
            risk_level=risk_level,
            procedure=string_list("procedure"),
            limitations=string_list("limitations"),
            source=str(raw.get("source", "local_builtin")).strip() or "local_builtin",
        )
