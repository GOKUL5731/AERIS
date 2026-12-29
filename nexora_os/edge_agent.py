from __future__ import annotations

import argparse
import asyncio
import atexit
import ast
import ctypes
from ctypes import wintypes
import base64
import hashlib
import sqlite3
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.error
import urllib.request
import uuid
import contextvars
from contextlib import contextmanager
from pathlib import Path
from typing import Any

if __package__:
    from .edge_runtime import EdgeJournal, ResourceBusy, connector_lease, desktop_lease, sanitize, verified
    from .input_safety import assert_local_input_allowed, InputBlocked
else:
    from edge_runtime import EdgeJournal, ResourceBusy, connector_lease, desktop_lease, sanitize, verified
    from input_safety import assert_local_input_allowed, InputBlocked

if os.name == 'nt':
    try:
        _u32 = ctypes.windll.user32
        _k32 = ctypes.windll.kernel32
        _hDesk = _u32.OpenDesktopW('Default', 0, False, 0x01FF)
        if _hDesk:
            _u32.SetThreadDesktop(_hDesk)
    except Exception:
        pass

_INPUT_TASK = contextvars.ContextVar('aeris_input_task', default=None)


@contextmanager
def _input_scope(task):
    token = _INPUT_TASK.set(task)
    try:
        yield
    finally:
        _INPUT_TASK.reset(token)


def _assert_input_allowed():
    assert_local_input_allowed()
    task = _INPUT_TASK.get() or {}
    if task.get('_cloud_url'):
        suffix = '?goal_id=' + urllib.parse.quote(str(task['goal_id']), safe='') if task.get('goal_id') else ''
        try:
            state = get_json(str(task['_cloud_url']), '/api/edge/emergency-status' + suffix)
            if type(state.get('active')) is not bool or state['active']:
                raise InputBlocked('Cloud emergency stop is active or unavailable')
            if task.get('goal_id') and state.get('goal_status') != 'ACTIVE':
                raise InputBlocked('Cloud goal is not active')
        except InputBlocked:
            raise
        except Exception as exc:
            raise InputBlocked('Cloud input authorization failed') from exc

AGENT_VERSION = "0.6.0-goal-journal"
RUNTIME_DIRECTORY = Path(__file__).parent / "data" / "edge_runtime"
REGISTER_HEARTBEAT_SECONDS = 30.0
RATE_LIMIT_BACKOFF_SECONDS = 60.0
CURSOR_MARKER_PROCESS: subprocess.Popen[Any] | None = None

if os.name == "nt":
    # UIA bounds, screenshots and input must share physical multi-monitor coordinates.
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

APP_ALIASES = {
    "notepad": "notepad.exe",
    "note pad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "windows explorer": "explorer.exe",
    "paint": "mspaint.exe",
    "ms paint": "mspaint.exe",
    "settings": r"C:\Windows\ImmersiveControlPanel\SystemSettings.exe",
    "windows settings": r"C:\Windows\ImmersiveControlPanel\SystemSettings.exe",
    "task manager": "taskmgr.exe",
    "visual studio code": "Code.exe",
    "vs code": "Code.exe",
    "vscode": "Code.exe",
    "wordpad": "write.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "spotify": "spotify.exe",
}

WEB_APP_URLS = {
    "gmail": "https://mail.google.com",
    "google mail": "https://mail.google.com",
    "whatsapp": "https://web.whatsapp.com",
    "whats app": "https://web.whatsapp.com",
    "aeris": "https://aeris-cloud.aeris-cloud.workers.dev/dialog",
    "aeris tab": "https://aeris-cloud.aeris-cloud.workers.dev/dialog",
    "spotify": "https://open.spotify.com",
    "spotify web": "https://open.spotify.com",
}

CAPABILITY_CANDIDATES = {
    "video_editing": {
        "apps": ["DaVinci Resolve", "Kdenlive", "Shotcut", "Blender", "CapCut", "Clipchamp", "FFmpeg"],
        "file_types": ["mp4", "mov", "mkv", "avi", "webm"],
        "install_candidates": [
            {
                "name": "Shotcut",
                "source": "https://shotcut.org/download/",
                "cost": "free",
                "reason": "Free video editor with broad format support.",
            },
            {
                "name": "Kdenlive",
                "source": "https://kdenlive.org/download/",
                "cost": "free",
                "reason": "Free open-source timeline video editor.",
            },
        ],
    },
    "audio_editing": {
        "apps": ["Audacity", "Ocenaudio", "FFmpeg", "DaVinci Resolve"],
        "file_types": ["mp3", "wav", "m4a", "aac", "flac"],
        "install_candidates": [
            {
                "name": "Audacity",
                "source": "https://www.audacityteam.org/download/",
                "cost": "free",
                "reason": "Free audio editor with automation-friendly export workflows.",
            },
        ],
    },
    "image_editing": {
        "apps": ["Photoshop", "GIMP", "Paint.NET", "Krita", "Canva", "Paint"],
        "file_types": ["png", "jpg", "jpeg", "webp", "gif", "svg"],
        "install_candidates": [
            {
                "name": "GIMP",
                "source": "https://www.gimp.org/downloads/",
                "cost": "free",
                "reason": "Free image editor with broad format support.",
            },
            {
                "name": "Krita",
                "source": "https://krita.org/en/download/",
                "cost": "free",
                "reason": "Free image and illustration editor.",
            },
        ],
    },
    "document_editing": {
        "apps": ["Microsoft Word", "LibreOffice Writer", "Google Docs", "WordPad", "Notepad"],
        "file_types": ["docx", "doc", "pdf", "rtf", "txt"],
        "install_candidates": [
            {
                "name": "LibreOffice",
                "source": "https://www.libreoffice.org/download/download-libreoffice/",
                "cost": "free",
                "reason": "Free office suite for documents, spreadsheets, and presentations.",
            },
        ],
    },
    "presentation_editing": {
        "apps": ["PowerPoint", "LibreOffice Impress", "Google Slides"],
        "file_types": ["pptx", "ppt", "odp"],
        "install_candidates": [
            {
                "name": "LibreOffice",
                "source": "https://www.libreoffice.org/download/download-libreoffice/",
                "cost": "free",
                "reason": "Free office suite with presentation editing.",
            },
        ],
    },
    "code_editing": {
        "apps": ["Cursor", "Visual Studio Code", "Notepad++", "Git", "PowerShell"],
        "file_types": ["py", "ts", "tsx", "js", "json", "md"],
        "install_candidates": [
            {
                "name": "Visual Studio Code",
                "source": "https://code.visualstudio.com/Download",
                "cost": "free",
                "reason": "Free code editor with broad language/tooling support.",
            },
        ],
    },
}

BROWSER_ALIASES = {
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "browser": "msedge.exe",
}

COMMON_EXECUTABLE_PATHS = {
    "chrome.exe": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        str(Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe"),
    ],
    "msedge.exe": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        str(Path.home() / r"AppData\Local\Microsoft\Edge\Application\msedge.exe"),
    ],
    "mspaint.exe": [
        r"C:\Windows\System32\mspaint.exe",
        r"C:\Windows\SysWOW64\mspaint.exe",
    ],
    "write.exe": [
        r"C:\Windows\System32\write.exe",
        r"C:\Windows\SysWOW64\write.exe",
    ],
    "spotify.exe": [
        str(Path.home() / r"AppData\Roaming\Spotify\Spotify.exe"),
        str(Path.home() / r"AppData\Local\Microsoft\WindowsApps\Spotify.exe"),
    ],
}

USER32_HELPER = r"""
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public class AerisWin32 {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
  [DllImport("user32.dll")] public static extern bool GetCursorPos(out POINT lpPoint);
  [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
}
public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
public struct POINT { public int X; public int Y; }
'@ -ErrorAction SilentlyContinue;
"""


def edge_auth_headers() -> dict[str, str]:
    if __package__:
        from .backend.providers.credential_vault import CredentialVault
    else:
        from backend.providers.credential_vault import CredentialVault
    vault = CredentialVault()
    credentials = {
        "CF_ACCESS_CLIENT_ID": vault.get_secret("EDGE", "client_id"),
        "CF_ACCESS_CLIENT_SECRET": vault.get_secret("EDGE", "client_secret"),
        "AERIS_EDGE_DEVICE_TOKEN": vault.get_secret("EDGE", "device_token"),
    }
    missing = [name for name, value in credentials.items() if not value]
    if missing:
        raise RuntimeError(f"Edge authentication is not configured: {', '.join(missing)}")
    return {
        "CF-Access-Client-Id": credentials["CF_ACCESS_CLIENT_ID"],
        "CF-Access-Client-Secret": credentials["CF_ACCESS_CLIENT_SECRET"],
        "X-AERIS-Device-ID": os.environ.get("AERIS_EDGE_DEVICE_ID", f"windows-{uuid.getnode():x}"),
        "X-AERIS-Device-Token": credentials["AERIS_EDGE_DEVICE_TOKEN"],
    }


def validate_cloud_url(base_url: str) -> None:
    parsed = urllib.parse.urlsplit(base_url)
    allowed = os.environ.get("AERIS_EDGE_ALLOWED_CLOUD_HOST", "aeris-cloud.aeris-cloud.workers.dev").casefold()
    if (parsed.scheme != "https" or parsed.hostname != allowed or parsed.port not in {None, 443}
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"}):
        raise RuntimeError("Cloud URL must match the configured HTTPS Edge host; credentials were not sent.")


class NoCloudRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if fp is not None:
            fp.close()
        raise CloudRequestError(code, rejection_layer="CLOUDFLARE")


def post_json(base_url: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    validate_cloud_url(base_url)
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AERIS-Windows-Edge/0.1",
            **edge_auth_headers(),
        },
        method="POST",
    )
    return open_json_request(request)


def get_json(base_url: str, path: str) -> dict[str, Any]:
    validate_cloud_url(base_url)
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        headers={
            "Accept": "application/json",
            "User-Agent": "AERIS-Windows-Edge/0.1",
            **edge_auth_headers(),
        },
        method="GET",
    )
    return open_json_request(request)


class CloudRequestError(RuntimeError):
    def __init__(self, http_status: int, *, cloudflare_code=None, rejection_layer="UNKNOWN", ray_id=None):
        self.http_status = http_status
        self.cloudflare_code = cloudflare_code
        self.rejection_layer = rejection_layer if rejection_layer in {"WORKER_DEVICE", "WORKER_JWT", "WORKER_OWNER", "CLOUDFLARE", "UNKNOWN"} else "UNKNOWN"
        self.ray_id = ray_id if isinstance(ray_id, str) and re.fullmatch(r"[0-9a-f]{16,32}(?:-[A-Z]{3})?", ray_id) else None
        self.retryable = http_status == 429 or http_status >= 500
        self.owner_action_required = not self.retryable
        if 300 <= http_status < 400:
            self.retryable = False
            self.owner_action_required = True
            message = f"HTTP {http_status}: Cloud API redirected. Check the Cloudflare Service Auth policy; credentials were not forwarded and no action was executed."
        elif cloudflare_code == 1010:
            self.retryable = False
            self.owner_action_required = True
            message = "HTTP 403: Cloudflare 1010 browser-signature block. Owner must review Cloudflare security; no automatic retry or action."
        elif http_status in {401, 403}:
            if self.rejection_layer == "WORKER_DEVICE":
                message = f"HTTP {http_status}: Worker device authorization rejected. Compare Worker EDGE_DEVICE_ID, EDGE_ACCESS_CLIENT_ID and EDGE_DEVICE_TOKEN with this connector's local configuration. No action executed."
            elif self.rejection_layer == "WORKER_JWT":
                message = f"HTTP {http_status}: Worker Access JWT rejected. Check ACCESS_TEAM_DOMAIN and ACCESS_AUD against the hostname Access application. No action executed."
            else:
                message = f"HTTP {http_status}: Cloud access rejected. Check Service Auth and device credentials locally; no automatic retry or action."
        else:
            message = f"HTTP {http_status}: Cloud API request failed."
        if self.ray_id:
            message += f" Cloudflare request ID: {self.ray_id}."
        super().__init__(message)


def open_json_request(request: urllib.request.Request) -> dict[str, Any]:
    try:
        with urllib.request.build_opener(NoCloudRedirect()).open(request, timeout=20) as response:
            content_type = response.headers.get("Content-Type", "")
            body = response.read()
            if "application/json" not in content_type.lower():
                raise RuntimeError(
                    f"Expected JSON from {request.full_url}, got {content_type or 'no Content-Type'} "
                    f"({len(body)} bytes). The cloud API route may be missing; action was not executed."
                )
            try:
                payload = json.loads(body)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RuntimeError(f"Invalid JSON from {request.full_url}; action was not executed.") from exc
            if not isinstance(payload, dict):
                raise RuntimeError(f"Expected a JSON object from {request.full_url}; action was not executed.")
            return payload
    except urllib.error.HTTPError as exc:
        cloudflare_code = None
        rejection_layer = "UNKNOWN"
        ray_id = exc.headers.get("CF-Ray") if exc.headers else None
        try:
            body = exc.read(8192)
            known = {b"Device not authorized": "WORKER_DEVICE", b"Device mismatch": "WORKER_DEVICE",
                     b"Invalid access token": "WORKER_JWT", b"Authentication required": "WORKER_JWT",
                     b"Owner access required": "WORKER_OWNER"}
            rejection_layer = known.get(body.strip(), "UNKNOWN")
            payload = json.loads(body)
            if isinstance(payload, dict) and type(payload.get("error_code")) is int:
                cloudflare_code = payload["error_code"]
                rejection_layer = "CLOUDFLARE"
        except (ValueError, OSError):
            pass
        finally:
            exc.close()
        # Error bodies can contain credentials or login HTML. Never log them.
        raise CloudRequestError(exc.code, cloudflare_code=cloudflare_code,
                                rejection_layer=rejection_layer, ray_id=ray_id) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error from {request.full_url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError(f"Network timeout from {request.full_url}: {exc}") from exc


def run_powershell(script: str) -> str:
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        text=True,
        capture_output=True,
        timeout=20,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip())
    return completed.stdout.strip()


def ensure_cursor_marker() -> dict[str, Any]:
    global CURSOR_MARKER_PROCESS
    if os.environ.get("AERIS_CURSOR_MARKER", "1").lower() in {"0", "false", "off"}:
        return {"ok": False, "status": "disabled"}
    if CURSOR_MARKER_PROCESS and CURSOR_MARKER_PROCESS.poll() is None:
        return {"ok": True, "status": "running", "pid": CURSOR_MARKER_PROCESS.pid}
    script_path = Path(__file__).with_name("cursor_marker.py")
    if not script_path.exists():
        return {"ok": False, "status": "missing", "path": str(script_path)}
    try:
        import psutil
        for process in psutil.process_iter(['pid', 'cmdline']):
            arguments = process.info.get('cmdline') or []
            if any(str(argument).casefold() == str(script_path.resolve()).casefold() for argument in arguments[1:]):
                return {'ok': True, 'status': 'running', 'pid': process.pid}
        CURSOR_MARKER_PROCESS = subprocess.Popen(
            [sys.executable, str(script_path)],
            cwd=str(Path(__file__).parent),
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            close_fds=True,
        )
        marker_process = CURSOR_MARKER_PROCESS
        atexit.register(lambda: marker_process.terminate() if marker_process.poll() is None else None)
        return {"ok": True, "status": "started", "pid": CURSOR_MARKER_PROCESS.pid}
    except Exception as exc:
        return {"ok": False, "status": "failed", "reason": str(exc)}


def cursor_marker_status() -> dict[str, Any]:
    """Report an existing marker without launching a Python/Tk helper."""
    process = CURSOR_MARKER_PROCESS
    if process is not None and process.poll() is None:
        return {"ok": True, "status": "running", "pid": process.pid}
    try:
        import psutil
        script_path = Path(__file__).with_name("cursor_marker.py").resolve()
        for candidate in psutil.process_iter(["pid", "cmdline"]):
            arguments = candidate.info.get("cmdline") or []
            if any(str(argument).casefold() == str(script_path).casefold() for argument in arguments[1:]):
                return {"ok": True, "status": "running", "pid": candidate.pid}
    except Exception:
        pass
    return {"ok": True, "status": "inactive"}


def stop_cursor_marker() -> None:
    global CURSOR_MARKER_PROCESS
    process = CURSOR_MARKER_PROCESS
    CURSOR_MARKER_PROCESS = None
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)


def cursor_position() -> dict[str, Any]:
    try:
        from ctypes import wintypes
        point = wintypes.POINT()
        ok = bool(ctypes.windll.user32.GetCursorPos(ctypes.byref(point)))
        return {"ok": ok, "x": point.x, "y": point.y}
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}


