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
    from backend import live_apps
    assert live_apps.absent("wikipedia")
    def no_prompt(*args):
        raise AssertionError("Should not need launch permission")
    presence.confirm=no_prompt
    first=turn(presence.Conversation(text="Open Wikipedia"))
    assert first["suggestion"].lower()=="open wikipedia website",first
    ref=""
    from backend import live_skills
    live_skills.DB=Path(tmp)/"tasks.db"
    pending=turn(presence.Conversation(text="Add task to study then open Wikipedia then list tasks"))
    assert pending["workflow"]["verified"]==1
    ref=pending["choice"]
    questions=["Yes","Open Wikipedia","System health then open Wikipedia then list tasks"]
    while questions:
        question=questions.pop(0)
        if question=="Open Wikipedia":
            site_navigation._cache.clear()
            def unexpected_search(term):
                raise AssertionError("Should use saved sources")
            site_navigation.search=unexpected_search
        start=time.monotonic()
        job=pool.submit(turn,presence.Conversation(text=question,choice=ref))
        ref=""
        while not job.done() and time.monotonic()-start<65:
            app.processEvents()
            time.sleep(.01)
        result=job.result(timeout=.2)
        print(question,round(time.monotonic()-start,1),ascii(result["reply"][:240]),flush=True)
        if result.get("choice"):
            print("Candidate sites",result["choices"])
            assert question=="Yes" and result["workflow"]["verified"]==1
            pick=next(i for i,label in enumerate(result["choices"],1)
                      if label.removeprefix("www.")=="wikipedia.org")
            ref=result["choice"]
            questions.insert(0,str(pick))
            continue
        assert result.get("verified") and result["browser_open"] and panel.loaded
        if question!="Open Wikipedia":
            assert result["workflow"]["verified"]==3 and "#1 study" in result["reply"]
            assert "#2 study" not in result["reply"]
        assert panel.view.url().host().removeprefix("www.")=="wikipedia.org"
        assert "Wikipedia" in panel.view.title()
    print("PASS absent Windows app, website discovery, encrypted recall and verified browser fallback")
shell.close()
