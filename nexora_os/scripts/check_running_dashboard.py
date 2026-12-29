"""Opt-in read-only smoke test through a clean dashboard client."""
import sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

def run():
    base="http://127.0.0.1:8000"
    cases=[
        ("17 times 23? just the answer","391"),
        ("What is 18% of 50?","9"),
        ("Five talks A-E, A before C, C immediately before B, D after B, E not first. List all valid orders.",
         "- A-C-B-D-E\n- A-C-B-E-D\n- A-E-C-B-D"),
        ("List agents",None),
        ("Summarize in exactly two bullets: Riya will send a report by 3 pm and Arun will review it at 5 pm.","- Riya will send a report by 3 pm\n- Arun will review it at 5 pm."),
    ]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
        page=browser.new_page(reduced_motion="reduce",service_workers="block")
        page.add_init_script("localStorage.setItem('aeris-auto-speak','off');localStorage.setItem('aeris-field-help','off')")
        def guard(route):
            request=route.request
            url=urlsplit(request.url)
            if request.url.startswith(base+"/"):
                if request.method=="GET" and (url.path in ("/","/api/runtime/version") or url.path.startswith(("/assets/","/api/presence/activity/"))):
                    return route.continue_()
                if request.method=="POST" and url.path=="/api/presence/turn" and request.post_data_json["text"] in [q for q,_ in cases]:
                    return route.continue_()
            return route.abort()
        page.route("**/*",guard)
        with page.expect_response(base+"/api/runtime/version",timeout=10000) as version:
            page.goto(base)
        revision=version.value.json()
        label="Local online · Restart needed" if revision.get("restart_required") else "Local online"
        page.wait_for_function("label=>document.querySelector('.os-connected')?.innerText.trim()===label",arg=label,timeout=4000)
        print("Displayed",label,flush=True)
        field=page.get_by_label("Message Aeris",exact=True)
        for prompt,expected in cases:
            field.fill(prompt,timeout=6000)
            with page.expect_response(base+"/api/presence/turn",timeout=8000) as reply:
                field.press("Enter")
            data=reply.value.json()
            if expected is None:
                assert data.get("verified") and data.get("input_kind")=="agent"
                expected=data["reply"]
                assert all(name in expected.lower() for name in ("planner","workflow","voice"))
            assert data.get("verified") and data["reply"]==expected,data.get("reply")
            page.wait_for_function("""expected=>{
              const row=[...document.querySelectorAll("article")].at(-1)
              return row && row.innerText.split("\\n").slice(1).join("\\n")===expected
            }""",arg=expected,timeout=4000)
            assert page.locator("article").last.is_visible()
            if data.get("input_kind")=="agent":
                bubble=page.locator("article").nth(-2)
                assert bubble.is_visible() and bubble.inner_text().strip()==prompt
            print("Displayed",repr(expected) if data.get("input_kind")!="agent" else "agent inventory",flush=True)
        browser.close()

if __name__=="__main__" and sys.argv[1:]==["--live"]:
    run()