def _win32_window_record(handle: int) -> dict[str, Any]:
    try:
        import psutil
        user32 = ctypes.windll.user32
        title_length = user32.GetWindowTextLengthW(wintypes.HWND(handle))
        title_buffer = ctypes.create_unicode_buffer(title_length + 1)
        user32.GetWindowTextW(wintypes.HWND(handle), title_buffer, len(title_buffer))
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(handle), ctypes.byref(pid))
        rect = wintypes.RECT()
        bounded = bool(user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(rect)))
        observed_process = psutil.Process(pid.value) if pid.value else None
        process = observed_process.name().removesuffix(".exe") if observed_process else ""
        binary_identity = None
        if observed_process:
            try:
                executable = Path(observed_process.exe())
                metadata = executable.stat()
                binary_identity = hashlib.sha256(json.dumps([str(executable).casefold(), metadata.st_size,
                    metadata.st_mtime_ns]).encode()).hexdigest()
            except (OSError, psutil.Error):
                pass
        return {
            "ok": bounded and rect.right > rect.left and rect.bottom > rect.top,
            "native_handle": handle,
            "process": process,
            "binary_identity": binary_identity,
            "pid": pid.value,
            "process_started": observed_process.create_time() if observed_process else None,
            "title": title_buffer.value,
            "left": rect.left,
            "top": rect.top,
            "right": rect.right,
            "bottom": rect.bottom,
        }
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}


def active_window_snapshot() -> dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "reason": "Windows foreground observation is unavailable on this platform."}
    fg = ctypes.windll.user32.GetForegroundWindow()
    return _win32_window_record(int(fg or 0))


def screen_fingerprint() -> dict[str, Any]:
    try:
        from PIL import ImageGrab  # type: ignore
        image = ImageGrab.grab(all_screens=True).convert("RGB")
        width, height = image.size
        digest_image = image.resize((160, max(1, int(height * (160 / max(1, width))))))
        digest = hashlib.sha256(digest_image.tobytes()).hexdigest()
        return {"ok": True, "width": width, "height": height, "hash": digest}
    except Exception as exc:
        return {"ok": False, "reason": str(exc), "error_type": type(exc).__name__}


def observe_desktop(label: str = "observation") -> dict[str, Any]:
    # Observation must not create a graphical helper process. The visible A
    # marker starts only when an action obtains the desktop input lease.
    active = active_window_snapshot()
    screen = screen_fingerprint()
    cursor = cursor_position()
    marker = cursor_marker_status()
    return {
        "ok": bool(screen.get("ok") or active.get("ok") or cursor.get("ok")),
        "label": label,
        "observation_id": f"obs_{uuid.uuid4().hex}",
        "screen": screen,
        "cursor": cursor,
        "active_window": active,
        "cursor_marker": marker,
        "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def append_experience(task: dict[str, Any], result: dict[str, Any], before: dict[str, Any], after: dict[str, Any]) -> None:
    try:
        path = Path(__file__).parent / "data" / "edge_experience.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        reward = 1 if result.get("ok") else -1
        if before.get("screen", {}).get("hash") and before.get("screen", {}).get("hash") == after.get("screen", {}).get("hash"):
            reward = min(reward, 0)
        record = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "task_id": task.get("task_id"),
            "command": "[TEXT INPUT OMITTED]" if any(isinstance(a, dict) and "text" in a for a in task.get("actions", [])) else task.get("command"),
            "actions": task.get("actions"),
            "reward": reward,
            "status": result.get("status"),
            "before": {
                "screen": before.get("screen"),
                "cursor": before.get("cursor"),
                "active_window": before.get("active_window"),
            },
            "after": {
                "screen": after.get("screen"),
                "cursor": after.get("cursor"),
                "active_window": after.get("active_window"),
            },
            "result_summary": {
                "ok": result.get("ok"),
                "message": result.get("message"),
                "verification": result.get("verification"),
            },
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(sanitize(record), ensure_ascii=False) + "\n")
    except Exception as exc:
        print(f"Experience logging failed: {exc}")


def process_exists(executable: str) -> bool:
    process_name = Path(executable).stem
    script = (
        f"$p = Get-Process -Name '{process_name}' -ErrorAction SilentlyContinue; "
        "if ($p) { 'true' } else { 'false' }"
    )
    try:
        return run_powershell(script).lower() == "true"
    except (OSError, RuntimeError):
        # Process presence is diagnostic only. Launch verification depends on
        # a freshly observed foreground HWND, so a transient PowerShell probe
        # must not turn an otherwise verified launch into a generic failure.
        return False


def window_exists(target: str) -> bool:
    escaped = target.replace("'", "''")
    script = (
        "$p = Get-Process | Where-Object { "
        f"$_.MainWindowTitle -and $_.MainWindowTitle -match '{escaped}' "
        "}; if ($p) { 'true' } else { 'false' }"
    )
    return run_powershell(script).lower() == "true"


def resolve_app(target: str) -> str:
    normalized = target.strip().lower()
    return APP_ALIASES.get(normalized, target.strip())


def _score_app_candidate(query: str, name: str, path: str) -> int:
    q = query.lower().replace(".exe", "").strip()
    haystack = f"{name} {Path(path).stem} {path}".lower()
    score = 0
    if q and q in haystack:
        score += 80
    for token in [part for part in q.replace("-", " ").replace("_", " ").split() if len(part) > 1]:
        if token in haystack:
            score += 15
    if Path(path).name.lower() == f"{q}.exe":
        score += 40
    if path.lower().endswith(".lnk"):
        score += 8
    return score


def discover_application(target: str) -> dict[str, Any]:
    """Discover an installed application without requiring a dedicated adapter.

    The search order intentionally uses generic Windows discovery locations:
    aliases, PATH, common executable locations, App Paths registry entries,
    Start Menu shortcuts, and common Program Files executables.
    """
    query = target.strip().strip('"')
    resolved_alias = resolve_app(query)
    candidates: list[dict[str, Any]] = []

    def add(path: str | None, name: str, source: str) -> None:
        if not path:
            return
        clean = str(path).strip().strip('"')
        if not clean:
            return
        score = _score_app_candidate(query, name, clean)
        if score <= 0 and source not in {"alias", "path", "common_path"}:
            return
        candidates.append({
            "name": name,
            "path": clean,
            "source": source,
            "score": score + (20 if source == "alias" else 0),
        })

    direct = resolve_executable(resolved_alias)
    add(direct or (resolved_alias if Path(resolved_alias).exists() else None), resolved_alias, "alias")
    if direct:
        return {"query": query, "ok": True, "best": candidates[0], "candidates": candidates,
                "method": "resolved_alias_or_path"}

    # App Paths registry exposes many GUI apps that are not on PATH.
    escaped_query = query.replace("'", "''")
    script = r"""
$query = '__QUERY__'
$roots = @(
  'HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths',
  'HKLM:\Software\Microsoft\Windows\CurrentVersion\App Paths',
  'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths'
)
$items = @()
foreach ($root in $roots) {
  if (Test-Path $root) {
    Get-ChildItem $root -ErrorAction SilentlyContinue | ForEach-Object {
      $name = $_.PSChildName
      $value = (Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction SilentlyContinue).'(default)'
      if (-not $value) { $value = (Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction SilentlyContinue).'(Default)' }
      if ($name -match [regex]::Escape($query) -or $value -match [regex]::Escape($query)) {
        $items += [pscustomobject]@{ name=$name; path=$value; source='app_paths_registry' }
      }
    }
  }
}
$startRoots = @(
  "$env:APPDATA\Microsoft\Windows\Start Menu\Programs",
  "$env:ProgramData\Microsoft\Windows\Start Menu\Programs"
)
foreach ($root in $startRoots) {
  if (Test-Path $root) {
    Get-ChildItem $root -Recurse -Filter *.lnk -ErrorAction SilentlyContinue |
      Where-Object { $_.BaseName -match [regex]::Escape($query) } |
      Select-Object -First 20 |
      ForEach-Object { $items += [pscustomobject]@{ name=$_.BaseName; path=$_.FullName; source='start_menu_shortcut' } }
  }
}
$programRoots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, "$env:LOCALAPPDATA\Programs") | Where-Object { $_ -and (Test-Path $_) }
foreach ($root in $programRoots) {
  Get-ChildItem $root -Recurse -Filter *.exe -ErrorAction SilentlyContinue |
    Where-Object { $_.BaseName -match [regex]::Escape($query) -or $_.DirectoryName -match [regex]::Escape($query) } |
    Select-Object -First 30 |
    ForEach-Object { $items += [pscustomobject]@{ name=$_.BaseName; path=$_.FullName; source='program_files_scan' } }
}
$items | ConvertTo-Json -Compress
""".replace("__QUERY__", escaped_query)
    try:
        output = run_powershell(script)
        payload = json.loads(output) if output else []
        if isinstance(payload, dict):
            payload = [payload]
        for item in payload if isinstance(payload, list) else []:
            add(str(item.get("path") or ""), str(item.get("name") or query), str(item.get("source") or "windows_discovery"))
    except Exception:
        pass

    # De-duplicate and choose the strongest candidate.
    unique: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        key = str(candidate.get("path") or "").lower()
        if key and (key not in unique or int(candidate.get("score") or 0) > int(unique[key].get("score") or 0)):
            unique[key] = candidate
    ranked = sorted(unique.values(), key=lambda item: int(item.get("score") or 0), reverse=True)
    best = ranked[0] if ranked else None
    return {
        "query": query,
        "ok": bool(best),
        "best": best,
        "candidates": ranked[:8],
        "method": "alias_path_registry_start_menu_program_files",
    }


def resolve_executable(executable: str) -> str | None:
    candidate = executable.strip().strip('"')
    if not candidate:
        return None
    if Path(candidate).exists():
        return candidate
    found = shutil.which(candidate)
    if found:
        return found
    for common in COMMON_EXECUTABLE_PATHS.get(Path(candidate).name.lower(), []):
        if Path(common).exists():
            return common
    return None


def browser_candidates(browser: str) -> list[str]:
    requested = BROWSER_ALIASES.get(browser.strip().lower(), browser.strip() or "msedge.exe")
    candidates = [requested]
    if Path(requested).name.lower() != "msedge.exe":
        candidates.append("msedge.exe")
    if Path(requested).name.lower() != "chrome.exe":
        candidates.append("chrome.exe")
    return candidates


def process_name_for_target(target: str) -> str:
    executable = resolve_app(target)
    if not resolve_executable(executable) and not Path(executable).exists():
        try:
            discovery = discover_application(target)
            best = discovery.get("best") if isinstance(discovery.get("best"), dict) else None
            if best and best.get("path"):
                executable = str(best.get("path"))
        except Exception:
            pass
    return Path(executable).stem


def focus_window(target: str, native_handle: int | None = None) -> dict[str, Any]:
    try:
        import ctypes
        import uiautomation as auto
        query = target.strip().casefold()
        process_query = Path(APP_ALIASES.get(query, query)).stem.casefold()
        if native_handle is not None:
            # A caller that retained a HWND has a stronger identity than a
            # repeated document title. Resolve that exact Win32 window before
            # consulting the UIA root, whose children can lag during Paint
            # startup and make identical untitled documents look ambiguous.
            record = _win32_window_record(int(native_handle))
            if not record.get('ok'):
                raise ValueError('The requested window handle is no longer valid.')
            if query and not (
                query in str(record.get('title') or '').casefold()
                or process_query == str(record.get('process') or '').casefold()
            ):
                raise ValueError('The requested window handle does not match the target application.')
            activation = activate_visible_window(int(native_handle))
            return {
                'ok': bool(activation.get('ok')),
                'action': 'window.focus',
                'target': target,
                'title': record.get('title'),
                'verification': activation.get('verification', {
                    'verified': False, 'reason': activation.get('reason', 'window activation failed'),
                }),
            }
        windows = []
        for w in auto.GetRootControl().GetChildren():
            if native_handle is not None and w.NativeWindowHandle != native_handle:
                continue
            record = _win32_window_record(w.NativeWindowHandle) if query not in str(w.Name).casefold() else {}
            if query and (query in str(w.Name).casefold() or process_query == str(record.get('process') or '').casefold()):
                windows.append(w)
        if len(windows) > 1 and native_handle is None:
            foreground = active_window_snapshot().get('native_handle')
            active_matches = [w for w in windows if w.NativeWindowHandle == foreground]
            if len(active_matches) == 1:
                windows = active_matches
        if len(windows) != 1:
            raise ValueError("Target window is missing or ambiguous; specify its full title.")
        if os.name == 'nt':
            try:
                _hDesk = ctypes.windll.user32.OpenDesktopW('Default', 0, False, 0x01FF)
                if _hDesk:
                    ctypes.windll.user32.SetThreadDesktop(_hDesk)
            except Exception:
                pass
        window = windows[0]
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        hwnd = window.NativeWindowHandle
        _assert_input_allowed()
        if user32.GetForegroundWindow() == hwnd:
            return {'ok': True, 'action': 'window.focus', 'target': target,
                    'verification': {'verified': True, 'method': 'foreground_handle_readback'}}
        if user32.IsIconic(ctypes.c_void_p(hwnd)):
            user32.ShowWindow(ctypes.c_void_p(hwnd), 9)
        user32.ShowWindow(ctypes.c_void_p(hwnd), 5)  # SW_SHOW
        user32.BringWindowToTop(ctypes.c_void_p(hwnd))
        user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        try:
            window.SetActive()
        except Exception:
            pass
        time.sleep(0.15)
        if user32.GetForegroundWindow() != hwnd:
            try:
                window.SetFocus()
            except Exception:
                pass
            time.sleep(0.15)
        # A live HWND is not proof that it received focus.  Treating it as
        # such caused later screen captures and pointer actions to target the
        # wrong application while reporting a successful focus operation.
        focused = user32.GetForegroundWindow() == hwnd
        return {"ok": bool(focused), "action": "window.focus", "target": target, "title": window.Name,
                "verification": {"verified": bool(focused), "method": "foreground_handle_readback"}}
    except Exception as exc:
        return {"ok": False, "action": "window.focus", "target": target,
                "verification": {"verified": False, "reason": str(exc)}}


def click_window_center(target: str, native_handle: int | None = None) -> dict[str, Any]:
    marker = ensure_cursor_marker()
    windows = visible_window_candidates(target)
    if native_handle:
        windows = [w for w in windows if w.get("native_handle") == native_handle]
    if len(windows) != 1:
        return {"ok": False, "action": "mouse.click_window_center", "target": target,
                "cursor_marker": marker, "verification": {"verified": False,
                    "reason": "A unique visible target window is required; no click was sent."}}
    window = windows[0]
    focus = activate_visible_window(int(window.get("native_handle") or 0))
    if not focus.get("ok"):
        return {"ok": False, "action": "mouse.click_window_center", "target": target,
                "cursor_marker": marker, "focus": focus,
                "verification": {"verified": False, "reason": "Target activation failed; no click was sent."}}
    x = int((int(window["left"]) + int(window["right"])) / 2)
    y = int((int(window["top"]) + int(window["bottom"])) / 2)
    click = click_mouse(x, y)
    verified = verified_result = bool(click.get("verification", {}).get("verified"))
    return {
        "ok": verified,
        "action": "mouse.click_window_center",
        "target": target,
        "x": x,
        "y": y,
        "title": window.get("name"),
        "cursor_marker": marker,
        "cursor_after": click.get("cursor_after"),
        "input": click,
        "verification": {
            "verified": verified_result,
            "method": "uia_window_bounds_direct_win32_click_readback",
            "cursor_arrived": click.get("verification", {}).get("cursor_arrived", False),
        },
    }


def window_snapshot(target: str) -> dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "target": target, "reason": "Window observation is unavailable on this platform."}
    query = target.strip().casefold()
    process_query = Path(APP_ALIASES.get(query, query)).stem.casefold()
    if not query:
        return {"ok": False, "target": target, "reason": "A target is required."}
    foreground = active_window_snapshot()
    if foreground.get("ok") and (
        query in str(foreground.get("title") or "").casefold()
        or process_query == str(foreground.get("process") or "").casefold()
    ):
        return foreground
    candidates: list[dict[str, Any]] = []
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def collect(handle: int, _param: int) -> bool:
        if not user32.IsWindowVisible(wintypes.HWND(handle)):
            return True
        record = _win32_window_record(int(handle))
        if record.get("ok") and (
            query in str(record.get("title") or "").casefold()
            or process_query == str(record.get("process") or "").casefold()
        ):
            candidates.append(record)
        return True

    user32.EnumWindows(callback_type(collect), 0)
    if not candidates:
        return {"ok": False, "target": target, "reason": "No visible window matched the target."}
    candidates.sort(key=lambda row: (str(row.get("title") or "").casefold() != query, str(row.get("process") or "").casefold() != query))
    return candidates[0]


