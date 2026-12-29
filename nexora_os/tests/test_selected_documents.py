import pytest
from backend import live_workbench as work, presence, live_skills, original_comparison as diff

@pytest.fixture
def ask(tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.sqlite")
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("unexpected confirmation"))
    def send(command,*files,remote=False):
        pairs=iter(zip(("compare_first","compare_second"),files))
        def pick(mode):
            expected,path=next(pairs)
            assert expected==mode
            return path
        monkeypatch.setattr(work,"picker",pick)
        route=presence.routes(remote=remote,registered=remote).routes[0].endpoint
        return route(presence.Conversation(text=command))
    return send


def test_word_and_pdf(ask,tmp_path):
    from docx import Document
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    a,b=tmp_path/"first.pdf",tmp_path/"second.docx"
    pdf=PdfWriter()
    page=pdf.add_blank_page(600,800)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
                           NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    stream=DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 80 740 Td (Quarterly meeting. Lunch starts at noon.) Tj ET")
    page[NameObject("/Contents")]=stream
    pdf.write(a)
    doc=Document()
    doc.add_paragraph("Quarterly meeting.")
    doc.add_paragraph("Lunch starts at one.")
    doc.save(b)
    raw=(a.read_bytes(),b.read_bytes())
    result=ask("Compare a PDF with a Word document",a,b)
    assert result["private"] and result["verified"] and result["silent"],result
    assert "[Page 1] Lunch starts at noon." in result["reply"]
    assert "[Paragraph 2] Lunch starts at one." in result["reply"]
    assert "Quarterly" not in result["reply"]
    assert raw==(a.read_bytes(),b.read_bytes())

def test_presentation(ask,tmp_path):
    from pptx import Presentation
    paths=[]
    for i in (30,45):
        deck=Presentation()
        deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text=f"Budget is {i} million."
        paths.append(tmp_path/f"deck{i}.pptx")
        deck.save(paths[-1])
    result=ask("Compare these two PowerPoint presentations",*paths)
    assert result["verified"] and "Earlier [Slide 1] Budget is 30" in result["reply"]
    assert "Later [Slide 1] Budget is 45" in result["reply"]

def test_text_cancellation_and_change(ask,tmp_path,monkeypatch):
    a,b=tmp_path/"x.md",tmp_path/"y.txt"
    a.write_text("Earlier content.")
    b.write_text("")
    assert "Removed [Line 1]" in ask("Compare two documents",a,b)["reply"]
    for pair in [(None,),(a,None),(a,a)]:
        result=ask("Compare two documents",*pair)
        assert not result["verified"] and result["private"]
    with pytest.raises(presence.HTTPException) as error:
        ask("Compare two PDFs",remote=True)
    assert error.value.status_code==403
    compare=diff.changes
    def change(*args):
        a.write_text("Replacement.")
        return compare(*args)
    monkeypatch.setattr(diff,"changes",change)
    failed=ask("Compare two text files",a,b)
    assert not failed["verified"] and "discarded" in failed["reply"] and "Earlier content" not in failed["reply"]

def test_previous_reports_do_not_prompt(ask):
    assert ask("Compare my last two PDFs")["input_kind"]=="automation_report"


def test_picker_followup(ask,tmp_path):
    a,b=tmp_path/"one.txt",tmp_path/"two.txt"
    a.write_text("Budget 200\nDelivery Friday")
    b.write_text("Budget 350\nDelivery Tuesday")
    ref=ask("Compare two documents",a,b)["download_ref"]
    turn=presence.routes().routes[0].endpoint
    result=turn(presence.Conversation(text="What changed in the budget?",download_ref=ref))
    assert result["verified"] and "Budget 350" in result["reply"] and "Tuesday" not in result["reply"]
