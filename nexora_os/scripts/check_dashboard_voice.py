"""Exercise local wake, follow-up and stop without recording or opening personal apps."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
dist=Path(__file__).resolve().parents[1]/"frontend/dist"
with sync_playwright() as pw:
    b=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
    page=b.new_page(reduced_motion='reduce')
    page.add_init_script("localStorage.setItem('aeris-dashboard-talk','on')")
    heard=['','', 'room chatter','மீராவுக்கு ஒரு செய்தி','மீரா, குரோம், ஓபன் பண்ணு.','two','Kai, review last repair.','Mira at a task to buy bread.', 'yes', 'காய், கேட்பதை நிறுத்து']
    heard[0:0]=["Goodbye!", "End conversation."]
    sent=[]
    wake=[]
    def handle(route):
        r=route.request
        if r.method=='GET':
            path=urlsplit(r.url).path
            file=(dist/(path.lstrip("/") or "index.html")).resolve()
            if file.is_relative_to(dist) and file.is_file():
                return route.fulfill(path=file)
            return route.fulfill(json={})
        if '/listen' in r.url:
            return route.fulfill(json={'text':heard.pop(0) if heard else ''})
        if r.url.endswith('/turn'):
            wake.append(r.post_data_json.get('wake_detected'))
            sent.append((r.post_data_json['text'],r.post_data_json['choice']))
            if sent[-1][0]=="at a task to buy bread.":
                assert r.post_data_json["conversation_only"]
                return route.fulfill(json={"reply":"Did you mean to add this task?","kind":"chat",
                                           "suggestion":"Add a task to buy bread","silent":True})
            return route.fulfill(json={'reply':'Test','kind':'system','choice':'chrome' if len(sent)==1 else '', 'silent':True})
        route.fulfill(status=403,json={})
    page.route('**/*',handle)
    page.goto("http://127.0.0.1:8000")
    page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=30000)
    assert sent==[('குரோம், ஓபன் பண்ணு.',''),('two','chrome'),('review last repair.',''),('at a task to buy bread.',''),('Add a task to buy bread','')] and not heard,(sent,heard)
    assert wake==[True,False,True,True,False],wake
    print("Passed standby, silence, explicit wake flags, profile follow-up, task clarification and voice stop")
    # Leave the first capture unresolved so the user can interact during standby.
    held=[]
    commands=[]
    attempts=[]
    def overlap(route):
        r=route.request
        if "/listen-ready?" in r.url:
            return route.fulfill(json={"ready":False})
        if "/listen" in r.url:
            attempts.append(r.url)
            if len(attempts)==1:
                route.fulfill(status=409,json={"detail":"Microphone busy."})
            elif len(attempts) in (2,3):
                held.append(route)
            else:
                route.fulfill(json={"text":"Kai, stop listening."})
        elif r.url.endswith("/turn"):
            commands.append(r.post_data_json["text"])
            route.fulfill(json={"reply":"Saved task #1","kind":"system","silent":True})
        else:
            handle(route)

    page.route("**/*",overlap)
    page.reload()
    field=page.get_by_label("Message Aeris",exact=True)
    def wait_capture(count):
        for _ in range(100):
            if len(held)>=count:
                return
            page.wait_for_timeout(100)
        raise AssertionError((attempts, commands))

    wait_capture(1)
    assert field.is_enabled()
    field.fill("Add task prepare slides")
    page.wait_for_timeout(250)
    held[0].fulfill(json={"text":"Mira, add task stale speech"})
    page.wait_for_timeout(750)
    assert field.input_value()=="Add task prepare slides" and not commands and len(attempts)==2
    field.press("Enter")
    page.get_by_text("Saved task #1",exact=False).first.wait_for()
    wait_capture(2)
    page.get_by_role("button",name="Find a skill",exact=True).click()
    held[1].fulfill(json={"text":"Mira, add task stale picker"})
    page.wait_for_timeout(750)
    assert len(attempts)==3
    page.get_by_role("button",name="Close skill search").click()
    page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=8000)
    assert commands==["Add task prepare slides"],commands
    print("Passed microphone contention, typed preemption, search, stale input and resumption")
    # Respond during the prompt, before the normal listener restarts.
    import io,wave
    audio=io.BytesIO()
    with wave.open(audio,"wb") as stream:
        stream.setparams((1,2,16000,0,"NONE","NONE"))
        stream.writeframes(bytes(16000*2*4))
    profile="chrome-"+"a"*32
    selected=[]
    listening=["Mira open Chrome","Mira stop listening"]
    checks=[]
    def barge(route):
        r=route.request
        if "/listen" in r.url:
            return route.fulfill(json={"text":listening.pop(0) if listening else ""})
        if "/interrupt" in r.url:
            checks.append(r.url)
            return route.fulfill(json={"action":"profile","text":"9" if len(checks)==1 else "2"})
        if r.url.endswith("/speech"):
            return route.fulfill(content_type="audio/wav",body=audio.getvalue())
        if r.url.endswith("/turn"):
            payload=r.post_data_json
            selected.append((payload["text"],payload["choice"],payload["conversation_only"]))
            if len(selected)==1:
                return route.fulfill(json={"reply":"Which Chrome profile should I open?","choice":profile,
                  "kind":"system","choices":["Personal","Work","Other"]})
            return route.fulfill(json={"reply":"Opened","kind":"system","silent":True})
        return handle(route)
    page.route("**/*",barge)
    page.add_init_script("localStorage.setItem('aeris-auto-speak','on')")
    page.reload()
    page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=16000)
    assert selected==[("open Chrome","",True),("2",profile,True)],(selected,checks)
    assert len(checks)==2 and all("profile=true" in u for u in checks)
    print("PASS desktop ignores invalid profile and interrupts speech with a valid choice")
    # Manually selecting in Chrome can happen while the four-second prompt
    # is still playing. A late profile number must not become a new command.
    selected.clear()
    listening[:]=["Mira open Chrome","two","Mira stop listening"]
    def manual_choice(route):
        request=route.request
        if request.url.endswith("/chrome-choice"):
            assert request.headers.get("x-choice")==profile
            return route.fulfill(json={"pending":False})
        if "/interrupt" in request.url:
            return route.fulfill(json={"action":""})
        return barge(route)
    page.route("**/*",manual_choice)
    page.reload()
    page.get_by_role("group",name="Choose an option").wait_for(timeout=6000)
    page.get_by_text("Chrome profile selection ended.",exact=False).first.wait_for(timeout=6000)
    page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=2500)
    assert selected==[("open Chrome","",True)],selected
    print("PASS manual choice stops the profile question and ignores a late number")
    # Only the first response after a separate wake gets the addressed flag.
    page.route("**/*",handle)
    heard[:]=["Hey Aeris!", "check battery", "check storage", "Mira", "list tasks", "stop listening"]
    sent.clear()
    wake.clear()
    page.reload()
    page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=16000)
    assert wake==[True,False,True] and not heard,(wake,heard)
    print("PASS one wake applies to one command only")
    for typed in (False,True):
        task_page=b.new_page(reduced_motion="reduce")
        task_page.add_init_script("localStorage.setItem('aeris-dashboard-talk','on')")
        task_page.route_web_socket("**/*",lambda ws:None)
        jobs=[]
        interrupts=[]
        def task_route(route):
            req=route.request
            if "/listen?" in req.url:
                if typed and not jobs:
                    return route.fulfill(status=409,json={})
                return route.fulfill(json={"text":"Mira stop listening" if jobs else "Mira open calculator"})
            if req.url.endswith("/turn"):
                jobs.append(route)
                return
            if "/activity/" in req.url:
                return route.fulfill(json={"desktop":True,"phase":"execution","operation":"Checking the target"})
            if "/interrupt?" in req.url:
                interrupts.append(req.url)
                if len(interrupts)==1:
                    return route.fulfill(status=409,json={})
                return route.fulfill(json={"action":"stop_task"})
            handle(route)
        task_page.route("**/*",task_route)
        task_page.goto("http://127.0.0.1:8000")
        if typed:
            editor=task_page.get_by_label("Message Aeris",exact=True)
            editor.fill("Open Calculator")
            editor.press("Enter")
        task_page.get_by_text("Stopping at the next checkpoint…",exact=True).wait_for(timeout=8000)
        assert len(jobs)==1 and len(interrupts)==2
        assert all(url.endswith("&task="+jobs[0].request.post_data_json["activity_id"]) for url in interrupts)
        jobs[0].fulfill(json={"reply":"Stopped before input","kind":"system","silent":True,"stopped":True,"verified":False})
        task_page.wait_for_function("!localStorage.getItem('aeris-dashboard-talk')",timeout=6000)
        assert len(jobs)==1 and len(interrupts)==2
        task_page.close()
    print("PASS task voice stop, busy retry, turn binding and return to standby")
    # Each retry must wait for actual stream readiness, independent of the voice host.
    for native,initial_busy in ((True,True),(False,True),(True,False),(False,False)):
        test=b.new_page(reduced_motion="reduce")
        test.add_init_script("window.aerisVoiceHost='on'" if native else "localStorage.setItem('aeris-dashboard-talk','on')")
        captures=[]
        foreground=[]
        ready=[]
        pending=[]
        def contention(route):
            req=route.request
            if "/listen-ready?" in req.url:
                ready.append(req.url.split("capture=")[-1])
                return route.fulfill(json={"ready":len(ready)==2,
                                           "phase":"transcribing" if len(ready)>2 else "starting"})
            if "/listen?" in req.url:
                captures.append(req.headers.get("x-aeris-capture"))
                foreground.append("&foreground=true" in req.url)
                if initial_busy and len(captures)==1:
                    return route.fulfill(status=409,json={"detail":"Busy"})
                pending.append(route)
                return
            handle(route)
        test.route("**/*",contention)
        test.goto("http://127.0.0.1:8000")
        status=test.locator(".orb-status [role=status]").first
        for _ in range(65):
            test.wait_for_timeout(50)
            if len(ready)==1:
                break
        expected="Waiting for microphone…" if initial_busy else "Starting microphone…"
        assert pending and status.inner_text()==expected,(native,status.inner_text(),captures,ready)
        test.wait_for_function("document.querySelector('.orb-status [role=status]').innerText.includes('Listening')",timeout=4000)
        test.wait_for_function("document.querySelector('.orb-status [role=status]').innerText.includes('Transcribing')",timeout=4000)
        assert len(captures)==len(set(captures))==1+int(initial_busy) and ready==[captures[-1]]*3
        assert foreground==[native]*len(captures),foreground
        pending[0].fulfill(json={"text":"Mira stop listening"})
        test.wait_for_timeout(250)
        test.close()
        print("PASS busy and stream recovery",native)
    # Exercise screenshot requests without reading the actual Windows desktop.
    import base64,io
    from PIL import Image
    image=io.BytesIO()
    Image.new("RGB",(160,80),"skyblue").save(image,format="JPEG")
    screen=b.new_page(reduced_motion="reduce")
    captures=[]
    turns=[]
    def preview(route):
        req=route.request
        if req.url.endswith("/desktop/preview"):
            assert req.method=="POST" and req.headers.get("x-aeris")=="live"
            captures.append(req.url)
            return route.fulfill(json={"image":base64.b64encode(image.getvalue()).decode(),"width":160,"height":80})
        if req.url.endswith("/turn"):
            turns.append(req.post_data_json)
            return route.fulfill(json={"kind":"system","reply":"No action","silent":True})
        return handle(route)
    screen.route("**/*",preview)
    screen.goto("http://127.0.0.1:8000")
    composer=screen.get_by_label("Message Aeris",exact=True)
    for text in ("Capture my screen","Could you take a screenshot of the desktop?"):
        composer.fill(text)
        composer.press("Enter")
        screen.get_by_role("button",name="Enlarge Desktop preview").wait_for(timeout=5000)
        screen.get_by_role("button",name="Clear preview",exact=True).click()
        assert not screen.get_by_alt_text("Desktop preview",exact=True).count()
    composer.fill("Do not take a screenshot")
    composer.press("Enter")
    screen.locator("article").last.filter(has_text="No action").wait_for(timeout=5000)
    assert len(captures)==2 and len(turns)==1 and not turns[0].get("history")
    print("PASS private one-shot previews, clearing and negation")
    b.close()
