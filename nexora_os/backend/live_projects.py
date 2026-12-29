"""Small, owner-approved projects. Generated Python runs only in a WASI guest."""

import hashlib
import html
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

from backend.live_skills import Step, notebook

ROOT = Path.home() / "Aeris Projects"
MARKS = """import sys

def summary(marks):
    if not marks or any(not 0 <= n <= 100 for n in marks):
        raise ValueError('Supply marks between 0 and 100')
    return f'Total {sum(marks)} | Average {sum(marks)/len(marks):.2f}'

if __name__ == '__main__':
    values = sys.argv[1:] or input('Enter marks separated by spaces: ').split()
    try:
        print(summary([int(v) for v in values]))
    except ValueError:
        sys.exit("Supply whole numbers between 0 and 100")
"""


def preview(file):
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            data = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Page) as http:
        thread = threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            with build_opener(ProxyHandler({})).open(
                f"http://127.0.0.1:{http.server_port}/", timeout=3
            ) as response:
                return response.read()
        finally:
            http.shutdown()
            thread.join()


class VerifiedPage(str):
    """Only attach the exact bytes checked by the browser to this turn."""
    def __new__(cls, message, data, report, folder=None):
        bundle="files" in report
        expected=report["files"]["index.html"] if bundle else report["sha256"]
        if not report["passed"] or hashlib.sha256(data).hexdigest()!=expected:
            raise OSError("No matching browser verification")
        result=super().__new__(cls,message)
        result.preview={"html":data.decode("utf8"),"checks":report["checks"],"sha256":report["sha256"]}
        result.layout=report.get("layout")
        result.source=report["source"] if bundle else result.preview["html"]
        if bundle:
            from backend.ide.site_bundle import register,layout_names
            result.preview["pages"]=list(layout_names(result.layout).values())
            result.preview["bundle"]=register(folder,data,report)
        return result


def build(step, check_stop):
    return build_local(step, check_stop)[0]


