"""Local, user-directed handoffs to developer tools and managed web apps."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

ROOT = Path(os.environ.get("LOCALAPPDATA",str(Path.home()))) / "Aeris" / "tools"
TOOLS = {"codex":"Codex","antigravity":"Antigravity IDE","vscode":"VS Code","devin":"Devin","canva":"Canva"}
NAME = r"(codex|antigravity(?: ide)?|vs ?code|visual studio code|devin|canva)"
WEB = {"devin":"https://app.devin.ai/", "canva":"https://www.canva.com/ai/"}
PROFILE = r"[a-zA-Z][a-zA-Z0-9_-]{0,29}"
HIDDEN = getattr(subprocess,"CREATE_NO_WINDOW",0)


def name(value):
    return {"visual studio code":"vscode","vs code":"vscode","antigravity ide":"antigravity"}.get(value.lower(),value.lower())


def parse_request(text):
    text = text.strip()
    for pattern,op in [
        (rf"(?:switch|use|select) {NAME} (?:account|profile)(?: to)? ({PROFILE})","profile"),
        (rf"(?:sign in to|login to|log in to) {NAME}","login"),
        (rf"(?:check|verify) (?:my |the )?(?:last )?{NAME} (?:build|project)","verify"),
        (rf"(?:open|start|launch) {NAME}","open"),
        (rf"(?:ask|use|tell|prompt|open) {NAME}(?: in my project)?(?: to |[:,] +| and )(.+)","prompt"),
        (rf"(?:give|send) (?:a |the )?prompt to {NAME}[:, ]+(.+)","prompt"),
    ]:
        m=re.fullmatch(pattern,text,re.I)
        if m:
            return op,name(m[1]),m[2] if m.lastindex==2 else ""
    m=re.fullmatch(r"((?:build|make|create|design|develop|fix|write|edit) .+?) (?:with|using|in) "+NAME,text,re.I)
    if m:
        return "prompt",name(m[2]),m[1]


def selected(tool):
    file=ROOT/(tool+".profile")
    if file.is_file():
        label=file.read_text("ascii").strip()
        if re.fullmatch(PROFILE,label):
            return label
    return "default"


def profile_dir(tool,profile):
    if tool not in TOOLS or not re.fullmatch(PROFILE,profile):
        raise ValueError("Choose a short profile name.")
    return ROOT/tool/("profile-"+profile.lower())


def codex_binary():
    exe=shutil.which("codex.exe")
    if exe:
        return Path(exe)
    appdata=Path(os.environ.get("APPDATA",""))
    if not appdata.is_absolute():
        return None
    root=appdata/"npm/node_modules/@openai/codex"
    matches=[p for p in root.glob("node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe") if p.is_file()]
    return matches[0] if len(matches)==1 else None


def editor(tool):
    folder,exe={"vscode":("Microsoft VS Code","Code.exe"),"antigravity":("Antigravity IDE","Antigravity IDE.exe")}[tool]
    for key,base in [("LOCALAPPDATA","Programs"),("ProgramFiles",""),("ProgramFiles(x86)","")]:
        if not os.environ.get(key):
            continue
        root=Path(os.environ[key])/base/folder
        cli=root/"resources/app/out/cli.js"
        wrapper=root/"bin/code.cmd"
        if tool=="vscode" and wrapper.is_file():
            match=re.search(r"([0-9a-f]{8,40})\\resources\\app\\out\\cli\.js",wrapper.read_text(encoding="utf8"))
            if match:
                cli=root/match[1]/"resources/app/out/cli.js"
        if (root/exe).is_file() and cli.is_file():
            return root/exe,cli
    return None


def environment(tool, profile):
    env={k:v for k,v in os.environ.items() if k.upper() not in {
        "OPENAI_API_KEY","CODEX_API_KEY","CODEX_ACCESS_TOKEN","CODEX_HOME","VSCODE_IPC_HOOK_CLI",
        "ELECTRON_RUN_AS_NODE","VSCODE_DEV","CODEX_THREAD_ID","CODEX_MANAGED_BY_NPM"
    }}
    if tool=="codex" and profile!="default":
        env["CODEX_HOME"]=str(profile_dir(tool,profile))
    return env


def signed_in(exe,profile):
    if not exe or (profile!="default" and not profile_dir("codex",profile).exists()):
        return False
    try:
        return subprocess.run([str(exe),"login","status"],env=environment("codex",profile),timeout=8,
                              stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              creationflags=HIDDEN).returncode==0
    except (OSError,subprocess.TimeoutExpired):
        return False


def status():
    rows=[]
    for tool,label in TOOLS.items():
        profile=selected(tool)
        if tool=="codex":
            exe=codex_binary()
            mode=("signed in" if signed_in(exe,profile) else "sign in required") if exe else "CLI missing"
        elif tool in WEB:
            mode="browser workspace"
        else:
            mode="editor installed" if editor(tool) else "editor missing"
        rows.append(f"{label} · {mode} · {profile}")
    return "\n".join(rows)


def editor_command(tool,profile,folder,prompt):
    install=editor(tool)
    if not install:
        raise FileNotFoundError("Editor unavailable")
    exe,cli=install
    base=[str(exe),str(cli)]
    if profile!="default":
        base+=["--user-data-dir",str(profile_dir(tool,profile))]
    if prompt and profile!="default":
        # The chat subcommand of these builds ignores --user-data-dir. Keep
        # non-default identities in an isolated editor and present the brief.
        return base+["--new-window",str(folder),str(folder/"AERIS-BRIEF.md")]
    if prompt:
        return base+["chat","--mode","agent","--new-window","--add-file",str(folder/"AERIS-BRIEF.md"),"Implement the attached Aeris project brief and verify the result."]
    return base+["--new-window",str(folder)]


def invoke(command,folder,env,text,stop,timeout):
    # Always send user text on stdin, never through cmd.exe or a shell string.
    with subprocess.Popen(command,cwd=folder,env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL,creationflags=HIDDEN) as child:
        end=time.monotonic()+timeout
        data=text.encode("utf8")
        try:
            while True:
                stop()
                try:
                    child.communicate(input=data,timeout=.4)
                    return child.returncode
                except subprocess.TimeoutExpired:
                    if time.monotonic()>end:
                        raise TimeoutError("Provider timeout")
                    data=None
        finally:
            if child.poll() is None:
                child.terminate()


def baseline(folder):
    # Check source artifacts only. Never execute provider-generated build scripts.
    files={}
    for current,dirs,names in os.walk(folder):
        dirs[:]=[d for d in dirs if not d.startswith(".") and d not in {"node_modules","venv","__pycache__","target"}
                 and not (Path(current)/d).is_symlink() and not _redirected(Path(current)/d)]
        if len(files)>3000:
            raise ValueError("Select a smaller project.")
        for filename in names:
            path=Path(current)/filename
            if filename.startswith(".") or filename=="AERIS-BRIEF.md" or path.is_symlink() or _redirected(path):
                continue
            if path.suffix.lower() not in {".html",".css",".js",".jsx",".ts",".tsx",".py",".cs",".java",".c",".cpp",".rs",".go",".sql",".php",".dart",".kt",".json",".svg",".vue",".svelte",".swift"}:
                continue
            if 0<path.stat().st_size<=2_000_000:
                files[path.relative_to(folder).as_posix()]=hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def _redirected(path):
    return bool(getattr(path.lstat(),"st_file_attributes",0)&0x400)


def verify(tool,profile):
    file=profile_dir(tool,profile)/"latest.json"
    if not file.exists():
        return False,"No tracked build for this profile."
    info=json.loads(file.read_text("utf8"))
    folder=Path(info["path"])
    if not folder.is_dir() or _redirected(folder):
        return False,"The selected project folder is unavailable."
    changed=[k for k,v in baseline(folder).items() if info["before"].get(k)!=v]
    if not changed:
        return False,f"No new or changed source files verified yet.\n{folder}"
    if "index.html" in changed:
        from backend.ide.site_check import inspect_page
        report=inspect_page((folder/"index.html").read_bytes(),generated=False)
        if not report["passed"]:
            return False,f"Changed source files found. Static preview still needs attention. {report['reason']}\n{folder}"
        return True,f"Verified {len(changed)} changed source files and the static HTML layout at phone and desktop widths. Scripts and external resources were disabled for this check.\n{folder}"
    return True,f"Verified {len(changed)} changed source files. Runtime tests are still needed.\n"+", ".join(changed[:8])+f"\n{folder}"


def run(text,source,stop,confirm):
    from backend import live_projects
    if source!="the local dashboard":
        return False,"Use this feature on your PC."
    parsed=parse_request(text)
    if not parsed:
        return False,"Choose a supported application."
    op,tool,value=parsed
    label=TOOLS[tool]
    profile=selected(tool)
    stop()
    if op=="prompt" and re.search(r"\b(?:password|passcode|api key|access token|secret key|otp|pin)\s*(?:is |with |[:=])",value,re.I):
        return False,"Keep credentials out of build prompts."
    if op=="profile":
        value=value.lower()
        if not confirm(source,f"Use the {value} profile for future Aeris requests to {label}? Other sessions stay open."):
            return False,"Profile change declined."
        stop()
        ROOT.mkdir(parents=True,exist_ok=True)
        (ROOT/(tool+".profile")).write_text(value,encoding="ascii")
        return selected(tool)==value,f"Aeris selected {label} profile {value}. Sign in to {label} if this profile is new."
    if op=="verify":
        return verify(tool,profile)
    if op=="open" and tool=="vscode" and profile=="default":
        from backend.presence import launch
        ok=launch("vs code")
        return ok,"Verified VS Code opened." if ok else "Could not verify a new VS Code window."
    exe=codex_binary() if tool=="codex" else None
    if tool=="codex" and not exe:
        return False,"Install Codex CLI before sending prompts."
    if tool in ("antigravity","vscode") and not editor(tool):
        return False,label+" is unavailable."
    if op=="prompt" and tool=="codex" and not signed_in(exe,profile):
        return False,f"Sign in to Codex for profile {profile} first."
    folder=None
    if op=="prompt" and tool not in WEB and re.search(r"^.+? in my project(?: to |[:,]| and )",text,re.I):
        from backend.live_workbench import picker
        folder=picker("file_destination")
        if not folder:
            return False,"Project selection cancelled."
    if op=="prompt":
        action="Prepare a draft in" if tool in WEB or (tool!="codex" and profile!="default") else "Send a build prompt to"
        if not confirm(source,f"{action} {label} using profile {profile}?\n\n{value}\n\nWorkspace: {folder or 'new Aeris project'}\nThis external service can receive the prompt and project context, and may use plan credits. Editor agents may edit files or request commands."):
            return False,"Nothing sent."
    elif op=="login" and not confirm(source,f"Open {label} sign-in for profile {profile}? Complete sign-in yourself in the provider window."):
        return False,"Sign-in cancelled."
    stop()
    home=profile_dir(tool,profile)
    home.mkdir(parents=True,exist_ok=True)
    if tool in WEB:
        return web(tool,home,value,stop)
    if op!="prompt":
        if tool=="codex":
            cmd=[str(exe)]+(["login"] if op=="login" else [])
            live_projects.ROOT.mkdir(parents=True,exist_ok=True)
            workspace=tempfile.mkdtemp(prefix="codex-",dir=live_projects.ROOT)
            subprocess.Popen(cmd,cwd=workspace,env=environment(tool,profile),creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            app,cli=editor(tool)
            cmd=[str(app),"--new-window"]
            if profile!="default":
                cmd+=["--user-data-dir",str(home)]
            subprocess.Popen(cmd,cwd=home,env=environment(tool,profile))
        return False,f"Requested {label} profile {profile}. Use the provider’s account menu to sign in if needed."
    if not folder:
        live_projects.ROOT.mkdir(parents=True,exist_ok=True)
        folder=Path(tempfile.mkdtemp(prefix=tool+"-",dir=live_projects.ROOT))
    before=baseline(folder)
    prompt=(f"Work only in the project folder {folder}. Build the following request, verify it with relevant tests, "
            "and report files changed, checks run, and any remaining issues. Do not deploy, publish, access credentials, "
            "or change unrelated files.\n\n"+value)
    if tool!="codex":
        brief=folder/"AERIS-BRIEF.md"
        if brief.exists():
            return False,"This project already contains AERIS-BRIEF.md. Nothing was overwritten."
        with brief.open("x",encoding="utf8") as out:
            out.write(prompt)
    (home/"latest.json").write_text(json.dumps({"path":str(folder),"before":before}),encoding="utf8")
    stop()
    env=environment(tool,profile)
    if tool=="codex":
        cmd=[str(exe),"exec","--sandbox","workspace-write","--skip-git-repo-check","--ephemeral","--cd",str(folder),"-"]
        code=invoke(cmd,folder,env,prompt,stop,600)
        if code:
            return False,f"Codex exited with code {code}. Review any partial changes in\n{folder}"
        stop()
        return verify(tool,profile)
    env["ELECTRON_RUN_AS_NODE"]="1"
    code=invoke(editor_command(tool,profile,folder,True),folder,env,"",stop,35)
    if code:
        return False,f"{label} did not accept the command. The brief is saved in\n{folder}"
    if profile!="default":
        return False,f"Opened the project brief in {label} profile {profile}. Confirm your account in the editor, then submit the brief in chat. No automatic submission.\n{folder}"
    return False,f"{label} accepted the chat command. Check the editor for approvals. Say “Check {label} build” to inspect the files.\n{folder}"


def web(tool,home,prompt,stop):
    """Open a dedicated browser profile and hand off an optional unsubmitted draft."""
    import queue
    import threading
    from backend.web_draft import serve
    result=queue.Queue()
    cancelled=threading.Event()
    threading.Thread(target=serve,args=(WEB[tool],home/"browser",prompt,result,cancelled),daemon=True).start()
    try:
        for _ in range(90):
            stop()
            try:
                return result.get(timeout=.5)
            except queue.Empty:
                continue
    finally:
        cancelled.set()
    return False,"The browser did not confirm the draft in time. Check the application."

