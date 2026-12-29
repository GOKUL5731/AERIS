"""Check portal follow-ups with simulated public pages and a real dashboard."""
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

from fastapi import FastAPI,WebSocket
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright,expect
import uvicorn

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import presence


def check(directory):
    from backend import embedded_browser as panel, site_navigation as sites
    presence.DATA=directory
    panel.available.is_set=lambda:True
    sites.search=lambda q:["https://northwind.edu/","https://college.edu/"]
    sites.product_page=lambda u:(u,'<title>Northwind</title><a href="/login">Student Portal</a>')
    visited=[]
    def visit(job):
        visited.append(job.value)
        job.finish(True,"Loaded (college.edu).")
    panel.requests.put_nowait=visit
    app=FastAPI()
    app.include_router(presence.routes())
    @app.websocket("/{path:path}")
    async def no_push(socket:WebSocket):
        await socket.close()
    app.mount("/",StaticFiles(directory=ROOT/"frontend/dist",html=True))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url="http://127.0.0.1:"+str(sock.getsockname()[1])
        server=uvicorn.Server(uvicorn.Config(app,access_log=False,log_level="error"))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.05)
            assert server.started
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                import json
                from aeris_browser import ARTICLE
                probe=browser.new_page()
                for field in ('type="password"','autocomplete="one-time-code"'):
                    probe.set_content(f'<main>Restricted page text<input {field}></main>')
                    captured=json.loads(probe.evaluate(ARTICLE))
                    assert captured["restricted"] and not captured["text"] and not captured["links"]
                probe.set_content('<main>Public article<input type="password" hidden></main>')
                assert json.loads(probe.evaluate(ARTICLE))["text"]=="Public article"
                probe.close()
                print("PASS visible sign-in fields stop article capture")
                page=browser.new_page(viewport={"width":1366,"height":800})
                page.set_default_timeout(7000)
                page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
                page.goto(url)
                field=page.get_by_label("Message Aeris")
                def send(text):
                    field.fill(text)
                    with page.expect_response(lambda r:r.url.endswith('/turn')) as reply:
                        field.press('Enter')
                    return reply.value.json()
                first=send("Open my student portal")
                assert first["choice"]
                cancel=page.get_by_role("button",name="Cancel",exact=True)
                cancel.click()
                expect(page.get_by_text("Cancelled. No page opened.")).to_be_visible()
                assert send("Open my student portal")["choice"]
                assert send("What time is it?")["aside"]
                assert send("Northwind")["choices"]
                assert not visited
                page.get_by_role("button",name="college.edu/login").click()
                expect(page.get_by_text("Opened northwind student portal",exact=False)).to_be_visible()
                expect(cancel).to_have_count(0)
                assert visited==["https://college.edu/login"]
                print("PASS dashboard cancel, interruption, name reply, selection and verified destination")
                from backend import portal_memory
                assert portal_memory.remember("southwind student portal",("https://southwind.edu/",)*2)
                assert send("Open my portal again")["choices"]==["southwind student portal","northwind student portal"]
                sites.product_page=lambda u:(u,'<title>Northwind</title><a href="/changed">Student Portal</a>')
                with page.expect_response(lambda r:r.url.endswith('/turn')) as selected:
                    page.get_by_role("button",name="northwind student portal").click()
                assert selected.value.json()["verified"] and visited[-1]=="https://college.edu/changed"
                print("PASS dashboard saved portal selection and updated destination")
                before=len(visited)
                again=send("I'd like to see the student login page for Northwind please")
                assert again["verified"] and visited[before:]==["https://college.edu/changed"],again
                print("PASS conversational request rechecks the institution and visits its student link")
                from backend import live_apps
                live_apps.absent=lambda q:q=="northwind"
                sites.search=lambda q:["https://college.edu/"]
                sites.product_page=lambda u:(u,"<title>College</title>")
                assert send("Open Northwind")["suggestion"]
                expect(page.get_by_text("Should I look for its official website?",exact=False)).to_be_visible()
                sites.search=lambda q:["https://northwind.edu/"]
                sites.product_page=lambda u:(u,"<title>Northwind</title>")
                def homepage(job):
                    visited.append(job.value)
                    job.finish(True,"Loaded (northwind.edu).")
                panel.requests.put_nowait=homepage
                assert send("No, the website")["verified"]
                expect(page.get_by_text("Loaded (northwind.edu)",exact=False)).to_be_visible()
                assert send("Open Northwind")["browser_open"]
                expect(page.get_by_text("your saved web alternative",exact=False)).to_be_visible()
                assert visited==["https://college.edu/login"]+["https://college.edu/changed"]*2+["https://northwind.edu/"]*2
                print("PASS dashboard website clarification and reuse")
                from backend import live_skills,portal_memory
                live_skills.DB=directory/"tasks.db"
                portal_memory.manage("forget",web=True)
                pending=send("Add task to study then open Northwind then list tasks")
                assert pending["workflow"]["verified"]==1
                with page.expect_response(lambda r:r.url.endswith('/turn')) as response:
                    page.get_by_role("button",name="Open website",exact=False).click()
                done=response.value.json()
                assert done["verified"] and done["workflow"]["verified"]==3
                expect(page.get_by_text("#1 study",exact=False)).to_be_visible()
                print("PASS dashboard mixed sequence and web choice")
                def capture(job):
                    assert job.verb=="capture"
                    job.finish(True,(job.value,"Battery research","Researchers tested three batteries for more than six months.\n"
                                     +"Laboratory notes\n"*600+"Calibration reference 84271"))
                panel.requests.put_nowait=capture
                digest=send("Open https://northwind.edu/results then summarize it and save it to my notes")
                assert digest["verified"] and digest["browser_ref"]
                expect(page.get_by_text("Researchers tested three batteries",exact=False)).to_be_visible()
                expect(page.get_by_role("group",name="Browser sources")).to_be_visible()
                print("PASS dashboard page summary, note and source actions")
                found=send("Show the passage about calibration")
                assert found["verified"] and "84271" in found["reply"]
                expect(page.get_by_text("Calibration reference 84271",exact=False)).to_be_visible()
                print("PASS dashboard follow-up beyond the original summary")
                from backend import desktop_research,research_office
                focused_dir=directory/"focused"
                focused_dir.mkdir()
                desktop_research.target_dir=lambda:focused_dir
                def unexpected_navigation(job):
                    raise AssertionError("Unexpected navigation")
                panel.requests.put_nowait=unexpected_navigation
                previous=send("Make slides from that")
                assert previous["verified"]
                source=panel.saved_report(previous["browser_ref"])
                assert "84271" in source.summary
                slides,=focused_dir.glob("*.pptx")
                assert research_office.verified(slides.read_bytes(),"pptx",source)
                if "--pdf" in sys.argv:
                    from pypdf import PdfReader
                    page.set_default_timeout(100000)
                    pdf_result=send("Turn that report into a PDF")
                    assert pdf_result["verified"] and pdf_result["pdf_token"],pdf_result["reply"]
                    expect(page.get_by_role("button",name="Open PDF",exact=True)).to_be_visible()
                    expect(page.get_by_alt_text("PDF page 1",exact=True)).to_be_visible()
                    pdf,=focused_dir.glob("*.pdf")
                    body="".join("".join(p.extract_text().split()) for p in PdfReader(pdf).pages)
                    assert "84271" in body and "https://northwind.edu/results" in body
                    page.set_default_timeout(7000)
                    print("PASS dashboard focused passage PDF, embedded citation, first preview and open control")
                panel.requests.put_nowait=capture
                print("PASS dashboard export from preceding passage without navigation")
                desktop_research.target_dir=lambda:directory
                run=send("Open https://northwind.edu/results then summarize it then save it as Word and PowerPoint then add task to review battery data")
                assert run["verified"] and run["workflow"]["verified"]==5
                report=panel.saved_report(run["browser_ref"])
                for fmt in ("docx","pptx"):
                    file,=directory.glob("*."+fmt)
                    assert research_office.verified(file.read_bytes(),fmt,report)
                assert "review battery data" in live_skills.notebook(live_skills.Step("list tasks"))
                expect(page.get_by_role("group",name="Browser sources")).to_be_visible()
                print("PASS dashboard one request to read, summarize, write two Office files and add a review task")
                from backend import live_projects
                live_projects.ROOT=directory/"Aeris Projects"
                desktop_research.target_dir=lambda:directory/"missing desktop"
                waiting=send("Open https://northwind.edu/results then summarize it then save it as Word on my desktop then save it as PowerPoint then add task to review exports")
                assert waiting["workflow"]["state"]=="waiting" and waiting["workflow"]["verified"]==2,waiting
                with page.expect_response(lambda r:r.url.endswith("/turn")) as response:
                    page.get_by_role("button",name="Save in Aeris Exports",exact=False).click()
                recovered=response.value.json()
                assert recovered["verified"] and recovered["workflow"]["verified"]==5,recovered
                for fmt in ("docx","pptx"):
                    file,=(live_projects.ROOT/"Exports").glob("*."+fmt)
                    assert research_office.verified(file.read_bytes(),fmt,panel.saved_report(recovered["browser_ref"]))
                assert live_skills.notebook(live_skills.Step("list tasks")).count("review exports")==1
                desktop_research.target_dir=lambda:directory
                print("PASS dashboard export recovery, verified Word and PowerPoint, one follow-up task")
                def load_pair(job):
                    n=700 if "northwind" in job.value else 900
                    job.finish(True,(job.value,"Enrollment",f"Annual campus results for the school year. The program enrolled {n} students."))
                panel.requests.put_nowait=load_pair
                presence.answer=lambda body:"The reports cover enrollment [1] [2]."
                comparison=send("Compare https://northwind.edu and https://college.edu in the browser")
                assert comparison["source_count"]==2
                with page.expect_response(lambda r:r.url.endswith('/turn')) as response:
                    page.get_by_role("button",name="Check agreement").click()
                checked=response.value.json()
                assert checked["verified"] and "700 students" in checked["reply"] and "900 students" in checked["reply"]
                expect(page.get_by_text("Different figures",exact=False).last).to_be_visible()
                print("PASS dashboard comparison and cited disagreement")
                page.set_default_timeout(15000)
                first=send("My PC keeps lagging")
                assert first["private"] and first["performance_ref"]
                prompt=send("Just one app")
                assert prompt["performance_ref"]==first["performance_ref"]
                expect(page.get_by_text("Which app is lagging?",exact=False)).to_be_visible()
                app=send("Just Python")
                assert app["verified"] and "python averaged" in app["reply"],app
                expect(page.get_by_text("Previous and current averages",exact=False)).to_be_visible()
                repeated=send("Is it any better now?")
                assert repeated["spoken_summary"].startswith("For python, CPU"),repeated["spoken_summary"]
                expect(page.get_by_text("python · CPU",exact=False)).to_be_visible()
                extended=send("Across Windows")
                assert extended["verified"] and "Previous and current averages" in extended["reply"]
                assert extended["spoken_summary"].startswith("Across Windows, CPU")
                assert extended["reply"].split("\nCPU ")[1].split(" · ")[0].count("/") == 7
                stored=page.evaluate("JSON.stringify(localStorage)")
                assert first["performance_ref"] not in stored and "Previous and current averages" not in stored
                print("PASS dashboard app clarification, live process metrics, extended comparison and private storage")
                from backend import outcome_review
                for _ in range(2):
                    presence.audit(outcome_review.LOCAL,"automation_report","unverified")
                review=send("Aeris, what keeps failing?")
                assert review["verified"] and review["private"] and "Earlier automatic checks" in review["reply"]
                expect(page.get_by_text("Compare all CPU and memory readings",exact=False)).to_be_visible()
                assert "Earlier automatic checks" not in page.evaluate("JSON.stringify(localStorage)")
                print("PASS dashboard local task diagnostics and historical automatic check")
                sites.search=lambda q:["https://westwind.edu/"]
                sites.product_page=lambda u:(u,'<title>Westwind</title><a href="/login">Student Portal</a>')
                attempts=[]
                def reconnect(job):
                    attempts.append(job.value)
                    if len(attempts)==1:
                        job.finish(False,panel.ConnectionFailure("Connection failed"))
                    else:
                        job.finish(True,"Loaded (westwind.edu).")
                panel.requests.put_nowait=reconnect
                recovered=send("Add a task to prepare slides then open Westwind student portal and add a task to review grades")
                assert recovered["verified"] and recovered["workflow"]["verified"]==3,recovered
                assert attempts==["https://westwind.edu/login"]*2
                expect(page.get_by_text("I rechecked the link and tried again",exact=False)).to_be_visible()
                stored=live_skills.notebook(live_skills.Step("list tasks"))
                assert stored.count("prepare slides")==stored.count("review grades")==1
                print("PASS dashboard connection recovery between two task writes, each saved once")
                approved=[]
                presence.confirm=lambda source,label:approved.append(label) or True
                page.get_by_role("button",name="Save as routine",exact=True).click()
                page.get_by_label("Routine name").fill("Weekly review")
                with page.expect_response(lambda r:r.url.endswith('/turn')) as response:
                    page.get_by_role("button",name="Review and save",exact=True).click()
                saved=response.value.json()
                assert saved["verified"] and saved["private"] and len(approved)==1,saved
                assert recovered["routine_draft"] in approved[0]
                assert "westwind" not in page.evaluate("JSON.stringify(localStorage)").lower()
                sites.product_page=lambda u:(u,'<title>Westwind</title><a href="/next">Student Portal</a>')
                preview=send("What will my weekly review routine do?")
                assert preview["private"] and preview["verified"] and len(attempts)==2
                expect(page.get_by_text("Recheck the source",exact=False)).to_be_visible()
                rerun=send("Run my weekly review routine")
                assert rerun["verified"] and attempts[-1]=="https://westwind.edu/next"
                assert "routine_draft" not in rerun
                print("PASS dashboard review, local save and replay with changed portal")
                browser.close()
        finally:
            server.should_exit=True
            thread.join(5)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
