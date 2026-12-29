"""Registered phone, local Cloudflare storage, no Windows or AI connection."""
from pathlib import Path
import subprocess
import tempfile
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
server=subprocess.Popen(["node","test/reminder-server.cjs"],cwd=root/"cloud",
                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
    url=server.stdout.readline().strip()
    assert url.startswith("http://127.0.0.1:")
    with sync_playwright() as pw:
        b=pw.chromium.launch(channel="msedge",headless=True)
        p=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,
                     timezone_id="Asia/Kolkata",reduced_motion="reduce")
        p.set_default_timeout(5000)
        errors=[]
        turns=[]
        p.on("pageerror",lambda exc:errors.append(str(exc)))
        p.on("request",lambda r:turns.append(r.post_data_json) if r.url.endswith("/cloud/turn") else None)
        p.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
        p.goto(url)
        expect(p.locator("#pairButton")).to_have_text("Cloud")
        def send(text):
            with p.expect_response(lambda r:r.url.endswith("/cloud/turn")) as event:
                if isinstance(text,str):
                    p.locator("#composer input").fill(text)
                    p.locator("#send").click()
                else:
                    text.click()
            assert event.value.ok,event.value.text()
            expect(p.locator("#composer input")).to_have_value("")
            return event.value.json()
        assert "Added" in send("Add cloud task Prepare slides")["reply"]
        assert "Added" in send("Add cloud task Pack samples and remind me in ten minutes")["reply"]
        send("Remind me tomorrow at 7 PM to Collect projector")
        p.locator("#newChat").click()
        send("What do I need to do today?")
        agenda=p.locator(".agenda").last
        expect(agenda).to_contain_text("Prepare slides")
        expect(agenda).not_to_contain_text("Collect projector")
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        p.screenshot(path=str(Path(tempfile.gettempdir())/"aeris-agenda-check.png"))
        assert "Collect projector" in send("What about tomorrow?")["reply"]
        assert "Collect projector" not in send("What about morning?")["reply"]
        assert "Collect projector" in send("And evening?")["reply"]
        assert "Collect projector" in send(p.locator(".agenda + .tools").last.get_by_text("Refresh",exact=True))["reply"]
        assert turns[-1]["text"]=="Show my cloud agenda for tomorrow evening"
        assert "Pack samples" in send(p.locator(".agenda + .tools").last.get_by_text("Next",exact=True))["reply"]
        assert "Cloud reminder #1" in send(agenda.get_by_text("Snooze 10m",exact=True))["reply"]
        assert turns[-1]["history"]==[]
        send(p.get_by_text("Refresh agenda",exact=True).last)
        assert "Removed its reminder" in send(agenda.get_by_text("Done",exact=True))["reply"]
        assert turns[-1]["text"]=="Complete cloud task #2"
        send("Show my cloud agenda")
        expect(agenda).not_to_contain_text("Pack samples")
        assert "Completed cloud task #1" in send("Mark the first one done")["reply"]
        p.reload()
        expect(p.locator("#pairButton")).to_have_text("Cloud")
        history=send("Show cloud task history")
        assert len(history["taskActivity"])==4 and "Prepare slides" not in str(history)
        region=p.get_by_role("region",name="Cloud task history").last
        expect(region).to_contain_text("#2 · Marked complete")
        checked=send(region.get_by_text("Check #2",exact=True).first)
        assert "was marked complete" in checked["reply"] and len(checked["taskActivity"])==2
        assert not turns[-1]["history"]
        assert "No open tasks" in send(p.get_by_text("Open tasks",exact=True).last)["reply"]
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        print("PASS task history after reload, individual completion status and private title handling")
        assert not errors,errors
        print("PASS agenda day changes, snooze, refresh, correct task IDs, ordinal follow-up and mobile width")
        b.close()
finally:
    server.stdin.close()
    server.wait(timeout=10)
