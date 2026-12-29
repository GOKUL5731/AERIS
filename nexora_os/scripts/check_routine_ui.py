"""Exercise the built desktop UI in a disposable browser, without changing user routines."""
from playwright.sync_api import sync_playwright

draft = "Use Editor to check Preview then Use Studio to select tab Details"
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
    for width,height in [(1440,900),(390,844)]:
        page=browser.new_page(viewport={"width":width,"height":height},reduced_motion="reduce")
        sent=[]
        errors=[]
        def route(r):
            if r.request.method=="GET":
                return r.continue_()
            if r.request.url.endswith("/turn"):
                text=r.request.post_data_json["text"]
                sent.append(text)
                if text==draft:
                    return r.fulfill(json={"kind":"system","verified":True,"reply":"Verified setup","silent":True,"routine_draft":draft})
                return r.fulfill(json={"kind":"system","reply":"Review requested","silent":True})
            r.fulfill(status=403,json={})
        page.route("**/*",route)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(6000)
        page.goto("http://127.0.0.1:8000")
        composer=page.get_by_label("Message Aeris")
        def ask(text):
            composer.fill(text)
            composer.press("Enter")
        ask(draft)
        save=page.get_by_role("button",name="Save as routine",exact=True)
        save.click()
        name=page.get_by_label("Routine name",exact=True)
        approve=page.get_by_role("button",name="Review and save")
        name.fill("bad:command")
        assert not approve.is_enabled()
        page.locator(".routine-review").get_by_text("Cancel",exact=True).click()
        assert sent==[draft]
        save.click()
        name.fill("Preview mode")
        assert page.locator(".routine-review").evaluate("(el)=>[...el.querySelectorAll('button,input')].every(e=>e.getBoundingClientRect().left>=0&&e.getBoundingClientRect().right<=innerWidth+1)")
        approve.click()
        save.wait_for(state="hidden")
        assert sent[-1]=="Save routine Preview mode: "+draft
        ask(draft)
        save.wait_for()
        ask("Save that as morning prep")
        save.wait_for(state="hidden")
        assert sent[-1]=="Save routine morning prep: "+draft
        assert len(sent)==4 and not errors
        print(width,"passed name validation, preview, cancellation, review, command and layout")
        page.close()
    browser.close()
