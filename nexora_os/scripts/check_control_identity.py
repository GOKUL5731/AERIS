"""Exercise the embedded control script on offline forms in headless Edge."""
from pathlib import Path
from playwright.sync_api import sync_playwright

SCRIPT = (Path(__file__).resolve().parents[1] / "backend/browser_controls.js").read_text(encoding="utf8")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True, chromium_sandbox=True)
        page = browser.new_page()
        page.route("**/*", lambda route: route.fulfill(content_type="text/html", body="<body></body>"))
        page.goto("https://forms.example.test/")
        def reset():
            page.set_content("""
              <form id="a" action="/preview"><input aria-label="City" name="city">
              <button type="button">Preview</button></form><form id="b"></form>
              <script>
              window.field=document.querySelector('input')
              window.btn=document.querySelector('button')
              window.clicks=0
              document.onclick=()=>window.clicks++
              document.onsubmit=e=>e.preventDefault()
              </script>""")
        def run(action):
            button=action in ("prepare","press")
            args=["Preview" if button else "City","" if button else "Oslo", "https://forms.example.test"]
            return page.evaluate("([action,args])=>("+SCRIPT+")(action,args)",[action,args])[0]
        failures=[]
        for action,mutation in [
            ("fill","field.setAttribute('form','b')"),
            ("fill","field.name='other'"),
            ("fill","field.type='search'"),
            ("fill","field.form.action='/publish'"),
            ("fill","field.onclick=()=>field.autocomplete='one-time-code'"),
            ("fill","field.onfocus=()=>field.name='password'"),
            ("verifyField","field.setAttribute('form','b')"),
            ("verifyField","field.type='url'; field.type='search'"),
            ("press","btn.type='submit'"),
            ("press","btn.form.action='/publish'"),
            ("press","btn.setAttribute('form','b')"),
        ]:
            reset()
            assert run("prepare" if action=="press" else "prepareField")
            if action=="verifyField":
                assert run("fill")
            page.evaluate("()=>{"+mutation+"}")
            if (run(action) or (action=="fill" and page.evaluate("field.value")) or
                    (action=="press" and page.evaluate("window.clicks"))):
                failures.append(mutation)
        reset()
        assert run("prepareField") and run("fill") and run("verifyField")
        assert page.evaluate("field.value")=="Oslo"
        assert run("prepare") and run("press") and not run("press")
        assert page.evaluate("window.clicks")==2
        for case in ("same","cross_form","detached","role_change","different_dialog"):
            reset()
            page.evaluate("""()=>{field.insertAdjacentHTML('afterend','<input aria-label="Country" name="country">')
                window.country=document.querySelector('[name=country]')}""")
            def guided(action,args):
                return page.evaluate("([action,args])=>("+SCRIPT+")(action,args)",[action,args])[0]
            if case=="different_dialog":
                page.evaluate("""()=>{document.body.innerHTML='<div role="form"><input aria-label="City"></div><dialog open><input aria-label="Country"></dialog>'}""")
            assert guided("markField",["City","","","","","old"])
            if case=="cross_form":
                page.evaluate("country.setAttribute('form','b')")
            if case=="detached":
                page.evaluate("field.remove()")
            if case=="role_change":
                page.evaluate("field.setAttribute('role','button')")
            assert guided("prepareField",["Country","","","","old","new",False,True])==(case=="same"),case
        for case in ("duplicate","reset","late_duplicate","changed_target","stable"):
            reset()
            page.evaluate("""()=>{field.insertAdjacentHTML('afterend','<input aria-label="Full name" name="fullname">')}""")
            def form(action):
                return page.evaluate("([action,args])=>("+SCRIPT+")(action,args)",[action,params])
            params=[]
            ok,meta=form("survey")
            assert ok and set(meta[2])=={"name","city"}
            params=[meta[1],{"city":"Oslo","name":"Example"}]
            if case=="duplicate":
                page.evaluate("field.oninput=()=>field.after(field.cloneNode())")
            if case=="reset":
                page.evaluate("field.onchange=()=>field.value=''")
            if case=="changed_target":
                page.evaluate("field.form.target='_blank'")
            filled,_=form("populate")
            if case in ("duplicate","reset","changed_target"):
                if filled or page.evaluate("document.querySelector('[name=fullname]').value"):
                    failures.append(case)
                continue
            assert filled
            if case=="late_duplicate":
                page.evaluate("field.after(field.cloneNode())")
            if form("verifyForm")[0]!=(case=="stable"):
                failures.append(case)
        browser.close()
        assert not failures,failures
        print("PASS 11 changed targets, stable input readback, single button click, 5 field corrections and 5 registration cases")


if __name__=="__main__":
    main()
