"""Detect source changes since import; not a claim about model or action health."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib import error, request


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def probe_running_revision(port=8000):
    """Bounded loopback-only probe; never follow a login redirect or print its body."""
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("A valid local port is required")
    try:
        opener = request.build_opener(request.ProxyHandler({}), _NoRedirect())
        with opener.open(f"http://127.0.0.1:{port}/api/runtime/version", timeout=1) as response:
            if response.headers.get_content_type() != "application/json":
                return {"status": "VERSION_UNVERIFIED", "reason": "expected_json"}
            body = response.read(4097)
            if len(body) > 4096:
                return {"status": "VERSION_UNVERIFIED", "reason": "response_too_large"}
            value = json.loads(body)
        if (not isinstance(value, dict) or value.get("schema_version") != 1
            or value.get("status") not in {"SOURCE_CHANGED", "MATCHES_IMPORT_SNAPSHOT", "UNAVAILABLE"}
            or (value["status"] == "SOURCE_CHANGED" and value.get("restart_required") is not True)
            or (value["status"] == "MATCHES_IMPORT_SNAPSHOT" and value.get("restart_required") is not False)):
            return {"status": "VERSION_UNVERIFIED", "reason": "invalid_contract"}
        return {"status": value["status"], "restart_required": value.get("restart_required"),
                "process_id": value.get("process_id") if type(value.get("process_id")) is int and value["process_id"] > 0 else None,
                "execution_verified": False}
    except error.HTTPError as exc:
        return {"status": "VERSION_UNVERIFIED", "http_status": exc.code}
    except (OSError, ValueError, error.URLError):
        return {"status": "VERSION_UNAVAILABLE"}


class RuntimeRevision:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.import_snapshot = self._digest()

    def _digest(self):
        try:
            files = set((self.root / "backend").rglob("*.py"))
            files.update(self.root / name for name in (
                "edge_agent.py", "edge_runtime.py", "visible_controls.py",
                "input_safety.py", "screen_planner.py", "screen_perception.py",
                "cursor_marker.py",
            ) if (self.root / name).is_file())
            if not files:
                return None
            digest = hashlib.sha256()
            for path in sorted(files):
                relative = path.relative_to(self.root).as_posix().encode("utf-8")
                content = path.read_bytes()
                digest.update(len(relative).to_bytes(8, "big"))
                digest.update(relative)
                digest.update(len(content).to_bytes(8, "big"))
                digest.update(content)
            return {"revision": digest.hexdigest(), "file_count": len(files)}
        except (OSError, ValueError):
            return None

    def status(self):
        current = self._digest()
        known = self.import_snapshot is not None and current is not None
        changed = known and self.import_snapshot != current
        return {
            "schema_version": 1,
            "status": "SOURCE_CHANGED" if changed else "MATCHES_IMPORT_SNAPSHOT" if known else "UNAVAILABLE",
            "restart_required": changed if known else None,
            "import_snapshot": self.import_snapshot,
            "disk_snapshot": current,
            "scope": "python_execution_sources",
            "execution_verified": False,
        }
