"""Real localhost Worker, cloud storage and mobile UI. Never send an external notification."""
from pathlib import Path
import subprocess
from datetime import datetime,timedelta
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1]
server=subprocess.Popen(["node","test/reminder-server.cjs"],cwd=root/"cloud",stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf8")
try:
    url=server.stdout.readline().strip()
    assert url.startswith("http://127.0.0.1:"),url
    with sync_playwright() as pw:
        b=pw.chromium.launch(channel="msedge",headless=True)
        p=b.new_page(viewport={"width":390,"height":844},reduced_motion="reduce")
        p.set_default_timeout(6500)
        errors=[]
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
        p.goto(url)
        expect(p.locator("#pairButton")).to_have_text("Cloud")
        def chat(text,expected):
            count=p.locator(".reply").count()
            p.locator("#composer input").fill(text)
            p.locator("#send").click()
            expect(p.locator(".reply").nth(count)).to_contain_text(expected)
        def rows():
            return p.evaluate("""async()=> (await (await fetch('/cloud/reports',{method:'POST',
                headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'list'})})).json()).reports""")
        chat("Save that to my PC","Which reply")
        chat("Cancel that save","check PC save status")
        assert not rows()
        chat("Add cloud task Write the plan","Added cloud task #1")
        attempts=[]
        def lost(route):
            data=route.request.post_data_json
            if data['action']=='save':
                attempts.append(data)
                if len(attempts)==1:
                    assert route.fetch().status==200
                    return route.abort()
            route.continue_()
        p.route('**/cloud/reports',lost)
        chat("Save that to my PC","lost the connection")
        chat("Did it save?","Waiting for Windows")
        chat("Adha PC la save pannu","Waiting for Windows")
        assert len(rows())==1 and attempts[0]==attempts[1]
        assert attempts[0]['text']=='Added cloud task #1 · Write the plan'
        chat("Cancel that save","was cancelled")
        assert rows()[0]['status']=='cancelled'
        chat("Save a note to my PC: வணக்கம், Mira!","Waiting for Windows")
        assert attempts[-1]['text']=='வணக்கம், Mira!'
        print("PASS previous answer, retry, English and Tanglish, cancelled save and exact Tamil note")
        p.reload()
        expect(p.locator("#pairButton")).to_have_text("Cloud")
        chat("Check PC save status","Waiting for Windows")
        chat("Cancel that save","was cancelled")
        assert len(rows())==2 and all(r['status']=='cancelled' for r in rows())
        assert not errors,errors
        print("PASS reload, status, cancellation with Windows offline")
        chat("Save a note to my PC: Reconnect test","Waiting for Windows")
        import sys, tempfile, json, concurrent.futures
        sys.path.insert(0,str(root))
        from aeris_reports import deliver
        server.stdin.write("connect\n")
        server.stdin.flush()
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            packet=pool.submit(server.stdout.readline)
            try:
                job=json.loads(packet.result(timeout=10))
            except concurrent.futures.TimeoutError:
                server.terminate()
                raise
        assert job['text']=="Reconnect test" and job['id']==attempts[-1]['id']
        with tempfile.TemporaryDirectory() as scratch:
            base=Path(scratch)
            proof=deliver(job,base,base/'journal.sqlite',lambda key:key==job['owner'],lambda:None)
            assert proof['status']=='saved'
            files=list((base/'Aeris Reports').iterdir())
            assert len(files)==1 and files[0].read_bytes()==b'Reconnect test'
            reply={k:job[k] for k in ('owner','claim','id')}
            server.stdin.write(json.dumps(dict(reply,op='report-result',body=proof))+"\n")
            server.stdin.flush()
            expect(p.locator('.reply').last).to_contain_text(files[0].name,timeout=14500)
            chat("Did it save?","Saved and verified")
            chat("Cancel that save","Saved and verified")
            assert files[0].read_bytes()==b'Reconnect test'
            print("PASS Windows reconnect, verified file and automatic chat delivery update")
        assert not errors,errors
        chat("List cloud tasks","Write the plan")
        source=p.locator(".reply").last
        p.on("dialog",lambda d:d.accept())
        with tempfile.TemporaryDirectory() as scratch:
            base=Path(scratch)
            for fmt,command,label in [
                ("docx","Save that as a Word document on my PC","Word"),
                ("xlsx","Adha Excel la save pannu","Excel"),
                ("pptx","Save that to my PC as a PowerPoint presentation","PowerPoint")]:
                chat(command,label+" export")
                with concurrent.futures.ThreadPoolExecutor(1) as pool:
                    packet=pool.submit(server.stdout.readline)
                    try:
                        job=json.loads(packet.result(timeout=10))
                    except concurrent.futures.TimeoutError:
                        server.terminate()
                        raise
                assert job["format"]==fmt and job["text"]=="#1 · Write the plan",job
                proof=deliver(job,base,base/'journal.sqlite',lambda key:key==job['owner'],lambda:None)
                file=next(base.rglob("*."+fmt))
                assert proof["verification"]["output_bytes"]==file.stat().st_size
                reply={k:job[k] for k in ('owner','claim','id')}
                server.stdin.write(json.dumps(dict(reply,op='report-result',body=proof))+"\n")
                server.stdin.flush()
                expect(p.locator('.reply').last).to_contain_text(file.name,timeout=14500)
                assert rows()[0]["outputBytes"]==file.stat().st_size
            chat("Save that as a Word document","Saved and verified")
            assert len(rows())==6
            original=p.locator('.reply').filter(has_text="Write the plan").first
            original.locator("select.saveFormat").select_option("xlsx")
            original.get_by_text("Save to PC",exact=True).click()
            expect(p.locator("#reportStatus")).to_contain_text("6 of 10")
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            print("PASS Office requests, verified Windows files, per-format retry and mobile selector")
        assert not errors,errors
        b.close()
finally:
    server.stdin.close()
    server.wait(timeout=8)
