"""Local desktop tools. User files are data, never code or instructions."""

import ast
from collections import Counter
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

import psutil

LABELS = {
    "backup_list": "List tracked local project backups",
    "backup_verify": "Verify the latest local project backup",
    "backup_restore": "Restore the latest project backup to a separate folder in Aeris Projects",
    "pdf_report": "Extract page-referenced text from a selected PDF",
    "image_report": "Describe or read a selected image locally",
    "audio_report": "Transcribe up to 30 minutes of selected audio locally",
    "backend_status": "Check local Aeris and model services",
    "preview_sort": "Preview proposed Downloads moves",
    "sort_files": "Organize Downloads with approval",
    "undo_sort": "Restore the last group of Downloads moves with approval",
    "diagnose": "Measure CPU, memory, disks, network, GPU and process usage",
    "services": "Read Windows service status",
    "open_clean_table": "Open the last verified Excel copy from this session",
    "open_data_report": "Open the last verified data report from this session",
    "clean_table": "Trim whitespace and remove blank rows in a verified Excel copy",
    "dedup_table": "Clean a table and remove duplicate rows in a verified Excel copy",
    "data_report": "Analyze a selected table and write a local report",
    "compare_docs": "Compare two selected documents locally",
    "inspect_code": "Inspect a selected source folder without running its code",
    "backup_code": "Save a local ZIP of selected project source files. Source may contain private information",
    "screen_read": "Read the primary screen once with local OCR. Visible private text may appear in this conversation",
    "screen_describe": "Describe a single primary screen image locally. Visible content may appear in this conversation",
}
_TABLE = r"(?:(?:this|my|the|a|an) )?(?:spreadsheet|workbook|dataset|data|table|csv|excel|xlsx|json|tsv|xml)(?: file| sheet| workbook)?"
REQUESTS = {
    "backup_list": r"(?:list|show|find)(?: me)? (?:my |the )?(?:recent )?project backups",
    "backup_verify": r"(?:verify|check|test) (?:my |the )?(?:(?:latest|last|most recent) )?project backup",
    "backup_restore": r"(?:restore|recover) (?:my |the )?(?:(?:(?:latest|last|most recent) )?project backup|project from (?:my |the )?(?:(?:latest|last|most recent) )?backup)(?: to a new folder)?",
    "open_clean_table": r"(?:open|show) (?:me )?(?:(?:my|the|that|last|latest) )?(?:cleaned|clean) (?:workbook|spreadsheet|excel file|copy)",
    "open_data_report": r"(?:open|show) (?:me )?(?:(?:my|the|that) )?(?:(?:latest|last) )?(?:spreadsheet|excel|data) report",
    "clean_table": rf"(?:clean(?: up)?|tidy(?: up)?|trim) {_TABLE}(?: and (?:save|export|create) (?:an? )?(?:clean |excel )?copy)?|(?:convert|export) {_TABLE} (?:to|as) (?:an? )?(?:clean|cleaned) (?:excel|xlsx)(?: workbook| file)?",
    "dedup_table": rf"(?:remove (?:the )?(?:duplicate rows|duplicates) (?:in|from)|deduplicate) {_TABLE}|clean(?: up)? {_TABLE} and remove (?:the )?(?:duplicates|duplicate rows)",
    "pdf_report": r"(?:explain|summari[sz]e|read|analy[sz]e) (?:(?:my|the|this|a) )?(?:pdf(?: file)?|research paper)",
    "audio_report": r"(?:transcribe|convert) (?:(?:this|my|the|an) )?(?:audio(?: file)?|recording|voice note)(?: to text)?",
    "image_report": r"(?:describe|read|analy[sz]e) (?:the text (?:in|on) )?(?:(?:my|the|this|an) )?(?:image|picture|photo)",
    "backend_status": r"check (?:whether |if )?(?:the )?aeris backend(?: is running)?|is (?:the )?aeris backend running|check local services",
    "preview_sort": r"preview (?:my )?downloads (?:organization|moves)",
    "sort_files": r"organi[sz]e (?:my |the )?downloads(?: folder)?",
    "undo_sort": r"undo (?:my )?downloads (?:organization|moves)",
    "diagnose": r"why is (?:my |this |the )?(?:computer|pc|laptop|system) (?:running )?(?:so )?slow|(?:diagnose|check)(?: my)? (?:system |pc |laptop )?performance|identify unnecessary background processes|show resource usage",
    "services": r"(?:list|show|check)(?: my)? (?:windows |background |running )?services",
    "data_report": (
        r"(?:(?:analy[sz]e|inspect|report on) (?:(?:this|that|my|a|an|the) )?"
        r"(?:spreadsheet|workbook|dataset|table|csv|excel(?: workbook)?|xlsx|json|tsv|xml|sqlite|database)(?: database| file)?"
        r"(?: and (?:create|make|save|generate|write) (?:a |an |the )?(?:data |analysis )?report)?"
        r"|(?:create|make|save|generate|write) (?:a |an |the )?(?:data |analysis )?report (?:from|for|on) "
        r"(?:this|that|my|the) (?:workbook|spreadsheet|excel file|excel workbook))"
    ),
    "compare_docs": (r"(?:compare|what changed between|show (?:me )?(?:the )?differences between) "
                     r"(?:(?:these|my|the|selected) )?(?:(?:two|2|both) )?(?:selected )?"
                     r"(?:documents|text files|docs|pdfs|pdf files|word documents|powerpoint (?:presentations|decks)|"
                     r"(?:a )?(?:pdf|word document|powerpoint deck) (?:and|with) (?:a )?(?:pdf|word document|powerpoint deck))"),
    "inspect_code": r"(?:inspect|review|analy[sz]e|debug) (?:(?:my|a|this|the) )?(?:python |local )?(?:project|repository|codebase|application|source code)",
    "backup_code": r"(?:back ?up|archive) (?:(?:my|this|the) )?(?:important )?(?:project|source)(?: files| code)?",
    "screen_read": r"read (?:the (?:error|text) on )?(?:my |this |the )?screen",
    "screen_describe": (
        r"(?:describe|analy[sz]e|explain) (?:what is on )?(?:my |this |the )?screen|what do you see on my screen|"
        r"(?:(?:show|tell) me )?what(?: is|'s|’s) (?:happening |going |visible |currently )?on "
        r"(?:my |this |the )?(?:desktop )?screen(?: right now)?"
    ),
}


