"""Exercise packaged MCP servers with disposable grants in headless Edge."""
import os
import logging
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import threading
import time

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright, expect
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check(folder):
    os.environ["AERIS_DATA_ROOT"] = str(folder)
    logging.disable(logging.INFO)
    from backend import mcp, presence, live_skills
    from backend.server import local_mcp_status, plugins_list

    presence.DATA = folder
    live_skills.DB = folder/"test.db"
    mcp.PLUGIN = folder/"diagnostics"
    presence.confirm = lambda source, label: "diagnostics" in label or "github" in label
    token = secrets.token_hex(32)
    app = FastAPI()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.headers.get("x-test") != token:
            return Response(status_code=403)
        return await call_next(request)

    app.include_router(presence.routes())
    app.get("/api/mcp/local")(local_mcp_status)
    app.get("/api/plugins")(plugins_list)
    dist = ROOT/"frontend/dist"

    @app.get("/mcp")
    @app.get("/plugins")
    def index():
        return FileResponse(dist/"index.html")

    @app.websocket("/{path:path}")
    async def no_push(socket: WebSocket):
        await socket.close()

    app.mount("/",StaticFiles(directory=dist))
    with socket.socket() as sock, sync_playwright() as pw:
        sock.bind(("127.0.0.1",0))
        base = "http://127.0.0.1:" + str(sock.getsockname()[1])
        server = uvicorn.Server(uvicorn.Config(app,log_level="error"))
        runner = threading.Thread(target=server.run,kwargs=dict(sockets=[sock]),daemon=True)
        runner.start()
        browser = pw.chromium.launch(channel="msedge",args=["--mute-audio"])
        try:
            page = browser.new_page(extra_http_headers={"x-test":token},viewport={"width":1260,"height":900})
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
            page.goto(base+"/mcp")
            output = page.locator(".local-work output")
            def button(parent,name):
                return parent.get_by_role("button",name=name,exact=True)
            def click(parent,name,reply):
                button(parent,name).click(timeout=10000)
                expect(output).to_contain_text(reply,timeout=35000)
            local = page.locator("section[aria-label='Aeris Diagnostics']")
            click(local,"Install diagnostics plugin","RAM")
            click(local,"Run cpu_status","CPU")
            row = local.locator(".mcp-tool").filter(has_text="cpu_status")
            click(row,"Disable tool","disabled")
            expect(button(row,"Run cpu_status")).to_have_count(0)
            click(local,"Disable server","disabled")
            click(local,"Enable server","enabled")
            expect(button(row,"Run cpu_status")).to_have_count(0)
            click(row,"Enable tool","enabled")
            local.get_by_label("Timeout").select_option("30")
            expect(output).to_contain_text("30 seconds")
            click(local,"Test connection","verified")
            click(local,"Recheck version","updated")
            print("Diagnostics installation, grant retention, timeout, probe and update passed",flush=True)
            gh = page.locator("section[aria-label='Aeris GitHub']")
            click(gh,"Install github plugin","installed")
            gh.get_by_label("repository",exact=True).fill("fastapi/fastapi")
            click(gh,"Run repository_info","https://github.com/fastapi/fastapi")
            gh.locator("summary").first.click()
            expect(gh.locator("pre").first).to_contain_text('"required"')
            page.goto(base+"/plugins")
            expect(page.get_by_role("heading",name="Aeris GitHub")).to_be_visible()
            page.goto(base+"/mcp")
            page.set_viewport_size({"width":390,"height":844})
            expect(gh).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            click(gh,"Remove","GitHub plugin disabled and removed")
            click(local,"Remove","Diagnostics plugin disabled and removed")
            assert not mcp.PLUGIN.exists() and not mcp.path("github").exists()
            print("Public GitHub lookup, schema, inventory, narrow layout and removal passed")
        finally:
            browser.close()
            server.should_exit = True
            runner.join(5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp))
