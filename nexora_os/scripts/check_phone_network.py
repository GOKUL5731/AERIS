"""Mobile layout -> local Worker -> Windows bridge, with read-only test consent."""
import json
import ipaddress
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import aeris_devices
from backend import presence, network_review, live_skills
from backend.drawing_revision import phone_session
from companion_bridge import create_bridge


def run():
    errors=[]
    packet_texts=[]
    consent=[]
    resets=[]
    simulate=False
    async def simulated_lookup():
        return bool(resets)
    windows=presence.windows
    def readonly(script):
        if simulate and script=="$ErrorActionPreference='Stop'; Clear-DnsClientCache":
            resets.append(True)
            return ""
        assert script==network_review.CHECKS
        return windows(script)
    def approve(source,label):
        consent.append(label)
        return network_review.REQUESTS["audit"] in label or (simulate and network_review.REQUESTS["repair"] in label)
    server=subprocess.Popen(["node","test/reminder-server.cjs"],cwd=root/"cloud",
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf-8")
    def write(data):
        server.stdin.write(data+"\n")
        server.stdin.flush()
    def relay():
        try:
            with TestClient(create_bridge("local",registered=True),base_url="http://localhost") as client:
                for line in server.stdout:
                    msg=json.loads(line)
                    status,body=200,{"paired":True}
                    if msg["op"]=="monitor":
                        body=aeris_devices.monitor()
                    if msg["op"]=="turn":
                        request=json.loads(msg["body"])
                        packet_texts.append(request["text"])
                        assert not request.get("history")
                        assert request["text"] in ("Check my PC network","Fix my Wi-Fi","Fix my PC network","List connected monitors")
                        with phone_session(aeris_devices.fingerprint(msg["device"])):
                            result=client.post("/api/presence/turn",json=request,headers={"Authorization":"Bearer local"})
                        status,body=result.status_code,result.json()
                    write(json.dumps({"id":msg["id"],"body":body,"status":status}))
        except BaseException as exc:
            errors.append(repr(exc))
    try:
        url=server.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1:")
        with tempfile.TemporaryDirectory() as tmp, patch.object(presence,"DATA",Path(tmp)), \
            patch.object(live_skills,"DB",Path(tmp)/"events.db"),patch.object(presence,"confirm",approve), \
            patch.object(presence,"windows",readonly),patch.object(presence,"answer",side_effect=AssertionError("unexpected model")), \
            patch.object(aeris_devices,"registered") as registry,sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.on("request",lambda req:errors.append("unexpected cloud turn") if req.url.endswith("/cloud/turn") else None)
            page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
            page.goto(url)
            expect(page.locator("#pairButton")).to_have_text("Cloud")
            field=page.locator("#composer input")
            def send(text):
                field.fill(text)
                page.locator("#send").click()
            send("Fix my Wi-Fi")
            expect(page.locator("#status")).to_contain_text("Nothing was queued")
            expect(field).to_have_value("Fix my Wi-Fi")
            assert not errors,errors
            print("PASS offline repair stays on the phone")
            write("connect")
            thread=Thread(target=relay,daemon=True)
            thread.start()
            # The local test Worker owns its random registration. Accept only that session.
            from backend.drawing_revision import current_phone
            registry.side_effect=lambda:{current_phone():{}}
            page.wait_for_function("async ()=>(await fetch('/session',{method:'POST',body:'{}'})).ok")
            send("Check my PC network")
            reply=page.locator("#messages .reply").last
            expect(reply).to_contain_text("No settings changed",timeout=30000)
            expect(reply).to_contain_text("firewall")
            expect(reply.get_by_text("Check PC network",exact=True)).to_be_visible()
            send("Fix my Wi-Fi")
            expect(reply).to_contain_text("declined")
            with patch.object(network_review,"lookup",simulated_lookup), \
                patch.object(network_review.device_health,"connectivity",return_value="local"), \
                patch.object(network_review.device_health,"addresses",return_value=[ipaddress.ip_address("192.0.2.2")]):
                simulate=True
                send("Fix my PC network")
                expect(reply).to_contain_text("hostname now resolves")
                assert resets==[True]
                simulate=False
            send("List connected monitors")
            expect(field).to_have_value("")
            assert packet_texts==["Check my PC network","Fix my Wi-Fi","Fix my PC network","List connected monitors"],packet_texts
            assert len(consent)==3 and not errors,(consent,errors)
            page.locator("#computer").click()
            expect(page.locator("#stats")).to_contain_text("Receiving")
            expect(page.locator("#stats")).to_contain_text("Sending")
            assert page.locator("#pc").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
            page.locator("#pc .tabs").get_by_text("Network",exact=True).click()
            page.locator("#controls").get_by_text("Check my PC network",exact=True).click()
            expect(page.locator("#pcStatus")).to_contain_text("firewall",timeout=30000)
            assert len(consent)==4 and not errors,(consent,errors)
            print("PASS mobile device metrics and network panel")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            print("PASS mobile relay, Windows audit, declined repair, simulated DNS recovery and private history")
            browser.close()
    finally:
        server.stdin.close()
        server.wait(timeout=10)
        if errors:
            print(errors)


if __name__=="__main__":
    run()
