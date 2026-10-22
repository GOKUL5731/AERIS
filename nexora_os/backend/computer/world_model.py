from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class WindowState:
    handle: int | str = ""
    title: str = ""
    process_name: str = ""
    pid: int | None = None
    focused: bool = False
    visible: bool = True
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> "WindowState":
        return cls(
            handle=raw.get("handle", ""),
            title=str(raw.get("title") or ""),
            process_name=str(raw.get("process_name") or ""),
            pid=int(raw["pid"]) if raw.get("pid") is not None else None,
            focused=bool(raw.get("focused")),
            visible=bool(raw.get("visible", True)),
            x=int(raw.get("x") or 0),
            y=int(raw.get("y") or 0),
            width=int(raw.get("width") or 0),
            height=int(raw.get("height") or 0),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TaskState:
    goal: str
    status: str = "PLANNED"
    app: str = ""
    step: str = ""
    evidence: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def record(self, step: str, evidence: dict[str, Any]) -> None:
        self.step = step
        self.evidence.append(evidence)
        self.updated_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class WorldState:
    active_window: WindowState | None = None
    windows: list[WindowState] = field(default_factory=list)
    monitors: list[dict[str, Any]] = field(default_factory=list)
    current_task: TaskState | None = None
    last_observation: dict[str, Any] = field(default_factory=dict)
    updated_at: float = field(default_factory=time.time)

    def observation_dict(self) -> dict[str, Any]:
        """A point-in-time state must not embed the plan that contains it."""
        return {
            "active_window": self.active_window.to_dict() if self.active_window else None,
            "windows": [window.to_dict() for window in self.windows],
            "monitors": [dict(monitor) for monitor in self.monitors],
            "current_task": {
                "goal": self.current_task.goal, "status": self.current_task.status,
                "app": self.current_task.app, "step": self.current_task.step,
            } if self.current_task else None,
            "last_observation": dict(self.last_observation),
            "updated_at": self.updated_at,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_window": self.active_window.to_dict() if self.active_window else None,
            "windows": [window.to_dict() for window in self.windows],
            "monitors": self.monitors,
            "current_task": self.current_task.to_dict() if self.current_task else None,
            "last_observation": self.last_observation,
            "updated_at": self.updated_at,
        }
