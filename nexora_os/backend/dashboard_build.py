"""Prepare the Windows dashboard without clearing the last working build."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


PAGES = ("index.html", "companion.html", "movie-guest.html", "guide.html")
INPUTS = (*PAGES, "package.json", "package-lock.json", "tsconfig.json", "vite.config.ts",
          "postcss.config.mjs", "postcss.config.js", "tailwind.config.ts", "scripts/build-scan.mjs")
SCAN = ("scan.js", "pdf-reader.js", "pdf-worker.js", "core.js", "worker.js",
        "eng.traineddata.gz", "tam.traineddata.gz", "scan.css")
STAMP = ".aeris-build.json"


def signature(frontend):
    inputs = [frontend / name for name in INPUTS]
    for folder in ("src", "public", "scan"):
        inputs.extend((frontend / folder).rglob("*"))
    digest = hashlib.sha256()
    for path in sorted(inputs):
        if path.is_file():
            digest.update(path.relative_to(frontend).as_posix().encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def inventory(folder):
    files = {}
    for path in folder.rglob("*"):
        if path.is_file():
            files[path.relative_to(folder).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def validate(folder):
    for page in PAGES:
        html = (folder / page).read_text(encoding="utf8")
        assets = re.findall(r"""(?:src|href)=["']/assets/([^"']+)""", html)
        if not any(name.endswith(".js") for name in assets):
            raise ValueError(f"No entry script for {page}")
        for name in assets:
            if not (folder / "assets" / name).stat().st_size:
                raise ValueError("Empty dashboard resource")
    for name in SCAN:
        if not (folder / "assets/scan" / name).stat().st_size:
            raise ValueError("Incomplete scan resources")


def current(frontend):
    dist = frontend / "dist"
    try:
        stamp = json.loads((frontend / STAMP).read_text(encoding="utf8"))
        if not isinstance(stamp, dict) or stamp.get("source") != signature(frontend):
            return False
        validate(dist)
        installed = inventory(dist)
        expected = stamp.get("files")
        return isinstance(expected, dict) and all(name in expected for name in PAGES) and all(
            installed.get(name) == value for name, value in expected.items())
    except (OSError, ValueError):
        return False


def compile_ui(frontend, output):
    node = shutil.which("node.exe" if os.name == "nt" else "node")
    if not node:
        raise OSError("Node.js unavailable")
    commands = [
        ["node_modules/typescript/bin/tsc", "--noEmit"],
        ["node_modules/vite/bin/vite.js", "build", "--outDir", str(output), "--logLevel", "error"],
        ["--input-type=module", "-e",
         "import {buildScan} from './scripts/build-scan.mjs'; await buildScan(process.argv[1])",
         str(output / "assets/scan")],
    ]
    for args in commands:
        subprocess.run([node, *args], cwd=frontend, check=True, timeout=180,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def publish(frontend, stage, source):
    dist = frontend / "dist"
    if dist.resolve() != dist:
        raise OSError("Redirected dashboard directory")
    validate(stage)
    files = inventory(stage)
    installed = inventory(dist)
    backup = stage.parent / "previous"
    stamp = stage.parent / "stamp.json"
    try:
        previous = json.loads((frontend / STAMP).read_text(encoding="utf8"))
    except (OSError, ValueError):
        previous = {}
    if not isinstance(previous, dict):
        previous = {}
    # Keep one prior generation for already-open pages that lazy-load chunks.
    def retired(key):
        rows = previous.get(key)
        if not isinstance(rows, dict):
            return {}
        return {name: digest for name, digest in rows.items()
                if name not in files and installed.get(name) == digest
                and re.fullmatch(r"assets/(?:scan/)?[\w.-]+-[\w-]{8}\.(?:js|css)", name)}
    keep = retired("files")
    discard = retired("retired")
    stamp.write_text(json.dumps({"source": source, "files": files, "retired": keep}), encoding="utf8")
    replaced = []
    try:
        # Publish hashed dependencies before their entry pages. Leave unrelated files alone.
        for name in sorted(files, key=lambda n: (n == "index.html", n in PAGES)):
            if files[name] == installed.get(name):
                continue
            target = dist / name
            if target.resolve() != target:
                raise OSError("Redirected dashboard asset")
            target.parent.mkdir(parents=True, exist_ok=True)
            old = backup / name if target.exists() else None
            if old:
                old.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, old)
            (stage / name).replace(target)
            replaced.append((target, old))
        validate(dist)
        actual = inventory(dist)
        if any(actual.get(name) != value for name, value in files.items()):
            raise OSError("Published files failed verification")
        for name, digest in discard.items():
            target = dist / name
            if name in keep or target.resolve() != target or actual.get(name) != digest:
                continue
            old = backup / name
            old.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.replace(old)
            except OSError:
                continue
            replaced.append((target, old))
        stamp.replace(frontend / STAMP)
    except BaseException:
        for target, old in reversed(replaced):
            if old:
                old.replace(target)
            else:
                target.unlink(missing_ok=True)
        raise


def ensure_dashboard(frontend, force=False):
    frontend = Path(frontend).resolve()
    if not force and current(frontend):
        return "current"
    with (frontend / ".aeris-build.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            for attempt in range(90):
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if attempt == 89:
                        raise
                    time.sleep(1)
        if not force and current(frontend):
            return "current"
        source = signature(frontend)
        with tempfile.TemporaryDirectory(dir=frontend, prefix=".aeris-stage-") as tmp:
            output = Path(tmp) / "dist"
            compile_ui(frontend, output)
            if signature(frontend) != source:
                raise RuntimeError("Dashboard sources changed during the build")
            publish(frontend, output, source)
        return "updated"


if __name__ == "__main__":
    import sys
    try:
        print(ensure_dashboard(Path(__file__).resolve().parents[1] / "frontend", "--force" in sys.argv))
    except subprocess.CalledProcessError as error:
        print(error.stdout.decode("utf8", "replace"))
        raise SystemExit(1)
