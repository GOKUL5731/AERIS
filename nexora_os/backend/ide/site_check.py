"""Browser checks in a fresh, offline Chromium context with untrusted page scripts blocked."""
import hashlib
import json
from pathlib import Path
import secrets


def inspect_page(data,generated=True,stop=lambda:None):
    from playwright.sync_api import Error, sync_playwright
    report={"sha256":hashlib.sha256(data).hexdigest(),"passed":False,"checks":[]}
    if not data or len(data)>2_000_000:
        return dict(report,reason="Use a nonempty page of at most 2 MB.")
    url="https://aeris.invalid/"+secrets.token_hex(12)
    def serve(route):
        if route.request.url==url and route.request.is_navigation_request():
            route.fulfill(status=200,body=data,content_type="text/html; charset=utf-8",
                          headers={"Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-src 'none'"})
        else:
            route.abort()
    try:
        with sync_playwright() as pw:
            browser=None
            for channel in ("msedge","chrome"):
                try:
                    browser=pw.chromium.launch(channel=channel,headless=True,chromium_sandbox=True,timeout=12000)
                    break
                except Error:
                    continue
            if not browser:
                return dict(report,reason="Install Edge or Chrome for browser verification.")
            try:
                context=browser.new_context(service_workers="block",accept_downloads=False,reduced_motion="reduce")
                context.route("**/*",serve)
                page=context.new_page()
                page.set_default_timeout(3500)
                for width,height in [(390,844),(1366,850)]:
                    stop()
                    page.set_viewport_size(dict(width=width,height=height))
                    response=page.goto(url,wait_until="load")
                    if not response or response.body()!=data:
                        return dict(report,reason="Browser did not load the saved HTML.")
                    if not page.title().strip() or not page.locator("h1").first.is_visible() or not page.locator("h1").first.inner_text().strip():
                        return dict(report,reason="Missing page title or visible heading.")
                    if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
                        return dict(report,reason=f"Horizontal overflow at {width}px.")
                    result={"width":width,"height":height,"heading":True,"fits":True,"links":0,"faq":False}
                    if generated:
                        links=page.locator('a[href^="#"]')
                        if links.count()==0 or links.count()>20:
                            return dict(report,reason="Unexpected local navigation.")
                        for link in links.all():
                            stop()
                            anchor=link.get_attribute("href")
                            if not link.is_visible() or not page.evaluate("id=>!!document.getElementById(id)",anchor[1:]):
                                return dict(report,reason="Missing navigation target.")
                            link.click()
                            if page.evaluate("location.hash")!=anchor:
                                return dict(report,reason="Navigation click did not reach its target.")
                            result["links"]+=1
                        if page.locator("details").count():
                            summary=page.locator("details summary").first
                            summary.click()
                            if not page.locator("details[open] p").first.is_visible():
                                return dict(report,reason="FAQ did not expand.")
                            summary.click()
                            if page.locator("details[open]").count():
                                return dict(report,reason="FAQ did not collapse.")
                            result["faq"]=True
                    report["checks"].append(result)
                report["passed"]=True
            finally:
                browser.close()
    except Error:
        return dict(report,reason="The browser could not complete the page checks.")
    return report


def verify(file,stop,generated):
    data=file.read_bytes()
    result=inspect_page(data,generated=True,stop=stop)
    if not result["passed"] and result["reason"].startswith("Horizontal overflow"):
        # Only repair Aeris templates in the brand-new project directory.
        text=data.decode("utf8")
        patched=text.replace("</style>", "*{min-width:0;overflow-wrap:anywhere} img,svg{max-width:100%}</style>",1)
        stop()
        if file.read_bytes()!=data:
            raise OSError("Page changed during verification")
        file.write_text(patched,encoding="utf8")
        result=inspect_page(file.read_bytes(),generated=True,stop=stop)
        result["repair"]="Responsive minimum width"
    if generated and result["passed"] and not all(r["faq"] and r["links"]==4 for r in result["checks"]):
        result.update(passed=False,reason="Missing generated page interactions.")
    if hashlib.sha256(file.read_bytes()).hexdigest()!=result["sha256"]:
        raise OSError("Page changed during browser checks")
    with file.with_name("verification.json").open("x",encoding="utf8") as summary:
        json.dump(result,summary,indent=2)
    return result