def _rect_value(rect: Any, name: str, fallback: int = 0) -> int:
    for key in (name, name.capitalize()):
        value = getattr(rect, key, None)
        if value is not None:
            return int(value)
    return fallback


def _win32_visible_window_candidates(target: str) -> list[dict[str, Any]]:
    """Enumerate visible top-level windows when UI Automation omits one."""
    query = str(target).strip().casefold()
    process_query = Path(APP_ALIASES.get(query, query)).stem.casefold()
    if not query:
        return []
    rows: list[dict[str, Any]] = []
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def collect(handle: int, _param: int) -> bool:
        if not user32.IsWindowVisible(wintypes.HWND(handle)):
            return True
        record = _win32_window_record(int(handle))
        if record.get("ok") and (
            query in str(record.get("title") or "").casefold()
            or process_query == str(record.get("process") or "").casefold()
        ):
            rows.append(record)
        return True

    user32.EnumWindows(callback_type(collect), 0)
    return rows


def visible_window_candidates(target: str) -> list[dict[str, Any]]:
    try:
        import uiautomation as auto  # type: ignore
        query = str(target).strip().casefold()
        process_query = Path(APP_ALIASES.get(query, query)).stem.casefold()
        candidates: list[dict[str, Any]] = []
        for window in auto.GetRootControl().GetChildren():
            name = str(window.Name or "")
            # Keep process identity even when the title itself matched.  It is
            # required to distinguish otherwise identical windows and to make
            # a fresh visual observation traceable to an actual desktop app.
            record = _win32_window_record(window.NativeWindowHandle)
            if window.IsOffscreen or not (query in name.casefold() or process_query == str(record.get('process') or '').casefold()):
                continue
            rect = window.BoundingRectangle
            candidates.append({
                "ok": True,
                "name": name,
                "native_handle": int(window.NativeWindowHandle or 0),
                "process": record.get("process", ""),
                "pid": record.get("pid"),
                "process_started": record.get("process_started"),
                "left": _rect_value(rect, "left"),
                "top": _rect_value(rect, "top"),
                "right": _rect_value(rect, "right"),
                "bottom": _rect_value(rect, "bottom"),
            })
        candidates = [item for item in candidates if item["right"] > item["left"] and item["bottom"] > item["top"]]
        return candidates or _win32_visible_window_candidates(target)
    except Exception:
        try:
            return _win32_visible_window_candidates(target)
        except Exception:
            return []


def activate_visible_window(native_handle: int) -> dict[str, Any]:
    try:
        import uiautomation as auto  # type: ignore
        hwnd = int(native_handle)
        control = auto.ControlFromHandle(hwnd)
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        _assert_input_allowed()
        if user32.IsIconic(ctypes.c_void_p(hwnd)):
            user32.ShowWindow(ctypes.c_void_p(hwnd), 9)
        user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        control.SetActive()
        control.SetFocus()
        time.sleep(0.25)
        foreground = int(user32.GetForegroundWindow() or 0)
        active = active_window_snapshot()
        focused = foreground == hwnd
        return {"ok": focused, "native_handle": hwnd, "foreground_handle": foreground,
                "active_window": active, "verification": {
                    "verified": focused,
                    "method": "exact_foreground_native_handle_readback",
                    "expected_handle": hwnd,
                    "observed_handle": foreground,
                }}
    except Exception as exc:
        return {"ok": False, "native_handle": int(native_handle), "reason": str(exc)}


def visible_controls_with_bounds(target: str, native_handle: int | None = None) -> dict[str, Any]:
    try:
        import uiautomation as auto  # type: ignore
    except Exception as exc:
        return {"ok": False, "controls": [], "verification": {
            "verified": False,
            "reason": "uiautomation is required for visible screen understanding",
            "error": str(exc),
        }}
    query = str(target).strip().casefold()
    try:
        if native_handle:
            candidate = auto.ControlFromHandle(int(native_handle))
            windows = [candidate] if candidate and not candidate.IsOffscreen else []
        else:
            windows = [
                w for w in auto.GetRootControl().GetChildren()
                if (query in str(w.Name).casefold() or (query == "chrome" and "chrome" in str(w.Name).casefold()))
                and not w.IsOffscreen
            ]
    except Exception as exc:
        return {"ok": False, "controls": [], "verification": {
            "verified": False,
            "reason": "Could not inspect desktop accessibility tree",
            "error": str(exc),
        }}
    if not windows:
        return {"ok": False, "controls": [], "verification": {
            "verified": False,
            "reason": f"No visible window matched {target!r}",
        }}
    window = windows[0]
    queue: list[tuple[Any, int]] = [(window, 0)]
    controls: list[dict[str, Any]] = []
    incomplete = False
    deadline = time.monotonic() + 4
    while queue and len(controls) < 800 and time.monotonic() < deadline:
        control, depth = queue.pop(0)
        try:
            if control.IsOffscreen or control.IsPassword:
                continue
            rect = control.BoundingRectangle
            item = {
                "name": str(control.Name or "")[:200],
                "automation_id": str(getattr(control, "AutomationId", "") or "")[:200],
                "process_id": int(getattr(control, "ProcessId", 0) or 0),
                "role": str(control.ControlTypeName or ""),
                "enabled": bool(control.IsEnabled),
                "left": _rect_value(rect, "left"),
                "top": _rect_value(rect, "top"),
                "right": _rect_value(rect, "right"),
                "bottom": _rect_value(rect, "bottom"),
            }
            if item["name"] or item["role"]:
                controls.append(item)
            if depth < 24:
                queue.extend((child, depth + 1) for child in control.GetChildren())
            elif control.GetChildren():
                incomplete = True
        except Exception:
            incomplete = True
            continue
    incomplete = incomplete or bool(queue)
    return {"ok": True, "target": target, "controls": controls, "truncated": incomplete, "verification": {
        "verified": not incomplete,
        "method": "uia_visible_tree_with_bounds",
    }}


def _calculator_value(expression: str) -> float:
    """Evaluate only Calculator's basic arithmetic grammar for readback comparison."""
    normalized = str(expression or "").replace("×", "*").replace("÷", "/").replace(" ", "")
    if not normalized or len(normalized) > 120 or not re.fullmatch(r"[0-9.()+*/-]+", normalized):
        raise ValueError("Calculator accepts only numbers, decimal points, parentheses, and + - * / operators.")

    def evaluate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            value = float(node.value)
            if not math.isfinite(value):
                raise ValueError("Calculator values must be finite.")
            return value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Add):
                value = left + right
            elif isinstance(node.op, ast.Sub):
                value = left - right
            elif isinstance(node.op, ast.Mult):
                value = left * right
            else:
                if right == 0:
                    raise ValueError("Division by zero is not a Calculator action.")
                value = left / right
            if not math.isfinite(value):
                raise ValueError("Calculator result must be finite.")
            return value
        raise ValueError("Unsupported Calculator expression.")

    try:
        parsed = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Calculator expression is invalid.") from exc
    return evaluate(parsed)


def _calculator_button_expression(expression: str) -> str:
    """Preserve mathematical precedence in Calculator's immediate-execution UI."""
    normalized = str(expression or "").replace("×", "*").replace("÷", "/").replace(" ", "")
    if not normalized or len(normalized) > 120 or not re.fullmatch(r"[0-9.()+*/-]+", normalized):
        raise ValueError("Calculator accepts only numbers, decimal points, parentheses, and + - * / operators.")
    try:
        parsed = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Calculator expression is invalid.") from exc

    symbols = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.UAdd: "+", ast.USub: "-"}

    def render(node: ast.AST) -> str:
        if isinstance(node, ast.Expression):
            return render(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            value = str(node.value)
            if value.endswith(".0"):
                value = value[:-2]
            return value
        if isinstance(node, ast.UnaryOp) and type(node.op) in symbols:
            return "(" + symbols[type(node.op)] + render(node.operand) + ")"
        if isinstance(node, ast.BinOp) and type(node.op) in symbols:
            return "(" + render(node.left) + symbols[type(node.op)] + render(node.right) + ")"
        raise ValueError("Unsupported Calculator expression.")

    rendered = render(parsed)
    if len(rendered) > 180:
        raise ValueError("Calculator expression is too complex for visible button entry.")
    return rendered


def _calculator_button_segments(expression: str, supports_parentheses: bool) -> list[tuple[str, float]]:
    """Create basic Calculator stages when its current mode has no parentheses."""
    expected = _calculator_value(expression)
    if supports_parentheses:
        return [(_calculator_button_expression(expression), expected)]
    normalized = str(expression or "").replace("×", "*").replace("÷", "/").replace(" ", "")
    try:
        parsed = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Calculator expression is invalid.") from exc
    symbols = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}
    segments: list[tuple[str, float]] = []

    def number(value: float) -> str:
        if not math.isfinite(value):
            raise ValueError("Calculator result must be finite.")
        return format(value, ".15g")

    def value(node: ast.AST) -> tuple[str, float]:
        if isinstance(node, ast.Expression):
            return value(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            result = float(node.value)
            return number(result), result
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            text, result = value(node.operand)
            if isinstance(node.op, ast.USub):
                return "-" + text, -result
            return text, result
        if isinstance(node, ast.BinOp) and type(node.op) in symbols:
            left_text, left_value = value(node.left)
            right_text, right_value = value(node.right)
            if isinstance(node.op, ast.Add):
                result = left_value + right_value
            elif isinstance(node.op, ast.Sub):
                result = left_value - right_value
            elif isinstance(node.op, ast.Mult):
                result = left_value * right_value
            else:
                if right_value == 0:
                    raise ValueError("Division by zero is not a Calculator action.")
                result = left_value / right_value
            if not math.isfinite(result):
                raise ValueError("Calculator result must be finite.")
            segments.append((left_text + symbols[type(node.op)] + right_text, result))
            return number(result), result
        raise ValueError("Unsupported Calculator expression.")

    _, calculated = value(parsed)
    if not math.isclose(calculated, expected, rel_tol=1e-12, abs_tol=1e-12):
        raise ValueError("Calculator expression could not be represented safely.")
    return segments


def evaluate_calculator_expression(expression: str, native_handle: int | None = None) -> dict[str, Any]:
    """Press observed Calculator controls and verify the visible display result."""
    try:
        expected = _calculator_value(expression)
    except ValueError as exc:
        return {"ok": False, "action": "calculator.evaluate", "expression": expression,
                "input_sent": False, "verification": {"verified": False, "reason": str(exc)}}

    snapshot = window_snapshot("calculator")
    handle = int(native_handle or snapshot.get("native_handle") or 0)
    if not handle:
        return {"ok": False, "action": "calculator.evaluate", "expression": expression,
                "input_sent": False, "verification": {"verified": False,
                "reason": "Calculator was not observed; no input was sent."}}
    focus = focus_window("calculator", handle)
    if not focus.get("ok"):
        return {"ok": False, "action": "calculator.evaluate", "expression": expression,
                "input_sent": False, "focus": focus, "verification": {"verified": False,
                "reason": "Calculator could not be focused; no input was sent."}}
    try:
        import uiautomation as auto  # type: ignore
        root = auto.ControlFromHandle(handle)
        queue = [root]
        controls: dict[str, Any] = {}
        deadline = time.monotonic() + 4
        while queue and len(controls) < 250 and time.monotonic() < deadline:
            control = queue.pop(0)
            try:
                automation_id = str(getattr(control, "AutomationId", "") or "")
                if automation_id and not control.IsOffscreen and bool(control.IsEnabled):
                    controls.setdefault(automation_id, control)
                queue.extend(control.GetChildren())
            except Exception:
                continue
    except Exception as exc:
        return {"ok": False, "action": "calculator.evaluate", "expression": expression,
                "input_sent": False, "focus": focus, "verification": {"verified": False,
                "reason": f"Calculator accessibility controls are unavailable: {exc}"}}

    button_ids = {
        **{str(index): f"num{index}Button" for index in range(10)},
        ".": "decimalSeparatorButton", "+": "plusButton", "-": "minusButton",
        "*": "multiplyButton", "/": "divideButton", "(": "openParenthesisButton",
        ")": "closeParenthesisButton", "=": "equalButton",
    }
    normalized = str(expression).replace("×", "*").replace("÷", "/").replace(" ", "")
    supports_parentheses = all(button_id in controls for button_id in ("openParenthesisButton", "closeParenthesisButton"))
    try:
        segments = _calculator_button_segments(normalized, supports_parentheses)
    except ValueError as exc:
        return {"ok": False, "action": "calculator.evaluate", "expression": expression,
                "input_sent": False, "focus": focus, "verification": {"verified": False, "reason": str(exc)}}
    needed = [button_ids.get(character, "") for entry, _ in segments for character in entry + "="]
    missing = [button_id for button_id in needed if button_id not in controls]
    if missing:
        return {"ok": False, "action": "calculator.evaluate", "expression": expression,
                "input_sent": False, "focus": focus, "available_controls": sorted(controls),
                "verification": {"verified": False,
                "reason": f"Calculator controls were not observed: {', '.join(sorted(set(missing)))}. No input was sent."}}

    marker = ensure_cursor_marker()
    clear = controls.get("clearButton") or controls.get("clearEntryButton")
    input_sent = False
    try:
        if clear is not None:
            _assert_input_allowed()
            clear.Click()
            time.sleep(0.08)
        stage_results = []
        for entry, stage_expected in segments:
            if clear is not None:
                _assert_input_allowed()
                clear.Click()
                time.sleep(0.08)
            for character in entry + "=":
                _assert_input_allowed()
                controls[button_ids[character]].Click()
                input_sent = True
                time.sleep(0.06)
            time.sleep(0.18)
            stage_observed = visible_controls_with_bounds("calculator", handle)
            stage_display = next((item for item in stage_observed.get("controls", [])
                                  if isinstance(item, dict) and str(item.get("automation_id") or "") == "CalculatorResults"), {})
            stage_text = str(stage_display.get("name") or "")
            stage_matches = re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", stage_text)
            stage_actual = float(stage_matches[-1].replace(",", "")) if stage_matches else None
            stage_verified = stage_actual is not None and math.isclose(stage_actual, stage_expected, rel_tol=1e-9, abs_tol=1e-9)
            stage_results.append({"entry": entry, "expected": stage_expected, "observed": stage_actual,
                                  "display": stage_text, "verified": stage_verified})
            if not stage_verified:
                return {"ok": False, "action": "calculator.evaluate", "expression": normalized,
                        "input_expression": entry, "expected_result": stage_expected,
                        "observed_display": stage_text, "observed_result": stage_actual,
                        "stages": stage_results, "input_sent": input_sent, "cursor_marker": marker,
                        "verification": {"verified": False,
                        "method": "calculator_uia_buttons_and_stage_display_readback",
                        "reason": "Calculator display did not match an arithmetic stage."}}
    except Exception as exc:
        return {"ok": False, "action": "calculator.evaluate", "expression": expression,
                "expected_result": expected, "input_sent": input_sent, "cursor_marker": marker,
                "verification": {"verified": False, "reason": f"Calculator UI input failed: {exc}"}}

    time.sleep(0.25)
    observed = visible_controls_with_bounds("calculator", handle)
    display = next((item for item in observed.get("controls", [])
                    if isinstance(item, dict) and str(item.get("automation_id") or "") == "CalculatorResults"), {})
    display_text = str(display.get("name") or "")
    matches = re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", display_text)
    actual: float | None = None
    if matches:
        try:
            actual = float(matches[-1].replace(",", ""))
        except ValueError:
            actual = None
    verified_display = actual is not None and math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9)
    return {"ok": verified_display, "action": "calculator.evaluate", "expression": normalized,
            "input_expression": "; ".join(entry + "=" for entry, _ in segments), "stages": stage_results,
            "expected_result": expected, "observed_display": display_text, "observed_result": actual,
            "input_sent": input_sent, "cursor_marker": marker,
            "verification": {"verified": verified_display,
            "method": "calculator_uia_buttons_and_display_readback",
            "reason": "Calculator display did not match the requested expression." if not verified_display else ""}}