def parse(name):
    return next((key for key, pattern in REQUESTS.items() if re.fullmatch(pattern, name)), None)


def picker(mode):
    result = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).with_name("studio.py")),
            "folder" if mode == "file_destination" else mode,
        ],
        capture_output=True,
        encoding="utf-8",
        timeout=180,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if not result.stdout.strip():
        return None
    if mode == "move_group":
        return [Path(line) for line in result.stdout.splitlines()]
    path = Path(result.stdout.strip())
    if path.drive.startswith("\\\\") or not path.is_absolute() or path.is_symlink():
        raise ValueError("Choose a local file or folder.")
    if mode in {"compare_first","compare_second","office","docx","xlsx","pptx","learn", "managed", "archive", "plain", "file_destination"} and any(
        reparse(item) for item in (path, *path.parents)
    ):
        raise ValueError("Choose a local path without redirects.")
    return path.resolve(strict=True)


def diagnose(stop, app="", *, slowdown=False, previous=None):
    from backend.performance_check import sample, explain, Report, window_status
    readings, disk, net = sample(stop,8 if previous and not app else 3)
    lines, warnings = [], []
    from backend.system_metrics import graphics
    for gpu in graphics():
        busy, used, total, temp = (gpu[key] for key in ("busy","used","total","temp"))
        parts = []
        if busy is not None:
            parts.append(f"GPU {busy}%")
        if total:
            parts.append(f"VRAM {used}/{total} MiB")
        if temp is not None:
            parts.append(f"GPU temperature {temp} °C")
        lines.append(" · ".join(parts))
        if (busy is not None and busy >= 95) or (total and used >= 0.95 * total):
            warnings.append("Heavy GPU usage. Check active graphics and AI jobs.")
    if not lines:
        lines.append("GPU readings unavailable.")
    stop()
    text=explain(readings,disk,net,lines,warnings,app,slowdown=slowdown and not previous)
    if previous or (slowdown and app):
        text=window_status(app)+"\n"+text
    stop()
    return Report(text,readings,app,previous)


