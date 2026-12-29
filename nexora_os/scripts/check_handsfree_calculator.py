"""Exercise the hidden Windows dashboard with simulated transcripts and real Calculator."""
import sys,tempfile,concurrent.futures
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import presence
import win32gui,win32con
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
dist=Path(__file__).resolve().parents[1]/"frontend/dist"
with sync_playwright() as pw:
    b=pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
    page=b.new_page(reduced_motion='reduce')
    page.add_init_script("window.aerisVoiceHost='waiting';Object.defineProperty(document,'hidden',{get:()=>true})")
    import os
    sample=os.getenv("AERIS_TEST_SPEECH")
    words="Aeris, open calculator and add five plus ten."
    if sample:
        from backend import live_listen as listen
        from faster_whisper.audio import decode_audio
        words=listen.decode(decode_audio(sample),"auto",False,listen.recognizer)
        assert "aeris" in words.lower(),words
        print("Recognized",words)
    heard=['room chatter','open calculator and add five plus ten',words, 'stop listening']
    if not sample or 'calculator' not in words.lower():
        heard[2:3]=[words if sample else 'Hey, Aeris.', 'open calculator and add five plus ten.']
    heard[-1:-1]=["multiply that by three", "Aeris, save that to Excel"]
    initial=len(heard)
    sent=[]
    turn=presence.routes().routes[0].endpoint
    def handle(route):
        r=route.request
        if r.method=='GET':
            file=(dist/(urlsplit(r.url).path.lstrip("/") or "index.html")).resolve()
            if file.is_relative_to(dist) and file.is_file():
                return route.fulfill(path=file)
            return route.fulfill(json={})
        if '/listen' in r.url:
            return route.fulfill(json={'text':heard.pop(0) if heard else ''})
        if r.url.endswith('/turn'):
            body=presence.Conversation(**r.post_data_json)
            assert body.conversation_only and body.wake_detected==(len(sent)!=1)
            from backend import calculator_action,live_language
            if not sent:
                assert calculator_action.parse(live_language.action_request(body.text))==("calculate","5+10")
            else:
                assert body.calculation_ref==sent[-1]["calculation_ref"]
            response=pool.submit(turn,body).result(30)
            sent.append(response)
            return route.fulfill(json={**response,"silent":True,"spoken_summary":""})
        route.fulfill(status=403,json={})
    with tempfile.TemporaryDirectory() as tmp,concurrent.futures.ThreadPoolExecutor(1) as pool:
        presence.DATA=Path(tmp)
        from backend import live_projects,workbook_register
        live_projects.ROOT=Path(tmp)/"Projects"
        before=presence.app_windows("calculator")[0]
        page.route('**/*',handle)
        page.goto("http://127.0.0.1:8000")
        def host(value):
            page.evaluate("v=>{window.aerisVoiceHost=v;window.dispatchEvent(new Event('aeris-voice-host'))}",value)
        host("locked")
        page.wait_for_timeout(1100)
        assert len(heard)==initial
        host("on")
        page.wait_for_function("window.aerisVoiceHost==='stopped'",timeout=35000)
        assert len(sent)==3 and all(row["verified"] for row in sent) and "5+10 = 15" in sent[0]["reply"],sent
        assert "15*3 = 45" in sent[1]["reply"]
        page.get_by_text('Saved the verified calculations to Excel.',exact=False).first.wait_for(timeout=3000)
        record=workbook_register.current(sent[-1]["workbook_ref"])
        assert record.layout.rows==((1,"5+10",15),(2,"15*3",45))
        print("PASS voice follow-up and Excel verification",record.layout.rows)
        print('PASS hidden dashboard, lock, chatter, wake, voice stop,',sent[0]['reply'])
        new=presence.app_windows("calculator")[0]-before
        assert len(new)==1,new
        if len(new)==1:
            win32gui.PostMessage(win32gui.GetAncestor(new.pop(),2),win32con.WM_CLOSE,0,0)
    b.close()