def select_first_profile(target: str = "chrome", ordinal: int = 1) -> dict[str, Any]:
    candidates = visible_window_candidates(target)
    if not candidates:
        fallback = window_snapshot(target)
        candidates = [fallback] if fallback.get("ok") else []
    selected_window: dict[str, Any] | None = None
    perception_before: dict[str, Any] = {}
    for candidate in candidates:
        perception, _ = _safe_perceive_window(candidate)
        names = [
            str(item.get("name") or "")
            for item in perception.get("ocr", {}).get("elements", [])
            if isinstance(item, dict)
        ]
        if any("who's using chrome" in name.casefold() for name in names):
            selected_window = candidate
            perception_before = perception
            break
    if selected_window is None:
        selected_window = candidates[0] if len(candidates) == 1 else None
        if selected_window is not None:
            perception_before, _ = _safe_perceive_window(selected_window)
    if selected_window is None:
        return {"ok": False, "action": "visual.select_first_profile", "target": target,
                "window_candidates": candidates, "verification": {"verified": False,
                    "reason": "Several Chrome windows exist, but no profile picker was observed; no input was sent."}}
    snapshot = selected_window
    marker = ensure_cursor_marker()
    focus = activate_visible_window(int(snapshot.get("native_handle") or 0)) if snapshot.get("native_handle") else focus_window(target)
    if not focus.get("ok"):
        return {"ok": False, "action": "visual.select_first_profile", "target": target,
                "focus": focus, "verification": {"verified": False, "reason": "The observed profile picker could not be activated."}}
    controls_result = visible_controls_with_bounds(target, int(snapshot.get("native_handle") or 0) or None)
    controls = controls_result.get("controls") if controls_result.get("ok") else []
    names = [str(item.get("name") or "") for item in controls if isinstance(item, dict)]
    ocr_elements = [item for item in perception_before.get("ocr", {}).get("elements", []) if isinstance(item, dict)]
    ocr_names = [str(item.get("name") or "") for item in ocr_elements]
    observed_names = names + ocr_names
    saw_picker = any("who's using chrome" in name.casefold() for name in observed_names) or (
        any(name.casefold() == "add" for name in observed_names)
        and sum(1 for name in observed_names if "gokul" in name.casefold()) >= 1
    )
    if not saw_picker:
        return {"ok": False, "action": "visual.select_first_profile", "target": target,
                "controls": controls_result, "verification": {
                    "verified": False,
                    "reason": "Chrome profile picker was not observed; no account click was sent.",
                }}
    left = int(snapshot.get("left") or 0)
    top = int(snapshot.get("top") or 0)
    right = int(snapshot.get("right") or 0)
    bottom = int(snapshot.get("bottom") or 0)
    width = max(1, right - left)
    height = max(1, bottom - top)
    excluded = ("who's using chrome", "guest mode", "show on startup", "add", "google chrome")
    profile_points: list[tuple[int, int, str, str]] = []
    semantic_cards = []
    for item in controls:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if item.get("role") == "ButtonControl" and name.casefold().startswith("open ") and name.casefold().endswith(" profile"):
            semantic_cards.append(item)
    semantic_cards.sort(key=lambda item: (int(item.get("left") or 0), int(item.get("top") or 0)))
    candidate_elements = [
        {**item, "source": str(item.get("source") or "uia")}
        for item in list(controls) + ocr_elements
        if isinstance(item, dict)
    ]
    for item in candidate_elements:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name or any(part in name.casefold() for part in excluded):
            continue
        item_left = int(item.get("left") or 0)
        item_top = int(item.get("top") or 0)
        item_right = int(item.get("right") or 0)
        item_bottom = int(item.get("bottom") or 0)
        center_x = int((item_left + item_right) / 2)
        center_y = int((item_top + item_bottom) / 2)
        if not (left + width * 0.12 <= center_x <= left + width * 0.84):
            continue
        if not (top + height * 0.35 <= center_y <= top + height * 0.76):
            continue
        if len(name) > 60:
            continue
        profile_points.append((center_x, center_y, name, str(item.get("source") or "uia")))
    if semantic_cards:
        selected_card = semantic_cards[max(0, min(int(ordinal) - 1, len(semantic_cards) - 1))]
        x = int((int(selected_card.get("left") or 0) + int(selected_card.get("right") or 0)) / 2)
        y = int((int(selected_card.get("top") or 0) + int(selected_card.get("bottom") or 0)) / 2)
        clusters = [[point] for point in profile_points]
        selection_method = "observed_semantic_profile_card_bounds_with_fresh_ocr"
    elif profile_points:
        profile_points.sort(key=lambda point: (point[0], point[1]))
        clusters: list[list[tuple[int, int, str, str]]] = []
        for point in profile_points:
            if not clusters or abs(point[0] - int(sum(item[0] for item in clusters[-1]) / len(clusters[-1]))) > width * 0.08:
                clusters.append([point])
            else:
                clusters[-1].append(point)
        selected_cluster = clusters[max(0, min(int(ordinal) - 1, len(clusters) - 1))]
        selected_x = int(sum(point[0] for point in selected_cluster) / len(selected_cluster))
        # Click the body of the card/avatar, not a three-dot menu or text label.
        x = selected_x
        y = int(top + height * 0.59)
        selection_method = "fresh_ocr_uia_profile_picker_leftmost_cluster"
    else:
        # Only reached after the picker was observed through UIA text.
        x = int(left + width * 0.242)
        y = int(top + height * 0.59)
        selection_method = "observed_profile_picker_geometry"
    click = click_mouse(x, y)
    time.sleep(1.0)
    after_controls = visible_controls_with_bounds(target, int(snapshot.get("native_handle") or 0) or None)
    after_names = [str(item.get("name") or "") for item in after_controls.get("controls", []) if isinstance(item, dict)]
    after_candidates = visible_window_candidates(target)
    after_snapshot = next((item for item in after_candidates if item.get("native_handle") == snapshot.get("native_handle")), snapshot)
    perception_after, _ = _safe_perceive_window(after_snapshot)
    after_ocr_names = [
        str(item.get("name") or "")
        for item in perception_after.get("ocr", {}).get("elements", [])
        if isinstance(item, dict)
    ]
    picker_still_visible = any("who's using chrome" in name.casefold() for name in after_names + after_ocr_names)
    verified = bool(click.get("ok")) and not picker_still_visible
    return {
        "ok": verified,
        "action": "visual.select_first_profile",
        "target": target,
        "ordinal": int(ordinal),
        "x": x,
        "y": y,
        "input": click,
        "observed_profile_labels": [point[2] for point in profile_points[:12]],
        "perception": {
            "fresh_frame": bool(perception_before.get("ok")),
            "ocr_available": perception_before.get("ocr", {}).get("available", False),
            "profile_clusters": len(clusters) if profile_points else 0,
        },
        "focus": focus,
        "cursor_marker": marker,
        "verification": {
            "verified": verified,
            "method": selection_method,
            "reason": "Profile picker changed after the click." if verified else "Click was sent, but the Chrome profile picker still appears visible.",
        },
    }


