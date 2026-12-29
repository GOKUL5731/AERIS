"""Offline compiled-dashboard checks. No personal files, provider or desktop input."""
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


def main():
    with TemporaryDirectory() as temp:
        os.environ["AERIS_DATA_ROOT"]=temp
        import onnxruntime  # Load the Windows runtime before other native libraries.
        from backend import presence,live_skills,named_documents,generated_art,paint_layout
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        import asyncio
        from playwright.sync_api import sync_playwright
        from PIL import Image
        from runpy import run_path
        root=Path(__file__).resolve().parents[1]
        dist=root/"frontend/dist"
        presence.DATA=generated_art.ROOT=Path(temp)
        live_skills.DB=Path(temp)/"test.db"
        named_documents.roots=lambda:[Path(temp)]
        run_path(str(root/"tests/test_dated_documents.py"))["saved"](Path(temp)/"Exam.pdf","Optics",15)
        def unexpected(*args,**kwargs):
            raise AssertionError("Unexpected action")
        presence.launch=presence.confirm=presence.answer=unexpected
        prompts=[]
        def picture(prompt):
            prompts.append(prompt)
            buf=io.BytesIO()
            Image.linear_gradient("L").save(buf,"PNG")
            return buf.getvalue()
        generated_art.request_image=picture
        from backend import browser_choice
        endpoints={r.path:r.endpoint for r in presence.routes().routes}
        endpoint=endpoints["/api/presence/turn"]
        release=Event()
        actions=[]
        jobs={}
        def paused_drawing(items,stop):
            presence.desktop_progress("Checking shape 1 of 2")
            actions.append("first")
            assert release.wait(10)
            stop()
            actions.append("second")
            return True,"Done"
        paint_layout.draw=paused_drawing
        picker=[True]
        presence.show_chrome_picker=lambda:(4321,101)
        browser_choice.profiles=lambda:[("Default","Study"),("Profile 1","Work")]
        browser_choice.picker_cards=lambda *_:("Work","Study")
        browser_choice.same_window=lambda win:picker[0] and win==(4321,101)
        base="http://127.0.0.1:8000"
        brief="design a powerbank for long batery capcity with 80000mah"
        def handler(route):
            req=route.request
            path=urlsplit(req.url).path
            if not req.url.startswith(base+"/"):
                return route.abort()
            if path.startswith("/api/presence/activity/"):
                key=path.split("/")[4]
                if req.method=="GET":
                    return route.fulfill(json=endpoints["/api/presence/activity/{key}"](key))
                if path.endswith("/stop") and key in jobs:
                    waiting,work=jobs.pop(key)
                    answer=pool.submit(asyncio.run,endpoints["/api/presence/activity/{key}/stop"](key,req.headers["x-aeris"])).result(3)
                    release.set()
                    route.fulfill(json=answer)
                    return waiting.fulfill(json=work.result(4))
                return route.abort()
            if req.method=="GET":
                if path=="/api/presence/chrome-choice":
                    return route.fulfill(json=endpoints[path](req.headers["x-aeris"],req.headers["x-choice"]))
                asset=(dist/(path.strip("/") or "index.html")).resolve()
                if asset.is_relative_to(dist) and asset.is_file():
                    return route.fulfill(path=asset)
                return route.fulfill(json={})
            if path!="/api/presence/turn":
                return route.abort()
            body=presence.Conversation(**req.post_data_json)
            if body.text.startswith("Open Paint"):
                jobs[body.activity_id]=(route,pool.submit(endpoint,body))
                return
            if body.text in (brief,"yes"):
                return route.fulfill(json=dict(kind="chat",reply="Design discussion",silent=True))
            return route.fulfill(json=endpoint(body))
        with ThreadPoolExecutor(max_workers=2) as pool, sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
            page=browser.new_page(service_workers="block",reduced_motion="reduce")
            page.route_web_socket("**/*",lambda ws:None)
            page.add_init_script("localStorage.setItem('aeris-auto-speak','off');localStorage.setItem('aeris-field-help','off')")
            page.route("**/*",handler)
            page.goto(base)
            page.set_default_timeout(6000)
            field=page.get_by_label("Message Aeris",exact=True)
            def ask(prompt):
                field.fill(prompt)
                with page.expect_response(base+"/api/presence/turn") as response:
                    field.press("Enter")
                return response.value.json()
            pdf=ask("tell about th pdf just saved in system")
            assert pdf["verified"] and pdf["private"]
            page.locator("article").last.filter(has_text="Optics").wait_for()
            assert "Exam.pdf" in page.locator("article").last.inner_text()
            print("PASS recent PDF name and summary visible")
            ask(brief)
            ask("yes")
            result=ask("give the final product image")
            assert not prompts and "80000mah" in result["suggestion"]
            page.locator(".live-suggestion").get_by_role("button",name="No thanks",exact=True).click()
            page.locator(".live-suggestion").wait_for(state="hidden")
            assert not prompts
            ask(brief)
            assert ask("show me a picture of it")["suggestion"]
            revision=ask("Make it matte blue")
            assert not prompts and "matte blue" in revision["suggestion"]
            revision=ask("Replace blue with green")
            assert not prompts and "green" in revision["suggestion"] and "blue" not in revision["suggestion"]
            page.locator(".live-suggestion").get_by_role("button",name="Yes",exact=True).click()
            page.get_by_role("button",name="Enlarge Generated image").wait_for()
            assert len(prompts)==1 and "powerbank" in prompts[0] and "Design discussion" not in prompts[0]
            assert "green" in prompts[0] and "blue" not in prompts[0]
            print("PASS reviewed design prompt and inline preview with fixture image")
            result=ask("open chrome")
            assert result["verified"] and result["choices"]==["Work","Study"]
            options=page.get_by_role("group",name="Choose an option")
            options.wait_for()
            with page.expect_response(base+"/api/presence/chrome-choice") as status:
                pass
            assert status.value.json()["pending"]
            picker[0]=False
            options.wait_for(state="detached")
            assert not browser_choice.pending_picker(result["choice"])
            print("PASS manual Chrome dismissal retired the choice and removed buttons")
            field.fill("Open Paint on a new blank canvas and draw a blue circle and a red square to the right")
            field.press("Enter")
            page.get_by_text("Checking shape 1 of 2").wait_for()
            page.get_by_role("button",name="Stop task",exact=True).click()
            page.get_by_text("Stopped at a checkpoint.",exact=False).first.wait_for()
            assert actions==["first"] and not presence.desktop.locked()
            print("PASS live progress and dashboard stop before next simulated stroke")
            browser.close()


if __name__=="__main__":
    main()
