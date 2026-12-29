"""Live public-site check in the same isolated Chromium panel used by Aeris Windows."""
import sys,time,tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QSplitter
from PySide6.QtWebEngineWidgets import QWebEngineView
from aeris_browser import BrowserPanel
from backend import presence,site_navigation,live_skills

app=QApplication([])
shell=QSplitter()
if "--hidden" in sys.argv:
    from PySide6.QtCore import Qt
    shell.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
shell.resize(1200,750)
shell.addWidget(QWebEngineView())
panel=BrowserPanel(shell,shell.show)
shell.addWidget(panel)
assert panel.profile.isOffTheRecord()
with tempfile.TemporaryDirectory() as tmp,ThreadPoolExecutor(max_workers=1) as pool:
    presence.DATA=Path(tmp)
    live_skills.DB=Path(tmp)/"tasks.db"
    turn=presence.routes().routes[0].endpoint
    ref=turn(presence.Conversation(text="Open my student portal"))["choice"]
    assert turn(presence.Conversation(text="What time is it?",choice=ref))["aside"]
    questions=["PMIST","open pmist studentportal","pmist studentportal web page","Open my student portal"]
    if "--model" in sys.argv:
        questions.insert(1,"Can you get me to where PMIST students log in?")
        questions.insert(2,"Take me to where I can check my grades at PMIST")
        questions.insert(3,"Take me to where I can check my grades at PMIST and add a task to review scores then list tasks")
        questions.append("Run my weekly review routine")
    for question in questions:
        if question=="Open my student portal":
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
        assert result.get("verified") and result["browser_open"] and panel.loaded
        assert panel.view.url().host()=="pmiststudentportal.in"
        assert "Periyar Maniammai" in panel.view.title()
        assert "pmu.edu" in result["reply"]
        if "list tasks" in question:
            assert result["workflow"]["verified"]==3 and "review scores" in result["reply"]
            from backend import live_routines
            step,preview=live_routines.prepare("weekly review",result["routine_draft"])
            assert preview["steps"]==3 and preview["nodes"][0]["group"]=="Browser"
            assert live_routines.manage(step).startswith("Saved.")
            generation=panel.generation
            review=turn(presence.Conversation(text="What will my weekly review routine do?"))
            assert review["private"] and "review scores" in review["reply"] and generation==panel.generation
        if question=="Run my weekly review routine":
            assert result["workflow"]["verified"]==3 and result["reply"].count("review scores")==2
            print("PASS saved three-step routine, preview without navigation and live replay")
    if "--model" in sys.argv and "--phone" in sys.argv:
        from backend import phone_routines
        from backend.drawing_revision import phone_session
        from companion_bridge import create_bridge
        import asyncio,httpx
        phone_routines.registered=lambda:{"a"*64:{"name":"Fixture"}}
        presence.confirm=lambda source,text,persistent=False:persistent and "Fixture" in text
        assert turn(presence.Conversation(text="Allow routine weekly review on my phone"))["verified"]
        bridge=create_bridge("sample",registered=True)
        async def phone():
            with phone_session("a"*64):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=bridge),base_url="http://127.0.0.1") as client:
                    response=await client.post("/api/presence/turn",headers={"Authorization":"Bearer sample"},
                                               json={"text":"Run routine weekly review"})
                    response.raise_for_status()
                    return response.json()
        before=panel.generation
        job=pool.submit(asyncio.run,phone())
        end=time.monotonic()+70
        while not job.done() and time.monotonic()<end:
            app.processEvents()
            time.sleep(.01)
        result=job.result(timeout=.2)
        assert result["verified"] and "Task count 3" in result["reply"] and "review scores" not in str(result),result
        assert panel.generation>before and panel.loaded and panel.view.url().host()=="pmiststudentportal.in"
        print("PASS phone fixture through PC bridge, live portal, only count returned")
    print("PASS interrupted follow-up, both phrases and encrypted recall reached the student portal")
shell.close()
