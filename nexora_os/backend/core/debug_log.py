"""Structured debug logging for active platform stabilization."""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from pathlib import Path
from typing import Any


DEFAULT_LOG_DIR = Path(__file__).resolve().parents[1] / "logs"
MAX_LOG_BYTES = 8 * 1024 * 1024
_write_lock = threading.Lock()


class DebugLogger:
    """Small JSONL logger used by every debug module."""

    def __init__(self, module: str, log_dir: Path | None = None) -> None:
        self.module = module
        self.log_dir = Path(log_dir or DEFAULT_LOG_DIR)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.log_dir / "runtime_debug.jsonl"
        self._logger = logging.getLogger(f"nexora.{module}")
        if not logging.getLogger().handlers:
            logging.basicConfig(
                level=logging.INFO,
                format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
                stream=sys.stdout,
            )

    def event(self, action: str, **payload: Any) -> dict[str, Any]:
        record = {
            "timestamp": time.time(),
            "module": self.module,
            "action": action,
            **payload,
        }
        line = (json.dumps(record, ensure_ascii=False, default=str) + "\n").encode("utf-8")
        if len(line) > MAX_LOG_BYTES:
            line = (json.dumps({"timestamp": time.time(), "action": "oversized_event",
                                "bytes": len(line)}) + "\n").encode("utf-8")
        # All modules share the same file. Retain one previous segment.
        with _write_lock:
            try:
                size = self.path.stat().st_size
                if size and size + len(line) > MAX_LOG_BYTES:
                    self.path.replace(self.path.with_suffix(".previous.jsonl"))
            except (FileNotFoundError, PermissionError):
                # First write, or another Windows process has the file open.
                pass
            with self.path.open("ab") as handle:
                handle.write(line)
        level = logging.ERROR if action == "error_occurred" else logging.INFO
        self._logger.log(level, "%s %s", action, json.dumps(payload, ensure_ascii=False, default=str))
        return record

    def started(self, **payload: Any) -> dict[str, Any]:
        return self.event("module_started", **payload)

    def received(self, **payload: Any) -> dict[str, Any]:
        return self.event("event_received", **payload)

    def running(self, **payload: Any) -> dict[str, Any]:
        return self.event("task_running", **payload)

    def response(self, **payload: Any) -> dict[str, Any]:
        return self.event("response_generated", **payload)

    def error(self, error: Exception | str, **payload: Any) -> dict[str, Any]:
        return self.event("error_occurred", error=str(error), **payload)


__all__ = ["DebugLogger"]

