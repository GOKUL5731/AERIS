"""Receive fixed health fields from the local VirtualBox guest. Never run guest text."""
import json
import re
import subprocess
import time
from pathlib import Path
from uuid import UUID

from backend import local_vm


def matches(command):
    return re.fullmatch(
        r"(?:(?:check|show|diagnose|inspect|connect to|run|troubleshoot) (?:my |the )?)?"
        r"(?:aeris )?ubuntu(?: linux)?(?: vm)?(?: network| security| health| status| diagnostics| checks?)*"
        r"|is (?:my |the )?ubuntu(?: vm)? (?:connected|running|online|healthy)"
        r"|(?:run |check )?(?:network|security|health) (?:checks? |diagnostics )?on (?:my )?ubuntu(?: vm)?",
        " ".join(command.lower().split()).rstrip(".?!"))


def connection():
    manager=local_vm.manager_path()
    if not manager or not manager.is_file():
        raise ValueError("Oracle VirtualBox is unavailable.")
    raw=subprocess.run([str(manager),"showvminfo","Aeris Ubuntu","--machinereadable"],
                       capture_output=True,timeout=6,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    values=dict(re.findall(r'^(\w+)="([^"\r\n]*)"\r?$',raw.stdout.decode("utf-8","replace"),re.M))
    if values.get("VMState")!="running":
        raise ValueError("Aeris Ubuntu is not running. Start it in VirtualBox and retry.")
    identity=str(UUID(values.get("UUID","")))
    pipe=r"\\.\pipe\aeris-ubuntu-"+identity
    if values.get("uartmode2")!="server,"+pipe:
        raise ValueError("The local Ubuntu health channel is not configured.")
    return pipe,manager.parent,values.get("nic1")=="nat"


def packet(raw):
    if not raw.startswith(b"AERIS1 ") or len(raw)>384:
        return None
    try:
        data=json.loads(raw[7:])
    except (ValueError,RecursionError):
        return None
    flags={"route","dns","apparmor","ssh","updates","reboot"}
    if (not isinstance(data,dict) or set(data)!=flags|{"timestamp","action"}
        or any(type(data[key]) is not bool for key in flags)
        or data["action"] not in ("none","failed","route","dns")
        or type(data["timestamp"]) is not int or abs(data["timestamp"]-time.time())>50):
        return None
    return data


def read(pipe,folder,stop):
    import ctypes
    from ctypes import wintypes
    import win32file,win32pipe,win32con,psutil
    handle=win32file.CreateFile(pipe,win32con.GENERIC_READ,0,None,win32con.OPEN_EXISTING,
                                win32con.SECURITY_SQOS_PRESENT,None)
    try:
        pid=wintypes.ULONG()
        identify=ctypes.WinDLL("kernel32").GetNamedPipeServerProcessId
        identify.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.ULONG)]
        if not identify(int(handle),ctypes.byref(pid)):
            return None
        try:
            exe=Path(psutil.Process(pid.value).exe())
        except psutil.Error:
            return None
        if exe.parent!=folder or exe.name.lower() not in ("vboxheadless.exe","virtualboxvm.exe"):
            return None
        deadline=time.monotonic()+8
        buffer=b""
        while time.monotonic()<deadline:
            stop()
            available=win32pipe.PeekNamedPipe(handle,0)[1]
            if not available:
                time.sleep(.1)
                continue
            buffer+=win32file.ReadFile(handle,min(4096,available))[1]
            lines=buffer.split(b"\n")
            buffer=lines.pop()[-384:]
            for line in reversed(lines):
                if data:=packet(line):
                    return data
        return None
    finally:
        handle.Close()


def status(stop):
    import pywintypes
    result=dict(kind="system",input_kind="diagnostics",private=True,verified=False,network_options="audit")
    stop()
    try:
        pipe,folder,nat=connection()
        data=read(pipe,folder,stop)
    except ValueError as exc:
        return dict(result,reply=str(exc))
    except (OSError,pywintypes.error,subprocess.SubprocessError):
        data=None
    if not data:
        return dict(result,reply="No fresh Ubuntu report. Check that Aeris Ubuntu has finished starting in VirtualBox.")
    lines=["Ubuntu guest · "+("NAT" if nat else "check the virtual adapter mode"),
           "Default route · "+("present" if data["route"] else "missing"),
           "Ubuntu archive DNS · "+("resolved" if data["dns"] else "not resolved" if data["route"] else "not tested"),
           "AppArmor · "+("enabled" if data["apparmor"] else "not confirmed"),
           "SSH service or socket · "+("active" if data["ssh"] else "no active unit reported"),
           "Automatic upgrade timer · "+("active" if data["updates"] else "not confirmed")]
    if data["reboot"]:
        lines.append("Ubuntu reports a restart is required.")
    if data["action"]!="none":
        lines.append({"dns":"Guest DNS cache cleared.","route":"Guest DHCP renewal requested.",
                      "failed":"Guest repair attempt failed."}[data["action"]])
    lines.append("These checks cover the VM. Ask “Check my PC network” for Windows.")
    return dict(result,verified=True,reply="\n".join(lines))
