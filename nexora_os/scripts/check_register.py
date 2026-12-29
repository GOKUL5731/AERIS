"""Exercise the built dashboard and local turn handler, then recalculate in Excel."""
from pathlib import Path
from urllib.parse import urlsplit
from tempfile import TemporaryDirectory
import sys
import subprocess
import win32com.client
from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import presence, live_projects, workbook_register, live_workbench, live_skills


with TemporaryDirectory() as tmp, sync_playwright() as pw:
    presence.DATA=Path(tmp)
    live_projects.ROOT=Path(tmp)/"Projects"
    live_skills.DB=Path(tmp)/"test.db"
    turn=presence.routes().routes[0].endpoint
    dist=root/"frontend/dist"
    b=pw.chromium.launch(channel="msedge",headless=True)
    page=b.new_page(reduced_motion="reduce")
    page.set_default_timeout(9000)
    answers=[]
    def handle(route):
        r=route.request
        if r.method=="GET":
            file=(dist/(urlsplit(r.url).path.lstrip("/") or "index.html")).resolve()
            if file.is_relative_to(dist) and file.is_file():
                return route.fulfill(path=file)
            return route.fulfill(json={})
        if r.url.endswith("/turn"):
            result=turn(presence.Conversation(**r.post_data_json))
            answers.append(result)
            return route.fulfill(json={**result,"silent":True})
        route.fulfill(status=403,json={})
    page.route("**/*",handle)
    page.goto("http://127.0.0.1:8000")
    field=page.get_by_label("Message Aeris",exact=True)
    for phrase in ("Make an Excel inventory tracker with Item, Quantity and Unit Price",
                   "Add row: Blue pens, 20, 15.50",
                   "Add a Total column multiplying Quantity by Unit Price",
                   "Change Quantity in entry 1 to 25",
                   "Rename Item to Product"):
        field.fill(phrase)
        with page.expect_response(lambda r:r.url.endswith("/turn")):
            field.press("Enter")
        assert answers[-1].get("verified"),answers[-1]
        expect(page.get_by_role("button",name="Open workbook",exact=True)).to_be_enabled()
    expect(page.get_by_text("387.50",exact=False).last).to_be_visible()
    paths=[workbook_register.current(a["workbook_ref"]).path for a in answers]
    assert len(set(paths))==5
    print("PASS dashboard create, add, calculate, correct, rename and preserve all five versions")
    with page.expect_response(lambda r:r.url.endswith("/turn")):
        page.get_by_role("button",name="Report and slides",exact=True).click()
    assert answers[-1]["verified"],answers[-1]
    from docx import Document
    from pptx import Presentation
    report,slides=answers[-1]["reply"].splitlines()[-2:]
    assert "387.50" in Document(report).tables[0].rows[-1].cells[-1].text
    assert any("387.50" in shape.text for shape in Presentation(slides).slides[0].shapes if shape.has_text_frame)
    print("PASS dashboard Report and slides used the verified Excel calculation")
    for phrase,expected in [("What is the sum of Total?","387.5"),("How did you get that?","Source rows · 5")]:
        field.fill(phrase)
        with page.expect_response(lambda r:r.url.endswith("/turn")):
            field.press("Enter")
        assert expected in answers[-1]["reply"],answers[-1]
        assert answers[-1]["workbook_ref"]==answers[4]["workbook_ref"]
        expect(page.get_by_role("button",name="Versions",exact=True)).to_be_enabled()
    print("PASS follow-up calculation, original Excel row, and retained workbook controls")
    with page.expect_response(lambda r:r.url.endswith("/turn")):
        page.get_by_role("button",name="Versions",exact=True).click()
    assert answers[-1]["reply"].count("Inventory tracker")==5
    with page.expect_response(lambda r:r.url.endswith("/turn")):
        page.get_by_role("group",name="Choose an option").get_by_role("button").nth(1).click()
    assert workbook_register.current(answers[-1]["workbook_ref"]).path==paths[-2]
    print("PASS Versions button selected the exact older workbook")
    subprocess.run([sys.executable,"-c",'''
from pathlib import Path
import sys
from backend import presence,live_projects,workbook_register
presence.DATA=Path(sys.argv[1])
live_projects.ROOT=presence.DATA/"Projects"
turn=presence.routes().routes[0].endpoint
assert not workbook_register._receipts
resumed=turn(presence.Conversation(text="Resume my inventory workbook"))
assert resumed["verified"],resumed
updated=turn(presence.Conversation(text="Change Quantity in entry 1 to 30",workbook_ref=resumed["workbook_ref"]))
assert updated["verified"] and "465.00" in updated["reply"],updated
''',tmp],cwd=root,check=True,timeout=30)
    workbook_register._receipts.clear()
    page.reload()
    for phrase in ("Resume my latest workbook","Create a spreadsheet for library loans with ISBN, Title and Borrower",
                   "Add row: 00123, Library guide, Test reader","Resume my library loans workbook"):
        field.fill(phrase)
        with page.expect_response(lambda r:r.url.endswith("/turn")):
            field.press("Enter")
        assert answers[-1]["verified"],answers[-1]
        expect(page.get_by_role("button",name="Open workbook",exact=True)).to_be_enabled()
    assert workbook_register.current(answers[-1]["workbook_ref"]).layout.rows[0][0]=="00123"
    print("PASS separate process resumed and edited the inventory, dashboard reload and library loans routing")
    source=Path(tmp)/"monthly.csv"
    source.write_text("Service,Sales,Invoice amount\nTire,100,200\nChain,250,150\nTire,20,10\n")
    live_workbench.picker=lambda mode:source
    for phrase in ("Make slides from another spreadsheet","Which service earned the most?"):
        field.fill(phrase)
        with page.expect_response(lambda r:r.url.endswith("/turn")):
            field.press("Enter")
    with page.expect_response(lambda r:r.url.endswith("/turn")):
        page.get_by_role("group",name="Table analysis").get_by_role("button",name="invoice amount",exact=True).click()
    assert "Tire · 210" in answers[-1]["reply"],answers[-1]
    print("PASS ambiguous amount resolved by dashboard button using the selected report")
    for phrase in ("Add a task to check stock then create an Excel stock tracker with Product, Quantity and Price "
                   "then add Paper with quantity 10, calculate the total, "
                   "create a Word report and PowerPoint presentation, then list tasks","15"):
        field.fill(phrase)
        with page.expect_response(lambda r:r.url.endswith("/turn")):
            field.press("Enter")
        if phrase!="15":
            assert answers[-1]["workflow"]["verified"]==2
            expect(page.get_by_text("What is the Price for Paper?",exact=False).last).to_be_visible()
    assert answers[-1]["verified"] and answers[-1]["workflow"]["verified"]==6
    assert "150.00" in answers[-1]["reply"]
    expect(page.get_by_role("button",name="Open workbook",exact=True)).to_be_enabled()
    print("PASS six-step task and Office workflow, single missing price correction")
    b.close()
    app=win32com.client.DispatchEx("Excel.Application")
    try:
        app.DisplayAlerts=False
        app.AutomationSecurity=3
        book=app.Workbooks.Open(str(paths[-1]),UpdateLinks=0,ReadOnly=True)
        try:
            sheet=book.Worksheets("Register")
            app.CalculateFull()
            assert sheet.Range("A4").Value=="Product"
            assert sheet.Range("D5").Value2==387.5
            sheet.Range("B5").Value2=30
            app.CalculateFull()
            assert sheet.Range("D5").Value2==465
            print("PASS Excel amount 387.50 recalculates to 465.00")
        finally:
            book.Close(False)
    finally:
        app.Quit()
