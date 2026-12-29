"""Exercise conversation scroll containment, navigation and controls in the production bundle."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

dist=Path(__file__).resolve().parents[1]/"frontend/dist"
answer="## Project update\n\n| Check | Status |\n| --- | --- |\n| Files | Ready |\n\n" + "1. Open the project and check the latest build.\n"*36 + "\n~~~txt\n" + "w"*600 + "\n~~~\n\nDone."
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(viewport={"width":1160,"height":780},reduced_motion="reduce")
    page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
    errors=[]
    page.on("pageerror",lambda err: errors.append(str(err)))
    def route(r):
        path=urlsplit(r.request.url).path
        f=(dist/(path.lstrip("/") if "." in path else "index.html")).resolve()
        if (r.request.resource_type=="document" or "." in path) and f.is_relative_to(dist) and f.is_file():
            return r.fulfill(path=f)
        if path.endswith("/turn"):
            return r.fulfill(json={"kind":"chat","reply":answer})
        if "conversations" in path:
            return r.fulfill(json={"turns":[{"role":"assistant","id":"1","content":answer,"timestamp":"2026-01-01T00:00:00Z"}]})
        r.fulfill(json={})
    page.route("**/*",route)
    page.set_default_timeout(6000)
    page.goto("http://127.0.0.1:8000/")
    field=page.get_by_label("Message Aeris",exact=True)
    field.fill("Give me a project update")
    field.press("Enter")
    expect(page.locator(".reply-prose table")).to_be_visible()
    expect(page.locator(".latest-reply")).to_be_visible()
    assert page.locator(".reply-prose h2").bounding_box()["y"]<200
    page.locator(".latest-reply").click()
    expect(page.locator(".latest-reply")).to_have_count(0)
    for mode in ("home","chat"):
        if mode=="chat":
            page.set_viewport_size({"width":1160,"height":780})
            page.keyboard.press("Control+/")
            search=page.get_by_label("Search workspace")
            search.fill("workspace")
            page.keyboard.press("ArrowDown")
            expect(page.locator("#destination-1")).to_have_attribute("aria-selected","true")
            search.fill("chat")
            page.keyboard.press("Enter")
            page.locator(".chat-history").wait_for()
        if mode=="home":
            assert page.locator(".live-thread").evaluate("e=>getComputedStyle(e).fontSize")=="14px"
        page.get_by_role("button",name="Appearance",exact=True).click()
        page.get_by_label("Chat text size").select_option("20")
        page.get_by_role("button",name="Close appearance").click()
        page.wait_for_function("getComputedStyle(document.documentElement).getPropertyValue('--chat-text')==='20px'")
        for w,h in [(1160,780),(850,600),(640,440),(390,740),(1440,900),(320,568),(928,624)]:
            page.set_viewport_size({"width":w,"height":h})
            page.wait_for_timeout(120)
            metrics=page.evaluate("""()=>{
             let thread=document.querySelector('.live-thread,.chat-history'), box=document.querySelector('.live-panel>form,.chat-controls')
             let tr=thread.getBoundingClientRect(), rect=box.getBoundingClientRect()
             return [document.documentElement.scrollWidth-innerWidth,document.documentElement.scrollHeight-innerHeight,
              thread.scrollWidth-thread.clientWidth,rect.bottom-innerHeight,tr.bottom-rect.top,rect.right-innerWidth,window.scrollY]
            }""")
            assert max(metrics)<=1,(mode,w,h,metrics)
            if mode=="home":
                orb=page.locator(".orb-center").bounding_box()
                thread=page.locator(".live-thread").bounding_box()
                assert abs(orb["x"]+orb["width"]/2-w/2)<1 and orb["width"]<=72,(w,orb)
                assert orb["y"]+orb["height"]<=thread["y"] and thread["height"]>60,(h,thread)
            else:
                thread=page.locator(".chat-history").bounding_box()
            canvas=page.locator(".os-orb").first.bounding_box()
            assert 40<=canvas["width"]<=72 and canvas["y"]+canvas["height"]<=thread["y"],(mode,w,canvas,thread)
            assert abs(canvas["x"]+canvas["width"]/2-thread["x"]-thread["width"]/2)<1,(mode,w,canvas,thread)
        print("PASS",mode,"at seven viewport sizes")
    assert not errors,errors
    browser.close()
