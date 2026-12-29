"""Inspect the built Windows UI in a temporary browser. Never submit API mutations."""
from pathlib import Path
import json, subprocess, sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,Error

ROOT=Path(__file__).resolve().parents[1]
BASE="http://127.0.0.1:8000"
import tempfile
OUT=Path(tempfile.gettempdir())/"Aeris-QA"
SOURCE=json.loads(subprocess.check_output(["node",str(ROOT/"scripts/ui_inventory.cjs")]))
ROUTES=[x for x in SOURCE["App.tsx"]["routes"] if x!="*"]+["/?view=overview"]
SELECT='button:visible,a:visible,input:visible,textarea:visible,select:visible,summary:visible,[role=button]:visible'
INFO="""els=>els.map(el=>{
 const rect=el.getBoundingClientRect()
 const label=el.getAttribute('aria-label')||el.title||el.labels?.[0]?.innerText||el.placeholder||el.innerText||''
 return {tag:el.tagName.toLowerCase(),label:label.trim().replace(/\\s+/g,' ').slice(0,75),
 disabled:el.matches(':disabled,[aria-disabled=true]'),size:[Math.round(rect.width),Math.round(rect.height)],
 hidden:el.closest('[inert],[aria-hidden=true]')!=null,href:el.pathname||null}
})"""


def audit(full=False):
    OUT.mkdir(parents=True,exist_ok=True)
    result={"source":SOURCE,"pages":[]}
    shared=set()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
        for width,height in [(1440,900),(390,844)]:
            ctx=browser.new_context(viewport=dict(width=width,height=height),accept_downloads=False,
                                    service_workers="block",permissions=[],reduced_motion="reduce")
            ctx.add_init_script("""navigator.clipboard.writeText=async()=>{};
            window.confirm=()=>false;window.prompt=()=>null;window.alert=()=>{};
            window.speechSynthesis.speak=()=>{};window.open=()=>null;
            navigator.mediaDevices.getUserMedia=async()=>{throw new Error("Disabled during audit")};
            HTMLInputElement.prototype.showPicker=()=>{};WebSocket.prototype.send=function(){};
            HTMLMediaElement.prototype.play=async()=>{};window.print=()=>{};""")
            def intercept(route):
                r=route.request
                if r.url.startswith(BASE+"/") and r.method=="GET":
                    route.continue_()
                else:
                    route.fulfill(status=403,json={"detail":"Disabled during UI audit"})
            ctx.route("**/*",intercept)
            for path in ROUTES:
                page=ctx.new_page()
                record={"route":path,"width":width,"errors":[],"http":[],"controls":[]}
                result["pages"].append(record)
                page.on("pageerror",lambda e:record["errors"].append(str(e)[:180]))
                page.on("response",lambda r:record["http"].append([r.status,urlsplit(r.url).path]) if r.status>=400 else None)
                page.on("dialog",lambda d:d.dismiss())
                page.on("filechooser",lambda c:c.set_files([]))
                page.set_default_timeout(4000)
                try:
                    page.goto(BASE+path,wait_until="domcontentloaded",timeout=12000)
                    page.wait_for_selector("main",timeout=5000)
                    page.wait_for_timeout(850 if path in ["/","/brain","/presence"] else 460)
                    record.update(page.evaluate("""()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,
                       content:document.querySelector('main').innerText.trim().length,
                       headings:[...document.querySelectorAll('main h1')].map(e=>e.innerText.slice(0,60))})"""))
                    ctls=page.locator(SELECT)
                    record["controls"]=ctls.evaluate_all(INFO)
                    if full:
                        handles=ctls.element_handles()
                        for i,control in enumerate(record["controls"]):
                            try:
                                el=handles[i]
                                common=control["href"] or control["label"] in ("Open navigation","Search pages","Appearance","Open vision","Open voice")
                                identity=(width,control["label"],control["href"])
                                if common and identity in shared:
                                    control["trial"]="shared"
                                    continue
                                if control["disabled"] or control["hidden"]:
                                    control["trial"]="disabled" if control["disabled"] else "hidden"
                                    continue
                                if not el.is_visible() or page.url!=BASE+path or page.locator("dialog[open]").count():
                                    page.goto(BASE+path,wait_until="domcontentloaded",timeout=12000)
                                    page.wait_for_timeout(480)
                                    el=page.locator(SELECT).nth(i)
                                    if not el.count() or el.evaluate("(el)=>"+INFO.replace("els=>els.map","[el].map")+"[0]")["label"]!=control["label"]:
                                        control["trial"]="state changed"
                                        continue
                                if el.get_attribute("type")=="file":
                                    el=el.evaluate_handle("e=>e.closest('label')||e").as_element()
                                el.evaluate("e=>e.scrollIntoView({block:'center',behavior:'instant'})")
                                el.click(trial=True,timeout=2400)
                                control["trial"]="reachable"
                                if common:shared.add(identity)
                                if control["tag"] in ("button","summary","a"):
                                    if control["href"] and control["href"] not in ROUTES:
                                        continue
                                    el.click(timeout=1200)
                                    page.wait_for_timeout(75)
                                    control["activation"]="clicked"
                                    if page.locator("dialog[open]").count():
                                        page.keyboard.press("Escape")
                                    if control["label"]=="Open navigation":page.keyboard.press("Escape")
                            except Error as e:
                                control["trial"]="blocked"
                                control["reason"]=str(e).splitlines()[0][:100]
                    print(width,path,len(record["controls"]),record["content"],len(record["errors"]),record["http"][:3],flush=True)
                except Error as e:
                    record["errors"].append(str(e)[:175])
                finally:
                    page.close()
                    (OUT/"ui-audit-local.json").write_text(json.dumps(result,indent=1),encoding="utf8")
            ctx.close()
        browser.close()


if __name__=="__main__":
    audit("--full" in sys.argv)

