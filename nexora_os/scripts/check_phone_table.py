"""Real localhost Worker, cloud storage and mobile UI. Never send an external notification."""

from pathlib import Path
import subprocess
from datetime import datetime
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
server = subprocess.Popen(
    ["node", "test/reminder-server.cjs"],
    cwd=root / "cloud",
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
    encoding="utf8",
)
try:
    url = server.stdout.readline().strip()
    assert url.startswith("http://127.0.0.1:"), url
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="msedge", headless=True)
        p = b.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
        p.set_default_timeout(6500)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
        import io
        import openpyxl
        import datetime

        requests = []
        p.on("request", lambda r: requests.append((r.url, r.post_data_buffer)))
        p.route(
            "**/phone-table.js*",
            lambda route: route.fulfill(
                path=root / "cloud/companion/mobile-dist/phone-table.js",
                content_type="text/javascript",
            ),
        )
        p.goto(url)
        expect(p.locator("#pairButton")).to_have_text("Cloud")
        last = p.locator(".reply").last

        def choose(name, content):
            p.locator("#settings").click()
            with p.expect_file_chooser() as picker:
                p.locator("#localTable").click()
            picker.value.set_files(
                dict(name=name, mimeType="application/octet-stream", buffer=content)
            )
            p.wait_for_timeout(350)
            if p.locator("#options").is_visible():
                raise AssertionError(p.locator("#tableInfo").text_content())

        def ask(text, response):
            count = p.locator(".reply").count()
            p.locator("#composer input").fill(text)
            p.locator("#send").click()
            expect(p.locator(".reply").nth(count)).to_contain_text(response)

        book = openpyxl.Workbook()
        first = book.active
        first.title = "Orders"
        first.append(["Region", "Order Value", "Date", "Formula"])
        first.append(["PrivateNorth", 0.1, datetime.date(2025, 1, 1), "=1+1"])
        first.append(["PrivateNorth", 0.2, datetime.date(2025, 1, 2), None])
        first.append(["South", -10, datetime.date(2025, 2, 1), None])
        other = book.create_sheet("Returns")
        other.append(["Region", "Order Value"])
        other.append(["East", 42])
        hidden = book.create_sheet("SecretSheet")
        hidden.sheet_state = "hidden"
        hidden.append(["Secret"])
        buf = io.BytesIO()
        book.save(buf)
        choose("test.xlsx", buf.getvalue())
        expect(last).to_contain_text("Orders")
        assert "SecretSheet" not in last.inner_text()
        ask("Total order value by region", "Which sheet")
        last.get_by_text("Orders", exact=True).click()
        expect(last).to_contain_text("PrivateNorth")
        expect(last).to_contain_text("1 unavailable")
        assert last.locator(".tableChart b").all_inner_texts() == ["0.3", "-10"]
        p.evaluate("""()=>{
          window.testVoice=[]
          window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}}
          const api={getVoices:()=>[{localService:false,lang:'en-US'}],cancel:()=>{},
              speak:u=>{testVoice.push([u.text,u.voice.localService]);u.onend()}}
          Object.defineProperty(window,'speechSynthesis',{configurable:true,value:api})
        }""")
        last.get_by_text("Read on device", exact=True).click()
        assert not p.evaluate("testVoice.length")
        p.evaluate(
            "()=>{speechSynthesis.getVoices=()=>[{localService:true,lang:'en-US'}]}"
        )
        last.get_by_text("Read on device", exact=True).click()
        assert p.evaluate("testVoice[0][1]") and "PrivateNorth" in p.evaluate(
            "testVoice[0][0]"
        )
        ask("Which is highest?", "PrivateNorth")
        ask("By month", "2025-01")
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        ask("Open Chrome", "Try")
        last.get_by_text("Exit table", exact=True).click()
        expect(p.locator("#messages")).not_to_contain_text("PrivateNorth")
        choose("options.csv", b"Model,Price,Rating,Battery,Stock\nAir,420,4.2,9,yes\nPro,510,4.9,10,yes\nPlus,420,4.6,12,yes\nMini,320,4.8,5,yes\nMax,350,,11,yes\nGone,300,5,12,no\n")
        ask("Rank model by lowest price then highest rating where battery at least 8 and stock is yes","Best match · Plus")
        expect(last).to_contain_text("3 of 6 eligible")
        expect(last).to_contain_text("higher Rating than Air")
        ask("Why not Mini?", "Battery is 5. Required >= 8")
        ask("Why not Max?", "Missing or invalid Rating")
        ask("Why not Air?", "Plus has higher Rating")
        ask("Why not Pro?", "Plus has lower Price")
        ask("Prioritize rating","Best match · Pro")
        ask("What if price under 500","Best match · Plus")
        ask("What if price under 400","No eligible options")
        ask("Remove filters","Best match · Gone")
        ask("Rank model by lowest price where stock is yes and battery at least 8 and price is 420","2 tied for first")
        ask("Rank model by highest rating where price under free","numeric column")
        ask("Total price","2,320")
        print("PASS local ranking, changing priorities, hard limits, ties and missing evidence")
        choose("sample.csv", 'Name,Amount\n"A, B",12\nசோதனை,2\n'.encode())
        ask("Total amount by name", "A, B")
        expect(last).to_contain_text("சோதனை")
        choose("sample.tsv", b"Name\tValue\nAlice\t22\nBob\t30")
        ask("Average value where name is Alice", "22")
        choose(
            "example.json", b'[{"key":"<img src=x>","N":123},{"key":"other","N":-1}]'
        )
        ask("Sum of N by key", "123")
        assert not last.locator("img").count()
        last.get_by_text("Exit table", exact=True).click()
        p.locator("#settings").click()
        p.locator("#tableFile").set_input_files(
            dict(name="bad.csv", mimeType="text/csv", buffer=b"a,a\n1,2")
        )
        expect(p.locator("#tableInfo")).to_contain_text("unique")
        assert not errors, errors
        assert not [
            u
            for u, b in requests
            if u.endswith(("/turn", "/speak", "/table"))
            or b"PrivateNorth" in (b or b"")
        ], [(u, len(b or b"")) for u, b in requests]
        print(
            "PASS local Excel, cached result warnings, hidden sheets, decimal sums, monthly dates, CSV, Tamil, TSV, JSON, privacy and clearing"
        )
        b.close()
finally:
    server.stdin.close()
    server.wait(timeout=8)
