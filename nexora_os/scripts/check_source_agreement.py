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
    urls=["https://docs.python.org/3.13/tutorial/introduction.html","https://docs.python.org/3.14/tutorial/introduction.html"]
    data=ask("Compare "+" and ".join(urls)+" in the browser")
    assert data["source_count"]==2
    generation=panel.generation
    checked=ask("Do these sources agree about Fibonacci?",data["browser_ref"])
    text=checked["reply"]
    assert panel.generation==generation and "Repeated wording" in text
    assert "share a host" in text and all(url in text for url in urls)
    print("PASS live same-host repetition and citations")
shell.close()
