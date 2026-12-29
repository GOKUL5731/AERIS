"""Exercise generated record controls against disposable local data."""
import json
import shutil
import tempfile
from pathlib import Path

from .records_server import running


def check_ui(folder, stop):
    from playwright.sync_api import Error, expect, sync_playwright

    stop()
    checks = []
    spec = json.loads((folder / "project.json").read_text("utf8"))
    booking = spec.get("kind") == "booking"
    values = [f"record{i}@example.org" for i in range(len(spec["fields"]))]
    if booking:
        values[2:6] = ["Studio A","2030-04-05","10:00","11:00"]
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        target = Path(tmp)
        for name in ("app.py", "main.js", "index.html", "style.css", "project.json", "schema.sql"):
            shutil.copyfile(folder / name, target / name)
        for channel in ("msedge", "chrome"):
            try:
                browser = pw.chromium.launch(channel=channel, chromium_sandbox=True, timeout=12000)
                break
            except Error:
                continue
        else:
            raise OSError("Install Edge or Chrome to check the generated app.")
        try:
            page = browser.new_page(service_workers="block")
            page.set_default_timeout(4000)
            errors = []
            page.on("pageerror", lambda error: errors.append(error.name))
            find = page.locator
            inputs = find("#fields input")
            row = find("tbody tr")
            for width in (1366, 390):
                stop()
                page.set_viewport_size({"width": width, "height": 844})
                with running(target) as (base, ticket):
                    page.goto(base + "/#" + ticket)
                    expect(find("#add")).to_be_enabled()
                    if page.url != base + "/":
                        raise ValueError("Session link was not cleared")
                    if width == 1366:
                        find("#add").click()
                        for i, field in enumerate(inputs.all()):
                            field.fill(values[i])
                        find("#save").click()
                        expect(row).to_have_count(1)
                        find("#add").click()
                        for i, value in enumerate(values):
                            inputs.nth(i).fill(value)
                        if booking:
                            inputs.nth(0).fill("Other")
                            inputs.nth(4).fill("10:30")
                        find("#save").click()
                        expect(find("#warning")).to_be_visible()
                        if booking:
                            expect(find("#warning")).to_contain_text("Already booked")
                            checks.append("UI overlapping slot")
                            inputs.nth(0).fill(values[0])
                            inputs.nth(2).fill("Studio B")
                            find("#save").click()
                            expect(find("#warning")).to_contain_text("already exists")
                        find("#cancel").click()
                        checks.extend(["UI create", "UI duplicate warning", "UI cancel"])
                        row.get_by_role("button").click()
                        inputs.nth(1).fill("edited@example.org")
                        find("#state").select_option(index=1)
                        find("#save").click()
                    expect(row).to_contain_text("edited@example.org")
                    if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
                        raise ValueError(f"Directory overflows at {width}px")
                    checks.append(f"layout {width}px")
                    if booking:
                        day = find('input[aria-label="Filter by date"]')
                        day.fill("2030-04-06")
                        expect(row).to_have_count(0)
                        day.fill("2030-04-05")
                        expect(row).to_have_count(1)
                        checks.append(f"date filter {width}px")
                    find("#query").fill("missing")
                    expect(row).to_have_count(0)
                    find("#query").fill("EDITED")
                    expect(row).to_have_count(1)
                    find("#filter").select_option(index=1)
                    expect(row).to_have_count(0)
                    find("#filter").select_option(index=2)
                    expect(row).to_have_count(1)
                    if width == 390:
                        with page.expect_download() as download:
                            find("#export").click()
                        data = json.loads(download.value.path().read_bytes())
                        if len(data["records"]) != 1 or data["records"][0]["values"][1] != "edited@example.org":
                            raise ValueError("Export did not match the saved edit")
                        row.get_by_role("button").click()
                        page.once("dialog", lambda prompt: prompt.dismiss())
                        find("#remove").click()
                        expect(find("dialog")).to_be_visible()
                        page.once("dialog", lambda prompt: prompt.accept())
                        find("#remove").click()
                        expect(find("#export")).to_be_disabled()
                        expect(row).to_have_count(0)
                        checks.extend(["UI edit across restart", "UI search", "UI status filter",
                                       "JSON export", "cancel deletion", "UI delete"])
            if errors:
                raise ValueError("Browser reported script errors")
        except (Error, AssertionError):
            raise OSError("Generated app failed browser verification") from None
        finally:
            browser.close()
    stop()
    return checks
