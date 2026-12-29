"""Run the Windows browser panel and issue real conversation requests."""
import sys, time, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QSplitter,QWidget
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtCore import QTimer
from aeris_browser import BrowserPanel
from backend import presence

app=QApplication([])
shell=QSplitter()
shell.resize(1200,750)
home=QWebEngineView()
shell.addWidget(home)
browser=BrowserPanel(shell,shell.show)
shell.addWidget(browser)
assert browser.profile.isOffTheRecord() and browser.profile!=home.page().profile()
with tempfile.TemporaryDirectory() as tmp,ThreadPoolExecutor(max_workers=1) as pool:
    presence.DATA=Path(tmp)
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith('/turn'))
    def ask(text,ok=True):
        future=pool.submit(turn,presence.Conversation(text=text,browser_ref=getattr(ask,"ref","")))
        end=time.monotonic()+90
        while not future.done() and time.monotonic()<end:
            app.processEvents()
            time.sleep(.01)
        result=future.result(timeout=.2)
        ask.ref=result.get("browser_ref","")
        print(text,result['verified'],ascii(result['reply'][:170]),flush=True)
        assert result['verified']==ok and result['private']
        return result['reply']
    ask("Open Aeris browser")
    assert browser.isVisible()
    ask("Open https://example.com and find domain")
    assert "Example Domain" in ask("Read this page")
    ask("Find domain on this page")
    assert "Learn more" in ask("List links on this page") and browser.links
    ask("Open link number 1")
    assert "iana.org" in browser.view.url().host()
    ask("Go back in browser")
    ask("Open http://127.0.0.1:8000 in Aeris browser",False)
    browser.view.page().runJavaScript("""document.body.innerHTML='<label>Topic<input type="text"></label><input type="password" aria-label="Password"><button>Show</button><p></p>';
    document.querySelector('button').onclick=()=>document.querySelector('p').innerText='Selected '+document.querySelector('input').value""")
    controls=ask("List controls on this page")
    assert "Topic" in controls and "Password" not in controls
    ask("Enter pottery in Topic on this page")
    ask("Enter sample in Password on this page",False)
    presence.confirm=lambda *_:False
    ask("Click Show on this page",False)
    presence.confirm=lambda _,msg:'"Show"' in msg and 'https://example.com' in msg
    ask("Click Show on this page and check for Selected pottery")
    ask("Click Show on this page and check for Selected pottery",False)
    from backend import desktop_research
    desktop_research.target_dir=lambda:Path(tmp)
    report=ask("Compare https://example.com and https://www.iana.org/help/example-domains in Aeris browser and save a report on my desktop")
    saved,=Path(tmp).glob("Aeris comparison *.txt")
    assert report.endswith(saved.read_text("utf-8")) and "https://www.iana.org/help/example-domains" in report
    assert "[1]" in report and "[2]" in report
    research=ask("Research solar energy in Aeris browser")
    assert "solar energy" in research.lower() and research.count("https://")>=2
    assert ask.ref
    ask("Save this research as a Word document on my desktop")
    ask("Save this research as a PowerPoint presentation on my desktop")
    assert len(list(Path(tmp).glob("*.docx")))==len(list(Path(tmp).glob("*.pptx")))==1
    from backend import learned_documents as docs
    docs.location=lambda:Path(tmp)/"browser-library.db"
    assert "Learned #" in ask("Save these sources to my library")
    assert docs.location().exists()
    assert len(list(Path(tmp).glob("Aeris comparison *.txt")))==1
    print(ascii(research.split("Coverage limits")[-1][:480]))
    ask("Hide Aeris browser")
    assert browser.isHidden()
    print("PASS native split pane, isolated profile, live navigation, extraction and link following")
shell.close()
