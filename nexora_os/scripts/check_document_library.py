"""Run the real local model and Windows library across two isolated app processes."""
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def serve():
    import uvicorn
    from aeris_desktop import desktop_app
    from backend import learned_documents, presence

    scratch = Path(os.environ["AERIS_LIBRARY_TEST_DIR"])
    presence.DATA = scratch
    from backend import live_skills
    live_skills.DB = scratch / "test-items.db"
    presence.confirm = lambda source, description: description == "1. Search public GitHub repositories  FastAPI"
    learned_documents.location = lambda: scratch / "test.sqlite3"
    if os.environ.get("AERIS_TEST_RECALL")=="1":
        from backend import security_notes
        for title,content in (("Morning","Workshop room Cedar."),("Evening","Workshop room Maple.")):
            learned_documents.handle(presence.Conversation(text="Learn this document as "+title,document=content),False,presence.check_stop)
        security_notes.install(presence.check_stop,book=True)
        security_notes.install(presence.check_stop)
    if os.environ.get("AERIS_TEST_AGENTS")=="1":
        presence.confirm=lambda source,label: source=="the local dashboard" and "report agent" in label.lower() and "morning" in label.lower()
        normal_execute=live_skills.execute
        def simulate_outage(step,*args,**kwargs):
            if (scratch/"reminders.busy").exists() and step.kind=="list reminders":
                raise OSError("Temporary test outage")
            return normal_execute(step,*args,**kwargs)
        live_skills.execute=simulate_outage
    if os.environ.get("AERIS_TEST_SOURCE_AUDIO")=="1":
        import numpy as np
        import sounddevice
        from scripts.check_command_audio import Stream
        from backend import named_documents,live_listen
        assert (live_listen.MODEL/"model.bin").is_file(), "Local speech model required"
        named_documents.roots=lambda:[scratch/"Documents"]
        recordings=iter(sorted(scratch.glob("utterance*.npy")))
        def test_stream(**kwargs):
            recording=next(recordings,None)
            return Stream(np.load(recording,allow_pickle=False) if recording else np.zeros(16000,dtype="float32"))
        sounddevice.InputStream=test_stream
        presence.confirm=lambda *_:False
    if os.environ.get("AERIS_TEST_FILE_GROUP")=="1":
        from backend import file_group, live_workbench
        folder=scratch/"Semester"
        file_group.explorer_selection=lambda:None
        live_workbench.picker=lambda mode:[folder/"Lab.txt",folder/"Notes.txt"] if mode=="move_group" else None
        presence.confirm=lambda source,label: (str(folder/"Coursework") in label and "Lab.txt" in label
                                               and "Notes.txt" in label and label.startswith(("Create ", "Restore ")))
    if os.environ.get("AERIS_TEST_NAMED") in {"1","native"}:
        from backend import named_documents
        named_documents.roots=lambda:[scratch/"Documents"]
        def capture(path,stop):
            (scratch/"selected").write_bytes(path.read_bytes())
            return False
        if os.environ["AERIS_TEST_NAMED"]=="1":
            from backend import live_projects,live_workbench
            live_projects.ROOT=scratch
            live_workbench.picker=lambda mode:None
            named_documents.open_document=capture
    if os.environ.get("AERIS_TEST_OFFICE_LIBRARY")=="1":
        from backend import live_projects
        live_projects.ROOT=scratch
        files=iter([scratch/"schedule.docx",scratch/"backup.pptx",scratch/"regions.xlsx"])
        learned_documents.live_workbench.picker=lambda mode:next(files) if mode=="learn" else None
    if os.environ.get("AERIS_TEST_PROJECT")=="1":
        from backend import live_workbench,live_projects
        folder=scratch/"Example"
        live_projects.ROOT=scratch/"reports"
        presence.confirm=lambda source,label:str(folder) in label and label.startswith(("Test and attempt repairs","Run tests","Apply this repair?","Undo this repair?"))
        if not folder.exists():
            folder.mkdir()
            (folder/"report.py").write_text("def total(x): return x*2")
            (folder/"test_report.py").write_text("from report import total\ndef test_total(): assert total(5)==10")
            live_workbench.picker=lambda mode:folder
        else:
            def reject(*args):
                raise AssertionError("Unexpected second folder picker")
            live_workbench.picker=reject
    if os.environ.get("AERIS_TEST_REPORT")=="1":
        from backend import desktop_research
        desktop_research.target_dir=lambda:scratch
        presence.confirm=lambda source,label: label=="1. "+live_skills.Step(
            "desktop_research","the latest AI frameworks").describe()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = desktop_app(port, token=os.environ["AERIS_LIBRARY_TEST_KEY"].encode())
        if os.environ.get("AERIS_TEST_WATCH") == "1":
            from backend import build_watch, live_watch
            import threading
            live_watch.enabled = lambda: True
            monitor = live_watch.Monitor()
            threading.Thread(target=build_watch.run, args=(monitor, None, presence.check_stop,.25), daemon=True).start()
        # Queue the browser's connection even while Uvicorn is starting.
        sock.listen(128)
        print(port, flush=True)
        uvicorn.Server(uvicorn.Config(app, log_level="error")).run(sockets=[sock])


