"""Offline Qt integration check. Run from nexora_os with python -m scripts.check_result_browser."""
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus

def main():
    with tempfile.TemporaryDirectory() as root:
        os.environ["AERIS_DATA_ROOT"]=root
        from PySide6.QtWidgets import QApplication,QSplitter,QWidget
        from PySide6.QtCore import Qt,QTimer,QUrl
        from aeris_browser import BrowserPanel,Filter,Page
        from backend import presence,page_actions
        from pathlib import Path
        presence.DATA=Path(root)
        def unexpected(*a,**kw):
            raise AssertionError("Unexpected action")
        presence.launch=presence.answer=unexpected
        approved=[]
        def approve(source,label):
            approved.append(label)
            return True
        presence.confirm=approve
        app=QApplication([])
        shell=QSplitter()
        shell.setAttribute(Qt.WA_DontShowOnScreen,True)
        shell.addWidget(QWidget())
        panel=BrowserPanel(shell,lambda:None)
        shell.addWidget(panel)
        shell.resize(1100,680)
        shell.show()
        class Offline(Filter):
            def interceptRequest(self,info):
                if info.requestUrl().scheme() not in ("data","about","blob"):
                    info.block(True)
        guard=Offline(panel.profile)
        panel.profile.setUrlRequestInterceptor(guard)
        original=Page.acceptNavigationRequest
        Page.acceptNavigationRequest=lambda self,url,*args:url.scheme()=="data" or original(self,url,*args)
        query="climate & ocean temperature"
        search=page_actions.SEARCH+quote_plus(query)
        first="https://example.org/science"
        second="https://example.com/library"
        pages={search:"""<title>Search</title>
            <div class="result--ad"><a class="result__a" href="https://example.org/ad">Ad</a></div>
            <div style="opacity:0"><a class="result__a" href="https://example.org/hidden">Hidden</a></div>
            <a class="result__a" href="/l/?uddg=https%3A%2F%2Fexample.org%2Fscience">Coastal science</a>
            <a class="result__a" href="https://example.org/science">Duplicate</a>
            <a class="result__a" href="https://example.com/library">Marine library</a>""",
            first:"""<title>Coastal science</title>
            <label>Notes<input></label><label>Country<input required></label><label>Department<input></label>""",second:"""<title>Marine library</title>
            <label>Region<input value="Keep this draft"></label>
            <label>City<input onclick="this.dataset.clicks=String(1+Number(this.dataset.clicks||0))"></label>
            <label>Country<input onclick="this.dataset.clicks=String(1+Number(this.dataset.clicks||0))"></label>
            <label>Subject<input></label><label>Subject<input></label>
            <label>Office<input oninput="setTimeout(()=>this.value='',60)"></label>
            <label>Route<input onclick="this.type='password'"></label>
            <button onclick="document.querySelector('output').textContent='Ready to review'">Preview</button><output>Not Ready to review</output>"""}
        visited=[]
        def navigate(url):
            visited.append(url)
            panel.view.setHtml(pages[url],QUrl(url))
        panel.navigate=navigate
        # A hidden test shell cannot become the foreground window.
        panel.window().isActiveWindow=lambda:True
        inspect=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/field-suggestion"))
        original_dispatch=panel.dispatch
        mutate=[]
        observed=[]
        def dispatch(job):
            if mutate and job.verb=="prepareField":
                mutate.clear()
                panel.view.page().runJavaScript(
                    """const n=document.querySelectorAll('input')[2];n.replaceWith(n.cloneNode())""",
                    lambda _:original_dispatch(job))
                return
            if job.verb=="inspect_fixture":
                panel.view.page().runJavaScript(
                    """JSON.stringify([...document.querySelectorAll('input')].map(i=>[i.value,i.dataset.clicks||'']))""",
                    lambda raw:(observed.append(raw),panel.complete(True,"read")))
                return
            if mutate and job.verb=="result_visit":
                mutate.clear()
                panel.view.page().runJavaScript(
                    """document.querySelector('a[href^="/l/"]').href='https://example.org/changed'""",
                    lambda _:original_dispatch(job))
            else:
                original_dispatch(job)
        panel.dispatch=dispatch
        from backend import live_skills
        live_skills.DB=Path(root)/"reports.sqlite"
        registry=lambda:[dict(name="planner",role="Plans tasks",status="running",type="stable")]
        endpoint=next(r.endpoint for r in presence.routes(agent_rows=registry).routes if r.path.endswith("/turn"))
        def run():
            import pythoncom
            pythoncom.CoInitialize()
            try:
                def turn(text,ref="",hint="",control=""):
                    return endpoint(presence.Conversation(text=text,result_ref=ref,field_ref=hint,control_ref=control))
                for n,word,dest in [(1,"first",first),(2,"second",second)]:
                    listing=turn("Search the web for "+query+" and show me the results")
                    assert listing.get("verified"),(listing,visited)
                    assert listing["reply"]=="1. Coastal science (example.org)\n2. Marine library (example.com)",listing
                    ref=listing["result_ref"]
                    result=turn("Open the "+word+" result from that search",ref)
                    assert result["verified"] and visited[-1]==dest,(result,visited)
                    assert not turn("Open result 1",ref)["verified"]
                    assert len(visited)==2*n
                    if n==1:
                        suggestion=inspect("live")
                        assert suggestion.get("label")=="Country" and suggestion["required"],suggestion
                        token=suggestion["ref"]
                        assert inspect("live")==suggestion
                        assert turn("yes",hint=token)["verified"]
                        assert len(approved)==2
                        filled=turn("fill it with India",hint=token)
                        assert filled["verified"],filled
                        assert len(approved)==3 and "India" in approved[-1]
                        assert not turn("use Japan",hint=token)["verified"]
                        following=inspect("live")
                        assert following["label"]=="Notes" and following["ref"]!=token
                        assert turn("show me",hint=following["ref"])["verified"]
                        assert not turn("use the previous one",hint=following["ref"])["verified"]
                        assert len(approved)==3
                        change=turn('type "Arts and Culture" into the Department field on this page',hint=following["ref"])
                        assert change["verified"],change
                        import json
                        from backend import embedded_browser as browser
                        read=browser.Request("inspect_fixture","")
                        browser.requests.put_nowait(read)
                        assert read.done.wait(3)
                        assert [v for v,_ in json.loads(observed.pop())]==["","India","Arts and Culture"]
                        print("Passed switch from suggested field to explicit destination")
                        print("Passed proactive suggestion, pointing, fill and stale refusal")
                    else:
                        assert not turn("use test",hint=following["ref"])["verified"]
                    print("Passed",word,dest)
                draft=turn("Type London into the Region field on this page")
                assert not draft.get("verified"),draft
                assert not turn("Type test into the Subject field on this page").get("verified")
                assert not turn("Type test into the Office field on this page").get("verified")
                assert not turn("Click the Route field on this page then type test").get("verified")
                presence.confirm=lambda *a:False
                assert not turn('Click the City field on this page then type "Denver"').get("verified")
                presence.confirm=approve
                anchor=turn("Point to the Country field on this page")["control_ref"]
                correction=turn("Actually, highlight the City box instead",control=anchor)
                assert correction["verified"] and correction["control_ref"]!=anchor,correction
                ambiguous=turn("Type my name",control=correction["control_ref"])
                assert not ambiguous["verified"] and "Nothing sent" in ambiguous["reply"],ambiguous
                assert ambiguous["control_ref"]!=correction["control_ref"]
                presence.confirm=lambda *a:False
                refused=turn('"Do not enter"',control=ambiguous["control_ref"])
                assert not refused["verified"] and "Cancelled" in refused["reply"],refused
                presence.confirm=approve
                assert not turn('"Replay"',control=ambiguous["control_ref"])["verified"]
                anchor=turn("Point to the Country field on this page")["control_ref"]
                redirected=turn('Put "Lima" into the City field instead',control=anchor)
                assert redirected["verified"],redirected
                assert not turn('Type "Wrong" there',control=anchor)["verified"]
                print("Passed named field corrections, ambiguous text refusal and reference expiry")
                for prompt in ["Point to the Preview button on this page",
                               "Highlight the City field on this page"]:
                    reply=turn(prompt)
                    assert reply.get("verified"),reply
                assert not turn("Type Rome into the City field on this page").get("verified")
                mark="Point to the Country field on this page"
                original=turn(mark)["control_ref"]
                mutate.append(True)
                assert not turn("Click it",control=original)["verified"] and not mutate
                assert not turn("Click it",control=original)["verified"]
                marked=turn(mark)["control_ref"]
                focused=turn("Now click it",control=marked)
                assert focused.get("control_ref"),focused
                typed=turn('Please type "New Zealand" there',control=focused["control_ref"])
                assert typed["verified"],typed
                assert not turn("type something else",control=focused["control_ref"])["verified"]
                print("Passed same-label replacement, click, follow-up typing and replay refusal")
                import json
                from backend import embedded_browser as browser
                read=browser.Request("inspect_fixture","")
                browser.requests.put_nowait(read)
                assert read.done.wait(3)
                assert json.loads(observed[0])==[["Keep this draft",""],["Lima","1"],["New Zealand","1"]]+[["",""]]*4,observed
                check="Click the Preview button on this page and verify Ready to review"
                preview=turn("Highlight the Preview button on this page")
                clicked=turn('Click it and verify "Ready to review" appears',control=preview["control_ref"])
                assert clicked["verified"],clicked
                assert not turn(check)["verified"]
                print("Passed protected draft, duplicate, delayed reset, guidance and field entry")
                ref=turn("Search for "+query)["result_ref"]
                mutate.append(True)
                changed=turn("Open result 1",ref)
                assert not changed["verified"] and visited[-1]==search and not mutate,changed
                print("Stopped after same-page link change")
                pages[first]="""
                    <figure><img alt="Coast" width="40" height="30"
                    src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==">
                    <figcaption>Coast at sunset</figcaption></figure>
                    <table><tr><th>Budget</th><td><span style="opacity:0">9</span>1,200 USD</td></tr>
                    <tr><th>Spending</th><td>1,500 USD</td></tr>
                    <tr><th>Total area</th><td>12<span style="display:none">999</span> km<sup>2</sup></td></tr></table>"""
                ref=turn("Search for "+query)["result_ref"]
                photo=turn("Visit result #1 and read the caption beneath the coast photo",ref)
                assert photo["verified"] and photo["reply"]=="Coast at sunset",photo
                ref=turn("Search for "+query)["result_ref"]
                budget=turn("Open the first result from that search, then subtract spending from budget",ref)
                assert budget["verified"] and budget["reply"].endswith("Difference — -300 USD"),budget
                print("Passed search follow-up with caption and table calculation")
                for prompt,expected in [
                    ("From this page subtract spending from budget","Difference — -300 USD"),
                    ("Calculate budget minus spending on this page","Difference — -300 USD"),
                    ("Read the total area from this page","Total area — 12 km^(2)")]:
                    result=turn(prompt)
                    assert result["verified"] and result["reply"].endswith(expected),result
                print("Passed ordered subtraction and visible table measurements")
                for restricted in ("<input type=password>",'<input autocomplete="cc-number">','<input autocomplete="one-time-code">'):
                    pages[first]='<label>City<input></label>'+restricted
                    ref=turn("Search for "+query)["result_ref"]
                    assert turn("Open result 1",ref)["verified"]
                    assert not inspect("live")
                print("Suppressed offers on login, card and one-time-code forms")
                pages[first]='<a href="/apply">Start application</a>'
                pages["https://example.org/apply"]=(
                    '<form><label>City<input required></label><label>Region<input></label>'
                    '<label>District<input></label><label>Country<input></label></form>')
                ref=turn("Search for "+query)["result_ref"]
                assert turn("Open result 1",ref)["verified"]
                offer=inspect("live")
                assert offer["link"] and offer["label"]=="Start application",offer
                presence.confirm=lambda *args:False
                assert not turn("yes",hint=offer["ref"])["verified"] and visited[-1]==first
                presence.confirm=approve
                response=turn("yes",hint=offer["ref"])
                assert response["verified"] and visited[-1]=="https://example.org/apply",response
                assert inspect("live")["label"]=="City"
                print("Passed registration link, decline, approval, verified destination and next field")
                # Submit natural turns through the built dashboard. Route only
                # its local turn calls to this isolated process's real router.
                from playwright.sync_api import sync_playwright
                from urllib.parse import urlsplit
                dist=Path(__file__).resolve().parents[1]/"frontend/dist"
                inputs=[]
                math_refs=[]
                companion=next(r.endpoint for r in presence.routes(remote=True,registered=True).routes if r.path.endswith("/turn"))
                def dashboard(route):
                    req=route.request
                    path=urlsplit(req.url).path
                    if req.method=="POST" and path=="/api/presence/turn":
                        data=presence.Conversation(**req.post_data_json)
                        if data.text=="Long history fixture":
                            return route.fulfill(json=dict(kind="chat",verified=True,reply="Long reply "+"🙂"*4100))
                        if data.text=="Check prior length":
                            prior=data.history[-1].content
                            assert len(prior)==4000 and prior.endswith("…")
                            return route.fulfill(json=dict(kind="chat",verified=True,reply="History fits"))
                        inputs.append(data.control_ref)
                        math_refs.append(data.math_ref)
                        handler=companion if req.headers.get("authorization")=="Bearer offline-fixture" else endpoint
                        return route.fulfill(json=handler(data))
                    file=(dist/(path.lstrip("/") or "index.html")).resolve()
                    if req.method=="GET" and file.is_relative_to(dist) and file.is_file():
                        return route.fulfill(path=file)
                    return route.fulfill(json={})
                with sync_playwright() as pw:
                    edge=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
                    page=edge.new_page(reduced_motion="reduce")
                    page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
                    page.route("**/*",dashboard)
                    page.goto("http://127.0.0.1:8000")
                    box=page.get_by_label("Message Aeris",exact=True)
                    for text in ["Highlight the City field on this page","click it","type Kyoto there",
                                 "Point to the Region field on this page","Actually, highlight the District box instead",
                                 "Click it","Enter the previous answer",'"Fushimi"',
                                 'Click the Country field on this page then type "Japan"']:
                        box.fill(text,timeout=6000)
                        with page.expect_response("**/api/presence/turn",timeout=8000) as response:
                            box.press("Enter")
                        result=response.value.json()
                        if text=="Enter the previous answer":
                            assert not result["verified"] and result["private"] and result.get("control_ref"),result
                        else:
                            assert result.get("verified"),result
                        page.locator("article").filter(has_text=result["reply"]).last.wait_for(timeout=3500)
                    assert len(inputs)==9 and [i for i,key in enumerate(inputs) if not key]==[0,3,8],inputs
                    assert len(set(filter(None,inputs)))==6
                    read=browser.Request("inspect_fixture","")
                    browser.requests.put_nowait(read)
                    assert read.done.wait(3)
                    assert json.loads(observed[-1])==[["Kyoto",""],["",""],["Fushimi",""],["Japan",""]],observed[-1]
                    print("Passed dashboard correction and direct entry, independently verified all four fields")
                    # Simulate recognition and playback only. Use the actual local
                    # interrupt route, dashboard, turn handler and Qt form.
                    import asyncio,io,wave
                    from unittest.mock import patch,AsyncMock
                    from backend import live_listen
                    interrupt=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/interrupt"))
                    sound=io.BytesIO()
                    with wave.open(sound,"wb") as stream:
                        stream.setparams((1,2,16000,0,"NONE","NONE"))
                        stream.writeframes(bytes(16000*2*5))
                    utterances=["Mira highlight the Region field on this page","Mira type the previous answer","Mira stop listening"]
                    spoken=[]
                    heard=[]
                    def voice_route(route):
                        req=route.request
                        path=urlsplit(req.url).path
                        if path.endswith("/listen"):
                            return route.fulfill(json={"text":utterances.pop(0) if utterances else ""})
                        if path.endswith("/speech"):
                            return route.fulfill(content_type="audio/wav",body=sound.getvalue())
                        if path.endswith("/interrupt"):
                            if not req.headers.get("x-aeris-field"):
                                return route.fulfill(json={"action":""})
                            class Request:
                                headers=req.headers
                                async def is_disconnected(self):
                                    return False
                            with ThreadPoolExecutor(1) as decoder:
                                reply=decoder.submit(asyncio.run,interrupt(Request(),"live")).result(5)
                            heard.append(reply)
                            return route.fulfill(json=reply)
                        if path.endswith("/turn"):
                            data=presence.Conversation(**req.post_data_json)
                            result=endpoint(data)
                            spoken.append((data,result))
                            if not result.get("awaiting_field_value"):
                                result.pop("spoken_summary",None)
                                result["silent"]=True
                            return route.fulfill(json=result)
                        return dashboard(route)
                    voice=edge.new_page(reduced_motion="reduce")
                    voice.route_web_socket("**/*",lambda ws:None)
                    voice.add_init_script("localStorage.setItem('aeris-dashboard-talk','on');localStorage.setItem('aeris-auto-speak','on')")
                    voice.route("**/*",voice_route)
                    (Path(root)/"model.bin").touch()
                    with patch.object(live_listen,"MODEL",Path(root)),patch.object(live_listen,"capture",AsyncMock(return_value=[1])),patch.object(
                            live_listen,"transcribe",side_effect=["the value is Wrong","Kai, the value, is Central Library."]):
                        voice.goto("http://127.0.0.1:8000")
                        voice.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=16000)
                    assert heard==[{"action":""},{"action":"field_answer","text":"the value, is Central Library."}],heard
                    assert len(spoken)==3 and spoken[-1][0].wake_detected and spoken[-1][1]["verified"],spoken
                    assert spoken[1][1]["control_ref"]==spoken[2][0].control_ref
                    read=browser.Request("inspect_fixture","")
                    browser.requests.put_nowait(read)
                    assert read.done.wait(3)
                    assert json.loads(observed[-1])==[["Kyoto",""],["Central Library",""],["Fushimi",""],["Japan",""]],observed[-1]
                    print("Passed voice clarification during playback and independent readback with memory keyword")
                    pages[second]="<table><tr><th>Depth</th><td>81 m</td></tr><tr><th>Width</th><td>504 m</td></tr></table>"
                    for follow in ("Open the second result and tell me its depth and width in two bullets",
                                   "Open the second one and tell me its depth and width in two bullets"):
                        utterances[:]=["Kai search the web for "+query,follow,"Kai stop listening"]
                        spoken.clear()
                        voice.reload()
                        voice.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=16000)
                        assert len(spoken)==2,spoken
                        listing,answer=spoken
                        assert listing[0].wake_detected and listing[1]["verified"],listing
                        assert not answer[0].wake_detected and answer[0].result_ref==listing[1]["result_ref"],answer
                        assert answer[1]["verified"] and answer[1]["reply"]=="- Depth — 81 m\n- Width — 504 m",answer
                        print("Passed spoken search and follow-up:",follow)
                    voice.close()
                    # Exercise the compiled Home composer with the isolated current
                    # backend. Keep both native apps unavailable and assert that
                    # the dashboard never reports a completed desktop action.
                    from unittest.mock import patch
                    from backend import calculator_action,live_keyboard
                    def ask(text,ok,expected):
                        box.fill(text,timeout=6000)
                        with page.expect_response("**/api/presence/turn",timeout=8000) as response:
                            box.press("Enter")
                        answer=response.value.json()
                        assert answer.get("verified") is ok and expected in answer["reply"],answer
                        page.locator("article").filter(has_text=expected).last.wait_for(timeout=4000)
                        return answer["reply"]
                    with patch.object(calculator_action,"operate",return_value=None) as operation, patch.object(live_keyboard,"draft",return_value=(False,"Test editor unavailable.")) as draft:
                        proof=ask("Without opening apps, find the smallest positive integer that leaves remainder 5 when divided by 8, remainder 3 when divided by 7, and remainder 4 when divided by 5. Show how you checked that it is the smallest.",True,"45, 101, 157, 213, 269")
                        ask("Why isn't it 119?",True,"119 divided by 8 leaves 7 instead of 5.")
                        ask("What about 269?",True,"Yes, 269 is the minimum.")
                        ask("12 + 15 * 3",True,"57")
                        ask("Show the steps",True,"15 * 3 = 45")
                        ask("Use 4 instead of 3",True,"12 + 60 = 72")
                        assert math_refs[-1] and math_refs[-1]==math_refs[-2]
                        page.get_by_role("button",name="Clear conversation",exact=True).click(timeout=3500)
                        ask("18 * 7",True,"126")
                        assert not math_refs[-1]
                        print("Passed prior problem verification, correction and new-chat isolation")
                        ask("Long history fixture",True,"Long reply")
                        ask("Check prior length",True,"History fits")
                        ask("Build a schedule starting at 14:00 with A 25 min, B 15 min, a 10-minute break and C 20 min. Return only time ranges and labels.",True,"14:50–15:10 C")
                        updated=ask("Lengthen B by five minutes",True,"14:55–15:15 C")
                        assert updated=="14:00–14:25 A\n14:25–14:45 B\n14:45–14:55 break\n14:55–15:15 C"
                        ask("Move the start to 10 am and make B ten minutes shorter",True,"10:45–11:05 C")
                        ask("Shorten B by 30 minutes",False,"The schedule is unchanged.")
                        ask("Actually, make B 15 minutes instead",True,"10:50–11:10 C")
                        ask("Move C before A",True,"10:00–10:20 C")
                        print("Passed Home schedule follow-up and dependent time changes")
                        ask("List agents",True,"planner — Plans tasks (running)")
                        assert page.locator("article").nth(-2).inner_text().strip()=="List agents"
                        assert "Personal memory" not in page.locator("article").last.inner_text()
                        print("Passed Home registered agent status and request label")
                        ask("Five talks A-E, A before C, C immediately before B, D after B, E not first. List all valid orders.",True,"A-E-C-B-D")
                        assert "269 = 7 × 38 + 3" in proof and not operation.called and not draft.called
                        ask("Open Windows Calculator. Calculate (37 + 15) * 4 - 18 using the calculator, and leave the final result visible. Do not change any files.",False,"190")
                        assert [int(step[-1]) for step in operation.call_args.args[0]]==[52,208,190]
                        ask('Open a new Notepad window without touching existing documents; write three lines "Project: Orion", "Color: blue", "Status: ready", then replace blue with green and leave it unsaved.',False,"Test editor unavailable.")
                        assert draft.call_args.args[0]=="Project: Orion\nColor: green\nStatus: ready"
                    print("Passed Home minimum proof and truthful app unavailability for calculation and edited draft")
                    ask("Search the web for "+query+" and show me the results",True,"Marine library")
                    readback=ask("Open the second result and tell me its depth and width in two bullets",True,"Depth — 81 m")
                    assert readback=="- Depth — 81 m\n- Width — 504 m" and visited[-1]==second,readback
                    ask("Visit the first result and read its caption",False,"recent search")
                    print("Passed Home search, combined result readback and consumed-reference refusal")
                    page.close()
                    page=edge.new_page(viewport={"width":390,"height":844},reduced_motion="reduce")
                    page.route("**/*",dashboard)
                    page.goto("http://127.0.0.1:8000/companion.html")
                    page.get_by_placeholder("Private pairing key").fill("offline-fixture",timeout=6000)
                    box=page.get_by_label("Message Aeris",exact=True)
                    ask("Create a timeline starting at 9 am with Lab 35 min, Review 10 min",True,"09:35–09:45 Review")
                    ask("Add five minutes to Lab",True,"09:40–09:50 Review")
                    print("Passed phone-size companion schedule and follow-up")
                    edge.close()
            finally:
                pythoncom.CoUninitialize()
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(run)
            timer=QTimer()
            timer.timeout.connect(lambda:app.quit() if future.done() else None)
            timer.start(80)
            app.exec()
            future.result()

if __name__=="__main__":
    main()

