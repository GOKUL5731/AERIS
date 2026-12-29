"""Exercise the built guide without bringing any window to the foreground."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]/"frontend"/"dist"

def serve(route):
    url=urlsplit(route.request.url)
    path=(root/url.path.lstrip("/")).resolve()
    if url.hostname!="127.0.0.1" or root not in path.parents or not path.is_file():
        return route.abort()
    route.fulfill(path=path)

if __name__=="__main__":
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True,args=["--enable-unsafe-swiftshader"])
        page=browser.new_page(viewport=dict(width=1100,height=670))
        page.route("**/*",serve)
        page.goto("http://127.0.0.1:8008/guide.html")
        page.wait_for_function("typeof window.aerisMark==='function'")
        for name,x,side in [("Mira",70,"left"),("Kai",800,"right")]:
            page.evaluate("m=>window.aerisMark(m)",dict(id=name,label="Destination",man=name=="Kai",x=x,y=270,w=180,h=36))
            page.wait_for_selector(f'.tag[data-mark="{name}"]')
            page.wait_for_selector(f'canvas[data-character="{name}"][data-activity="point {side}"]')
            assert page.locator("svg rect").last.bounding_box()==dict(x=x-5.5,y=264.5,width=191,height=47)
            assert page.locator("svg path").count()==2
            print(name,side,"passed")
        browser.close()
