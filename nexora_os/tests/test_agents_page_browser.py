"""Exercise the routed React Agents page with no connection to the running host."""
import json
from pathlib import Path
import subprocess

from playwright.sync_api import sync_playwright


def test_agent_page_tracks_identity_and_reports_capabilities(tmp_path):
    script = tmp_path / "agents.js"
    subprocess.run(["node", "-e", """
require('esbuild').buildSync({
  outfile: process.argv[1], bundle: true, jsx: "automatic",
  stdin: {resolveDir: process.cwd(), loader: "tsx", contents: `
    import React from "react";
    import {createRoot} from "react-dom/client";
    import {BrowserRouter} from "react-router-dom";
    import {QueryClient, QueryClientProvider} from "@tanstack/react-query";
    import Agents from "./src/pages/Agents";
    createRoot(document.querySelector("main")).render(
      <QueryClientProvider client={new QueryClient()}><BrowserRouter>
        <Agents />
      </BrowserRouter></QueryClientProvider>);
  `}
})
""", str(script)], cwd=Path(__file__).resolve().parents[1] / "frontend", check=True)
    agents = [
        {"name": "Atlas", "type": "stable", "role": "Plan", "status": "running"},
        {"name": "Atlas", "type": "dynamic", "role": "Read notes", "agent_id": "n2",
         "permissions": ["read"], "tools": ["notes"], "status": "ready"},
    ]
    calls = []

    def route(handler):
        request = handler.request
        if request.url.endswith("/api/agents"):
            calls.append(request.method)
            handler.fulfill(content_type="application/json", body=json.dumps({"agents": agents, "total": len(agents)}))
        elif request.url.endswith("/agents"):
            handler.fulfill(content_type="text/html", body="<main></main>")
        else:
            handler.abort()

    with sync_playwright() as api:
        browser = api.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(5000)
            page.route("**/*", route)
            page.goto("http://localhost/agents")
            page.add_script_tag(path=str(script))
            page.get_by_role("button").filter(has_text="Read notes").click()
            panel = page.locator("section")
            panel.get_by_text("read", exact=True).wait_for()
            panel.get_by_text("notes", exact=True).wait_for()
            agents[1]["status"] = "failed"
            agents.reverse()
            refresh = page.get_by_role("button", name="Refresh agents")
            refresh.click()
            panel.get_by_text("failed", exact=True).wait_for()
            agents.pop(0)
            refresh.click()
            page.get_by_role("status").wait_for()
            assert not panel.count()
            page.get_by_role("button").filter(has_text="Atlas").click()
            panel.get_by_text("Plan", exact=True).wait_for()
            assert calls == ["GET"] * 3
        finally:
            browser.close()
