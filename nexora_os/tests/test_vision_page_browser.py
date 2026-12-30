"""Headless React test with a synthetic camera and delayed network responses."""
from pathlib import Path
import subprocess

from playwright.sync_api import sync_playwright


def test_vision_poll_and_stop(tmp_path):
    bundle = tmp_path / "vision.js"
    subprocess.run(["node", "-e", r"""
const esbuild = require('esbuild');
esbuild.build({
  outfile: process.argv[1], bundle: true,
  stdin: {resolveDir: process.cwd(), loader: 'tsx', contents: `
    import React from "react";
    import {createRoot} from "react-dom/client";
    import {VisionPage} from "./src/app/components/pages/VisionPage";
    createRoot(document.querySelector("main")).render(<VisionPage />);
  `},
  plugins: [{name:"fake-camera",setup(build) {
    build.onResolve({filter: /context\/AERISContext|api\/client/}, () => ({path:"fake",namespace:"test"}));
    build.onLoad({filter: /.*/,namespace:"test"}, () => ({contents:
      "export const useAERIS=()=>({busy:false});export const AERISApi=window.fake;"}));
  }}]
}).catch(()=>process.exit(1));
""", str(bundle)], cwd=Path(__file__).resolve().parents[1] / "frontend", check=True)
    with sync_playwright() as browser_api:
        browser = browser_api.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(4500)
            page.set_content("<main></main>")
            page.evaluate("""() => {
              window.calls = 0; window.stops = 0;
              window.fake = {
                visionStart: async () => ({ok:true}),
                visionFrame: () => new Promise(resolve => {window.calls++;window.reply=resolve}),
                visionStop: async () => ++window.stops===1 ? {ok:false,error:"device busy"} : {ok:true}
              };
            }""")
            page.add_script_tag(path=str(bundle))
            start = page.get_by_role("button", name="Start Vision Stream")
            stop = page.get_by_role("button", name="Stop", exact=True)
            start.click()
            page.wait_for_function("calls > 0")
            page.wait_for_timeout(1050)
            assert page.evaluate("calls") == 1
            page.evaluate("reply({ok:true,frame:''})")
            page.get_by_text("Camera frame unavailable.", exact=True).wait_for()
            page.wait_for_function("calls === 2")
            page.evaluate("reply({ok:true,frame:document.createElement('canvas').toDataURL('image/jpeg').split(',')[1]})")
            page.get_by_alt_text("Live camera preview").wait_for()
            page.wait_for_function("calls === 3")
            stop.click()
            page.get_by_text("device busy", exact=True).wait_for()
            assert stop.is_enabled() and not start.is_enabled()
            stop.click()
            page.get_by_text("Camera stopped", exact=True).first.wait_for()
            page.evaluate("reply({ok:true,frame:'late'})")
            page.wait_for_timeout(1000)
            assert page.evaluate("calls") == 3
            assert start.is_enabled() and not stop.is_enabled()
            assert page.get_by_alt_text("Live camera preview").count() == 0
        finally:
            browser.close()
