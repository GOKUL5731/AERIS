from playwright.sync_api import sync_playwright
from urllib.parse import urlsplit
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"nexora_os"))
from backend.portfolio_visits import fetch,summarize
print('Before',summarize(fetch()))
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',headless=True)
    for url in ('https://gokul-portfolio-2026.s3.eu-north-1.amazonaws.com/index.html','https://gokul-portfolio-8a8b.web.app/'):
        page=browser.new_page(reduced_motion='reduce')
        page.route('**/*',lambda r:r.continue_() if urlsplit(r.request.url).hostname in (urlsplit(url).hostname,'aeris-portfolio-counts.antique-bagel.workers.dev') else r.abort())
        with page.expect_response('**/count/view',timeout=15000) as result:
            page.goto(url,wait_until='domcontentloaded')
        print(url,result.value.status)
        page.goto("about:blank")
        page.wait_for_timeout(1500)
        page.close()
    browser.close()
print('After',summarize(fetch()))