def build_local(step, check_stop):
    check_stop()
    ROOT.mkdir(exist_ok=True)
    if step.kind in ("python_project_test","python_project_repair","js_project_test","js_project_repair",
                     "auto_project_test","auto_project_repair"):
        if step.kind.startswith("auto_"):
            from backend.ide.project_suite import inspect_project
        elif step.kind.startswith("js_"):
            from backend.ide.js_project import inspect_project
        else:
            from backend.ide.project_tests import inspect_project
        from backend.ide.python_sandbox import VerificationError
        from backend.live_workbench import picker

        folder=picker("file_destination")
        if not folder:
            raise VerificationError("Project selection cancelled.")
        check_stop()
        result,entry=inspect_project(ROOT,folder,check_stop,repair=step.kind.endswith("_repair"))
        notebook(Step("note","Verified project - "+result))
        return result,entry
    if step.kind in ("python_program","python_function","python_repair"):
        from backend.ide.python_project import build_artifact
        from backend.ide.python_sandbox import VerificationError
        from backend.live_workbench import picker

        repair = None
        if step.kind=="python_repair":
            repair = picker("file_destination")
            if not repair:
                raise VerificationError("Folder selection cancelled. No project changed.")
        if step.kind=="python_program":
            result,entry=build_artifact(ROOT,step.value,check_stop,program=True)
        else:
            result,entry = build_artifact(ROOT,step.value,check_stop,repair=repair)
        if entry:
            notebook(Step("note", "Verified project - " + result))
        return result,entry
    if step.kind == "app_session":
        from backend.ide.app_session import manage
        from backend.ide.python_sandbox import VerificationError

        ok, reply = manage(step.value, check_stop)
        if not ok:
            raise VerificationError(reply)
        return reply, None
    if step.kind=="directory_extend":
        from backend.ide import records_builder, records_revision, app_session
        from backend.ide.python_sandbox import VerificationError
        receipt = {}
        try:
            revision = records_revision.prepare(step.value)
            goal = revision.source.name.rsplit("-",1)[0]
            project,count = records_builder.build_application(ROOT,goal,check_stop,receipt=receipt,revision=revision)
            check_stop()
            assets = app_session._snapshot(project,receipt)
            evidence = json.loads(assets["build.json"])["workers"][-1]["evidence"]
            app_session.remember(project,receipt)
        except VerificationError:
            raise
        except (OSError, sqlite3.Error, ValueError, TypeError, subprocess.SubprocessError) as exc:
            raise VerificationError("I couldn't verify the app or its records. I kept the original app selected.") from exc
        noun = "record" if evidence["rows"]==1 else "records"
        result = (f"Verified a separate app with {', '.join(revision.fields)}. Copied and checked {evidence['rows']} saved {noun}. "
                  f"Passed {count} app checks. Any open window still uses the original. Say open my last app to use the new copy.\n{project}")
        try:
            notebook(Step("note","Verified project - "+result))
        except sqlite3.Error:
            result="Verified the app but could not save a project note. "+result
        return records_revision.VerifiedRevision(result),project/"app.py"
    if step.kind in ("directory_app", "directory_open"):
        from backend.ide.app_session import remember as remember_app, manage
        from backend.ide.records_builder import build_application

        receipt = {}
        project, count = build_application(ROOT, step.value, check_stop, receipt=receipt)
        result = f"Verified {count} checks including desktop and mobile layouts, editing across restart, search, JSON export and deletion. Open Start.cmd in\n{project}"
        if step.value.partition(" with ")[0].endswith("booking"):
            result = "Built a local booking app and verified double-booking protection and cancellation. " + result
        notebook(Step("note", "Verified project - " + result))
        try:
            remember_app(project, receipt)
        except sqlite3.Error:
            return "I couldn't save an app shortcut. " + result, project / "app.py"
        if step.kind == "directory_open":
            from backend.ide.python_sandbox import VerificationError
            ok, message = manage("open", check_stop)
            if not ok:
                raise VerificationError(message + " " + result)
            result = message + f" Passed {count} checks.\n{project}"
        else:
            result = result.replace("Open Start.cmd", "Say “Open my last app” or run Start.cmd")
        return result,project / "app.py"
    if step.kind == "site":
        from backend.ide.live_site import render
        from backend.ide.python_sandbox import VerificationError
        from backend.presence import Conversation, answer, HTTPException

        if not step.value.strip():
            raise VerificationError("What should the website be about?")
        from backend.ide.site_plan import extras,needs_names
        if needs_names(step):
            raise VerificationError("Please specify each page, including Home.")
        extra=dict.fromkeys(extras(step.pages))
        layout={"names":list(step.pages),"copy":extra} if step.pages else None

        try:
            content = render(step.value, lambda text, schema: answer(Conversation(text=text), site=schema),extra)
        except HTTPException as exc:
            if exc.status_code!=503:
                raise
            raise VerificationError("No local model produced usable website text. No page was saved. You can still ask for a starter website for this topic.") from exc
        except ValueError:
            check_stop()
            content = render(step.value, lambda text, schema: answer(
                Conversation(text=text+" Return all fields with short printable values. No markdown or line breaks."), site=schema),extra)
        check_stop()
    folder = Path(tempfile.mkdtemp(dir=ROOT, prefix=step.kind + "-"))
    if step.kind == "site":
        file = folder / "index.html"
    elif step.kind == "website":
        title = html.escape(step.value)
        file = folder / "index.html"
        content = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{margin:0;background:#102c33;color:#fcf4dd;font:1.2rem system-ui}}
main{{padding:12vh 9vw}}h1{{font:clamp(3rem,9vw,9rem)/1 Georgia;overflow-wrap:anywhere}}
a{{color:#a4efcf}}section{{border-top:1px solid #648577;margin-top:15vh}}</style>
<main><small>01 / HOME</small><h1>{title}</h1><a href="#about">About this project ↓</a>
<section id="about"><h2>About {title}</h2><p>Welcome to {title}. Updates are coming soon.</p></section></main></html>"""
    elif step.kind == "marks":
        file, content = folder / "marks.py", MARKS
    else:
        name, content = step.value.split(" ", 1)
        file = folder / name
    if step.kind=="site" and step.multipage:
        from backend.ide.site_bundle import build as build_bundle
        from backend.ide.site_turn import remember
        report=build_bundle(folder,content,check_stop,layout)
        names=", ".join(step.pages or ("Home","Overview","About"))
        link_count=report["checks"][0]["links"]
        result=VerifiedPage(f"Built {names}. Tested {link_count} links at each of two widths and checked the FAQ. The portable site.zip is beside the homepage.\n{file}",file.read_bytes(),report,folder=folder)
        check_stop()
        remember(file,report)
        notebook(Step("note","Verified project • "+result))
        return result,file
    with file.open("xb") as stream:
        stream.write(content.encode())
    data = file.read_bytes()
    if data != content.encode():
        raise OSError("Readback failed")
    check_stop()
    evidence = "Verified file contents"
    if step.kind in ("website", "site"):
        if preview(file) != data:
            raise OSError("HTTP test failed")
        from backend.ide.site_check import verify
        report=verify(file,check_stop,step.kind=="site")
        if not report["passed"]:
            raise OSError("Browser verification failed")
        evidence = "Verified local HTTP, navigation and layout at phone and desktop widths. See verification.json"
    if step.kind == "marks":
        checks = []
        for args,expected in [
            (["70","80","90"],"Total 240 | Average 80.00"),
            (["0","100"],"Total 100 | Average 50.00"),
            (["1","2","2"],"Total 5 | Average 1.67"),
            (["-1"],None),(["101"],None),(["unknown"],None),
        ]:
            check_stop()
            test = subprocess.run(
                [sys.executable,"-I","-S","-B","-",*args],input=data,
                capture_output=True,timeout=5,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
            )
            output = test.stdout.decode().strip()
            error = test.stderr.decode().strip()
            if expected is None:
                if test.returncode!=1 or error!="Supply whole numbers between 0 and 100" or output:
                    raise OSError("Invalid mark accepted")
            elif test.returncode or output!=expected or error:
                raise OSError("Calculation failed")
            checks.append(dict(args=args,exit=test.returncode,output=output or error))
        if file.read_bytes()!=data:
            raise OSError("Program changed during checks")
        with (folder/"verification.json").open("x",encoding="utf8") as handle:
            json.dump(checks,handle,indent=2)
        evidence = "Ran the saved program with 70, 80 and 90. Verified total 240 and average 80.00. All six checks passed, including rounding and invalid input"
    if step.kind == "site":
        evidence = "Verified the local page at phone and desktop widths. Navigation and FAQ checks passed. Review the draft before publishing"
    result = f"{evidence}.\n{file}"
    if step.kind in ("site","website"):
        check_stop()
        result=VerifiedPage(result,file.read_bytes(),report)
    notebook(Step("note", "Verified project \u2022 " + result))
    if step.kind in ("site","website"):
        from backend.ide.site_turn import remember
        try:
            remember(file,report)
        except sqlite3.Error:
            result=VerifiedPage("I could not save the preview shortcut. "+str(result),file.read_bytes(),report)
    return result,file
