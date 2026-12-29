"""Check numbered choices without opening a user's profile or sending mouse input."""
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
    for width,height in [(1440,900),(390,844)]:
        page=browser.new_page(viewport={"width":width,"height":height},reduced_motion="reduce")
        errors=[]
        sent=[]
        def route(r):
            data=r.request.post_data_json
            if data["text"] in ("open chrome","cancel"):
                return r.continue_()
            if data["text"]=="mouse click bruhses in paint":
                return r.fulfill(json={"kind":"system","choice":"mouse-"+"a"*32,
                    "choices":["Brushes","Brush settings"],"reply":"Which one did you mean?","silent":True})
            sent.append((data["text"],data["choice"]))
            r.fulfill(json={"kind":"system","reply":"Received selection","silent":True})
        page.route("**/api/presence/turn",route)
        page.route("**/api/presence/speech",lambda r:r.fulfill(status=403,json={"detail":"Muted for test"}))
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_default_timeout(6500)
        page.goto("http://127.0.0.1:8000")
        composer=page.get_by_label("Message Aeris")
        buttons=page.locator(".live-choices button")
        for msg in ["open chrome","mouse click bruhses in paint"]:
            composer.fill(msg)
            composer.press("Enter")
            buttons.first.wait_for()
            assert buttons.count()>=3
            assert buttons.evaluate_all("(buttons)=>buttons.every(e=>e.getBoundingClientRect().left>=0 && e.getBoundingClientRect().right<=innerWidth+1)")
            if msg=="open chrome":
                buttons.last.click()
                page.get_by_text("I left Chrome alone",exact=False).last.wait_for()
            else:
                buttons.nth(1).click()
                page.get_by_text("Received selection",exact=False).last.wait_for()
            assert buttons.count()==0
        assert not errors and sent==[("2","mouse-"+"a"*32)]
        print(width,"passed choice layout, cancel, selection and reset")
        page.close()
    browser.close()