def _action_keywords(command: str) -> list[str]:
    stop = {
        "the", "and", "then", "please", "click", "choose", "select", "open", "press",
        "move", "mouse", "pointer", "cursor", "there", "this", "that", "first", "one",
        "aeris", "screen", "actual", "system", "do", "it", "in", "on", "by", "to",
    }
    requested = re.search(r'\b(?:click|press|tap|select|choose)\s+(.+)', command, re.I)
    if requested:
        command = re.split(r'\s+(?:in|inside|on)\s+(?:the\s+)?(?:calculator|notepad|chrome)\b', requested.group(1), flags=re.I)[0]
    digit_names = dict(zip('0123456789', ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine']))
    command = ' '.join(digit_names.get(word, word) for word in command.split())
    words = [
        word.strip().casefold()
        for word in command.replace('"', " ").replace("'", " ").replace("_", " ").replace("-", " ").split()
    ]
    return [word for word in words if (len(word) > 2 or word.isdigit()) and (word not in stop or word == 'one')][:12]


def _candidate_score(name: str, keywords: list[str], source: str) -> int:
    normalized = " ".join(name.casefold().split())
    if not normalized or not keywords:
        return 0
    score = 0
    for word in keywords:
        if word == normalized:
            score += 120
        elif normalized.startswith(f"{word} ") or normalized.endswith(f" {word}"):
            score += 55
        elif word in normalized:
            score += 25
    return score + (12 if source == "uia" else 0) if score else 0


def _rank_grounded_candidates(command: str, controls: list[dict[str, Any]], ocr: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keywords = _action_keywords(command)
    interactive_roles = {
        "MenuItemControl", "ButtonControl", "TabItemControl", "ListItemControl",
        "CheckBoxControl", "RadioButtonControl", "HyperlinkControl",
    }
    ranked: list[dict[str, Any]] = []
    for raw in controls + ocr:
        item = dict(raw)
        source = str(item.get("source") or "uia")
        if source == "uia" and item.get("role") not in interactive_roles:
            continue
        if not item.get("enabled", True):
            continue
        name = str(item.get("name") or "").strip()
        score = _candidate_score(name, keywords, source)
        if score:
            item.update({"source": source, "score": score})
            ranked.append(item)

    # UIA and OCR frequently describe the same visible control. Keep the stronger
    # semantic candidate for each nearby label instead of reporting false ambiguity.
    distinct: dict[tuple[str, int, int], dict[str, Any]] = {}
    for item in ranked:
        center_x = int((int(item.get("left") or 0) + int(item.get("right") or 0)) / 2)
        center_y = int((int(item.get("top") or 0) + int(item.get("bottom") or 0)) / 2)
        key = (str(item.get("name") or "").casefold(), center_x // 24, center_y // 24)
        previous = distinct.get(key)
        if previous is None or int(item["score"]) > int(previous["score"]):
            distinct[key] = item
    ranked = list(distinct.values())
    ranked.sort(key=lambda item: (
        -int(item.get("score") or 0),
        0 if item.get("source") == "uia" else 1,
        int(item.get("top") or 0),
        int(item.get("left") or 0),
    ))
    return ranked


def _safe_perceive_window(snapshot: dict[str, Any], *, ocr: bool = True) -> tuple[dict[str, Any], Any | None]:
    try:
        if __package__:
            from .screen_perception import perceive_window
        else:
            from screen_perception import perceive_window
        return perceive_window(snapshot, ocr=ocr)
    except Exception as exc:
        return {
            "ok": False,
            "ocr": {"available": False, "elements": [], "word_count": 0, "line_count": 0},
            "error_type": type(exc).__name__,
            "reason": str(exc),
        }, None


def observe_screen_semantics(target: str = "") -> dict[str, Any]:
    focused: dict[str, Any] | None = None
    if target:
        focused = focus_window(target)
        if not focused.get("ok"):
            return {"ok": False, "action": "screen.observe", "target": target, "focus": focused,
                    "verification": {"verified": False, "reason": "Target focus failed; no screen observation was claimed."}}
    active = active_window_snapshot()
    inspect_target = target or str(active.get("title") or active.get("process") or "")
    if not inspect_target:
        return {"ok": False, "action": "screen.observe", "verification": {
            "verified": False, "reason": "No active window could be identified."}}
    snapshot = window_snapshot(inspect_target)
    if not snapshot.get("ok"):
        return {"ok": False, "action": "screen.observe", "target": inspect_target,
                "verification": {"verified": False, "reason": "The active window could not be bounded."}}
    perception, _ = _safe_perceive_window(snapshot)
    controls_result = visible_controls_with_bounds(inspect_target, snapshot.get("native_handle"))
    controls = [item for item in controls_result.get("controls", []) if isinstance(item, dict)]
    ocr = perception.get("ocr", {})
    elements = [item for item in ocr.get("elements", []) if isinstance(item, dict)]
    readable_text: list[str] = []
    seen: set[str] = set()
    for item in elements:
        value = " ".join(str(item.get("name") or "").split())
        key = value.casefold()
        if not value or key in seen or item.get("role") == "OcrLine":
            continue
        seen.add(key)
        readable_text.append(value)
    verified_observation = bool(perception.get("ok")) and bool(ocr.get("available"))
    return {
        "ok": verified_observation,
        "action": "screen.observe",
        "target": inspect_target,
        "active_window": active,
        "focus": focused,
        "frame": {
            "width": perception.get("width"),
            "height": perception.get("height"),
            "fingerprint": perception.get("fingerprint"),
            "bounds": perception.get("bounds"),
        },
        "visible_text": readable_text[:120],
        "uia_controls": controls[:120],
        "perception": {
            "ocr_engine": ocr.get("engine"),
            "ocr_word_count": ocr.get("word_count", 0),
            "ocr_line_count": ocr.get("line_count", 0),
            "uia_control_count": len(controls),
        },
        "verification": {
            "verified": verified_observation,
            "method": "fresh_window_capture_tesseract_bounds_and_uia",
            "reason": "Fresh window pixels were captured and OCR was executed." if verified_observation else "Fresh screen OCR is unavailable.",
        },
    }


def _ocr_target_is_current(snapshot: dict[str, Any], selected: dict[str, Any]) -> bool:
    keys = ("native_handle", "pid", "process_started", "left", "top", "right", "bottom")
    def same_window():
        current = active_window_snapshot()
        return current.get("ok") is True and all(snapshot.get(key) is not None and current.get(key) == snapshot[key] for key in keys)
    if not same_window():
        return False
    fresh, _ = _safe_perceive_window(snapshot)
    if fresh.get("ok") is not True:
        return False
    matches = [item for item in fresh.get("ocr", {}).get("elements", [])
               if str(item.get("name", "")).casefold() == str(selected.get("name", "")).casefold()
               and all(key in item and key in selected and abs(float(item[key]) - float(selected[key])) <= 1
                       for key in ("left", "top", "right", "bottom"))]
    return bool(matches) and same_window()


def visual_autonomous_action(command: str, target: str = "", native_handle: int | None = None) -> dict[str, Any]:
    progress = []
    for ordinal in range(4):
        result = _visual_action_step(command, target, native_handle)
        grounding = result.get('grounding_model') or {}
        progress.append({'step': ordinal + 1, 'verified': verified(result),
                         'provider': grounding.get('provider'), 'method': (result.get('verification') or {}).get('method'),
                         'input_sent': result.get('input_sent')})
        if not verified(result) or grounding.get('final_step', True):
            return {**result, 'substeps': progress}
        if (result.get('verification') or {}).get('already_satisfied'):
            break
    return {**result, 'ok': False, 'substeps': progress, 'verification': {
        'verified': False, 'reason': 'The bounded action plan has unfinished steps; inspect the checkpoint before continuing.',
        'error_type': 'INCOMPLETE_UI_GOAL'}}


def _visual_action_step(command: str, target: str = "", native_handle: int | None = None) -> dict[str, Any]:
    if __package__:
        from .screen_planner import PROTECTED
    else:
        from screen_planner import PROTECTED
    if PROTECTED.search(command):
        return {"ok": False, "input_sent": False, "action": "visual.autonomous",
                "verification": {"verified": False, "error_type": "CONFIRMATION_REQUIRED"}}
    before = observe_desktop("visual_autonomous_before")
    focused: dict[str, Any] | None = None
    if target:
        focused = focus_window(target, native_handle) if native_handle else focus_window(target)
        if not focused.get("ok"):
            return {"ok": False, "action": "visual.autonomous", "focus": focused,
                    "verification": {"verified": False, "reason": "Target focus failed; no input sent."}}
    active = active_window_snapshot()
    inspect_target = target or str(active.get("title") or active.get("process") or "")
    if not inspect_target:
        return {
            "ok": False,
            "action": "visual.autonomous",
            "command": command,
            "verification": {"verified": False, "reason": "No active or target window could be identified."},
            "observation": before,
        }
    snapshot = window_snapshot(inspect_target)
    if not snapshot.get("ok"):
        return {
            "ok": False,
            "action": "visual.autonomous",
            "target": inspect_target,
            "verification": {"verified": False, "reason": "The target window could not be bounded for fresh screen perception."},
        }
    # Capture both accessibility controls and rendered screen text before choosing a
    # target.  Many desktop surfaces (including profile pickers and canvas apps)
    # expose useful labels only in their rendered pixels.
    perception_before, frame_before = _safe_perceive_window(snapshot, ocr=True)
    controls_result = visible_controls_with_bounds(inspect_target, snapshot.get("native_handle"))
    controls = [item for item in controls_result.get("controls", []) if isinstance(item, dict)]
    for item in controls:
        item.setdefault("source", "uia")
    ocr_elements = [
        {**item, "source": str(item.get("source") or "ocr")}
        for item in perception_before.get("ocr", {}).get("elements", [])
        if isinstance(item, dict)
    ]
    keywords_for_action = _action_keywords(command)
    candidates = _rank_grounded_candidates(command, controls, ocr_elements)
    model_grounding = None
    if (controls or ocr_elements) and perception_before.get('ok'):
        try:
            if __package__:
                from .screen_planner import propose_control
            else:
                from screen_planner import propose_control
            model_grounding = asyncio.run(propose_control(command, str(snapshot.get('process') or target),
                str(perception_before.get('fingerprint') or ''), controls + ocr_elements, RUNTIME_DIRECTORY / 'providers',
                frame=frame_before, frame_bounds=snapshot, application_identity=str(snapshot.get('binary_identity') or '')))
            if model_grounding.get('status') == 'PROPOSED':
                candidates = [model_grounding['control']]
        except Exception as exc:
            model_grounding = {'status': 'MODEL_GROUNDING_FAILED', 'error_type': type(exc).__name__}
    if not candidates:
        perception_before, frame_before = _safe_perceive_window(snapshot)
        ocr_elements = [
            {**item, "source": str(item.get("source") or "ocr")}
            for item in perception_before.get("ocr", {}).get("elements", [])
            if isinstance(item, dict)
        ]
        candidates = _rank_grounded_candidates(command, controls, ocr_elements)
    if not candidates and perception_before.get("ok") and model_grounding is None:
        try:
            if __package__:
                from .screen_planner import propose_control
            else:
                from screen_planner import propose_control
            model_grounding = asyncio.run(propose_control(command, str(snapshot.get("process") or target),
                str(perception_before.get("fingerprint") or before.get("observation_id") or ""), controls + ocr_elements,
                RUNTIME_DIRECTORY / "providers", frame=frame_before, frame_bounds=snapshot))
            if model_grounding.get("status") == "PROPOSED":
                candidates = [model_grounding["control"]]
        except Exception as exc:
            model_grounding = {"status": "MODEL_GROUNDING_FAILED", "error_type": type(exc).__name__}
    if not candidates:
        return {
            "ok": False,
            "action": "visual.autonomous",
            "target": inspect_target,
            "command": command,
            "focus": focused,
            "keywords": keywords_for_action,
            "grounding_model": model_grounding,
            "perception": {
                "fresh_frame": bool(perception_before.get("ok")),
                "frame_fingerprint": perception_before.get("fingerprint"),
                "uia_control_count": len(controls),
                "ocr_available": perception_before.get("ocr", {}).get("available", False),
                "ocr_word_count": perception_before.get("ocr", {}).get("word_count", 0),
                "ocr_line_count": perception_before.get("ocr", {}).get("line_count", 0),
            },
            "verification": {
                "verified": False,
                "reason": "No matching UI control or OCR-bounded screen text was found. AERIS did not send a blind click.",
            },
        }
    selected = candidates[0]
    digit = re.fullmatch(r'num([0-9])Button', str(selected.get('automation_id') or ''))
    outputs = [c for c in controls if c.get('automation_id') == 'CalculatorResults' and c.get('name') == 'Display is 0']
    if digit and len(outputs) == 1:
        selected['expect_label'] = {'name': 'Display is ' + digit.group(1), 'automation_id': 'CalculatorResults'}
    tied = [item for item in candidates if item["score"] == selected["score"]]
    ordinal_match = next((index for word, index in (("first", 0), ("second", 1), ("third", 2)) if word in command.casefold()), None)
    if len(tied) > 1 and ordinal_match is not None:
        tied.sort(key=lambda item: (int(item.get("left") or 0), int(item.get("top") or 0)))
        selected = tied[min(ordinal_match, len(tied) - 1)]
    elif len(tied) > 1:
        return {"ok": False, "input_sent": False, "action": "visual.autonomous", "grounding_model": model_grounding, "verification": {
            "verified": False, "reason": "Several controls match equally; no input sent."}}

    if PROTECTED.search(str(selected.get("name") or "")):
        return {"ok": False, "input_sent": False, "action": "visual.autonomous",
                "verification": {"verified": False, "error_type": "CONFIRMATION_REQUIRED"}}

    if selected.get("source") == "ocr":
        expected = str(selected.get("expect_visible") or "").strip()
        def expected_count(inspection):
            if inspection.get("ok") is not True or inspection.get("truncated") is not False:
                return None
            return sum(str(row.get("name") or "").casefold() == expected.casefold()
                       for row in inspection.get("controls", []) if row.get("is_password") is not True)
        if expected and expected_count(controls_result) != 0:
            return {"ok": False, "input_sent": False, "action": "visual.autonomous",
                    "verification": {"verified": False, "reason": "A complete baseline with an absent expected control is required."}}
        def fresh_target():
            if not _ocr_target_is_current(snapshot, selected):
                return False
            return not expected or expected_count(visible_controls_with_bounds(inspect_target, snapshot.get("native_handle"))) == 0
        x = int((int(selected.get("left") or 0) + int(selected.get("right") or 0)) / 2)
        y = int((int(selected.get("top") or 0) + int(selected.get("bottom") or 0)) / 2)
        click = click_mouse(x, y, pre_click_check=fresh_target)
        if not click.get("ok"):
            return {
                "ok": False,
                "action": "visual.autonomous",
                "target": inspect_target,
                "selected_control": selected,
                "input": click,
                "input_sent": click.get("input_sent"),
                "verification": {"verified": False, "reason": "The OCR target was observed, but the physical click failed readback."},
            }
        time.sleep(0.8)
        snapshot_after = window_snapshot(inspect_target)
        perception_after, frame_after = _safe_perceive_window(snapshot_after if snapshot_after.get("ok") else snapshot)
        change_score = 0.0
        if frame_before is not None and frame_after is not None:
            if __package__:
                from .screen_perception import visual_change_score
            else:
                from screen_perception import visual_change_score
            change_score = visual_change_score(
                frame_before,
                frame_after,
                ignore_point=(x, y),
                origin=(int(snapshot.get("left") or 0), int(snapshot.get("top") or 0)),
            )
        changed = change_score >= 0.002
        semantic_verified = False
        if expected and snapshot_after.get("ok") is True:
            identity = ("native_handle", "pid", "process_started")
            same_window = all(snapshot.get(key) is not None and snapshot_after.get(key) == snapshot[key] for key in identity)
            if same_window:
                semantic_verified = expected_count(visible_controls_with_bounds(inspect_target, snapshot["native_handle"])) == 1
        return {
            "ok": semantic_verified,
            "input_sent": True,
            "action": "visual.autonomous",
            "target": inspect_target,
            "selected_control": selected,
            "input": click,
            "perception": {
                "source": "fresh_window_screenshot_ocr",
                "before_fingerprint": perception_before.get("fingerprint"),
                "after_fingerprint": perception_after.get("fingerprint"),
                "change_score_excluding_cursor": change_score,
            },
            "before": before,
            "after": observe_desktop("visual_autonomous_after"),
            "verification": {
                "verified": semantic_verified,
                "method": "ocr_bounds_click_uia_postcondition" if semantic_verified else "ocr_bounds_click_pending_semantic_postcondition",
                "screen_changed": changed,
                "reason": "Expected control became uniquely visible in the same observed window." if semantic_verified else "The OCR-bounded target was clicked, but the intended application state has not been verified.",
            },
        }

    if __package__:
        from .visible_controls import VisibleControls
    else:
        from visible_controls import VisibleControls
    journal = EdgeJournal(RUNTIME_DIRECTORY / "runtime.sqlite3")
    attempts = []
    profile = {"status": "UNAVAILABLE"}
    if __package__:
        from .backend.computer.application_profiles import ApplicationProfiles, control_identity
        from .backend.computer.windows_identity import observed_hosted_scope
    else:
        from backend.computer.application_profiles import ApplicationProfiles, control_identity
        from backend.computer.windows_identity import observed_hosted_scope
    profiles = None
    try:
        snapshot = {**snapshot, **(observed_hosted_scope(snapshot, controls_result) or {})}
        profiles = ApplicationProfiles(RUNTIME_DIRECTORY / "application_profiles.sqlite3")
        profile = profiles.observe(snapshot, controls_result)
    except (ValueError, OSError, sqlite3.Error) as exc:
        profile["error_type"] = type(exc).__name__
    finally:
        if profiles:
            profiles.close()
    rank_target = profile.get("application_id", inspect_target)
    rank_control = control_identity(selected) if profile.get("application_id") else selected["name"]
    try:
        # The planner breaks ties. Observed outcomes outrank a new suggestion.
        available = ["pointer", "invoke"]
        if selected.get("preferred_method") == "invoke":
            available.reverse()
        methods = journal.rank_methods(rank_target, rank_control, available)
        if any(word in command.casefold() for word in ("mouse", "pointer", "cursor")):
            methods = ["pointer"]
        for method in methods:
            started = time.monotonic()
            try:
                outcome = VisibleControls(input_check=_assert_input_allowed).activate(inspect_target, selected["name"], method=method,
                    role=selected.get("role", ""), expect_visible=selected.get("expect_visible", ""),
                    expect_value=selected.get("expect_value"),
                    expect_label=selected.get("expect_label"),
                    **({'expect_closed': True} if selected.get('expect_closed') else {}),
                    native_handle=snapshot.get("native_handle"), process_id=snapshot.get("pid"),
                    observed_bounds={key: selected[key] for key in ("left", "top", "right", "bottom")}
                        if all(key in selected for key in ("left", "top", "right", "bottom")) else None)
            except Exception as exc:
                # An exception can occur after activation, during verification.
                outcome = {"ok": False, "input_sent": None, "verification": {
                    "verified": False, "reason": str(exc)}}
            journal.record_method(rank_target, rank_control, method, verified(outcome), time.monotonic() - started)
            attempts.append({"method": method, **outcome})
            if verified(outcome) or outcome.get("input_sent") is not False:
                break
        if verified(outcome) and model_grounding and model_grounding.get('status') == 'PROPOSED':
            try:
                if __package__:
                    from .screen_planner import remember_control
                else:
                    from screen_planner import remember_control
                remember_control(command, model_grounding, controls, RUNTIME_DIRECTORY / 'providers', True)
            except (OSError, ValueError, sqlite3.Error):
                pass
        return {**outcome, "action": "visual.autonomous", "target": inspect_target,
                "application_profile": profile,
                "grounding_model": model_grounding,
                "selected_control": selected, "attempts": attempts, "before": before,
                "perception": {
                    "source": "uia_with_fresh_screenshot",
                    "frame_fingerprint": perception_before.get("fingerprint"),
                    "ocr_available": perception_before.get("ocr", {}).get("available", False),
                    "ocr_word_count": perception_before.get("ocr", {}).get("word_count", 0),
                },
                "after": observe_desktop("visual_autonomous_after")}
    finally:
        journal.close()


def _set_cursor_position(x: int, y: int) -> bool:
    _assert_input_allowed()
    return bool(ctypes.windll.user32.SetCursorPos(int(x), int(y)))


def _send_left_click() -> bool:
    _assert_input_allowed()
    try:
        ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0)
        ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)
        return True
    except Exception:
        return False


def move_mouse(x: int, y: int) -> dict[str, Any]:
    marker = ensure_cursor_marker()
    cursor_before = cursor_position()
    ok = _set_cursor_position(int(x), int(y))
    time.sleep(0.08)
    cursor = cursor_position()
    arrived = bool(cursor.get("ok")) and abs(int(cursor.get("x") or 0) - int(x)) <= 2 and abs(int(cursor.get("y") or 0) - int(y)) <= 2
    return {
        "ok": ok and arrived,
        "action": "mouse.move",
        "x": int(x),
        "y": int(y),
        "cursor_marker": marker,
        "cursor_before": cursor_before,
        "cursor_after": cursor,
        "verification": {"verified": ok and arrived, "method": "dpi_aware_direct_setcursorpos_readback",
                         "cursor_arrived": arrived, "requested": {"x": int(x), "y": int(y)},
                         "observed": {"x": cursor.get("x"), "y": cursor.get("y")}},
    }


def move_mouse_center() -> dict[str, Any]:
    x = int(ctypes.windll.user32.GetSystemMetrics(0) / 2)
    y = int(ctypes.windll.user32.GetSystemMetrics(1) / 2)
    result = move_mouse(x, y)
    return {**result, "action": "mouse.move_center"}


def click_mouse(x: int | None = None, y: int | None = None, *, pre_click_check=None) -> dict[str, Any]:
    marker = ensure_cursor_marker()
    moved = True
    if x is not None and y is not None:
        moved = _set_cursor_position(int(x), int(y))
        time.sleep(0.1)
    cursor = cursor_position()
    arrived = True
    if x is not None and y is not None:
        arrived = bool(cursor.get("ok")) and abs(int(cursor.get("x") or 0) - int(x)) <= 2 and abs(int(cursor.get("y") or 0) - int(y)) <= 2
    if not moved or not arrived:
        return {"ok": False, "input_sent": False, "action": "mouse.click", "cursor_after": cursor,
                "verification": {"verified": False, "reason": "Cursor did not reach the observed target; click refused."}}
    if pre_click_check is not None:
        try:
            permitted = pre_click_check() is True
        except Exception:
            permitted = False
        if not permitted:
            return {"ok": False, "input_sent": False, "action": "mouse.click",
                    "verification": {"verified": False, "reason": "Target changed before click; capture again."}}
        cursor = cursor_position()
        if x is not None and y is not None and (cursor.get("ok") is not True or abs(int(cursor.get("x", -10000)) - int(x)) > 2 or abs(int(cursor.get("y", -10000)) - int(y)) > 2):
            return {"ok": False, "input_sent": False, "action": "mouse.click",
                    "verification": {"verified": False, "reason": "Cursor moved during target validation; click refused."}}
    ok = _send_left_click()
    time.sleep(0.08)
    return {
        "ok": ok and arrived,
        "input_sent": True,
        "action": "mouse.click",
        "x": x,
        "y": y,
        "cursor_marker": marker,
        "cursor_after": cursor,
        "verification": {"verified": ok and arrived, "method": "dpi_aware_direct_mouse_event_cursor_readback", "cursor_arrived": arrived},
    }


def manage_window(target: str, operation: str, native_handle: int | None = None) -> dict[str, Any]:
    if operation in {"maximize", "minimize", "restore"}:
        try:
            import uiautomation as auto
            query = target.strip().casefold()
            windows = [w for w in auto.GetRootControl().GetChildren()
                       if query and query in str(w.Name).casefold()
                       and (native_handle is None or w.NativeWindowHandle == native_handle)]
            if len(windows) != 1:
                raise ValueError("A unique target window is required; no window was changed.")
            pattern = windows[0].GetWindowPattern()
            expected = {"maximize": 1, "minimize": 2, "restore": 0}[operation]
            _assert_input_allowed()
            pattern.SetWindowVisualState(expected)
            actual = pattern.WindowVisualState
            return {"ok": actual == expected, "action": f"window.{operation}", "target": target,
                    "verification": {"verified": actual == expected, "method": "uia_window_state_readback",
                                     "expected": expected, "observed": actual}}
        except Exception as exc:
            return {"ok": False, "action": f"window.{operation}", "target": target,
                    "verification": {"verified": False, "reason": str(exc)}}
    if operation == "minimize_all":
        script = "(New-Object -ComObject Shell.Application).MinimizeAll(); Start-Sleep -Milliseconds 400; 'true'"
        ok = run_powershell(script).lower() == "true"
        return {
            "ok": ok,
            "action": "window.minimize_all",
            "target": "all_windows",
            "verification": {"verified": ok, "method": "shell_application_minimize_all"},
        }
    if operation == "restore_all":
        script = "(New-Object -ComObject Shell.Application).UndoMinimizeAll(); Start-Sleep -Milliseconds 500; 'true'"
        ok = run_powershell(script).lower() == "true"
        return {
            "ok": ok,
            "action": "window.restore_all",
            "target": "all_windows",
            "verification": {"verified": ok, "method": "shell_application_undo_minimize_all"},
        }
    if operation == "maximize_all":
        script = USER32_HELPER + """
$targets = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.ProcessName -notin @('ShellExperienceHost','StartMenuExperienceHost','SearchHost') }
$changed = @()
foreach ($p in $targets) {
  try {
    [AerisWin32]::ShowWindowAsync($p.MainWindowHandle, 3) | Out-Null
    $changed += ($p.ProcessName + ':' + $p.Id)
  } catch {}
}
Start-Sleep -Milliseconds 400
'true|' + ($changed -join ',')
"""
        output = run_powershell(script)
        ok, changed = (output.split("|", 1) + [""])[:2]
        return {
            "ok": ok.lower() == "true",
            "action": "window.maximize_all",
            "target": "all_windows",
            "changed": [item for item in changed.split(",") if item],
            "verification": {"verified": ok.lower() == "true", "method": "show_window_async_all"},
        }
    if operation == "close_all":
        return close_all_user_windows(force=False)
    escaped = target.replace("'", "''")
    process_name = process_name_for_target(target).replace("'", "''")
    show_map = {"maximize": 3, "minimize": 6, "restore": 9}
    if operation == "close":
      script = (
          f"$p = Get-Process -Name '{process_name}' -ErrorAction SilentlyContinue | Select-Object -First 1; "
          f"if (-not $p) {{ $p = Get-Process | Where-Object {{ $_.MainWindowTitle -match '{escaped}' }} | Select-Object -First 1 }} "
          "if ($p) { $p.CloseMainWindow() | Out-Null; Start-Sleep -Milliseconds 500; 'true|' + $p.ProcessName } else { 'false|' }"
      )
    else:
      show = show_map.get(operation, 9)
      script_template = USER32_HELPER + (
          "$p = Get-Process -Name '__PROCESS_NAME__' -ErrorAction SilentlyContinue | "
          "Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1; "
          "if (-not $p) { $p = Get-Process | Where-Object { $_.MainWindowTitle -match '__ESCAPED__' } | Select-Object -First 1 } "
          "if (-not $p -and '__OPERATION__' -in @('minimize','maximize','restore')) { "
          "  $hwnd = [AerisWin32]::GetForegroundWindow(); "
          "  $p = Get-Process | Where-Object { $_.MainWindowHandle -eq $hwnd } | Select-Object -First 1 "
          "} "
          "if ($p) { [AerisWin32]::ShowWindowAsync($p.MainWindowHandle, __SHOW__) | Out-Null; 'true|' + $p.ProcessName } else { 'false|' }"
      )
      script = (
          script_template
          .replace("__PROCESS_NAME__", process_name)
          .replace("__ESCAPED__", escaped)
          .replace("__OPERATION__", operation)
          .replace("__SHOW__", str(show))
      )
    output = run_powershell(script)
    ok, proc = (output.split("|", 1) + [""])[:2]
    return {
        "ok": ok.lower() == "true",
        "action": f"window.{operation}",
        "target": target,
        "process": proc,
        "verification": {"verified": ok.lower() == "true", "method": "window_management"},
    }


def close_all_user_windows(force: bool = False) -> dict[str, Any]:
    current_pid = os.getpid()
    excluded = [
        "System", "Idle", "Registry", "smss", "csrss", "wininit", "services", "lsass",
        "svchost", "fontdrvhost", "dwm", "winlogon", "explorer", "ShellExperienceHost",
        "StartMenuExperienceHost", "SearchHost", "RuntimeBroker", "conhost", "cmd",
        "powershell", "pwsh", "WindowsTerminal", "python", "pythonw",
    ]
    excluded_literal = "@(" + ",".join("'" + item.replace("'", "''") + "'" for item in excluded) + ")"
    force_switch = "-Force" if force else ""
    script = f"""
$excluded = {excluded_literal}
$currentPid = {int(current_pid)}
$targets = Get-Process | Where-Object {{
  $_.MainWindowHandle -ne 0 -and
  $_.Id -ne $currentPid -and
  ($excluded -notcontains $_.ProcessName)
}}
$closed = @()
$failed = @()
foreach ($p in $targets) {{
  try {{
    $closed += ($p.ProcessName + ':' + $p.Id)
    $null = $p.CloseMainWindow()
  }} catch {{
    $failed += ($p.ProcessName + ':' + $p.Id)
  }}
}}
Start-Sleep -Milliseconds 1200
if ('{force_switch}' -eq '-Force') {{
  foreach ($p in $targets) {{
    try {{
      $live = Get-Process -Id $p.Id -ErrorAction SilentlyContinue
      if ($live -and $live.MainWindowHandle -ne 0) {{
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
      }}
    }} catch {{}}
  }}
}}
[Console]::WriteLine((@{{ closed=$closed; failed=$failed; force={'true' if force else 'false'} }} | ConvertTo-Json -Compress))
"""
    output = run_powershell(script)
    try:
        payload = json.loads(output or "{}")
    except Exception:
        payload = {"closed": [], "failed": [], "raw": output}
    closed = payload.get("closed") or []
    failed = payload.get("failed") or []
    return {
        "ok": True,
        "action": "process.end_user_apps" if force else "window.close_all",
        "target": "visible_user_apps",
        "closed_count": len(closed) if isinstance(closed, list) else 1,
        "failed_count": len(failed) if isinstance(failed, list) else 1,
        "closed": closed,
        "failed": failed,
        "force": force,
        "verification": {
            "verified": True,
            "method": "close_main_window_visible_user_processes",
            "excluded_agent_and_system_processes": True,
        },
    }


def power_operation(operation: str) -> dict[str, Any]:
    op = operation.strip().lower()
    commands: dict[str, list[str]] = {
        "shutdown": ["shutdown.exe", "/s", "/t", "5", "/c", "AERIS confirmed shutdown"],
        "restart": ["shutdown.exe", "/r", "/t", "5", "/c", "AERIS confirmed restart"],
        "logoff": ["shutdown.exe", "/l"],
    }
    try:
        if op in commands:
            _assert_input_allowed()
            subprocess.Popen(commands[op], shell=False)
            method = "shutdown_exe"
        elif op in {"sleep", "hibernate"}:
            hibernate_flag = "$true" if op == "hibernate" else "$false"
            script = (
                "Add-Type -TypeDefinition @'\n"
                "using System;\n"
                "using System.Runtime.InteropServices;\n"
                "public static class AerisPower {\n"
                "  [DllImport(\"powrprof.dll\", SetLastError=true)]\n"
                "  public static extern bool SetSuspendState(bool hibernate, bool forceCritical, bool disableWakeEvent);\n"
                "}\n"
                "'@; "
                f"[AerisPower]::SetSuspendState({hibernate_flag}, $true, $false) | Out-Null; "
                "'true'"
            )
            ok = run_powershell(script).lower() == "true"
            return {
                "ok": ok,
                "action": "system.power",
                "operation": op,
                "verification": {"verified": ok, "method": "powrprof_set_suspend_state", "hibernate": op == "hibernate"},
            }
        else:
            return {
                "ok": False,
                "action": "system.power",
                "operation": op,
                "verification": {"verified": False, "reason": f"Unsupported power operation: {op}"},
            }
        return {
            "ok": True,
            "action": "system.power",
            "operation": op,
            "verification": {"verified": True, "method": method, "delay_seconds": 5 if op in {"shutdown", "restart"} else 0},
        }
    except Exception as exc:
        return {
            "ok": False,
            "action": "system.power",
            "operation": op,
            "verification": {
                "verified": False,
                "reason": "Power command failed",
                "error_type": type(exc).__name__,
                "error": str(exc),
            },
        }


def confirmation_required(target: str) -> dict[str, Any]:
    return {
        "ok": True,
        "action": "system.confirmation_required",
        "target": target,
        "message": f"Confirmation required. Send 'confirm {target}' to run this power command.",
        "verification": {"verified": True, "method": "safety_gate_no_operation"},
    }


def open_application(target: str) -> dict[str, Any]:
    normalized = target.strip().lower()
    if normalized in WEB_APP_URLS:
        result = open_url(WEB_APP_URLS[normalized], "chrome")
        result["action"] = "application.open"
        result["target"] = target
        result["resolved_as"] = "web_app"
        return result
    discovery = discover_application(target)
    best = discovery.get("best") if isinstance(discovery.get("best"), dict) else None
    executable = str(best.get("path") if best else resolve_app(target))
    resolved = executable if Path(executable).exists() else resolve_executable(executable)
    launch_target = resolved or executable
    before_handles = {int(w["native_handle"]) for w in visible_window_candidates(target)}
    try:
        _assert_input_allowed()
        if Path(launch_target).suffix.casefold() == ".lnk" and Path(launch_target).is_file():
            os.startfile(launch_target)
        else:
            subprocess.Popen([launch_target], shell=False)
    except FileNotFoundError as exc:
        return {
            "ok": False,
            "action": "application.open",
            "target": target,
            "executable": executable,
            "discovery": discovery,
            "verification": {
                "verified": False,
                "reason": f"Application not discovered or executable not found: {target}",
                "error": str(exc),
            },
        }
    # Modern packaged applications can create their top-level UI after their
    # launcher process returns. Poll for a uniquely observed window instead of
    # treating a fixed sleep as evidence that no safe target exists.
    deadline = time.monotonic() + 6.0
    windows: list[dict[str, Any]] = []
    selected: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        windows = visible_window_candidates(target)
        new_windows = [w for w in windows if int(w["native_handle"]) not in before_handles]
        selected = (new_windows[0] if len(new_windows) == 1 else
                    windows[0] if not new_windows and len(windows) == 1 else None)
        if selected:
            break
        time.sleep(0.25)
    proc_ok = process_exists(resolved or executable)
    handle = int(selected["native_handle"]) if selected else None
    focus = focus_window(target, handle) if handle else None
    verified = bool(selected and focus and focus.get("verification", {}).get("verified"))
    return {
        "ok": verified,
        "action": "application.open",
        "target": target,
        "executable": resolved or executable,
        "discovery": discovery,
        "window_handle": handle,
        "focus": focus,
        "verification": {
            "verified": verified,
            "process_exists": proc_ok,
            "window_exists": bool(selected),
            "method": "launched_window_handle_and_foreground_readback",
            **({"reason": "Launch did not identify a unique window; no later input is safe."} if not verified else {}),
        },
    }


def open_recent_file(extension: str, directory: str = "downloads") -> dict[str, Any]:
    ext = extension.strip().lower().lstrip(".")
    if not ext or not ext.replace("_", "").isalnum():
        return {
            "ok": False,
            "action": "file.open_recent",
            "extension": extension,
            "verification": {"verified": False, "reason": "Invalid file extension"},
        }
    base_map = {
        "downloads": Path.home() / "Downloads",
        "documents": Path.home() / "Documents",
        "desktop": Path.home() / "Desktop",
    }
    base = base_map.get(directory.strip().lower(), Path.home() / "Downloads")
    if not base.exists():
        return {
            "ok": False,
            "action": "file.open_recent",
            "extension": ext,
            "directory": str(base),
            "verification": {"verified": False, "reason": "Directory does not exist"},
        }
    matches = sorted(base.rglob(f"*.{ext}"), key=lambda item: item.stat().st_mtime, reverse=True)
    if not matches:
        return {
            "ok": False,
            "action": "file.open_recent",
            "extension": ext,
            "directory": str(base),
            "verification": {"verified": False, "reason": f"No .{ext} files found"},
        }
    selected = matches[0]
    try:
        os.startfile(str(selected))  # type: ignore[attr-defined]
    except Exception as exc:
        return {
            "ok": False,
            "action": "file.open_recent",
            "extension": ext,
            "path": str(selected),
            "verification": {
                "verified": False,
                "reason": "File open failed",
                "error_type": type(exc).__name__,
                "error": str(exc),
            },
        }
    time.sleep(2.0)
    return {
        "ok": True,
        "action": "file.open_recent",
        "extension": ext,
        "directory": str(base),
        "path": str(selected),
        "verification": {"verified": True, "method": "os_startfile_latest_modified"},
    }


def find_recent_file(file_types: list[str], directory: str = "downloads") -> dict[str, Any]:
    clean_exts = [str(item).strip().lower().lstrip(".") for item in file_types if str(item).strip()]
    clean_exts = [item for item in clean_exts if item.replace("_", "").isalnum()]
    roots = [
        Path.home() / "Downloads",
        Path.home() / "Desktop",
        Path.home() / "Documents",
    ]
    candidates: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for ext in clean_exts:
            candidates.extend(root.glob(f"*.{ext}"))
    if not candidates:
        return {
            "ok": False,
            "action": "file.find_recent",
            "file_types": clean_exts,
            "verification": {"verified": False, "reason": "No matching recent file found in Downloads, Desktop, or Documents"},
        }
    selected = max(candidates, key=lambda path: path.stat().st_mtime)
    return {
        "ok": True,
        "action": "file.find_recent",
        "path": str(selected),
        "name": selected.name,
        "extension": selected.suffix.lstrip(".").lower(),
        "modified_at": selected.stat().st_mtime,
        "verification": {"verified": True, "method": "recent_file_scan"},
    }


def resolve_capability_action(action: dict[str, Any]) -> dict[str, Any]:
    capability = str(action.get("capability") or "").strip().lower()
    spec = CAPABILITY_CANDIDATES.get(capability, {})
    candidate_apps = action.get("candidate_apps") if isinstance(action.get("candidate_apps"), list) else spec.get("apps", [])
    file_types = action.get("file_types") if isinstance(action.get("file_types"), list) else spec.get("file_types", [])
    goal = str(action.get("goal") or "")

    discoveries: list[dict[str, Any]] = []
    selected: dict[str, Any] | None = None
    for app_name in [str(item) for item in candidate_apps]:
        discovery = discover_application(app_name)
        discoveries.append({"app": app_name, **discovery})
        if discovery.get("ok") and not selected:
            selected = {"app": app_name, "discovery": discovery}

    artifact = find_recent_file([str(item) for item in file_types]) if action.get("needs_artifact") else {
        "ok": True,
        "action": "file.find_recent",
        "verification": {"verified": True, "method": "not_required"},
    }

    if selected:
        app_name = str(selected["app"])
        launch = open_application(app_name)
        steps = [launch]
        if artifact.get("ok") and artifact.get("path"):
            steps.append({
                "ok": True,
                "action": "capability.artifact_selected",
                "target": artifact.get("path"),
                "verification": {"verified": True, "method": "recent_artifact_selected"},
            })
        return {
            "ok": bool(launch.get("ok")),
            "action": "capability.resolve",
            "capability": capability,
            "goal": goal,
            "selected_app": app_name,
            "selected_artifact": artifact if artifact.get("ok") else None,
            "discoveries": discoveries,
            "steps": steps,
            "next_state": "READY_FOR_APP_OPERATION" if launch.get("ok") else "APP_LAUNCH_FAILED",
            "message": f"Found {app_name} for {capability}. I opened it and prepared the task path.",
            "verification": {
                "verified": bool(launch.get("ok")),
                "method": "capability_graph_application_discovery",
            },
        }

    install_candidates = spec.get("install_candidates", [])
    return {
        "ok": True,
        "action": "capability.resolve",
        "capability": capability,
        "goal": goal,
        "selected_app": None,
        "selected_artifact": artifact if artifact.get("ok") else None,
        "discoveries": discoveries,
        "next_state": "APPROVAL_REQUIRED_FOR_INSTALL" if install_candidates else "CAPABILITY_MISSING",
        "install_proposal": {
            "required": bool(install_candidates),
            "candidates": install_candidates,
            "permission_required": True,
            "message": "No installed application was found for this capability. I can install a trusted option only after you approve it.",
        },
        "verification": {
            "verified": True,
            "method": "capability_gap_detected_no_silent_install",
        },
    }


def open_url(url: str, browser: str = "edge") -> dict[str, Any]:
    normalized_url = url.strip()
    if not normalized_url.startswith(("http://", "https://")):
        normalized_url = f"https://{normalized_url}"
    resolved_browser = None
    requested_browser = BROWSER_ALIASES.get(browser.strip().lower(), browser.strip() or "msedge.exe")
    fallback_chain: list[str] = []
    for candidate in browser_candidates(browser):
        resolved = resolve_executable(candidate)
        fallback_chain.append(resolved or candidate)
        if resolved:
            resolved_browser = resolved
            break
    _assert_input_allowed()
    if resolved_browser:
        subprocess.Popen([resolved_browser, normalized_url], shell=False)
    else:
        try:
            os.startfile(normalized_url)  # type: ignore[attr-defined]
        except OSError as exc:
            return {
                "ok": False,
                "action": "browser.open_url",
                "target": normalized_url,
                "browser": requested_browser,
                "fallback_chain": fallback_chain,
                "verification": {
                    "verified": False,
                    "reason": "No browser executable was found and default URL open failed",
                    "error": str(exc),
                },
            }
    time.sleep(3.0)
    proc_ok = process_exists(resolved_browser or requested_browser) if resolved_browser else True
    host = urllib.parse.urlparse(normalized_url).netloc or normalized_url
    win_ok = window_exists(host) or proc_ok
    return {
        "ok": proc_ok or win_ok,
        "action": "browser.open_url",
        "target": normalized_url,
        "browser": resolved_browser or "windows-default-browser",
        "requested_browser": requested_browser,
        "fallback_chain": fallback_chain,
        "verification": {
            "verified": proc_ok or win_ok,
            "process_exists": proc_ok,
            "window_exists": win_ok,
            "method": "browser_process_window_observation",
        },
    }


def search_web(query: str, browser: str = "edge") -> dict[str, Any]:
    search_url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(query.strip())
    result = open_url(search_url, browser)
    result["action"] = "browser.search"
    result["query"] = query
    return result


def send_keys(sequence: str, target: str | None = None) -> dict[str, Any]:
    if not target or not target.strip():
        return {'ok': False, 'input_sent': False, 'action': 'keyboard.send_keys',
                'verification': {'verified': False, 'reason': 'A target application is required; no shortcut was sent.'}}
    focus_result = None
    if target:
        try:
            focus_result = focus_window(target)
        except Exception as exc:
            focus_result = {
                "ok": False,
                "action": "window.focus",
                "target": target,
                "verification": {"verified": False, "reason": str(exc)},
            }
    if focus_result.get('ok') is not True or focus_result.get('verification', {}).get('verified') is not True:
        return {'ok': False, 'input_sent': False, 'action': 'keyboard.send_keys', 'focus': focus_result,
                'verification': {'verified': False, 'reason': 'Target focus failed; no shortcut was sent.'}}
    escaped = sequence.replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        f"[System.Windows.Forms.SendKeys]::SendWait('{escaped}')"
    )
    _assert_input_allowed()
    run_powershell(script)
    return {
        "ok": False,
        "status": "UNVERIFIED",
        "input_sent": True,
        "action": "keyboard.send_keys",
        "target": target,
        "sequence": sequence,
        "focus": focus_result,
        "verification": {"verified": False, "method": "shortcut_dispatch_without_postcondition",
                         "reason": "Shortcut was dispatched, but its application outcome was not observed."},
    }


def play_spotify(query: str = "", kind: str = "auto", operation: str = "play") -> dict[str, Any]:
    clean_query = " ".join(query.strip().split())
    operation = (operation or "play").strip().lower()
    kind = (kind or "auto").strip().lower()

    if operation in {"pause", "resume"} and not clean_query:
        return {
            "ok": False,
            "status": "UNCONFIGURED",
            "input_sent": False,
            "action": "spotify.play",
            "operation": operation,
            "query": clean_query,
            "kind": kind,
            "steps": [],
            "verification": {"verified": False, "method": "playback_state_adapter_required",
                             "reason": "Playback state is unavailable; a blind toggle could perform the opposite operation."},
        }

    steps: list[dict[str, Any]] = []
    launched_via = "spotify_app"
    if clean_query:
        spotify_uri = "spotify:search:" + urllib.parse.quote(clean_query, safe="")
        try:
            _assert_input_allowed()
            os.startfile(spotify_uri)  # type: ignore[attr-defined]
            steps.append({
                "ok": True,
                "action": "spotify.open_uri",
                "target": spotify_uri,
                "verification": {"verified": False, "method": "spotify_uri_dispatched_without_readback"},
            })
        except InputBlocked:
            raise
        except Exception as exc:
            launched_via = "spotify_web"
            web_result = open_url("https://open.spotify.com/search/" + urllib.parse.quote(clean_query), "chrome")
            web_result["action"] = "spotify.open_web_search"
            web_result["fallback_reason"] = str(exc)
            steps.append(web_result)
    else:
        app_result = open_application("spotify")
        steps.append(app_result)
        if not app_result.get("ok"):
            launched_via = "spotify_web"
            web_result = open_url("https://open.spotify.com", "chrome")
            web_result["action"] = "spotify.open_web"
            steps.append(web_result)

    time.sleep(3.0)
    focus_result = focus_window("spotify")
    steps.append(focus_result)

    play_attempted = False
    return {
        "ok": False,
        "status": "UNVERIFIED",
        "action": "spotify.play",
        "operation": operation,
        "query": clean_query,
        "kind": kind,
        "launched_via": launched_via,
        "play_attempted": play_attempted,
        "steps": steps,
        "verification": {
            "verified": False,
            "method": "playback_state_adapter_required",
            "note": "Opening Spotify or its search does not prove playback. No blind play shortcut was sent.",
        },
    }


def open_vision_overlay(label: str = "Gokul", hand_control: bool = True) -> dict[str, Any]:
    script_path = Path(__file__).with_name("vision_overlay.py")
    if not script_path.exists():
        return {
            "ok": False,
            "action": "vision.open",
            "target": "camera",
            "verification": {"verified": False, "reason": "vision_overlay.py is missing"},
        }
    args = [sys.executable, str(script_path), "--label", label or "Gokul"]
    if hand_control:
        args.append("--enable-pointer")
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    process = subprocess.Popen(
        args,
        cwd=str(Path(__file__).parent),
        creationflags=creationflags,
        close_fds=True,
    )
    time.sleep(4.0)
    started = process.poll() is None
    return {
        "ok": started,
        "action": "vision.open",
        "target": "camera",
        "pid": process.pid,
        "label": label or "Gokul",
        "hand_control": hand_control,
        "verification": {
            "verified": started,
            "method": "opencv_overlay_process_alive_after_startup",
            "startup_wait_seconds": 4,
            "exit_code": process.poll(),
        },
    }


def capture_screenshot() -> dict[str, Any]:
    try:
        from PIL import ImageGrab  # type: ignore
    except Exception as exc:
        return {
            "ok": False,
            "action": "screenshot.capture",
            "target": "screen",
            "verification": {
                "verified": False,
                "reason": "Pillow ImageGrab is required for screenshots",
                "error": str(exc),
            },
        }
    try:
        image = ImageGrab.grab(all_screens=True)
        width, height = image.size
        max_width = 1280
        if width > max_width:
            next_height = int(height * (max_width / width))
            image = image.resize((max_width, next_height))
            width, height = image.size
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as handle:
            temp_path = handle.name
        image.convert("RGB").save(temp_path, "JPEG", quality=72, optimize=True)
        try:
            encoded = base64.b64encode(Path(temp_path).read_bytes()).decode("ascii")
        finally:
            try:
                Path(temp_path).unlink(missing_ok=True)
            except Exception:
                pass
        return {
            "ok": True,
            "action": "screenshot.capture",
            "target": "screen",
            "image": encoded,
            "width": int(width),
            "height": int(height),
            "summary": f"Desktop screenshot captured at {width}x{height}.",
            "verification": {
                "verified": True,
                "method": "pillow_imagegrab_jpeg_base64",
            },
        }
    except Exception as exc:
        return {
            "ok": False,
            "action": "screenshot.capture",
            "target": "screen",
            "verification": {
                "verified": False,
                "reason": "Screenshot capture failed",
                "error_type": type(exc).__name__,
                "error": str(exc),
            },
        }


def describe_camera(label: str = "Gokul", camera_index: int = 0) -> dict[str, Any]:
    try:
        import cv2  # type: ignore
    except Exception as exc:
        return {
            "ok": False,
            "action": "vision.describe",
            "target": "camera",
            "verification": {
                "verified": False,
                "reason": "OpenCV is required for camera observation",
                "error": str(exc),
            },
        }

    capture = cv2.VideoCapture(int(camera_index), cv2.CAP_DSHOW)
    if not capture.isOpened():
        capture = cv2.VideoCapture(int(camera_index))
    if not capture.isOpened():
        return {
            "ok": False,
            "action": "vision.describe",
            "target": "camera",
            "verification": {
                "verified": False,
                "reason": "Camera could not be opened",
            },
        }

    detections: list[dict[str, Any]] = []
    try:
        for _ in range(5):
            ok, frame = capture.read()
            if ok:
                break
            time.sleep(0.1)
        else:
            frame = None
        if frame is None:
            return {
                "ok": False,
                "action": "vision.describe",
                "target": "camera",
                "verification": {"verified": False, "reason": "Camera opened but no frame was captured"},
            }

        height, width = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        face_cascade_path = getattr(cv2.data, "haarcascades", "") + "haarcascade_frontalface_default.xml"
        face_cascade = cv2.CascadeClassifier(face_cascade_path)
        if not face_cascade.empty():
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(45, 45))
            for (x, y, w, h) in faces[:10]:
                detections.append({
                    "label": "face",
                    "confidence": 0.7,
                    "box": {"x": int(x), "y": int(y), "width": int(w), "height": int(h)},
                })

        try:
            hog = cv2.HOGDescriptor()
            hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            people, weights = hog.detectMultiScale(frame, winStride=(8, 8), padding=(8, 8), scale=1.05)
            for index, (x, y, w, h) in enumerate(people[:10]):
                confidence = float(weights[index]) if index < len(weights) else 0.5
                detections.append({
                    "label": "person",
                    "confidence": round(max(0.0, min(1.0, confidence)), 3),
                    "box": {"x": int(x), "y": int(y), "width": int(w), "height": int(h)},
                })
        except Exception:
            pass

        counts: dict[str, int] = {}
        for detection in detections:
            detection_label = str(detection.get("label") or "object")
            counts[detection_label] = counts.get(detection_label, 0) + 1
        labels = sorted(counts.keys())
        if counts:
            parts = [f"{count} {name}{'' if count == 1 else 's'}" for name, count in sorted(counts.items())]
            summary = f"I can see {', '.join(parts)} in the camera frame."
        else:
            summary = "The camera is open, but I did not detect a face or person in this frame."
        return {
            "ok": True,
            "action": "vision.describe",
            "target": "camera",
            "label": label or "Gokul",
            "summary": summary,
            "labels": labels,
            "counts": counts,
            "detections": detections,
            "frame": {"width": int(width), "height": int(height)},
            "verification": {
                "verified": True,
                "method": "opencv_face_hog_person_detection",
                "object_detection": "basic_face_person",
            },
        }
    finally:
        capture.release()