def services(stop):
    counts = Counter()
    stopped = []
    for service in psutil.win_service_iter():
        stop()
        try:
            state = service.status()
            counts[state] += 1
            if state == "stopped" and service.start_type() == "automatic":
                stopped.append(service.name())
        except psutil.Error:
            counts["unavailable"] += 1
    return (
        "Windows services · "
        + ", ".join(f"{k} {v}" for k, v in counts.items())
        + (
            "\nAutomatic but stopped (some are on demand) · " + ", ".join(sorted(stopped)[:15])
            if stopped
            else ""
        )
    )


SOURCE = {
    ".py",
    ".js",
    ".cjs",
    ".mjs",
    ".ts",
    ".jsx",
    ".tsx",
    ".mts",
    ".cts",
    ".java",
    ".css",
    ".html",
    ".md",
    ".c",
    ".cpp",
    ".h",
    ".rs",
    ".go",
    ".cs",
    ".sql",
    ".vue",
    ".kt",
    ".swift",
}
MANIFESTS = {
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "go.mod",
    "cargo.toml",
    "pom.xml",
    "tsconfig.json",
    "jsconfig.json",
}
IGNORE = {"venv", "env", "node_modules", "__pycache__", "dist", "build", "target", "vendor", "coverage"}


def project_files(root, stop):
    if not root.is_dir() or root == Path(root.anchor) or root == Path.home():
        raise ValueError("Choose an individual project folder.")
    files = []
    size = count = 0

    def fail(error):
        raise error

    for directory, dirs, names in os.walk(root, onerror=fail):
        stop()
        base = Path(directory)
        # A Chromium profile may contain extension scripts and user data.
        # Prune it before reading files or including them in project backups.
        if ("Local State" in names and any(d=="Default" or d.startswith("Profile ") for d in dirs)
                or "Preferences" in names and "Extensions" in dirs):
            dirs.clear()
            continue
        dirs[:] = sorted(
            d for d in dirs if d.lower() not in IGNORE and not d.startswith(".") and not reparse(base / d)
        )
        count += len(names) + len(dirs)
        if count > 40000:
            raise ValueError("Choose a smaller source folder.")
        for name in sorted(names):
            path = base / name
            if name.startswith(".") or re.search(
                r"(secret|credential|password|private.?key|token)", name, re.I
            ):
                continue
            if path.suffix.lower() not in SOURCE and name.lower() not in MANIFESTS:
                continue
            if reparse(path) or not path.is_file() or not path.resolve().is_relative_to(root):
                continue
            length = path.stat().st_size
            size += length
            if len(files) >= 3000 or size > 100 * 1024**2 or length > 5 * 1024**2:
                raise ValueError(
                    "Choose a smaller project. Limits are 3,000 files, 100 MiB total and 5 MiB per source."
                )
            files.append(path)
    if not files:
        raise ValueError("No supported source files found.")
    return files


