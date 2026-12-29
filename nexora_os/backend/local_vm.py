"""Read-only status of Kali registrations on the local VirtualBox host."""
from pathlib import Path, PureWindowsPath
import os
import re
import subprocess
from uuid import UUID

def local_path(value):
    path=PureWindowsPath(value)
    if not re.fullmatch("[A-Za-z]:",path.drive) or not path.is_absolute() or ".." in path.parts:
        return None
    import ctypes
    if ctypes.windll.kernel32.GetDriveTypeW(path.anchor)!=3:
        return None
    return Path(value)


def index_path():
    folder=local_path(os.environ.get("VBOX_USER_HOME") or str(Path.home()/".VirtualBox"))
    if folder is None:
        raise ValueError("VirtualBox home is not local")
    return folder/"VirtualBox.xml"


def manager_path():
    """Use the machine-wide Oracle registration, never PATH or an emulator."""
    import winreg
    for view in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"SOFTWARE\Oracle\VirtualBox",0,winreg.KEY_READ|view) as key:
                value,kind=winreg.QueryValueEx(key,"InstallDir")
            if kind==winreg.REG_SZ and (folder:=local_path(value)):
                return folder/"VBoxManage.exe"
        except OSError:
            continue
    return None


def matches(command):
    return re.fullmatch(
        r"(?:(?:check|show|connect(?: to)?|inspect) )?(?:my |the )?(?:local )?kali"
        r"(?: linux)?(?: (?:virtualbox )?(?:vm|virtual machine))?(?: status| health)?"
        r"|is (?:my )?kali(?: linux)?(?: vm)? (?:running|connected|installed|ready)"
        r"|(?:check|diagnose|verify) (?:my |the )?(?:virtualbox|kali(?: linux)?) (?:installation|setup)",
        " ".join(command.casefold().split()).rstrip("?.!"))


def registrations():
    from defusedxml import ElementTree
    index=index_path()
    with index.open("rb") as handle:
        raw=handle.read(4_000_001)
    if len(raw)>4_000_000:
        raise ValueError("VirtualBox index too large")
    root=ElementTree.fromstring(raw,forbid_dtd=True)
    for entry in root.findall(".//{*}MachineRegistry/{*}MachineEntry"):
        path=PureWindowsPath(entry.get("src",""))
        if not re.search(r"(^|[-_ .])kali([-_ .]|$)",path.stem,re.I) or path.suffix.lower()!=".vbox":
            continue
        if path.drive and not re.fullmatch("[A-Za-z]:",path.drive):
            continue
        if ".." in path.parts or (path.anchor and not path.is_absolute()):
            continue
        try:
            identity=str(UUID(entry.get("uuid","")))
        except ValueError:
            continue
        resolved=local_path(str(index.parent/Path(path)))
        if resolved:
            yield identity,resolved


def state(manager,identity):
    result=subprocess.run([str(manager),"showvminfo",identity,"--machinereadable"],
                          capture_output=True,check=True,timeout=6,creationflags=subprocess.CREATE_NO_WINDOW)
    # Do not return VM settings, device identifiers or local paths.
    match=re.search(rb'^VMState="([a-z]+)"\r?$',result.stdout,re.M)
    return match[1].decode("ascii") if match else "unknown"


def status(stop):
    from xml.etree.ElementTree import ParseError
    def reply(message,verified=False):
        return dict(kind="system",input_kind="diagnostics",private=True,verified=verified,
                    reply=message+" No guest session was opened.")
    stop()
    manager=manager_path()
    issues=[]
    if manager is None:
        issues.append("I couldn't verify a local Oracle VirtualBox installation in the Windows registry.")
    elif not manager.is_file():
        issues.append("Windows lists Oracle VirtualBox, but its registered VBoxManage.exe is missing or inaccessible.")
    try:
        items=list(registrations())
    except (OSError,ValueError,ParseError):
        return reply(" ".join([*issues,"I couldn't read your local VirtualBox registration list."]))
    if not items:
        return reply(" ".join([*issues,"I found no locally registered VirtualBox configuration named Kali."]))
    if len(items)>1:
        return reply(f"I found {len(items)} Kali configurations. Check which one is current in VirtualBox Manager.")
    identity,path=items[0]
    if not path.is_file():
        issues.append("The registered Kali .vbox configuration is missing or inaccessible.")
    if issues:
        return reply(" ".join(issues))
    stop()
    try:
        value=state(manager,identity)
    except (OSError,subprocess.SubprocessError):
        return reply("VirtualBox couldn't confirm the Kali VM state.")
    stop()
    label={"running":"running","poweroff":"powered off","paused":"paused","saved":"saved",
           "aborted":"aborted","starting":"starting","stopping":"stopping"}.get(value)
    if not label:
        return reply("VirtualBox returned an unrecognized VM state.")
    return reply(f"VirtualBox reports that the Kali VM is {label}.",True)