def open_self_repair_prompt(task: dict[str, Any], failure: dict[str, Any]) -> None:
    if os.environ.get("AERIS_REPAIR_POPUP", "0").lower() not in {"1", "true", "on"}:
        return
    script_path = Path(__file__).with_name("self_repair_prompt.py")
    if not script_path.exists():
        return
    payload = {
        "task_id": task.get("task_id"),
        "command": task.get("command"),
        "failure": failure,
        "project_root": str(Path(__file__).parent),
    }
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as handle:
            json.dump(payload, handle, indent=2)
            payload_path = handle.name
        subprocess.Popen(
            [sys.executable, str(script_path), "--payload", payload_path],
            cwd=str(Path(__file__).parent),
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            close_fds=True,
        )
    except Exception as exc:
        print(f"Self-repair prompt could not be opened: {exc}")


def type_text(text: str, target: str | None = None, click_first: bool = False,
              native_handle: int | None = None) -> dict[str, Any]:
    content = text.strip()
    if not content:
        return {
            "ok": False,
            "action": "keyboard.type",
            "verification": {"verified": False, "reason": "No text provided"},
        }
    focus_result: dict[str, Any] | None = None
    click_result: dict[str, Any] | None = None
    if not target:
        return {"ok": False, "action": "keyboard.type", "verification": {
            "verified": False, "reason": "A target window is required; no text was sent."}}
    if target:
        focus_result = focus_window(target, native_handle)
        if not focus_result.get("ok") or not focus_result.get("verification", {}).get("verified"):
            return {"ok": False, "action": "keyboard.type", "target": target,
                    "focus": focus_result, "verification": {"verified": False,
                    "reason": "Target window could not be focused; no text was sent."}}
        if click_first:
            click_result = click_window_center(target, native_handle)
            if not click_result.get("ok"):
                return {"ok": False, "action": "keyboard.type", "target": target,
                        "click": click_result, "verification": {"verified": False,
                        "reason": "Target click failed; no text was sent."}}
    if __package__:
        from .visible_controls import execute_visible_action
    else:
        from visible_controls import execute_visible_action
    result = execute_visible_action({"type": "ui.append", "target": target, "text": text,
                                     "window_handle": native_handle}, input_check=_assert_input_allowed)
    result.update({"action": "keyboard.type", "focus": focus_result, "click": click_result})
    return result


