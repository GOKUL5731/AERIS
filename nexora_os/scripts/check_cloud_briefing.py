"""Exercise the phone briefing dialog against the actual local Worker without Windows or AI."""

from pathlib import Path
import subprocess
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
server = subprocess.Popen(
    ["node", "test/reminder-server.cjs"],
    cwd=root / "cloud",
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)
try:
    url = server.stdout.readline().strip()
    assert url.startswith("http://127.0.0.1:"), url
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="msedge", headless=True)
        p = b.new_page(
            viewport={"width": 390, "height": 844}, timezone_id="Asia/Kolkata"
        )
        p.set_default_timeout(8500)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(url)

        def open_panel():
            p.wait_for_timeout(700)
            assert not errors, errors
            p.locator("#settings").click()
            p.locator("#openBriefing").click()
            expect(p.locator("#cloudBriefing")).to_be_visible()
            expect(p.locator("#briefNow")).to_be_enabled()

        open_panel()
        res = p.request.post(
            url + "/cloud/turn", data={"text": "Add cloud task Prepare agenda"}
        )
        assert res.ok, res.text()
        p.locator("#briefDay").select_option("daily")
        p.locator("#briefTime").fill("11:25")
        p.locator("#briefForm button").click()
        expect(p.locator("#briefNext")).to_contain_text(
            p.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone")
        )
        p.reload()
        open_panel()
        expect(p.locator("#briefTime")).to_have_value("11:25")
        p.locator("#cloudBriefing .row button").click()

        def chat(text, expected):
            index = p.locator(".reply").count()
            p.locator("#composer input").fill(text)
            p.locator("#send").click()
            expect(p.locator(".reply").nth(index)).to_contain_text(
                expected, timeout=18000
            )

        chat("Stop my cloud briefing","scheduling is off")
        chat("Schedule my cloud briefing at 9 AM","daily, on weekdays")
        chat("Every Friday","every friday")
        chat("Schedule my cloud briefing every weekday","At what time")
        chat("At seven","7 AM or 7 PM")
        chat("Evening", "7:00 PM")
        chat("Illa, atha kaalai ezhu ku maathu.", "7:00 AM")
        chat("Prepare cloud briefing now", "Prepare agenda")
        chat("Read my cloud briefing", "Prepare agenda")
        open_panel()
        expect(p.locator("#briefTime")).to_have_value("07:00")
        expect(p.locator("#briefingBody")).to_contain_text(
            "Prepare agenda", timeout=20000
        )
        expect(p.locator("#briefingBody")).to_contain_text("AI suggestions unavailable")
        for width in (390, 320):
            p.set_viewport_size({"width": width, "height": 670})
            assert p.locator("#cloudBriefing").evaluate(
                "e=>e.scrollWidth<=e.clientWidth+1"
            )
        p.locator("#briefOff").click()
        expect(p.locator("#briefNext")).to_contain_text("off")
        p.locator("#clearBrief").click()
        expect(p.locator("#briefingBody")).to_be_empty()
        assert not errors, errors
        print(
            "PASS mobile schedule, reload, real alarm without Windows, AI fallback, stop, clear"
        )
        b.close()
finally:
    server.stdin.close()
    server.wait(timeout=8)