def reparse(path):
    return path.is_symlink() or bool(
        getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def source_report(root, stop):
    from backend.ide.project_inventory import inventory
    from backend.ide.js_inspection import syntax_report

    files = project_files(root, stop)
    kinds = Counter(p.suffix.lower() for p in files)
    manifests = [p.relative_to(root).as_posix() for p in files if p.name.lower() in MANIFESTS]
    issues = []
    modules = Counter()
    checked = 0
    for p in files:
        stop()
        if p.suffix.lower() != ".py":
            continue
        if p.stat().st_size > 512000:
            continue
        checked += 1
        try:
            tree = ast.parse(p.read_bytes())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules.update(n.name.split(".")[0] for n in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    modules[node.module.split(".")[0]] += 1
        except (SyntaxError, ValueError, RecursionError) as exc:
            issues.append(
                f"{p.relative_to(root)} line {getattr(exc, 'lineno', '?')} · {getattr(exc, 'msg', 'parse failed')}"
            )
    return "\n".join(
        [
            f"{root.name} · {len(files)} source and manifest files",
            ", ".join(f"{ext} {n}" for ext, n in kinds.most_common(8)),
            "Manifests · " + (", ".join(manifests[:10]) or "none found"),
        ] + ([
            "Common Python imports · " + (", ".join(k for k, _ in modules.most_common(10)) or "none"),
            f"Parsed {checked} of {kinds['.py']} Python files · {len(issues)} parsing issues. No code ran.",
        ] if kinds[".py"] else [])
        + syntax_report(root,files,stop)
        + inventory(root,files,stop)
        + issues[:8]
    )


def backup(root, stop, destination=None):
    from backend.live_projects import ROOT
    from backend import live_files, project_backups
    from backend.live_watch import document_bytes

    live_files.folder(root)
    files = project_files(root, stop)
    folder = destination or ROOT / "Backups"
    folder.mkdir(parents=True, exist_ok=True)
    live_files.folder(folder)
    archive = folder / f"source-{uuid4().hex[:12]}.zip"
    hashes = {}
    total = 0
    with archive.open("x+b") as stream:
        try:
            with ZipFile(stream, "w", compression=ZIP_DEFLATED) as z:
                for path in files:
                    stop()
                    name = path.relative_to(root).as_posix()
                    project_backups.member(name)
                    if reparse(path) or not path.resolve().is_relative_to(root):
                        raise ValueError("File changed during backup.")
                    content = document_bytes(path)
                    total += len(content)
                    if len(content)>5*1024**2 or total>100*1024**2:
                        raise ValueError("File grew during backup.")
                    hashes[name] = hashlib.sha256(content).digest()
                    z.writestr(name, content)
            stream.flush()
            with ZipFile(stream) as z:
                if set(z.namelist()) != set(hashes):
                    raise OSError("Archive entries mismatch")
                for name, digest in hashes.items():
                    stop()
                    if hashlib.sha256(z.read(name)).digest() != digest:
                        raise OSError("Archive verification failed")
            if destination is None:
                project_backups.record(archive,root,len(files),stop,stream)
        except BaseException:
            stream.close()
            archive.unlink(missing_ok=True)
            raise
    return f"Verified {len(files)} source and manifest files in {archive}. Excludes hidden files, dependency folders, credential-like filenames, databases and media."


class ScreenUnavailable(ValueError):
    """A local capture failure that is safe to show in chat."""


def approved_frame(stop):
    """Wait for the Windows dialog to disappear and its closing animation to finish."""
    import time
    import win32gui
    import ctypes
    from PIL import ImageGrab
    from aeris_windows import desktop_unlocked
    def check_session():
        stop()
        if not desktop_unlocked():
            raise ScreenUnavailable("Windows is locked or showing a secure prompt. No image was returned.")
    check_session()
    deadline=time.monotonic()+1.5
    clear_since=None
    while time.monotonic()<deadline:
        stop()
        if win32gui.FindWindow("#32770","Aeris | Owner approval"):
            clear_since=None
        elif clear_since is None:
            clear_since=time.monotonic()
        elif time.monotonic()-clear_since>=.25:
            if ctypes.windll.dwmapi.DwmFlush()!=0:
                break
            check_session()
            if win32gui.FindWindow("#32770","Aeris | Owner approval"):
                break
            image=ImageGrab.grab().convert("RGB")
            check_session()
            if not win32gui.FindWindow("#32770","Aeris | Owner approval"):
                return image
            break
        time.sleep(.04)
    raise ScreenUnavailable("The approval window could still be visible. No image was returned.")


def screen(kind, stop):
    from backend.live_video import vision

    stop()
    image = approved_frame(stop)
    image.thumbnail((1800, 1200))
    stop()
    from backend import frame_questions
    reading=frame_questions.ask(image,kind,stop)
    stop()
    if reading:
        return "Local screen estimate. Check important details.\n" + reading
    task = "<OCR>" if kind == "screen_read" else "<MORE_DETAILED_CAPTION>"
    result = vision()._florence_run(image, task)
    stop()
    text = " ".join(result[task].split())[:1500]
    if not text:
        raise ValueError("No readable result for that screen.")
    return "Local screen estimate. Check important details.\n" + text


def run(kind, stop):
    if kind in {"backup_list","backup_verify","backup_restore"}:
        from backend.project_backups import recover
        return recover(kind,stop)
    if kind in {"preview_sort", "sort_files", "undo_sort"}:
        from backend.live_organize import organize
        from backend.presence import confirm

        return organize(kind, stop, confirm)
    if kind == "backend_status":
        import json
        from urllib.request import ProxyHandler, build_opener
        from backend.presence import NoRedirect

        opener = build_opener(ProxyHandler({}), NoRedirect())
        lines = ["Aeris Live · responding"]
        for service, address, key in (
            ("Dashboard", "8000/health", "snapshot"),
            ("Ollama", "11434/api/version", "version"),
        ):
            stop()
            try:
                with opener.open("http://127.0.0.1:" + address, timeout=3) as response:
                    data = json.loads(response.read(500000))
                status = "responding" if isinstance(data, dict) and data.get(key) else "unexpected response"
            except (OSError, ValueError):
                status = "unavailable"
            lines.append(service + " · " + status)
        return "\n".join(lines)
    if kind == "diagnose":
        return str(diagnose(stop))
    if kind == "services":
        return services(stop)
    if kind.startswith("screen_"):
        return screen(kind, stop)
    if kind in {"pdf_report", "image_report", "audio_report"}:
        mode = kind.split("_")[0]
        path = picker(mode)
        if not path:
            return None
        from backend.live_watch import write_report, summarize

        if mode == "pdf":
            result = summarize(path, stop)
        elif mode == "image":
            from PIL import Image, ImageOps
            from backend.live_video import vision

            with Image.open(path, formats=("JPEG", "PNG", "WEBP")) as im:
                if im.width * im.height > 30000000:
                    raise ValueError("Select a smaller image.")
                im.thumbnail((1600, 1600))
                image = ImageOps.exif_transpose(im).convert("RGB")
            stop()
            caption = vision()._florence_run(image, "<MORE_DETAILED_CAPTION>")["<MORE_DETAILED_CAPTION>"]
            stop()
            text = vision()._florence_run(image, "<OCR>")["<OCR>"]
            result = f"Estimated description\n{caption}\nPossible text\n{text or 'No text recognized.'}"
        else:
            import tempfile
            import numpy as np
            from backend.live_video import ffmpeg, transcribe

            fmt = {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".m4a": "mov", ".ogg": "ogg"}[
                path.suffix.lower()
            ]
            with tempfile.TemporaryDirectory() as directory:
                pcm = Path(directory) / "samples.pcm"
                ffmpeg(
                    [
                        "-protocol_whitelist",
                        "file",
                        "-f",
                        fmt,
                        "-i",
                        path,
                        "-t",
                        "1800",
                        "-map",
                        "0:a:0",
                        "-ar",
                        "16000",
                        "-ac",
                        "1",
                        "-f",
                        "s16le",
                        pcm,
                    ],
                    stop,
                    120,
                )
                words, status = transcribe(np.fromfile(pcm, dtype="<i2"), stop)
                if not words:
                    raise ValueError(status)
            result = "Automatic transcript · first 30 minutes maximum\n" + "\n".join(
                f"[{int(t) // 60:02}:{int(t) % 60:02}] {text}" for t, _, text in words
            )
        stop()
        report = write_report(mode, result)
        return result[:1300] + ("\n…" if len(result) > 1300 else "") + f"\nVerified report file\n{report}"
    if kind in {"open_clean_table", "open_data_report", "clean_table", "dedup_table", "data_report"}:
        from backend import table_results

        target = "report" if kind in {"open_data_report", "data_report"} else "workbook"
        if kind.startswith("open_"):
            return table_results.open_recent(target, stop)
        table_results.forget(target)
        if kind=="data_report":
            from backend import table_questions
            table_questions.forget()
    mode = {
        "clean_table": "clean_table",
        "dedup_table": "clean_table",
        "data_report": "table",
        "compare_docs": "compare_first",
        "inspect_code": "folder",
        "backup_code": "folder",
    }[kind]
    path = picker(mode)
    stop()
    if not path:
        return None
    if kind in ("clean_table","dedup_table"):
        from backend.live_clean import clean

        return clean(path, stop, remove_duplicates=kind=="dedup_table")
    if kind == "data_report":
        return table_questions.select(path, stop)
    if kind == "compare_docs":
        other = picker("compare_second")
        stop()
        if not other:
            return None
        from backend.original_comparison import selected
        return selected(path,other,stop)
    if kind == "backup_code":
        return backup(path, stop)
    return source_report(path, stop)