def new_notepad_tab(native_handle: int | None = None) -> dict[str, Any]:
    focus = focus_window('notepad', native_handle)
    result = {'ok': False, 'action': 'document.new_tab', 'target': 'notepad', 'input_sent': False}
    if not focus.get('ok'):
        return {**result, 'verification': {'verified': False, 'reason': 'Notepad focus could not be verified.'}}
    import uiautomation as auto
    if __package__:
        from .visible_controls import VisibleControls
    else:
        from visible_controls import VisibleControls
    window = auto.GetForegroundControl()
    def total_tabs():
        queue, count, visited = [window], 0, 0
        deadline = time.monotonic() + 2
        while queue and visited < 600 and time.monotonic() < deadline:
            node = queue.pop()
            visited += 1
            count += node.ControlTypeName == 'TabItemControl'
            queue.extend(node.GetChildren())
        return None if queue else count
    before_count = total_tabs()
    nodes, truncated = VisibleControls().controls(window)
    tabs = [node for node in nodes if node.ControlTypeName == 'TabItemControl']
    buttons = [node for node in nodes if node.ControlTypeName == 'ButtonControl' and
               (str(node.AutomationId) == 'AddButton' or str(node.Name).casefold() == 'add new tab')]
    if truncated or not tabs or before_count is None or len(buttons) != 1:
        return {**result, 'verification': {'verified': False, 'reason': 'A unique Add New Tab control was not observed.'}}
    _assert_input_allowed()
    buttons[0].GetInvokePattern().Invoke()
    result['input_sent'] = True
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        count = total_tabs()
        if count == before_count + 1:
            return {**result, 'ok': True, 'verification': {'verified': True,
                    'method': 'uia_tab_count_increased', 'tabs_before': before_count, 'tabs_after': count}}
        time.sleep(0.1)
    return {**result, 'verification': {'verified': False, 'reason': 'No new tab was observed after invocation.', 'error_type': 'UNCERTAIN_EFFECT'}}


def new_notepad_document(native_handle: int | None = None) -> dict[str, Any]:
    focus = focus_window("notepad", native_handle)
    if not focus.get("ok") or not focus.get("verification", {}).get("verified"):
        return {"ok": False, "action": "document.new", "target": "notepad", "focus": focus,
                "verification": {"verified": False, "reason": "Notepad could not be focused; no shortcut was sent."}}

    def blank_untitled() -> bool:
        from uiautomation import GetRootControl
        snapshot = active_window_snapshot()
        if not snapshot.get("ok") or "notepad" not in str(snapshot.get("title", "")).casefold():
            return False
        if native_handle and snapshot.get("native_handle") != native_handle:
            return False
        windows = [w for w in GetRootControl().GetChildren()
                   if w.NativeWindowHandle == snapshot.get("native_handle")]
        if len(windows) != 1:
            return False
        if __package__:
            from .visible_controls import VisibleControls
        else:
            from visible_controls import VisibleControls
        nodes, truncated = VisibleControls().controls(windows[0])
        editors = [c for c in nodes if c is not windows[0] and c.IsEnabled
                   and c.ControlTypeName in {"EditControl", "DocumentControl"}]
        return not truncated and len(editors) == 1 and editors[0].GetValuePattern().Value == ""

    try:
        created = new_notepad_tab(native_handle)
        if created.get('ok') is not True:
            return {**created, 'action': 'document.new'}
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if blank_untitled():
                return {"ok": True, "action": "document.new", "target": "notepad", "input_sent": True,
                        "verification": {"verified": True, "method": "untitled_empty_editor_readback"}}
            time.sleep(0.15)
    except Exception as exc:
        reason = str(exc)
    else:
        reason = "A new empty Notepad document was not observed; do not type into the old tab."
    return {"ok": False, "action": "document.new", "target": "notepad", "input_sent": True,
            "verification": {"verified": False, "reason": reason, "error_type": "UNCERTAIN_EFFECT"}}


def execute_task(task: dict[str, Any]) -> dict[str, Any]:
    task = {**task, "task_id": task.get("task_id") or f"local-{uuid.uuid4()}"}
    try:
        with _input_scope(task), desktop_lease(RUNTIME_DIRECTORY):
            journal = EdgeJournal(RUNTIME_DIRECTORY / "runtime.sqlite3")
            try:
                cached = journal.begin(task)
                if cached is not None:
                    return {**cached, "replayed_from_checkpoint": True}
                result = _execute_task(task, journal)
                journal.finish(task["task_id"], result)
                return result
            finally:
                journal.close()
                stop_cursor_marker()
    except (ResourceBusy, ValueError) as exc:
        return {"task_id": task["task_id"], "ok": False, "status": "FAILED",
                "message": str(exc), "verification": {"verified": False,
                "error_type": type(exc).__name__, "reason": str(exc)}}


