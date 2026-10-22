"""Read-only packaged-process identity. No elevation, UI input or title inference."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os

from .application_profiles import SHARED_HOST_PROCESSES, fingerprint


def _read_identity(function, handle):
    length = ctypes.c_uint32(0)
    if function(handle, ctypes.byref(length), None) != 122 or not 2 <= length.value <= 512:
        return None
    buffer = ctypes.create_unicode_buffer(length.value)
    if function(handle, ctypes.byref(length), buffer) != 0:
        return None
    value = buffer.value
    return value if 1 <= len(value) <= 200 else None


def query_process_package(pid, *, kernel32=None):
    if type(pid) is not int or not 1 <= pid <= 0xFFFFFFFF:
        return None
    if kernel32 is None and os.name != "nt":
        return None
    handle = None
    try:
        kernel32 = kernel32 or ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        for name in ("GetApplicationUserModelId", "GetPackageFullName"):
            function = getattr(kernel32, name)
            function.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_uint32), wintypes.LPWSTR]
            function.restype = wintypes.LONG
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        application = _read_identity(kernel32.GetApplicationUserModelId, handle)
        package = _read_identity(kernel32.GetPackageFullName, handle)
        return {"application": application, "package": package} if application and package else None
    except (OSError, AttributeError, ValueError):
        return None
    finally:
        if handle:
            kernel32.CloseHandle(handle)


def observed_hosted_scope(window, inspection, *, lookup=None):
    process = str(window.get("process") or "").casefold().removesuffix(".exe")
    if process not in SHARED_HOST_PROCESSES:
        return None
    if window.get("ok") is not True or inspection.get("ok") is not True or inspection.get("truncated") is not False:
        return None
    rows = inspection.get("controls")
    if not isinstance(rows, list) or len(rows) > 800:
        return None
    pids = {row.get("process_id") for row in rows if isinstance(row, dict)
            and type(row.get("process_id")) is int and row["process_id"] > 0
            and row["process_id"] != window.get("pid")}
    if not 1 <= len(pids) <= 16:
        return None
    lookup = lookup or query_process_package
    identities = []
    for pid in sorted(pids):
        identity = lookup(pid)
        if not isinstance(identity, dict) or any(not isinstance(identity.get(key), str)
            or not 1 <= len(identity[key]) <= 200 for key in ("application", "package")):
            return None
        identities.append((identity["application"], identity["package"]))
    if len(set(identities)) != 1:
        return None
    application, package = identities[0]
    return {"hosted_application_id": fingerprint({"application": application}),
            "hosted_binary_identity": fingerprint({"package": package})}
