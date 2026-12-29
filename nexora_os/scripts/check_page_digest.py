"""Live public-site check in the same isolated Chromium panel used by Aeris Windows."""
import sys,time,tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QSplitter
from PySide6.QtWebEngineWidgets import QWebEngineView
from aeris_browser import BrowserPanel
from backend import presence,site_navigation

app=QApplication([])
shell=QSplitter()
shell.resize(1200,750)
shell.addWidget(QWebEngineView())
panel=BrowserPanel(shell,shell.show)
shell.addWidget(panel)
assert panel.profile.isOffTheRecord()
with tempfile.TemporaryDirectory() as tmp,ThreadPoolExecutor(max_workers=1) as pool:
    presence.DATA=Path(tmp)
    turn=presence.routes().routes[0].endpoint
    from backend import desktop_research, live_skills, research_office, embedded_browser as browser
    desktop_research.target_dir=lambda:Path(tmp)
    live_skills.DB=Path(tmp)/"test.db"
    def ask(text,ref=""):
        job=pool.submit(turn,presence.Conversation(text=text,browser_ref=ref))
        start=time.monotonic()
        while not job.done() and time.monotonic()-start<60:
            app.processEvents()
            time.sleep(.01)
        result=job.result(timeout=.2)
        print(text,ascii(result["reply"][:340]),flush=True)
        assert result["verified"],result
        return result
    url="https://www.python.org/about/"
    first=ask("Open "+url+" then summarize it then save it as a Word document")
    assert first["workflow"]["verified"]==3 and panel.loaded
    ref=first["browser_ref"]
    report=browser.saved_report(ref)
    assert report.items[0].url==url
    ask("Save this report as PowerPoint",ref)
    for fmt in ("docx","pptx"):
        file,=Path(tmp).glob("*."+fmt)
        assert research_office.verified(file.read_bytes(),fmt,report)
    ask("Recheck these sources",ref)
    generation=panel.generation
    ask("Summarize this page and save it to my notes")
    assert generation==panel.generation
    assert url in live_skills.notebook(live_skills.Step("list notes"))
    print("PASS real browser, summary, Word, PowerPoint, source recheck and notes")
    long=ask("Summarize https://docs.python.org/3/tutorial/introduction.html")
    key=long["browser_ref"]
    saved=browser.saved_report(key)
    offset=saved.pages[0].lower().find("fibonacci")
    print("Captured",len(saved.pages[0]),"characters, first match at",offset)
    assert offset>5800
    generation=panel.generation
    found=ask("Show the passage about Fibonacci",key)
    assert "fibonacci" in found["reply"].lower() and panel.generation==generation
    print("PASS long article retrieval without reloading")
    response=ask("What does the page say about Fibonacci?",key)
    assert "[1]" in response["reply"] and "fibonacci" in response["reply"].lower()
    assert panel.generation==generation
    print("PASS cited local follow-up")
    focused=ask("Open https://docs.python.org/3/tutorial/introduction.html and tell me what the Fibonacci series is and save it to notes")
    assert focused["workflow"]["verified"]==3
    evidence=browser.saved_report(focused["browser_ref"]).summary.lower()
    assert "fibonacci" in evidence and "sum of two elements" in evidence
    assert "sum of two elements" in live_skills.notebook(live_skills.Step("list notes")).lower()
    print("PASS one request to open, find relevant text and save evidence")
    linked=ask("Open https://docs.python.org/3/tutorial/ and tell me what list comprehensions are and save it to notes")
    source=browser.saved_report(linked["browser_ref"])
    assert source.items[0].url=="https://docs.python.org/3/tutorial/datastructures.html"
    assert "concise way to create lists" in source.summary
    assert source.items[0].url in live_skills.notebook(live_skills.Step("list notes"))
    assert panel.view.url().path()=="/3/tutorial/"
    print("PASS linked chapter evidence saved without leaving the index")
    check=ask("Recheck these sources",linked["browser_ref"])
    assert "All saved passages" in check["reply"]
    print("PASS linked chapter passages verified in the rendered page")
    combined=ask("Open https://docs.python.org/3/tutorial/ then tell me what list comprehensions are then save it as Word and PowerPoint then add task to review list comprehensions")
    assert combined["workflow"]["verified"]==5
    combined_report=browser.saved_report(combined["browser_ref"])
    assert "concise way to create lists" in combined_report.summary
    for fmt in ("docx","pptx"):
        files=list(Path(tmp).glob("*."+fmt))
        assert len(files)==2 and sum(research_office.verified(f.read_bytes(),fmt,combined_report) for f in files)==1
    assert "review list comprehensions" in live_skills.notebook(live_skills.Step("list tasks"))
    print("PASS linked research, verified Word and PowerPoint output and task in one instruction")
    from backend import live_learning
    live_learning.setting("enable")
    original=set(Path(tmp).glob("*.pptx"))
    direct=ask("Make me a PowerPoint about list comprehensions from https://docs.python.org/3/tutorial/")
    target,=set(Path(tmp).glob("*.pptx"))-original
    report=browser.saved_report(direct["browser_ref"])
    assert "concise way to create lists" in report.summary
    assert research_office.verified(target.read_bytes(),"pptx",report)
    generation=panel.generation
    old=set(Path(tmp).iterdir())
    both=ask("I need a Word report and slides based on this article")
    assert panel.generation==generation
    summary=browser.saved_report(both["browser_ref"])
    for fmt in ("docx","pptx"):
        target,=set(Path(tmp).glob("*."+fmt))-old
        assert research_office.verified(target.read_bytes(),fmt,summary)
    print("PASS local model planned a focused presentation and two current-page exports")
    # The index is still open, but this conversation refers to the linked chapter.
    before=set(Path(tmp).glob("*.pptx"))
    again=ask("Make slides from that",direct["browser_ref"])
    deck,=set(Path(tmp).glob("*.pptx"))-before
    assert panel.generation==generation and research_office.verified(deck.read_bytes(),"pptx",report)
    assert not research_office.verified(deck.read_bytes(),"pptx",summary)
    print("PASS chat reference kept the chapter instead of the open index")
    import subprocess
    from backend import learned_documents as docs
    docs.location=lambda:Path(tmp)/"documents.sqlite3"
    docs.embeddings=lambda texts,stop:[None]*len(texts)
    ask("Save these sources to my library",direct["browser_ref"])
    subprocess.run([sys.executable,"-c","""
import sys
from pathlib import Path
from backend import learned_documents as docs, embedded_browser as eb, desktop_research, presence, research_office
folder=Path(sys.argv[1])
presence.DATA=folder
docs.location=lambda:folder/"documents.sqlite3"
desktop_research.target_dir=lambda:folder
def unexpected(*args,**kwargs):
    raise AssertionError("Unexpected navigation or generation")
eb.requests.put_nowait=unexpected
presence.answer=unexpected
assert not eb._reports
old=set(folder.glob("*.docx"))
turn=presence.routes().routes[0].endpoint
result=turn(presence.Conversation(text="Create a Word report from my saved research on data structures"))
assert result["verified"],result
restored=eb.saved_report(result["browser_ref"])
assert "concise way to create lists" in restored.summary
file,=set(folder.glob("*.docx"))-old
assert research_office.verified(file.read_bytes(),"docx",restored)
""",tmp],cwd=Path(__file__).resolve().parents[1],check=True,timeout=30)
    print("PASS fresh process, encrypted single-source restore and Word export without browser or model")
    def offline(body,**kwargs):
        if "intent" in kwargs["control_plan"][1]["properties"]:
            raise AssertionError("Already verified procedure should skip planning")
        raise presence.HTTPException(503)
    presence.answer=offline
    before=set(Path(tmp).glob("*.docx"))
    reuse=ask("Prepare a Word report about Fibonacci from https://docs.python.org/3/tutorial/introduction.html")
    assert "Reused a verified procedure" in reuse["reply"]
    file,=set(Path(tmp).glob("*.docx"))-before
    saved=browser.saved_report(reuse["browser_ref"])
    assert "sum of two elements" in saved.summary and research_office.verified(file.read_bytes(),"docx",saved)
    live_learning.setting("disable")
    def unavailable(*a,**kwargs):
        raise presence.HTTPException(503)
    presence.answer=unavailable
    before=set(Path(tmp).glob("*.pptx"))
    fallback=ask("Turn this page into slides")
    assert "model was unavailable" in fallback["reply"]
    file,=set(Path(tmp).glob("*.pptx"))-before
    assert research_office.verified(file.read_bytes(),"pptx",browser.saved_report(fallback["browser_ref"]))
    print("PASS automatic procedure reuse with a new topic, URL and output, then offline fallback with learning off")
shell.close()
