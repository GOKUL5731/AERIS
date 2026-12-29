"""Use two fixed public repositories and a temporary Desktop. No private data or credentials."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import presence,desktop_research,live_skills
from pypdf import PdfReader

request="Compare pallets/flask and fastapi/fastapi and save a PDF report on my desktop"
with TemporaryDirectory() as folder:
    root=Path(folder)
    live_skills.DB=root/"local.db"
    presence.DATA=root
    desktop_research.target_dir=lambda:root
    turn=presence.routes().routes[0].endpoint
    def approve(source,label):
        print(ascii(label),flush=True)
        return all(t in label for t in ("GitHub","pallets/flask","fastapi/fastapi","PDF"))
    with patch.object(presence,"confirm",approve):
        data=turn(presence.Conversation(text=request))
    print(ascii(data["reply"][:220]),flush=True)
    assert data["verified"] and data["pdf_token"] and data["pdf_previews"]
    pdf,=root.glob("*.pdf")
    pages=PdfReader(pdf).pages
    content="".join(p.extract_text() for p in pages)
    assert all(t in content for t in ("pallets/flask","fastapi/fastapi"))
    print("Verified",len(pages),"pages,",pdf.stat().st_size,"bytes,",len(data["pdf_previews"]),"previews")


    from playwright.sync_api import sync_playwright,expect
    from urllib.parse import urlsplit
    dist=Path(__file__).resolve().parents[1]/"frontend/dist"
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True)
        page=browser.new_page(reduced_motion="reduce")
        page.add_init_script("localStorage.setItem('aeris-auto-speak','off')")
        def route(r):
            path=urlsplit(r.request.url).path
            f=(dist/(path.lstrip("/") or "index.html")).resolve()
            if f.is_relative_to(dist) and f.is_file():
                return r.fulfill(path=f)
            if path.endswith(("/turn","/memory-turn")) and r.request.post_data_json["text"]==request:
                return r.fulfill(json=data)
            return r.fulfill(json={})
        page.route("**/*",route)
        page.goto("http://127.0.0.1:8000/")
        field=page.get_by_label("Message Aeris",exact=True)
        field.fill(request)
        field.press("Enter")
        expect(page.get_by_role("button",name="Open PDF",exact=True)).to_be_visible()
        page.wait_for_function("n=>Array.from(document.querySelectorAll('.react-preview .zoom-art img')).filter(i=>i.naturalWidth>0).length===n",arg=len(data["pdf_previews"]),timeout=10000)
        page.get_by_role("button",name="Enlarge PDF page 1").click()
        expect(page.get_by_role("dialog",name="PDF page 1")).to_be_visible()
        page.get_by_role("dialog",name="PDF page 1").get_by_text("Close").click()
        if len(sys.argv)==2:
            with Path(sys.argv[1]).open("xb") as sample:
                sample.write(pdf.read_bytes())
        print("PASS chat preview and Open PDF control")
        browser.close()
