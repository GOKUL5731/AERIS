"""Two dashboard clients, a real ASGI bridge, and isolated registration fixtures."""
from pathlib import Path
import tempfile,sys,asyncio
import httpx
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import live_skills,presence,live_watch,report_share
from backend.drawing_revision import phone_session
from companion_bridge import create_bridge

dist=root/"frontend/dist"
mobile=root/"cloud/companion"
html=(mobile/"mobile.html").read_text(encoding="utf8")
for marker,file in [("MEDIA","media"),("DEVICE_PANEL","panel"),("EMBER_RENDERER","renderer.generated")]:
    html=html.replace("/* "+marker+" */",(mobile/(file+".html")).read_text(encoding="utf8"))
with tempfile.TemporaryDirectory() as tmp,ThreadPoolExecutor(1) as pool,sync_playwright() as pw:
    base=Path(tmp)
    live_skills.DB=base/"tasks.db"
    live_watch.OUTPUT=base/"Reports"
    presence.DATA=base/"state"
    report_share.registered=lambda:{"a"*64:{"name":"Test phone","created":1200}}
    live_skills.health=lambda:"CPU 23% · RAM 41%"
    live_watch.configure(live_skills.Step("watch","weekly"))
    live_watch.tick(lambda:None)
    turn=presence.routes().routes[0].endpoint
    app=create_bridge("test-token",registered=True)
    async def bridge(data):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://127.0.0.1") as client:
            with phone_session("a"*64):
                resp=await client.post("/api/presence/turn",headers={"Authorization":"Bearer test-token"},json=data)
                assert resp.status_code==200,resp.text
                return resp.json()
    browser=pw.chromium.launch(channel="msedge",headless=True)
    desktop=browser.new_page(reduced_motion="reduce")
    phone=browser.new_page(viewport={"width":390,"height":844},reduced_motion="reduce")
    errors=[]
    for p in (desktop,phone):
        p.set_default_timeout(5500)
        p.on("pageerror",lambda err:errors.append(str(err)))
    def pc(r):
        path=r.request.url.split(":8000")[-1]
        f=(dist/(path.lstrip("/") or "index.html")).resolve()
        if f.is_relative_to(dist) and f.is_file():
            return r.fulfill(path=f)
        if path.endswith("/turn"):
            return r.fulfill(json=turn(presence.Conversation(**r.request.post_data_json)))
        r.fulfill(json={})
    def handset(r):
        path=r.request.url.split(":8888")[-1]
        if path=="/":
            return r.fulfill(content_type="text/html",body=html)
        if path=="/turn":
            data=r.request.post_data_json
            assert data["history"]==[]
            if data["text"]=="Test next turn":
                return r.fulfill(json={"reply":"No private history"})
            return r.fulfill(json=pool.submit(asyncio.run,bridge(data)).result())
        assert path!="/cloud/turn"
        r.fulfill(json={"paired":True,"devices":[]})
    desktop.route("**/*",pc)
    desktop.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
    desktop.goto("http://127.0.0.1:8000/")
    phone.route("**/*",handset)
    phone.goto("http://127.0.0.1:8888/")
    field=desktop.get_by_label("Message Aeris",exact=True)
    field.fill("Show my latest weekly report")
    field.press("Enter")
    desktop.get_by_role("button",name="Share with phone",exact=True).click()
    desktop.get_by_role("button",name="Test phone",exact=False).click()
    end=desktop.get_by_role("button",name="Stop sharing report",exact=True)
    expect(end).to_be_visible()
    def send(text):
        f=phone.locator("#composer input")
        f.fill(text)
        f.press("Enter")
    send("Show shared report")
    expect(phone.get_by_text("CPU 23%",exact=False)).to_be_visible()
    phone.get_by_text("Ask report",exact=True).click()
    expect(phone.locator("#composer input")).to_have_value("Ask shared report ")
    send("Ask shared report CPU")
    expect(phone.get_by_text("Matching passages",exact=False)).to_be_visible()
    send("Test next turn")
    expect(phone.get_by_text("No private history",exact=False)).to_be_visible()
    end.click()
    expect(end).to_have_count(0)
    send("Show shared report")
    expect(phone.get_by_text("No active report",exact=False)).to_be_visible()
    from backend import phone_routines,live_routines,site_navigation,embedded_browser
    phone_routines.registered=report_share.registered
    live_routines.manage(live_routines.prepare("weekly review","open northwind student portal then add task to review scores then list tasks")[0])
    site_navigation.search=lambda text:["https://northwind.edu/"]
    site_navigation.product_page=lambda url:(url,'<title>Northwind</title><a href="/login">Student Portal</a>')
    embedded_browser.available.is_set=lambda:True
    visits=[]
    def visit(job):
        visits.append(job.value)
        job.finish(True,"Loaded (northwind.edu).")
    embedded_browser.requests.put_nowait=visit
    presence.confirm=lambda source,text,persistent=False:persistent and source=="the local dashboard"
    field.fill("Allow routine weekly review on my phone")
    field.press("Enter")
    expect(desktop.get_by_text("Allowed Test phone",exact=False)).to_be_visible()
    send("Run my weekly review routine")
    expect(phone.get_by_text("Completed 3 of 3 steps on Windows",exact=False)).to_be_visible()
    phone.get_by_role("button",name="Check status").click()
    expect(phone.get_by_text("Completed 3 of 3 steps on Windows",exact=False)).to_have_count(2)
    send("Run routine weekly review")
    expect(phone.get_by_text("Recent request",exact=False)).to_be_visible()
    assert visits==["https://northwind.edu/login"] and "review scores" not in phone.locator("body").inner_text()
    field.fill("Stop sharing routine weekly review")
    field.press("Enter")
    expect(desktop.get_by_text("Phone access removed",exact=False)).to_be_visible()
    send("Run routine weekly review")
    expect(phone.get_by_text("No active permission",exact=False)).to_be_visible()
    assert len(visits)==1
    print("PASS registered mobile workflow, status without replay, duplicate prevention and revoke")
    assert not errors,errors
    browser.close()
    print("PASS desktop grant, mobile reading, question, private history and revocation")
