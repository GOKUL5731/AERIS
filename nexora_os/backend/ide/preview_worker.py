"""Disposable Edge worker. Receives only a browser bundle through standard input."""
import base64
import json
import sys
from playwright.sync_api import sync_playwright, Error

ORIGIN = "https://preview.invalid"
HTML = """<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1">
<link href="/preview.css" rel="stylesheet"></head>
<body><div id="root"></div><script src="/preview.js"></script></body></html>"""
CSP = ("sandbox allow-scripts allow-forms; default-src 'none'; script-src https://preview.invalid; "
       "style-src https://preview.invalid 'unsafe-inline'; img-src data:; font-src data:; "
       "form-action 'none'; base-uri 'none'; frame-ancestors 'none'; connect-src 'none'")
METRICS = """() => {
  const root = document.getElementById('root')
  if (!root) return null
  const visible = n => {
    const r = n.getBoundingClientRect()
    return r.width>0 && r.height>0 && r.bottom>0 && r.top<innerHeight &&
      r.right>0 && r.left<innerWidth && n.checkVisibility({opacityProperty:true,visibilityProperty:true})
  }
  const nodes = [...root.querySelectorAll('*')].filter(visible)
  const content = [root,...nodes].some(n => visible(n) &&
    (n.matches('input,textarea,select,canvas,svg,img') ||
    [...n.childNodes].some(c=>c.nodeType===3 && c.textContent.trim())))
  return {content,overflow:Math.max(0, document.documentElement.scrollWidth-innerWidth),
          controls:nodes.filter(n=>n.matches('button,input,select,textarea,a[href]')).length}
}"""


def form_controls(page):
    return page.evaluate("""() => {
      const inputs=[], buttons=[]
      const clean=value=>value?.trim().replace(/\\s+/g,' ').slice(0,121)
      for(const el of document.querySelectorAll('#root input,#root select,#root textarea,#root button')){
        if(!el.checkVisibility({opacityProperty:true,visibilityProperty:true})||el.disabled)continue
        const label=el.labels?.[0]?.cloneNode(true)
        label?.querySelectorAll('select,input,textarea').forEach(n=>n.remove())
        const name=clean(el.getAttribute('aria-label')||label?.textContent||el.innerText)
        if(!name||name.length>120||name.includes('"'))continue
        if(el.tagName==='BUTTON'){
          if(buttons.length<12)buttons.push(name)
          continue
        }
        if(inputs.length>=8||!['text','search','number','email','tel','url','date','time','datetime-local','textarea','checkbox','radio','select-one'].includes(el.type))continue
        const options=Array.from(el.options||[]).filter(o=>!o.disabled).slice(0,30).map(o=>clean(o.label)).filter(v=>v&&v.length<=120&&!v.includes('"'))
        inputs.push({name,kind:el.type,options})
      }
      return {inputs,buttons}
    }""")


def exercise(page, step, errors):
    completed=0
    phase="locate the expected result"
    try:
        target=page.get_by_text(step["expected"],exact=True)
        if any(item.is_visible() for item in target.all()):
            errors.append("expected text already visible before click")
            return completed
        for field in step["fields"]:
            label,action,value=field["label"],field["action"],field["value"]
            phase=f"{action} field {label}"
            control=page.get_by_role("combobox",name=label,exact=True) if action=="select" else page.get_by_label(label,exact=True)
            control.wait_for(state="visible",timeout=1400)
            kind=control.evaluate("el=>el.type")
            if action=="enter" and kind in ("text","search","number","email","tel","url","date","time","datetime-local","textarea"):
                control.fill(value,timeout=1400)
                matched=control.input_value()==value
            elif action=="select" and kind=="select-one":
                control.select_option(label=value,timeout=1400)
                matched=control.evaluate("el=>el.selectedOptions[0]?.label")==value
            elif action in ("check","uncheck") and kind in ("checkbox","radio"):
                control.set_checked(action=="check",timeout=1400)
                matched=control.is_checked()==(action=="check")
            else:
                errors.append(f"unsupported control for {label}")
                return completed
            if not matched:
                errors.append(f"could not verify field {label}")
                return completed
            completed+=1
        phase="find the submit button"
        button=page.get_by_role("button",name=step["button"],exact=True)
        button.click(trial=True,timeout=1800)
        if any(item.is_visible() for item in target.all()):
            errors.append("expected text already visible before click")
            return completed
        phase="click the requested button"
        button.click(timeout=1800)
        phase="verify the expected text after the click"
        target.wait_for(state="visible",timeout=1800)
        target.scroll_into_view_if_needed(timeout=900)
        page.wait_for_timeout(180)
        after=page.evaluate(METRICS)
        if not after or not after.get("content") or not target.is_visible() or not target.evaluate(
                "n=>n.checkVisibility({opacityProperty:true,visibilityProperty:true})"):
            errors.append("result disappeared after click")
        elif after["overflow"]>1:
            errors.append("horizontal overflow after click")
    except Error:
        errors.append("could not "+phase)
    return completed


def check(browser, bundle, width, height):
    errors = []
    context = browser.new_context(viewport={"width":width,"height":height},
                                  accept_downloads=False,
                                  reduced_motion="reduce",offline=True)
    try:
        page = context.new_page()
        page.set_default_timeout(4000)
        def route(request):
            req = request.request
            if req.method=="GET" and req.frame==page.main_frame:
                if req.url==ORIGIN+"/" and req.resource_type=="document" and not page.url.startswith(ORIGIN):
                    return request.fulfill(body=HTML,content_type="text/html",headers={"Content-Security-Policy":CSP})
                if req.url==ORIGIN+"/preview.js" and req.resource_type=="script":
                    return request.fulfill(body=bundle["js"],content_type="text/javascript")
                if req.url==ORIGIN+"/preview.css" and req.resource_type=="stylesheet":
                    return request.fulfill(body=bundle.get("css",""),content_type="text/css")
            errors.append("blocked request")
            request.abort()
        context.route("**/*",route)
        page.on("pageerror",lambda _:errors.append("runtime error"))
        page.on("console",lambda msg:errors.append("console error") if msg.type=="error" else None)
        page.on("dialog",lambda dlg:(errors.append("unexpected dialog"),dlg.dismiss()))
        page.goto(ORIGIN+"/")
        page.wait_for_timeout(500)
        data = page.evaluate(METRICS)
        if not data or not data.get("content"):
            errors.append("no visible content in #root")
        if data and data["overflow"]>1:
            errors.append(f"horizontal overflow of {data['overflow']}px")
        form=form_controls(page) if not errors else None
        completed=exercise(page,bundle["step"],errors) if bundle.get("step") and not errors else 0
        image = page.screenshot(type="jpeg",quality=78,animations="disabled")
        if page.url!=ORIGIN+"/" or len(context.pages)!=1:
            errors.append("unexpected navigation")
        return dict(form=form,width=width,height=height,completed=completed,controls=(data or {}).get("controls",0),
                    issues=sorted(set(errors)),image=base64.b64encode(image).decode())
    finally:
        context.close()


def main():
    bundle=json.loads(sys.stdin.buffer.read())
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",chromium_sandbox=True,timeout=9000)
        try:
            results=[check(browser,bundle,w,h) for w,h in ((1366,800),(390,844))]
            print(json.dumps(results))
        finally:
            browser.close()


if __name__=="__main__":
    main()
