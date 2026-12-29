"""Read-only JS/TS diagnostics for desktop project inspection."""
import json
import os
import shutil
import subprocess
import time

from .js_project import RUNTIME

EXTENSIONS = (".js",".mjs",".cjs",".jsx",".ts",".tsx",".cts",".mts")


def syntax_report(root, files, stop, *, outlines=None, skipped=None):
    def skip(path,reason):
        if skipped is not None:
            skipped[path.relative_to(root).as_posix()]=reason
    scripts = [p for p in files if p.suffix.lower() in EXTENSIONS]
    if not scripts:
        return []
    node = shutil.which("node.exe") or shutil.which("node")
    if not node:
        return ["JavaScript/TypeScript syntax check unavailable. Node was not found."]
    batch = []
    labels = []
    total = 0
    for path in scripts:
        stop()
        size = path.stat().st_size
        if size>512000:
            skip(path,"file over 500 KiB")
            continue
        if total+size>8*1024**2 or len(batch)>=400:
            skip(path,"scan budget reached")
            continue
        try:
            with path.open("rb") as stream:
                data = stream.read(size+1)
            if len(data)!=size:
                skip(path,"file changed")
                continue
            batch.append((path.suffix.lower(),data.decode("utf-8-sig")))
        except (UnicodeError,OSError):
            skip(path,"unreadable or not UTF-8")
            continue
        total += size
        labels.append(path.relative_to(root).as_posix())
    if not batch:
        return [f"Skipped {len(scripts)} JavaScript/TypeScript files. Choose readable UTF-8 files up to 512 KB each."]
    env = {k:os.environ[k] for k in ("SystemRoot","WINDIR","TEMP","TMP") if k in os.environ}
    try:
        payload = json.dumps(batch,ensure_ascii=False).encode()
        args=[node,"--max-old-space-size=256","inspect.cjs"]
        if outlines is not None:
            args.append("--outline")
        with subprocess.Popen(args, cwd=RUNTIME,
                env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
            deadline = time.monotonic()+15
            try:
                while True:
                    stop()
                    try:
                        raw,_ = proc.communicate(payload,timeout=.25)
                        break
                    except subprocess.TimeoutExpired:
                        payload = None
                        if time.monotonic() >= deadline:
                            return ["JavaScript/TypeScript syntax check timed out. Try a smaller folder."]
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        report = json.loads(raw)
        if proc.returncode or len(report)!=len(batch):
            raise ValueError
    except (ValueError,OSError):
        return ["JavaScript/TypeScript syntax check unavailable. Check the Aeris Node and TypeScript installation."]
    if outlines is not None:
        outlines.update(zip(labels,report))
        return []
    issues = []
    count = 0
    for name,problem in zip(labels,report):
        if problem:
            n,line,column,code,message = problem
            count += n
            issues.append(f"{name} line {line}, column {column} (TS{code}) {message}")
    lines = [f"Parsed {len(batch)} of {len(scripts)} JavaScript/TypeScript files. {count} syntax issues. No project code ran."]
    if len(batch)<len(scripts):
        lines.append("Skipped unreadable files or files outside the size and count limits.")
    return lines + issues[:8]
