"""Exercise the installed model panel with a fixed public question. No action commands."""
import argparse
from playwright.sync_api import sync_playwright

parser=argparse.ArgumentParser()
parser.add_argument("--model",default="granite4:micro")
opts=parser.parse_args()
with sync_playwright() as p:
    browser=p.chromium.launch(channel='msedge',headless=True,chromium_sandbox=True)
    for w in (1440,390):
        page=browser.new_page(viewport={"width":w,"height":860},reduced_motion='reduce')
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto("http://127.0.0.1:8000/models",wait_until='domcontentloaded')
        lab=page.get_by_label("Local chat models")
        lab.get_by_label('Refresh local models').click(timeout=20000)
        button=lab.locator("button").filter(has_text=opts.model)
        button.click(timeout=12000)
        assert button.get_attribute("aria-pressed")=="true"
        lab.get_by_label("Test message").fill("What is 7 plus 8? Give just the number.")
        with page.expect_response(lambda r:r.url.endswith('/presence/turn'),timeout=100000) as response:
            lab.get_by_label("Ask selected model").click()
        payload=response.value.json()
        assert response.value.ok and payload.get("model")==opts.model, payload
        lab.get_by_role('status').filter(has_text=opts.model).wait_for(timeout=5000)
        assert '15' in payload["reply"],payload
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), "Page overflows viewport"
        assert not errors,errors
        print(w,opts.model,"selection, local response, arithmetic and width passed")
        page.close()
    browser.close()

