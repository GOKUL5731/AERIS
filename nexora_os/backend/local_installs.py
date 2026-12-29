"""Direct owner-approved installations. No shell, model-generated commands or remote clients."""
import json
import os
from pathlib import Path
import re
import subprocess
import threading
from urllib.request import Request

from fastapi import HTTPException
from backend import gpu_runtime
from backend.model_budget import STORY_MODEL

REPO = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}"
TAG = r"(?:latest|[Ii]?[Qq][2-8](?:_[A-Za-z0-9]{1,8}){0,3})"
LINK = re.compile(rf"(?:(pull|install|download) (?:(?:hugging ?face |hf )?model )?)?https://(?:huggingface\.co|hf\.co)/({REPO})/?(?:[ :]+({TAG}))?", re.I | re.ASCII)
APPS = {
    "7-zip":"7zip.7zip", "vlc":"VideoLAN.VLC", "chrome":"Google.Chrome",
    "firefox":"Mozilla.Firefox", "notepad++":"Notepad++.Notepad++",
    "vs code":"Microsoft.VisualStudioCode", "blender":"BlenderFoundation.Blender",
    "obs studio":"OBSProject.OBSStudio", "audacity":"Audacity.Audacity",
    "gimp":"GIMP.GIMP", "libreoffice":"TheDocumentFoundation.LibreOffice",
    "spotify":"Spotify.Spotify", "powertoys":"Microsoft.PowerToys",
}
ALIASES = {"7zip":"7-zip", "google chrome":"chrome", "vscode":"vs code",
           "visual studio code":"vs code", "vlc media player":"vlc", "obs":"obs studio"}
_busy = threading.Lock()
_status = "No installation started since Aeris launched."


def active(data):
    try:
        value = (data / "story-model.txt").read_text("utf-8").strip()
        if re.fullmatch(rf"hf\.co/{REPO}:{TAG}", value):
            return value
    except (OSError, UnicodeError):
        pass
    return STORY_MODEL


def inspect_model(repo, tag):
    # Rebuild a fixed HTTPS endpoint. User links never supply headers or query strings.
    if not re.fullmatch(REPO, repo) or not re.fullmatch(TAG, tag):
        raise ValueError
    url = f"https://huggingface.co/v2/{repo}/manifests/{tag}"
    with gpu_runtime.local_opener().open(url, timeout=12) as response:
        manifest = json.loads(response.read(262144))
    layers = manifest["layers"]
    if not any(x["mediaType"] == "application/vnd.ollama.image.model" for x in layers):
        raise ValueError
    if not all(type(x["size"]) is int and x["size"] >= 0 for x in layers):
        raise ValueError
    return sum(x["size"] for x in layers)


def pull(model, data, stop):
    global _status
    op = gpu_runtime.local_opener()
    req = Request(gpu_runtime.HOST + "/api/pull", json.dumps({"model":model, "stream":True}).encode(),
                  {"Content-Type":"application/json"})
    stop()
    with op.open(req, timeout=180) as response:
        for line in response:
            stop()
            msg = json.loads(line)
            if msg.get("error"):
                raise ValueError
            if msg.get("status") == "success":
                break
            if msg.get("total"):
                _status = f"{model} · current file {int(msg.get('completed',0)*100/msg['total'])}%"
        else:
            raise ValueError
    stop()
    with op.open(gpu_runtime.HOST + "/api/tags", timeout=5) as response:
        rows = json.load(response)["models"]
    if not any(m["name"].casefold() == model.casefold() and not m.get("remote_host")
               and not m.get("remote_model") and m["size"] > 10_000_000 for m in rows):
        raise ValueError
    # Require a successful local text generation before switching models.
    test = {"model":model, "stream":False, "think":False, "keep_alive":"30s",
            "messages":[{"role":"user","content":"Write a one-line joke about a cat."}],
            "options":{"num_ctx":4096,"num_predict":80}}
    _status = "Testing local story generation."
    stop()
    with op.open(Request(gpu_runtime.HOST+"/api/chat", json.dumps(test).encode(),
                         {"Content-Type":"application/json"}), timeout=60) as response:
        result = json.load(response)["message"]
    if not result["content"].strip() or result.get("tool_calls"):
        raise ValueError
    stop()
    data.mkdir(parents=True, exist_ok=True)
    tmp = data / "story-model.tmp"
    tmp.write_text(model, "utf-8")
    tmp.replace(data / "story-model.txt")
    return f"Installed and tested {model} for entertainment."


