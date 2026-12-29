"""Exercise the local conversation, browser handoff and persistent SQLite data."""
import json
import os
import sys
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_projects, live_skills, presence
from backend.ide import app_session


@pytest.mark.skipif(sys.platform != "win32", reason="Windows host")
def test_conversation_browser_reopen_and_tamper(tmp_path, monkeypatch):
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(live_projects, "ROOT", tmp_path / "apps")
    monkeypatch.setattr(live_skills, "DB", tmp_path / "memory.sqlite")
    monkeypatch.setattr(presence, "confirm", lambda *_: True)
    endpoint = "/api/presence/turn"
    remote = FastAPI()
    remote.include_router(presence.routes(remote=True))
    with TestClient(remote) as client:
        for text in ("open my last app", "stop my last app", "build and open a book tracker"):
            assert client.post(endpoint, json={"text":text}).status_code == 403

    app = FastAPI()
    app.include_router(presence.routes())
    launches = []
    monkeypatch.setattr(os, "startfile", launches.append)
    with TestClient(app) as client, sync_playwright() as pw:
        from concurrent.futures import ThreadPoolExecutor
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)

        def ask(text):
            response = client.post(endpoint, json={"text": text})
            assert response.status_code == 200
            result = response.json()
            if result["reply"].startswith("Opened "):
                assert "records loaded" in result["spoken_summary"]
            return result["reply"]

        def open_in_browser(text):
            import time
            count = len(launches)
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(ask, text)
                until = time.monotonic() + 45
                while len(launches) == count and not result.done() and time.monotonic() < until:
                    time.sleep(0.05)
                if len(launches) == count:
                    pytest.fail(result.result())
                page.goto(launches[-1])
                reply = result.result(timeout=15)
                assert "verified the records view" in reply, reply
                assert "#" not in page.url and launches[-1].split("#")[1] not in reply
                return reply

        try:
            assert "couldn't find" in ask("open my last app")
            folder = Path(open_in_browser("build and open a book tracker").splitlines()[-1])
            monkeypatch.setattr(presence, "confirm", lambda *_: pytest.fail("extra approval"))
            page.locator("#add").click()
            fields = page.locator("#fields input")
            fields.nth(0).fill("A42")
            fields.nth(1).fill("Morning Walk")
            page.locator("#save").click()
            page.get_by_text("Morning Walk").wait_for()
            first = page.url
            assert "Stopped" in ask("stop my last app")
            with pytest.raises(OSError):
                build_opener(ProxyHandler({})).open(first,timeout=2)
            open_in_browser("reopen my book tracker")
            page.get_by_text("Morning Walk").wait_for()
            assert launches[0] != launches[1]
            assert "Stopped" in ask("stop my book tracker")
            open_in_browser("open my last app")
            session = app_session._sessions[folder]
            emergency = tmp_path / "emergency_stop.json"
            emergency.write_text('{"active":true}')
            session.thread.join(timeout=3)
            assert session.done.is_set() and not session.thread.is_alive()
            with pytest.raises(OSError):
                build_opener(ProxyHandler({})).open(page.url, timeout=2)
            emergency.unlink()
            monkeypatch.setattr(app_session, "_TIMEOUT", 0.15)
            assert "couldn't verify" in ask("open my last app")
            assert not app_session._sessions
            (folder / "main.js").write_text("throw Error()")
            (folder / "build.json").write_text(json.dumps({"sha256": {}}))
            assert "project changed" in ask("open my last app")
            assert len(launches) == 4 and not app_session._sessions
        finally:
            for session in app_session._sessions.values():
                session.close()
            app_session._sessions.clear()
            browser.close()
