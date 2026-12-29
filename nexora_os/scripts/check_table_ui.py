from pathlib import Path
import os
import socket
import sys
import tempfile
import threading
import time

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check(base):
    os.environ["AERIS_DATA_ROOT"] = str(base)
    from backend import live_projects, live_skills, presence

    presence.DATA = base
    live_projects.ROOT = base / "sites"
    live_skills.DB = base / "notebook.db"
    app = FastAPI()
    app.include_router(presence.routes())

    @app.websocket("/{path:path}")
    async def no_push(socket: WebSocket):
        await socket.close()

    app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = "http://127.0.0.1:" + str(sock.getsockname()[1])
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="error")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel="msedge", headless=True, args=["--mute-audio"]
                )
                page = browser.new_page(viewport={"width": 1366, "height": 850})
                page.set_default_timeout(10000)
                page.goto(url)
                page.get_by_role("button", name="Speak replies").first.click()

                from backend import live_workbench, table_questions
                import openpyxl

                from hashlib import sha256
                from playwright.sync_api import expect
                import json

                owner = sha256(b"example-device").hexdigest()
                table_questions.device_list = lambda: {
                    owner: {"name": "Test phone", "created": 1}
                }
                source = base / "test.xlsx"
                b = openpyxl.Workbook()
                for i, name in enumerate(("Orders", "Returns")):
                    sheet = b.active if not i else b.create_sheet()
                    sheet.title = name
                    sheet.append(["Region", "Amount"])
                    sheet.append(["North", 12 + i])
                    sheet.append(["South", 5])
                b.save(source)
                live_workbench.picker = lambda mode: source

                def ask(text):
                    field = page.get_by_label("Message Aeris")
                    field.fill(text)
                    field.press("Enter")

                ask("Analyze this Excel file and create a report")
                group = page.get_by_role("group", name="Table analysis")
                group.get_by_text("Compare options",exact=True).click()
                page.get_by_text("Rank model by lowest price",exact=False).first.wait_for()
                ask("Rank region by highest amount")
                group.get_by_text("Orders",exact=True).click()
                page.get_by_text("Best match · North",exact=False).first.wait_for()
                group.get_by_text("List columns", exact=True).click()
                group.get_by_text("Returns", exact=True).click()
                page.get_by_text("Region, Amount", exact=False).first.wait_for()
                ask("Total amount by region")
                group.get_by_text("Orders", exact=True).click()
                page.get_by_text("North", exact=False).first.wait_for()
                assert "North" in page.locator(".live-thread").last.inner_text()
                assert (
                    "Personal memory"
                    not in page.locator(".live-thread").last.inner_text()
                )
                group.get_by_text("Share table with phone", exact=True).click()
                group.get_by_text("Test phone", exact=False).click()
                stop = page.get_by_role("button", name="Stop sharing table", exact=True)
                stop.wait_for()
                companion = ROOT / "cloud/companion"
                html = (companion / "mobile.html").read_text(encoding="utf8")
                for marker, file in [
                    ("MEDIA", "media"),
                    ("DEVICE_PANEL", "panel"),
                    ("EMBER_RENDERER", "renderer.generated"),
                ]:
                    html = html.replace(
                        "/* " + marker + " */",
                        (companion / (file + ".html")).read_text(encoding="utf8"),
                    )
                phone = browser.new_page(
                    viewport={"width": 390, "height": 844}, reduced_motion="reduce"
                )
                phone.set_default_timeout(5500)
                phone.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
                errors = []
                phone.on("pageerror", lambda err: errors.append(str(err)))
                forwarded = []

                def route(r):
                    path = r.request.url.split(url)[1]
                    if path == "/":
                        return r.fulfill(content_type="text/html", body=html)
                    if path == "/session":
                        return r.fulfill(json={"paired": True})
                    if path == "/table":
                        data = r.request.post_data_json
                        assert set(data) == {"text"}
                        if data["text"] == "PC offline":
                            return r.fulfill(
                                status=503,
                                json={"detail": "PC offline. Use Cloud mode"},
                            )
                        status, result = table_questions.handle_phone(
                            "example-device", json.dumps(data)
                        )
                        return r.fulfill(status=status, json=result)
                    if path in ("/turn", "/cloud/turn"):
                        forwarded.append(r.request.post_data_json)
                        return r.fulfill(json={"reply": "Ordinary answer"})
                    return r.fulfill(json={})

                phone.route(url + "/**", route)
                phone.goto(url)
                phone.locator("#pairButton").filter(has_text="PC paired").wait_for()
                phone.locator("#settings").click()
                phone.locator("#askTable").click()
                last = phone.locator(".reply").last
                expect(last).to_contain_text("Available tables")

                def send(text):
                    phone.locator("#composer input").fill(text)
                    phone.locator("#send").click()

                send("Total amount by region")
                last.get_by_role("button", name="Returns").click()
                expect(last).to_contain_text("North · 13")
                assert table_questions._active.previous.sheet == "Orders"
                assert not last.get_by_text("Share", exact=True).count()
                send("PC offline")
                expect(last).to_contain_text("PC is offline")
                assert not forwarded
                stop.click()
                expect(page.locator(".live-thread").last).to_contain_text(
                    "Table sharing stopped"
                )
                send("Count rows")
                expect(last).to_contain_text("On Windows")
                last.get_by_role("button", name="Exit table").click()
                send("Hello")
                expect(last).to_contain_text("Ordinary answer")
                assert len(forwarded) == 1 and forwarded[0]["history"] == []
                assert not errors, errors
                print(
                    "PASS desktop share, 390px paired phone, choice isolation, offline fallback prevention, stop and chat separation"
                )
                group.get_by_text("Forget table", exact=True).click()
                page.get_by_text(
                    "Spreadsheet questions cleared", exact=False
                ).first.wait_for()
                assert table_questions._active is None
                ask("Analyze this Excel file")
                group.wait_for()
                page.get_by_role(
                    "button", name="Clear conversation", exact=True
                ).first.click()
                for _ in range(30):
                    if table_questions._active is None:
                        break
                    page.wait_for_timeout(100)
                assert table_questions._active is None
                print(
                    "PASS built dashboard, selection, grouped totals, privacy labels, forget and clear conversation"
                )
                browser.close()
        finally:
            server.should_exit = True
            thread.join(8)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        check(Path(root))
