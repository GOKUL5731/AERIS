"""Exercise the built dashboard with synthetic visual-choice responses."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect

dist=Path(__file__).resolve().parents[1]/"frontend/dist"
token="flow-"+"a"*32
layouts=[["Top left","Top right","Bottom left","Bottom right"],
         ["Top right","Bottom left","Bottom right"],["Left","Middle","Right"],
         ["Top","Bottom"],["Left","2 from left","3 from left","4 from left","Right"]]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(4000)
    page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
    seen=[]
    def route(r):
        path=urlsplit(r.request.url).path
        f=(dist/(path.lstrip("/") or "index.html")).resolve()
        if f.is_relative_to(dist) and f.is_file():
            return r.fulfill(path=f)
        if path.endswith(("/turn","/memory-turn")):
            req=r.request.post_data_json
            if req.get("choice"):
                seen.append((req["choice"],req["text"]))
                return r.fulfill(json=dict(kind="system",reply="Checked the last step.",verified=True))
            return r.fulfill(json=dict(kind="system",reply="Which position?",choice=token,choices=options,
                   workflow=dict(total=3,verified=1,app=2,apps=3,state="waiting",checking=False)))
        return r.fulfill(json={})
    page.route("**/*",route)
    page.goto("http://127.0.0.1:8000/")
    for options in layouts:
        field=page.get_by_label("Message Aeris",exact=True)
        field.fill("Test position")
        field.press("Enter")
        group=page.get_by_role("group",name="Choose an option")
        expect(group).to_be_visible()
        for width in (390,1280):
            page.set_viewport_size(dict(width=width,height=780))
            assert group.evaluate("el=>el.scrollWidth<=el.clientWidth+1 && el.getBoundingClientRect().right<=innerWidth"),options
            buttons=group.locator("[data-position]")
            boxes=buttons.evaluate_all("els=>els.map(el=>({x:el.offsetLeft,y:el.offsetTop}))")
            assert len(boxes)==len(options)
            if options[0].startswith("Top "):
                assert boxes[-1]["x"]>boxes[-2]["x"] and boxes[0]["y"]<boxes[-1]["y"]
            elif options[0]=="Top":
                assert boxes[0]["y"]<boxes[1]["y"]
            else:
                assert all(a["x"]<b["x"] and a["y"]==b["y"] for a,b in zip(boxes,boxes[1:])),(options,boxes)
        buttons.last.click()
        expect(group).to_have_count(0)
        assert seen[-1]==(token,str(len(options)))
    print("PASS five visual position layouts at two widths, selected choices and continuations")
    browser.close()