def _execute_task(task: dict[str, Any], journal: EdgeJournal) -> dict[str, Any]:
    actions = task.get("actions") if isinstance(task.get("actions"), list) else []
    results: list[dict[str, Any]] = []
    bound_windows: dict[str, int] = {}
    ok = bool(actions)
    repair_prompt_opened = False
    blocked_reason = None
    observation_before = observe_desktop("task_before")
    journal.record_observation(task["task_id"], None, observation_before)
    for ordinal, action in enumerate(actions):
        cloud_url = task.get("_cloud_url")
        if cloud_url:
            try:
                goal_id = task.get("goal_id")
                suffix = "?goal_id=" + urllib.parse.quote(str(goal_id), safe="") if goal_id else ""
                stop_state = get_json(str(cloud_url), "/api/edge/emergency-status" + suffix)
                if type(stop_state.get("active")) is not bool:
                    raise RuntimeError("Cloud emergency-stop status is unavailable or malformed; action was not executed.")
                if stop_state.get("active"):
                    raise RuntimeError("Emergency stop is active")
                if goal_id and stop_state.get("goal_status") != "ACTIVE":
                    blocked_reason = "GOAL_PAUSED" if stop_state.get("goal_status") == "PAUSED" else "GOAL_CANCELLED" if stop_state.get("goal_status") == "CANCELLED" else "GOAL_NOT_ACTIVE"
                    results.append({"ok": False, "action": "goal.preflight", "verification": {
                        "verified": False, "error_type": blocked_reason}})
                    ok = False
                    break
            except RuntimeError as exc:
                results.append({"ok": False, "action": "security.preflight", "verification": {
                    "verified": False, "reason": str(exc)}})
                ok = False
                break
        if not isinstance(action, dict):
            results.append({"ok": False, "action": "invalid", "verification": {"verified": False, "reason": "Action must be an object"}})
            ok = False
            break
        checkpoint = journal.step(task["task_id"], ordinal)
        if checkpoint:
            if checkpoint["status"] == "SUCCESS":
                prior = json.loads(checkpoint["result"])
                if prior.get("action") == "application.open" and prior.get("window_handle"):
                    bound_windows[str(prior.get("target") or "").casefold()] = int(prior["window_handle"])
                results.append(prior)
                continue
            results.append({"ok": False, "action": action.get("type"), "verification": {
                "verified": False, "reason": "Interrupted or failed action requires outcome reconciliation before retry.",
                "error_type": "UNCERTAIN_PREVIOUS_EFFECT"}})
            ok = False
            break
        step_observation = observe_desktop("step_before")
        journal.record_observation(task["task_id"], ordinal, step_observation)
        journal.start_step(task["task_id"], ordinal)
        action_type = str(action.get("type") or "")
        target_name = str(action.get("target") or "")
        bound_handle = bound_windows.get(target_name.casefold())
        saved_window = journal.bound_window(str(task["goal_id"]), target_name) if task.get("goal_id") and target_name else None
        if saved_window and action_type != "application.open":
            current = _win32_window_record(int(saved_window["handle"]))
            if (not current.get("ok") or current.get("pid") != saved_window["pid"]
                    or current.get("process_started") != saved_window["process_started"]):
                result = {"ok": False, "action": action_type, "input_sent": False,
                          "verification": {"verified": False, "error_type": "BOUND_WINDOW_CHANGED",
                                           "reason": "The goal's window identity changed; reopen the target before continuing."}}
                journal.finish_step(task["task_id"], ordinal, result)
                results.append(result)
                ok = False
                break
            bound_handle = int(saved_window["handle"])
        try:
            if action_type in {"ui.inspect", "ui.click", "ui.fill"}:
                if __package__:
                    from .visible_controls import execute_visible_action
                else:
                    from visible_controls import execute_visible_action
                result = execute_visible_action({**action, "window_handle": bound_handle}, input_check=_assert_input_allowed)
            elif action_type == "application.open":
                result = open_application(str(action.get("target") or ""))
                if result.get("ok") and result.get("window_handle"):
                    bound_windows[target_name.casefold()] = int(result["window_handle"])
                    if task.get("goal_id"):
                        journal.bind_window(str(task["goal_id"]), target_name, _win32_window_record(int(result["window_handle"])))
            elif action_type == "browser.open_url":
                result = open_url(str(action.get("url") or action.get("target") or ""), str(action.get("browser") or "edge"))
            elif action_type == "browser.search":
                result = search_web(str(action.get("query") or action.get("target") or ""), str(action.get("browser") or "edge"))
            elif action_type == "spotify.play":
                result = play_spotify(
                    str(action.get("query") or ""),
                    str(action.get("kind") or "auto"),
                    str(action.get("operation") or "play"),
                )
            elif action_type == "capability.resolve":
                result = resolve_capability_action(action)
            elif action_type == "file.open_recent":
                result = open_recent_file(
                    str(action.get("extension") or action.get("target") or ""),
                    str(action.get("directory") or "downloads"),
                )
            elif action_type == "vision.open":
                result = open_vision_overlay(
                    str(action.get("label") or "Gokul"),
                    bool(action.get("hand_control", True)),
                )
            elif action_type == "vision.describe":
                result = describe_camera(
                    str(action.get("label") or "Gokul"),
                    int(action.get("camera_index") or 0),
                )
            elif action_type == "screenshot.capture":
                result = capture_screenshot()
            elif action_type == "screen.observe":
                result = observe_screen_semantics(str(action.get("target") or task.get("target") or ""))
            elif action_type == "visual.select_first_profile":
                result = select_first_profile(
                    str(action.get("target") or "chrome"),
                    int(action.get("ordinal") or 1),
                )
            elif action_type == "calculator.evaluate":
                result = evaluate_calculator_expression(
                    str(action.get("expression") or ""),
                    bound_handle,
                )
            elif action_type == "visual.autonomous":
                arguments = (str(action.get("command") or task.get("command") or task.get("goal") or ""),
                             str(action.get("target") or task.get("target") or ""))
                result = visual_autonomous_action(*arguments, native_handle=bound_handle) if bound_handle else visual_autonomous_action(*arguments)
            elif action_type == "system.confirmation_required":
                result = confirmation_required(str(action.get("target") or action.get("operation") or "power"))
            elif action_type == "system.power":
                result = power_operation(str(action.get("operation") or action.get("target") or ""))
            elif action_type == "process.end_user_apps":
                result = close_all_user_windows(bool(action.get("force")))
            elif action_type == "keyboard.type":
                result = type_text(
                    str(action.get("text") or ""),
                    str(action.get("target") or "") or None,
                    bool(action.get("click_first")),
                    bound_handle,
                )
            elif action_type == "document.new_tab" and str(action.get("target") or "").casefold() == "notepad":
                result = new_notepad_tab(bound_handle)
            elif action_type == "document.new" and str(action.get("target") or "").casefold() == "notepad":
                result = new_notepad_document(bound_handle)
            elif action_type == "window.focus":
                result = focus_window(str(action.get("target") or ""), bound_handle)
            elif action_type == "mouse.click_window_center":
                result = click_window_center(str(action.get("target") or ""))
            elif action_type == "mouse.move":
                result = move_mouse(int(action.get("x") or 0), int(action.get("y") or 0))
            elif action_type == "mouse.move_center":
                result = move_mouse_center()
            elif action_type == "mouse.click":
                raw_x = action.get("x")
                raw_y = action.get("y")
                result = click_mouse(int(raw_x) if raw_x is not None else None, int(raw_y) if raw_y is not None else None)
            elif action_type.startswith("window."):
                result = manage_window(str(action.get("target") or ""), action_type.split(".", 1)[1], bound_handle)
            elif action_type == "command.needs_clarification":
                result = {
                    "ok": False,
                    "action": action_type,
                    "target": action.get("target"),
                    "message": action.get("message") or "More detail is needed.",
                    "verification": {"verified": False, "method": "clarification_no_operation",
                                     "error_type": "NEEDS_CLARIFICATION"},
                }
            else:
                result = {
                    "ok": False,
                    "action": action_type,
                    "verification": {"verified": False, "reason": f"Unsupported action: {action_type}"},
                }
        except Exception as exc:
            result = {
                "ok": False,
                "action": action_type,
                "target": action.get("target"),
                "verification": {
                    "verified": False,
                    "reason": "Action raised an exception",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                },
            }
            if not repair_prompt_opened:
                open_self_repair_prompt(task, result)
                repair_prompt_opened = True
        result["observation_id"] = step_observation.get("observation_id")
        if isinstance(result.get("grounding_model"), dict):
            journal.record_inference(task["task_id"], ordinal, result["grounding_model"])
        if not verified(result):
            result["ok"] = False
        journal.finish_step(task["task_id"], ordinal, result)
        results.append(result)
        ok = ok and verified(result)
        if not result.get("ok") and not repair_prompt_opened:
            open_self_repair_prompt(task, result)
            repair_prompt_opened = True
        if not result.get("ok"):
            # Later steps may type or click in the wrong app if a prerequisite failed.
            break
    observation_after = observe_desktop("task_after")
    journal.record_observation(task["task_id"], None, observation_after)
    response = {
        "task_id": task.get("task_id"),
        "goal_id": task.get("goal_id"),
        "ok": ok,
        "status": "CANCELLED" if blocked_reason == "GOAL_CANCELLED" else "BLOCKED" if blocked_reason else "SUCCESS" if ok else "FAILED",
        "message": "Windows Edge task verified." if ok else "Windows Edge task failed verification.",
        "results": results,
        "observation": {
            "before": observation_before,
            "after": observation_after,
        },
        "verification": {
            "verified": ok,
            **({"error_type": blocked_reason} if blocked_reason else {}),
            "method": "observe_act_verify_learn",
            "screen_changed": observation_before.get("screen", {}).get("hash") != observation_after.get("screen", {}).get("hash"),
        },
    }
    append_experience(task, response, observation_before, observation_after)
    return response


def run_self_test() -> int:
    print(f"AERIS Windows Edge connector {AGENT_VERSION}")
    print(f"Python: {sys.executable}")
    print(f"Project: {Path(__file__).parent}")
    print("Checking browser executable resolution...")
    for browser in ("chrome.exe", "msedge.exe"):
        print(f"  {browser}: {resolve_executable(browser) or 'NOT FOUND'}")
    print("Checking action isolation with an unsupported dry-run task...")
    result = execute_task({
        "task_id": "self_test",
        "command": "self-test unsupported action",
        "actions": [{"type": "self_test.unsupported", "target": "dry_run"}],
    })
    print(json.dumps(result, indent=2))
    if result.get("status") != "FAILED":
        print("Self-test failed: unsupported action should report FAILED.")
        return 1
    print("Self-test PASS: failures are reported without crashing the agent.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AERIS Windows Edge connector")
    parser.add_argument("--cloud", help="AERIS Cloud Worker base URL")
    parser.add_argument("--device-id", default=f"windows-{uuid.getnode():x}")
    parser.add_argument("--name", default=f"{platform.node() or 'Windows PC'}")
    parser.add_argument("--interval", type=float, default=2.5)
    parser.add_argument("--self-test", action="store_true", help="Run local Edge-agent diagnostics and exit")
    parser.add_argument("--runtime-status", action="store_true", help="Show saved task checkpoints and learned method statistics")
    args = parser.parse_args()

    if args.runtime_status:
        journal = EdgeJournal(RUNTIME_DIRECTORY / "runtime.sqlite3")
        try:
            print(json.dumps(journal.status(), indent=2))
        finally:
            journal.close()
        return 0
    if args.self_test:
        return run_self_test()
    if not args.cloud:
        parser.error("--cloud is required unless --self-test is used")
    os.environ["AERIS_EDGE_DEVICE_ID"] = args.device_id
    try:
        edge_auth_headers()
    except RuntimeError as exc:
        print(str(exc))
        return 2

    process_lease = connector_lease(RUNTIME_DIRECTORY)
    try:
        process_lease.__enter__()
    except ResourceBusy as exc:
        print(str(exc))
        return 2
    atexit.register(process_lease.__exit__, None, None, None)

    capabilities = [
        "WINDOWS_EDGE",
        "ui.inspect",
        "ui.click",
        "ui.fill",
        "application.discover",
        "application.open",
        "document.new",
        "capability.resolve",
        "capability.gap_detect",
        "capability.install_proposal",
        "browser.open_url",
        "browser.search",
        "spotify.play",
        "media.play",
        "file.open_recent",
        "keyboard.type",
        "window.focus",
        "window.maximize",
        "window.maximize_all",
        "window.minimize",
        "window.minimize_all",
        "window.restore",
        "window.restore_all",
        "window.close",
        "window.close_all",
        "process.end_user_apps",
        "system.confirmation_required",
        "system.power",
        "system.sleep",
        "system.hibernate",
        "system.shutdown",
        "system.restart",
        "system.logoff",
        "command.needs_clarification",
        "screen.observe",
        "screen.semantic_observe",
        "visual.autonomous",
        "visual.select_first_profile",
        "cursor.marker",
        "experience.learn",
        "mouse.move",
        "mouse.click",
        "mouse.click_window_center",
        "vision.open",
        "vision.describe",
        "object.detect",
        "camera.answer",
        "screenshot.capture",
        "screen.share",
        "gesture.control",
        "hand.pointer",
        "window_exists",
        "process_exists",
        "calculator.evaluate",
    ]
    print(f"AERIS Windows Edge connector {AGENT_VERSION}")
    print("Cursor marker A appears while AERIS owns desktop control.")
    last_register_at = 0.0
    while True:
        try:
            registered = post_json(
                args.cloud,
                "/api/edge/register",
                {
                    "id": args.device_id,
                    "name": args.name,
                    "capabilities": capabilities,
                },
            )
            last_register_at = time.monotonic()
            print(f"Registered Edge device: {registered.get('id')} ({registered.get('status')})")
            break
        except RuntimeError as exc:
            message = str(exc)
            if isinstance(exc, CloudRequestError) and not exc.retryable:
                print(f"Registration blocked: {message}")
                return 2
            if "HTTP 429" in str(exc):
                print(f"Cloudflare rate limited registration. Waiting {int(RATE_LIMIT_BACKOFF_SECONDS)} seconds before retry...")
                time.sleep(RATE_LIMIT_BACKOFF_SECONDS)
                continue
            if "Network error" in message or "Network timeout" in message or "timed out" in message:
                print(f"Registration network warning: {message}. Retrying in {int(RATE_LIMIT_BACKOFF_SECONDS)} seconds...")
                time.sleep(RATE_LIMIT_BACKOFF_SECONDS)
                continue
            print(f"Registration failed: {message}. Retrying in {int(RATE_LIMIT_BACKOFF_SECONDS)} seconds...")
            time.sleep(RATE_LIMIT_BACKOFF_SECONDS)
            continue
    print("Polling for cloud tasks. Press Ctrl+C to stop.")

    while True:
        try:
            delivery_journal = EdgeJournal(RUNTIME_DIRECTORY / "runtime.sqlite3")
            try:
                for pending in delivery_journal.outbox():
                    post_json(args.cloud, "/api/edge/tasks/result", pending)
                    delivery_journal.acknowledge(pending["task_id"])
            finally:
                delivery_journal.close()
            current_time = time.monotonic()
            if current_time - last_register_at >= REGISTER_HEARTBEAT_SECONDS:
                post_json(
                    args.cloud,
                    "/api/edge/register",
                    {
                        "id": args.device_id,
                        "name": args.name,
                        "capabilities": capabilities,
                    },
                )
                last_register_at = current_time
            item = get_json(args.cloud, f"/api/edge/tasks/next?device_id={args.device_id}&protocol_version=2")
            task = item.get("task")
            if task:
                print(f"Executing task {task.get('task_id')}: {task.get('command')}")
                task["_cloud_url"] = args.cloud
                result = execute_task(task)
                post_json(args.cloud, "/api/edge/tasks/result", result)
                delivery_journal = EdgeJournal(RUNTIME_DIRECTORY / "runtime.sqlite3")
                try:
                    delivery_journal.acknowledge(result["task_id"])
                finally:
                    delivery_journal.close()
                print(json.dumps(result, indent=2))
        except KeyboardInterrupt:
            print("Stopped.")
            return 0
        except (urllib.error.URLError, urllib.error.HTTPError, RuntimeError, TimeoutError) as exc:
            message = str(exc)
            print(f"Edge loop warning: {message}")
            if isinstance(exc, CloudRequestError) and not exc.retryable:
                print("Cloud polling stopped. Resolve the reported configuration/security issue, then restart Edge.")
                return 2
            if "HTTP 429" in message:
                time.sleep(RATE_LIMIT_BACKOFF_SECONDS)
                continue
        except Exception as exc:
            failure = {
                "ok": False,
                "action": "edge.loop",
                "verification": {
                    "verified": False,
                    "reason": "Unexpected Edge loop exception",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                },
            }
            print(f"Edge loop unexpected error: {type(exc).__name__}: {exc}")
            open_self_repair_prompt({"task_id": "edge_loop", "command": "Edge polling loop"}, failure)
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