def verify(browser, temp, first, *, native_document=None):
    from playwright.sync_api import expect

    key = secrets.token_hex(24)
    audio_test="--source-audio" in sys.argv
    if audio_test:
        import numpy as np
        from scripts.check_command_audio import samples
        folder=Path(temp)/"Documents"
        folder.mkdir()
        (folder/"Workshop.txt").write_text("Registration is due Friday.\nThe workshop meets in Maple Hall.\n"
                                          "The board approved a second session.\n")
        for i,line in enumerate(("Mira, summarize my workshop text file.","When is the deadline?",
                                 "What decisions were made?", "Read line two.",
                                 "Mira, read line two out loud.","Kai, stop listening.")):
            np.save(Path(temp)/f"utterance{i}.npy",samples(line,"english"),allow_pickle=False)
    server = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve"], cwd=ROOT,
                              stdout=subprocess.PIPE, text=True,
                              env=dict(os.environ, AERIS_LIBRARY_TEST_KEY=key, AERIS_LIBRARY_TEST_DIR=temp,
                                       AERIS_TEST_SOURCE_AUDIO=str(int(audio_test)),
                                       AERIS_TEST_RECALL=str(int("--recall" in sys.argv)),
                                       AERIS_TEST_AGENTS=str(int("--agents" in sys.argv)),
                                       AERIS_TEST_NAMED="native" if native_document else str(int("--named" in sys.argv)),
                                       AERIS_TEST_FILE_GROUP=str(int("--file-group" in sys.argv)),
                                       AERIS_TEST_OFFICE_LIBRARY=str(int("--office-library" in sys.argv)),
                                       AERIS_TEST_PROJECT=str(int("--project" in sys.argv)), AERIS_TEST_REPORT=str(int("--report" in sys.argv)), AERIS_TEST_WATCH=str(int("--watch" in sys.argv))))
    import threading
    drain = None
    try:
        port = int(server.stdout.readline().strip())
        # Keep verbose registry events from blocking the test server on a full pipe.
        def drain_logs():
            for _ in server.stdout:
                pass
        drain = threading.Thread(target=drain_logs, daemon=True)
        drain.start()
        page = browser.new_page(extra_http_headers={"x-aeris-session":key})
        page.set_default_timeout(30000)
        if audio_test:
            page.route(f"http://127.0.0.1:{port}/",lambda route:route.fulfill(
                path=ROOT/"frontend/dist/index.html", content_type="text/html"))
            page.add_init_script("""localStorage.setItem('aeris-dashboard-talk','on');
                localStorage.setItem('aeris-auto-speak','off');
                localStorage.setItem('aeris-language','english')""")
            turns=[]
            answers=[]
            def record_response(response):
                if response.url.endswith("/turn"):
                    answers.append(response.json())
            page.on("response",record_response)
            def capture_command(request):
                if request.url.endswith("/turn"):
                    body=request.post_data_json
                    turns.append((body["text"],body["wake_detected"],bool(body.get("named_source_ref"))))
                    print("Voice turn",turns[-1],flush=True)
            page.on("request",capture_command)
        page.goto(f"http://127.0.0.1:{port}/")
        if audio_test:
            page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=90000)
            assert [(wake,source) for _,wake,source in turns]==[(True,False),(False,True),(False,True),(False,True),(True,True)],turns
            messages=[answer["reply"] for answer in answers]
            assert len(messages)==5 and "Key excerpts" in messages[0],messages
            assert all(a["private"] and a["verified"] and a["silent"] for a in answers)
            assert all(not any(term in a["spoken_summary"] for term in ("Maple","Friday","second session")) for a in answers[:-1])
            assert "[Line 1] Registration is due Friday" in messages[1] and "Maple Hall" not in messages[1],messages
            assert "[Line 3] The board approved a second session." in messages[2] and answers[2]["document_checks"][0]["topic"]=="decisions"
            assert "[Line 2] The workshop meets in Maple Hall" in messages[3] and "Friday" not in messages[3],messages
            assert answers[-1]["spoken_summary"]=="The workshop meets in Maple Hall.",answers[-1]
            speech=page.request.post(f"http://127.0.0.1:{port}/api/presence/speech",
                                     headers={"X-Aeris":"live","x-aeris-session":key,"Origin":f"http://127.0.0.1:{port}"},
                                     data={"text":answers[-1]["spoken_summary"],"language":"english"})
            assert speech.ok and speech.body().startswith(b"RIFF") and len(speech.body())>16000,speech.status
            print("Verified requested passage through local WAV generation")
            expect(page.locator("article.system")).to_have_count(1)
            expect(page.locator("article.system")).to_contain_text(messages[3])
            print("Verified synthetic audio through listen, wake, document retrieval, decision check, line lookup and stop")
            page.close()
            return
        field = page.get_by_label("Message Aeris", exact=True)
        result = page.locator("article.system").last
        def enter(command, expected):
            field.fill(command)
            field.press("Enter")
            expect(result).to_contain_text(expected, timeout=90000)

        if "--recall" in sys.argv:
            page.route(f"http://127.0.0.1:{port}/",lambda route:route.fulfill(
                path=ROOT/"frontend/dist/index.html",content_type="text/html"))
            page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
            page.reload()
            enter("Explain smishing","fraudulent text")
            enter("Compare it with vishing","A caller")
            expect(result).to_contain_text("Smishing")
            enter("Allsopp chapter 4","Chapter 4,")
            enter("Next chapter","Chapter 5,")
            enter("Search my library for workshop","Workshop room")
            enter("What about the room?","Which source")
            page.get_by_role("group",name="Choose a source").get_by_text("Morning",exact=False).click()
            expect(result).to_contain_text("Workshop room Cedar",timeout=100000)
            expect(result).not_to_contain_text("Workshop room Maple")
            print("PASS saved source selection, pending question, comparisons and next chapter")
            page.close()
            return
        if "--network" in sys.argv:
            page.route(f"http://127.0.0.1:{port}/",lambda route:route.fulfill(
                path=ROOT/"frontend/dist/index.html",content_type="text/html"))
            page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
            page.reload()
            enter("Check network security","No settings changed")
            expect(result).to_contain_text("firewall")
            expect(page.get_by_role("button",name="Check network security",exact=True)).to_be_visible()
            enter("Access another system","Which device")
            page.get_by_role("button",name="Remote help for Windows",exact=True).click()
            expect(result).to_contain_text("Quick Assist")
            print("Local review and consent guidance passed")
            page.close()
            return
        if "--service" in sys.argv:
            from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
            class Health(BaseHTTPRequestHandler):
                def do_GET(self):
                    self.server.calls.append(self.path)
                    self.send_response(503 if len(self.server.calls)==1 else 200)
                    self.send_header("Content-Type","application/json")
                    self.end_headers()
                    self.wfile.write(b'{"ok":true,"note":"server-private"}')
                def log_message(self,*args):
                    pass
            page.route(f"http://127.0.0.1:{port}/",lambda route:route.fulfill(
                path=ROOT/"frontend/dist/index.html",content_type="text/html"))
            page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
            page.reload()
            with ThreadingHTTPServer(("127.0.0.1",0),Health) as health:
                health.calls=[]
                thread=threading.Thread(target=health.serve_forever,daemon=True)
                thread.start()
                try:
                    enter("Check whether my backend is running","Which port")
                    enter(str(health.server_port),"HTTP 503")
                    with page.expect_response("**/turn",timeout=15000) as response:
                        page.get_by_role("group",name="Service checks").get_by_role("button",name="Check again").click()
                    expect(result).to_contain_text("HTTP 200",timeout=15000)
                    data=response.value.json()
                    assert data["verified"] and data["private"] and "server-private" not in str(data)
                    assert health.calls==["/health","/health"]
                finally:
                    health.shutdown()
                    thread.join(2)
            print("Dashboard backend clarification, outage and recovery passed")
            page.close()
            return

        if "--agents" in sys.argv:
            page.route(f"http://127.0.0.1:{port}/",lambda route:route.fulfill(
                path=ROOT/"frontend/dist/index.html",content_type="text/html"))
            page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
            page.reload()
            def click(label, expected):
                page.get_by_role("button",name=label,exact=True).click()
                expect(result).to_contain_text(expected,timeout=12000)
            if first:
                enter("Add task Review the lab notes","Saved task")
                enter("Create agent Morning for tasks and reminders","verified v1")
                assert "Review the lab notes" in result.inner_text()
                click("Benchmark morning","3/3 verified")
                assert "Review the lab notes" not in result.inner_text()
                enter("Update agent Morning for notes","verified v2")
                print("Dashboard created, benchmarked and updated the local report agent")
            else:
                enter("List agents","morning v2")
                click("Inspect morning","4/4 verified")
                assert "Review the lab notes" not in result.inner_text()
                click("Restore v1","verified v3")
                assert "Review the lab notes" in result.inner_text()
                click("Inspect morning","active v3")
                click("Run morning","verified v3")
                assert "Review the lab notes" in result.inner_text()
                outage=Path(temp)/"reminders.busy"
                outage.touch()
                click("Run morning","Could not verify reminders")
                assert "Review the lab notes" in result.inner_text()
                expect(page.get_by_role("button",name="Save as PDF",exact=True)).to_have_count(0)
                outage.unlink()
                click("Retry failed checks","Verified 2 of 2 checks")
                expect(page.get_by_role("button",name="Save as PDF",exact=True)).to_be_visible()
                assert "Review the lab notes" in result.inner_text()
                print("Recovered an interrupted briefing and enabled report export after verification")
                enter("Run agent Missing","No such report agent")
                expect(page.locator(".orb-status [role=status]")).not_to_have_text("Verified")
                print("Restart preserved versions and metrics, restored v1 as v3 and verified missing-agent handling")
            page.close()
            return

        if "--file-group" in sys.argv:
            folder=Path(temp)/"Semester"
            target=folder/"Coursework"
            names=("Lab.txt","Notes.txt")
            page.route(f"http://127.0.0.1:{port}/", lambda route: route.fulfill(
                path=ROOT/"frontend/dist/index.html", content_type="text/html"))
            page.reload()
            expect(page.locator("canvas.os-orb")).to_be_visible(timeout=15000)
            voice=page.get_by_role("button",name="Speak replies",exact=True)
            if voice.get_attribute("aria-pressed")=="true":
                voice.click()
            if first:
                folder.mkdir()
                for name in names:
                    (folder/name).write_text(name)
                enter("Create a new folder called Coursework and move these files","Verified move of 2")
                assert all(not (folder/name).exists() and (target/name).read_text()==name for name in names)
                print("Verified two files moved in the dashboard")
            else:
                enter("Undo last file move","Verified restoration of 2")
                assert not target.exists() and all((folder/name).read_text()==name for name in names)
                print("Verified group undo after process restart")
            expect(page.locator(".orb-status [role=status]")).to_have_text("Verified")
            page.close()
            return
        if native_document:
            page.route(f"http://127.0.0.1:{port}/", lambda route: route.fulfill(
                path=ROOT/"frontend/dist/index.html", content_type="text/html"))
            page.reload()
            expect(page.locator("canvas.os-orb")).to_be_visible(timeout=15000)
            field.fill("G, open my college timetable.")
            field.press("Enter")
            expect(result).to_contain_text(native_document, timeout=30000)
            expect(result).to_contain_text("Opened")
            expect(page.locator(".orb-status [role=status]")).to_have_text("Verified")
            page.close()
            return
        if "--named" in sys.argv:
            folder=Path(temp)/"Documents"
            selected=Path(temp)/"selected"
            if first:
                folder.mkdir()
                (folder/"College_Time-Table.txt").write_text("Monday")
                enter("G, open my college timetable.","Sent")
                assert selected.read_text()=="Monday"
                selected.unlink()
            else:
                (folder/"College timetable updated.txt").write_text("Tuesday")
                enter("Open my college timetable","I found 2 documents")
                assert not selected.exists()
                page.get_by_role("button",name="Open 2",exact=True).click()
                expect(result).to_contain_text("Sent",timeout=10000)
                assert selected.read_text()=="Tuesday"
                enter("Find my college timetable","I found 2 documents")
                (folder/"College_Time-Table.txt").write_text("Changed")
                page.get_by_role("button",name="Open 1",exact=True).click()
                expect(result).to_contain_text("file changed",timeout=10000)
                assert selected.read_text()=="Tuesday"
                print("Dashboard single match, multiple matches, correct file handoff and stale selection passed")
                from docx import Document
                for name, location in [("April","Cedar"),("May","Maple")]:
                    doc=Document()
                    doc.add_paragraph(f"The workshop meets in {location} Hall at noon on Friday.")
                    doc.add_paragraph("Registration is due by 12 August." if name=="May" else "Registration is due by 2 April.")
                    if name=="May":
                        for index in range(1,9):
                            doc.add_paragraph(f"The committee approved proposal {index}.")
                    doc.save(folder/f"Workshop {name}.docx")
                enter("Find my Workshop Word document and summarize it","Choose a number to summarize")
                page.get_by_role("button",name="Summarize 2",exact=True).click()
                expect(result).to_contain_text("Maple Hall",timeout=30000)
                assert "Cedar" not in result.inner_text() and "[Paragraph 1]" in result.inner_text()
                with page.expect_response("**/turn", timeout=30000) as review:
                    page.get_by_role("button",name="Review key details",exact=True).click()
                assert review.value.ok,review.value.status
                assert len(review.value.json().get("document_checks",[]))==6,review.value.json()
                expect(result).to_contain_text("6/6 checks verified",timeout=15000)
                assert "[Paragraph 2] Registration is due by 12 August." in result.inner_text()
                assert "No matching wording" in result.inner_text() and "2 April" not in result.inner_text()
                print("Verified six specialist checks with a citation from the selected document")
                enter("What decisions were made?", "1/1 checks verified")
                assert "[Paragraph 3] The committee approved proposal 1." in result.inner_text()
                assert "proposal 7." not in result.inner_text() and "Registration" not in result.inner_text()
                more=page.get_by_role("button",name="Show more matches",exact=True)
                more.click()
                expect(result).to_contain_text("[Paragraph 9] The committee approved proposal 7.",timeout=15000)
                assert "proposal 8." in result.inner_text() and "proposal 6." not in result.inner_text()
                expect(more).to_have_count(0)
                print("Conversational decision lookup and remaining Word citations passed")
                enter("When is the deadline?","Original Word")
                assert "[Paragraph 2]" in result.inner_text() and "12 August" in result.inner_text()
                assert "2 April" not in result.inner_text()
                page.get_by_role("button",name="Ask about this file",exact=True).click()
                expect(field).to_have_value("In this document, ")
                field.press("End")
                field.press_sequentially("show paragraph 1")
                field.press("Enter")
                expect(result).to_contain_text("Maple Hall", timeout=15000)
                assert "12 August" not in result.inner_text()
                page.get_by_role("button",name="Close source",exact=True).click()
                expect(result).to_contain_text("Document context closed")
                expect(page.get_by_role("group",name="Document source")).to_have_count(0)
                print("Source lookup, paraphrased deadline, exact citation and close passed")
                enter("Find deadlines and risks in my Workshop","Choose a number to review")
                page.get_by_role("button",name="Review 1",exact=True).click()
                expect(result).to_contain_text("2/2 checks verified",timeout=15000)
                assert "[Paragraph 2] Registration is due by 2 April." in result.inner_text()
                assert "12 August" not in result.inner_text()
                for region,price in [("East",42),("West",80)]:
                    (folder/f"Sales {region}.csv").write_text(f"Sales\n{price}\n10\n")
                enter("Find my Sales CSV and create a report","Choose a number to analyze")
                page.get_by_role("button",name="Analyze 2",exact=True).click()
                expect(result).to_contain_text("Verified report saved",timeout=15000)
                report,=(Path(temp)/"Reports").glob("data-*.html")
                html=report.read_text(encoding="utf8")
                assert "Sales West.csv" in html and "Mean 45" in html
                enter("What is the total Sales?","90")
                assert selected.read_text()=="Tuesday"
                print("Selected Word summary, CSV report and numeric follow-up passed")
            page.close()
            return
        if "--office-library" in sys.argv:
            if first:
                from docx import Document
                from pptx import Presentation
                doc=Document()
                doc.add_paragraph("The Orion workshop begins at 7:45 AM. The meeting room is Cedar.")
                doc.save(Path(temp)/"schedule.docx")
                deck=Presentation()
                deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text="The Orion workshop begins at noon in Maple."
                deck.save(Path(temp)/"backup.pptx")
                enter("Learn this Word document as Schedule","Learned #1")
                enter("Learn my PowerPoint as Backup","Learned #2")
                from openpyxl import Workbook
                book=Workbook()
                book.active.title="North"
                book.active.append(["Sales"])
                book.active.append([125])
                book.active.append([9000])
                book.active.row_dimensions[3].hidden=True
                book.active.append([225])
                south=book.create_sheet("South")
                south.append(["Sales"])
                south.append([800])
                book.save(Path(temp)/"regions.xlsx")
                enter("Learn this Excel workbook as Regions","Learned #3")
                for name in ("schedule.docx","backup.pptx","regions.xlsx"):
                    (Path(temp)/name).unlink()
                print("Imported Office files, removed test originals and closing process")
            else:
                enter("Search document #1 for Orion","paragraph 1")
                page.get_by_role("button",name="Ask document #1").click()
                expect(field).to_have_value("In this document, ")
                field.fill(field.input_value()+"which room is the Orion workshop in?")
                field.press("Enter")
                expect(result).to_contain_text("Source passages",timeout=90000)
                reply=result.inner_text()
                assert "Cedar" in reply.split("Source passages")[0] and "Maple" not in reply,reply
                page.get_by_role("button",name="Close document").click()
                expect(page.get_by_text("Cedar",exact=False)).to_have_count(0)
                enter("Search document #2 for Orion","slide 1")
                assert "Maple" in result.inner_text() and "Cedar" not in result.inner_text()
                print("Restarted, verified local answer, isolated sources and closed document")
                enter("Ask workbook #3 for total Sales","More than one sheet matches")
                page.get_by_role("button",name="Use North",exact=True).click()
                expect(result).to_contain_text("Source rows · 2, 4",timeout=10000)
                assert "350" in result.inner_text() and "9000" not in result.inner_text()
                enter("What about South?","800")
                assert "Source rows · 2" in result.inner_text() and "350" not in result.inner_text()
                print("Excel snapshot restored, sheet selection and follow-up calculation verified")
                page.get_by_role("button",name="Save local HTML report",exact=True).click()
                expect(result).to_contain_text("Verified report saved",timeout=10000)
                report, = (Path(temp)/"Reports").glob("data-*.html")
                page.goto(report.as_uri())
                expect(page.locator("h1")).to_have_text("Regions")
                expect(page.locator("section h2")).to_have_text(["North","South"])
                assert "9000" not in page.locator("body").inner_text()
                print("Verified the saved HTML report and both worksheets in Edge")
            page.close()
            return
        if "--project" in sys.argv:
            speech=[]
            page.on("request",lambda req:speech.append(req.url) if req.url.endswith("/speech") else None)
            if first:
                enter("Remember for this project: Fix the report then review formatting","Saved a checkpoint")
                expect(page.get_by_role("button",name="Inspect last project")).to_be_visible()
                (Path(temp)/"Example/report.py").write_text("def total(x)\n    return x*2\n")
                print("Saved a verified local project checkpoint")
            else:
                enter("Mira, last project continue pannu","Modified (1)")
                expect(result).to_contain_text("Fix the report then review formatting")
                expect(result).to_contain_text("report.py · line 1")
                with page.expect_request("**/api/presence/turn") as request:
                    page.get_by_role("button",name="Inspect last project").click()
                    expect(result).to_contain_text("Parsed 2 of 2")
                assert request.value.post_data_json["history"]==[]
                page.get_by_role("button",name="Find affected tests").click()
                expect(result).to_contain_text("test_report.py L1 → report.py (modified)")
                expect(result).to_contain_text("syntax error")
                extra=Path(temp)/"Example/extra"
                extra.mkdir()
                (extra/"pyproject.toml").write_text("")
                (extra/"count.py").write_bytes(b"def triple(x)\n    return x*3\n")
                (extra/"test_count.py").write_text(
                    "import pytest\nfrom count import triple\n"
                    "@pytest.mark.parametrize('x, expected', [(2,6),(0,0),(-3,-9)])\n"
                    "def test_three(x,expected): assert triple(x)==expected\n"
                    "def test_invalid():\n    with pytest.raises(TypeError): triple(None)\n")
                tests_before=(extra/"test_count.py").read_bytes()
                second=(extra/"count.py").read_bytes()
                page.get_by_role("button",name="Run project tests").click()
                expect(result).to_contain_text("SyntaxError",timeout=60000)
                page.get_by_role("button",name="Test and repair a copy").click()
                expect(result).to_contain_text("Confirmed in a fresh run",timeout=90000)
                assert (Path(temp)/"Example/report.py").read_text().startswith("def total(x)\n")
                copy,=(Path(temp)/"reports").glob("*/source/report.py")
                assert "def total(x):" in copy.read_text()
                enter("Continue my last project","repaired copy only")
                original=Path(temp)/"Example/report.py"
                before=original.read_bytes()
                for button,expected in [("Review last repair","Verified repair preview"),
                                        ("Apply last repair","5 tests passed on the updated project"),
                                        ("Undo last repair","Restored and verified")]:
                    page.get_by_role("button",name=button).click()
                    expect(result).to_contain_text(expected,timeout=90000)
                    assert original.read_bytes()==(copy.read_bytes() if button.startswith("Apply") else before)
                    if button.startswith("Apply"):
                        enter("Continue my last project","Last verified run")
                        expect(result).to_contain_text("5 tests passed on the updated project")
                    if button.startswith("Review"):
                        expect(result).to_contain_text("count.py")
                    repaired=(copy.parent/"extra/count.py").read_bytes()
                    assert repaired!=second
                    assert (extra/"count.py").read_bytes()==(repaired if button.startswith("Apply") else second)
                    assert (extra/"test_count.py").read_bytes()==(copy.parent/"extra/test_count.py").read_bytes()==tests_before
                print("Verified two-package review, application and byte-exact undo")
                print("Verified syntax failure, separate repair copy, fresh run and remembered evidence")
                enter("Forget last project shortcut","removed the recent project shortcut")
                enter("Continue my last project","No recent project")
                print("Restart, changed source, inspection, private history and unlink passed")
            assert not speech,speech
            page.close()
            return

        if "--report" in sys.argv:
            if first:
                canvas=page.locator("canvas[data-character]")
                expect(canvas).to_be_visible(timeout=30000)
                import io,wave
                quiet=io.BytesIO()
                with wave.open(quiet,"wb") as track:
                    track.setparams((1,2,16000,0,"NONE",""))
                    track.writeframes(bytes(3200))
                page.route("**/api/presence/speech**",lambda route:route.fulfill(
                    content_type="audio/wav",body=quiet.getvalue()))
                with page.expect_response("**/api/presence/turn",timeout=90000) as response:
                    field.fill("G, research the latest AI frameworks, compare them, create a report and save it on my desktop.")
                    field.press("Enter")
                    expect(page.locator(".live-thread [role=status]")).to_contain_text("Research agent",timeout=10000)
                    expect(canvas).to_have_attribute("data-activity","research")
                data=response.value.json()
                assert data.get("verified") and "verified" in data["spoken_summary"],str(data)[:120]
                expect(canvas).to_have_attribute("data-activity","success")
                (file,)=Path(temp).glob("Aeris research *.txt")
                contents=file.read_text(encoding="utf8")
                assert contents in data["reply"] and str(file) in data["reply"]
                assert contents.count("https://github.com/")>=2
                print("Research agent progress, verified file, source links and avatar reaction passed")
            else:
                enter("Show research history","READY")
                result.get_by_role("button",name="Open report 1").click()
                expect(result).to_contain_text("Stable releases")
                (file,)=Path(temp).glob("Aeris research *.txt")
                assert file.read_text(encoding="utf8").strip() in result.inner_text()
                print("Reopened identical research after restarting the service")
            page.close()
            return

        if "--watch" in sys.argv:
            import shutil
            page.route("**/api/presence/speech**", lambda r:r.fulfill(status=204))
            feed = page.get_by_label("Aeris build activity")
            if first:
                enter("watch codex aeris built and report", "watching")
                expect(feed).to_contain_text("Live build activity")
                page.close()
                subprocess.run([shutil.which("npm.cmd"), "run", "check"], cwd=ROOT/"frontend",
                               timeout=75, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
                import time
                time.sleep(2)
                print("Headless build after closing chat passed")
                return
            enter("Aeris build status", "TypeScript check passed")
            expect(feed).to_contain_text("TypeScript check passed")
            page.get_by_role("button",name="Stop watching",exact=True).click()
            expect(result).to_contain_text("Stopped watching")
            expect(feed).to_have_count(0)
            print("Live report after restart and stop button passed")
        elif "--research" in sys.argv:
            if first:
                page.get_by_label("Skills", exact=True).select_option(label="Research")
                page.get_by_role("button", name="Search GitHub for FastAPI", exact=True).click()
                expect(field).to_have_value("Search GitHub for FastAPI")
                field.press("Enter")
                expect(result).to_contain_text("https://github.com/", timeout=90000)
                print("GitHub retrieval passed")
            else:
                enter("Show research history", "READY")
                result.get_by_role("button", name="Open report 1").click()
                expect(result).to_contain_text("https://github.com/")
                result.get_by_role("button", name="Save source excerpts to my library").click()
                expect(result).to_contain_text("semantic and keyword", timeout=60000)
                enter("Search my library for FastAPI", "https://github.com/")
                assert "Local interpretation" not in result.inner_text()
                print("Restart, history, excerpt import and cited retrieval passed")
        elif first:
            page.get_by_label("Skills", exact=True).select_option(label="Document library")
            page.get_by_role("button", name="Learn this document", exact=True).click()
            expect(field).to_have_value("Learn this document")
            page.locator('input[type="file"]').first.set_input_files(dict(
                name="observatory.txt", mimeType="text/plain",
                buffer=b"The observatory opens at 7:45 PM on Fridays. Visitors take the violet shuttle."))
            expect(page.get_by_text("Text attached", exact=False)).to_be_visible()
            canvas=page.locator('canvas[data-character]')
            expect(canvas).to_be_visible(timeout=30000)
            with page.expect_response("**/memory-turn",timeout=90000) as response:
                enter("Learn this document as Visitor guide", "semantic and keyword")
            assert response.value.json().get("verified") is True
            expect(canvas).to_have_attribute("data-activity","success")
            print("3D reaction to verified document save passed")
            print("Encrypted local import and embedding passed")
            # Exercise the built home page against this same isolated library.
            page.route(f"http://127.0.0.1:{port}/", lambda route: route.fulfill(
                path=ROOT/"frontend/dist/index.html", content_type="text/html"))
            page.reload()
            orb = page.locator("canvas.os-orb")
            expect(orb).to_be_visible(timeout=15000)
            status=page.locator(".orb-status [role=status]")
            for expected in ("Learned #2", "Already learned"):
                page.locator('input[type="file"]').first.set_input_files(dict(
                    name="schedule.txt", mimeType="text/plain", buffer=b"Monday is the maintenance day."))
                expect(page.get_by_text("Text attached",exact=False)).to_be_visible()
                enter("Learn this document as Schedule",expected)
                if expected.startswith("Learned"):
                    expect(status).to_have_text("Verified")
                    expect(orb).to_have_attribute("data-signal","verify")
                else:
                    expect(status).not_to_have_text("Verified")
                    expect(orb).not_to_have_attribute("data-signal","verify")
            enter("Forget document #2","Forgot document")
            print("Home orb verified new save and withheld verification on duplicate")
        else:
            enter("Ask my library when does the observatory open on Friday?", "Source passages")
            reply = result.inner_text()
            assert "7:45" in reply.split("Source passages")[0] and "Visitor guide" in reply and "line 1" in reply
            print("Restart, local answer and source line passed")
            with page.expect_request("**/memory-turn") as request:
                enter("Show my library", "1 passage")
            assert request.value.post_data_json["history"] == []
            enter("Forget document #1", "Forgot document")
            enter("Show my library", "empty")
            print("Private history, deletion and empty library passed")
        page.close()
    finally:
        server.terminate()
        server.wait(10)
        if drain:
            drain.join(5)
        server.stdout.close()


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve()
    else:
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as api:
            browser = api.chromium.launch(channel="msedge", args=["--mute-audio","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
            try:
                verify(browser, temp, True)
                if not {"--source-audio","--service","--network","--recall"}.intersection(sys.argv):
                    verify(browser, temp, False)
            finally:
                browser.close()
