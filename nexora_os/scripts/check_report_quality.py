"""Check an actual offline report in Edge and optionally keep a synthetic example."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from playwright.sync_api import sync_playwright

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import live_data

with TemporaryDirectory() as tmp, sync_playwright() as pw:
    folder=Path(sys.argv[1]).absolute() if len(sys.argv)>1 else Path(tmp)
    source=Path(tmp)/"Sample orders.csv"
    source.write_text("Date,Revenue,Order ID,Region\n"
                      "2026-01-02,190,001,West\n2026-01-20,210,002,South\n"
                      "2026-02-04,230,003,West\n2026-02-04,230,003,West\n"
                      "2026-04-08,240,004,South\n2026-04-12,260,005,\n"
                      "2026-05-05,210,006,North\n2026-06-01,270,007,West\n")
    original=source.read_bytes()
    answer=live_data.analyze(source,lambda:None,folder)
    print(answer)
    output=Path(answer.split("saved in ")[-1])
    assert source.read_bytes()==original
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page()
    page.goto(output.as_uri())
    for width in (320,390,768,1280):
        page.set_viewport_size(dict(width=width,height=900))
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert "12.5%" in page.locator("aside").inner_text()
        assert "+70" in page.locator(".delta").inner_text()
        assert page.locator("svg line").count()==3
        assert "treated as identifiers" in page.locator("body").inner_text()
        page.locator("aside a").click()
        page.get_by_text("Monthly values",exact=True).click()
        assert "2026-01 · 200" in page.locator("figure details").inner_text()
        page.get_by_text("Monthly values",exact=True).click()
    page.evaluate("window.scrollTo(0,0)")
    page.screenshot(path=str(output.with_suffix(".png")),full_page=True)
    print("PASS saved data, arithmetic, navigation, chart gaps and four viewport widths")
    browser.close()
