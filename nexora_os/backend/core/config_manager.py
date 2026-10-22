from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class ConfigManager:
    def __init__(self, path: Path, bus: Any | None = None) -> None:
        self.path = path
        self.bus = bus
        self._data: dict[str, Any] = {}
        self._config = self._data
        if self.path.exists():
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
                self._config = self._data
            except Exception as exc:
                if self.bus:
                    self.bus.publish("config.load_failed", {"path": str(self.path), "error": str(exc)}, "config")

    def get(self, key: str, default: Any = None) -> Any:
        return self._config.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._config[key] = value
        self._data = self._config
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._config, indent=2), encoding="utf-8")