def winget(action, package, *options):
    exe = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WindowsApps/winget.exe"
    return subprocess.run([str(exe), action, "--id", package, "--exact", "--source", "winget",
                           "--disable-interactivity", *options], shell=False, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=900 if action=="install" else 25,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def install_app(package, version, stop):
    stop()
    result = winget("install", package, "--version", version, "--no-upgrade")
    stop()
    check = winget("list", package)
    if check.returncode == 0 and re.search(rf"(?i)(?:^|\s){re.escape(package)}\s+{re.escape(version)}(?:\s|$)", check.stdout):
        return (f"{package} {version} is installed." if result.returncode == 0 else
                f"{package} {version} is present. WinGet did not confirm a new install.")
    return f"Could not verify {package}. WinGet returned {result.returncode}. Check Windows Installed apps."


def run(job):
    global _status
    try:
        _status = job()
    except HTTPException:
        _status = "Stopped. Check installation status before retrying."
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        _status = "Installation or verification failed. Check disk space, connection and compatibility."
    finally:
        _busy.release()


def handle(command, data, remote, approve, stop):
    global _status
    text = command.strip()
    key = text.lower().rstrip(".!?")
    link = LINK.fullmatch(text)
    if not (link or key.startswith(("install ", "pull http", "pull model ", "https://huggingface.co/", "https://hf.co/",
                            "download https://huggingface.co/", "download https://hf.co/"))
            or key in {"installation status", "list installable apps", "entertainment model status"}):
        return None
    if key.startswith("install ") and key.endswith(" plugin"):
        from backend.mcp import parse as plugin_command
        if plugin_command(key):
            return None  # The plugin handler validates the manifest and asks for approval.
    if remote:
        return "Use the Windows dashboard to manage installations."
    if key in {"install status", "installation status"}:
        return _status
    if key == "entertainment model status":
        return "Selected local entertainment model · " + active(data)
    if key == "list installable apps":
        return "Available Windows apps · " + ", ".join(APPS)
    if not _busy.acquire(False):
        return "An installation is pending. Ask for install status."
    started = False
    try:
        stop()
        if link:
            verb, repo, tag = link.groups()
            tag = tag or "latest"
            model = f"hf.co/{repo}:{tag}"
            size = inspect_model(repo, tag)
            description = f"{model} ({size/1e9:.2f} GB) for local entertainment only"
            if not 10_000_000 < size <= 5_000_000_000:
                return f"{description}. Choose a smaller compatible GGUF for this laptop (5 GB limit)."
            if not verb:
                return f"{description}. To install, say pull {text}"
            job = lambda: pull(model, data, stop)
        elif key.startswith("install ") and "://" not in key:
            name = key.removeprefix("install ").removeprefix("app ").removeprefix("application ").strip()
            package = APPS.get(ALIASES.get(name, name))
            if not package:
                return "Choose a supported Windows package. Say list installable apps."
            info = winget("show", package)
            version = re.search(r"(?im)^Version:\s*([0-9][\w.+-]{0,60})\s*$", info.stdout)
            if info.returncode or f"[{package}]" not in info.stdout or not version:
                return "WinGet could not verify the exact package and version."
            pinned = version[1]
            description = f"{package} version {pinned} from the WinGet catalog"
            job = lambda: install_app(package, pinned, stop)
        else:
            return "Use a public model repository link like pull https://huggingface.co/owner/model Q4_K_M"
        stop()
        if not approve("Install " + description):
            return "Installation declined."
        stop()
        _status = "Installing " + description
        threading.Thread(target=run, args=(job,), daemon=True, name="aeris-install").start()
        started = True
        return "Started installing " + description + ". Ask for install status."
    except (OSError, ValueError, KeyError, AttributeError, TypeError, subprocess.SubprocessError):
        return "Could not verify the package. Check WinGet or use a public Ollama-compatible GGUF repository link."
    finally:
        if not started:
            _busy.release()
