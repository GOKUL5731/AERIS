"""Run the actual journal and file operations on disposable local paths."""

import hashlib
import time
import uuid
import pytest
from nexora_os import aeris_reports as reports


def packet(text="Aeris — café · வணக்கம்"):
    return dict(
        id=f"{int(time.time() * 1000)}-{uuid.uuid4().hex}",
        owner="a" * 64,
        text=text,
        digest=hashlib.sha256(text.encode()).hexdigest(),
    )


@pytest.fixture
def save(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()

    def run(job, allow=lambda _: True, stop=lambda: None):
        return reports.deliver(job, desktop, tmp_path / "db.sqlite", allow, stop)

    return run


def test_lost_ack_rechecks_and_never_rewrites(save, tmp_path):
    job = packet()
    proof = save(job)
    assert proof["verification"]["verified"]
    file = next(tmp_path.rglob("*.txt"))
    assert file.read_text(encoding="utf8") == job["text"]
    stamp = file.stat().st_mtime_ns
    assert save(job) == proof and file.stat().st_mtime_ns == stamp
    assert len(list(tmp_path.rglob("*.txt"))) == 1
    changed = packet("Other")
    changed["id"] = job["id"]
    assert save(changed)["status"] == "conflict"
    file.write_text("User edit")
    assert save(job)["status"] == "conflict" and file.read_text() == "User edit"
    file.unlink()
    assert save(job)["status"] == "changed" and not file.exists()


def test_invalid_and_revoked(save, tmp_path):
    job = packet()
    for modified in [
        dict(id="../unsafe"),
        dict(digest="bad"),
        dict(text="x" * 8001),
        dict(text=""),
    ]:
        assert save({**job, **modified})["status"] == "invalid"
    with pytest.raises(PermissionError):
        save(job, allow=lambda _: False)
    answers = iter([True, True, False])
    with pytest.raises(PermissionError):
        save(job, allow=lambda _: next(answers))
    assert not list(tmp_path.rglob("*.txt")) and not list(tmp_path.rglob("*.tmp"))


def test_interruption_after_publish(save, tmp_path, monkeypatch):
    job = packet()
    original = reports.EdgeJournal.finish_step

    def crash(*_):
        raise RuntimeError("power loss")

    monkeypatch.setattr(reports.EdgeJournal, "finish_step", crash)
    with pytest.raises(RuntimeError):
        save(job)
    output = next(tmp_path.rglob("*.txt"))
    stamp = output.stat().st_mtime_ns
    monkeypatch.setattr(reports.EdgeJournal, "finish_step", original)
    assert save(job)["status"] == "saved"
    assert output.stat().st_mtime_ns == stamp
    assert not list(tmp_path.rglob("*.tmp"))


@pytest.mark.parametrize("fmt", ["docx", "xlsx", "pptx"])
def test_office_save(save, tmp_path, fmt):
    from io import BytesIO
    from zipfile import ZipFile

    text = "# Status\n- வணக்கம்\n- Progress & costs <weekly>"
    if fmt == "xlsx":
        text = "Name,Count,Original\nவணக்கம்,12,=1+1\nApril,8,https://example.com"
    job = dict(packet(text), format=fmt)
    proof = save(job)["verification"]
    path = next(tmp_path.rglob("*." + fmt))
    data = path.read_bytes()
    assert proof["file"] == path.name and proof["bytes"] == len(text.encode())
    assert proof["output_digest"] == hashlib.sha256(data).hexdigest()
    assert proof["output_bytes"] == len(data)
    with ZipFile(BytesIO(data)) as z:
        assert z.testzip() is None
    if fmt == "xlsx":
        from openpyxl import load_workbook

        sheet = load_workbook(BytesIO(data)).active
        assert sheet["B2"].value == 12 and sheet["A2"].value == "வணக்கம்"
        assert sheet["C2"].data_type == "s" and sheet["C2"].value == "=1+1"
        assert sheet["C3"].hyperlink is None
    if fmt == "docx":
        from docx import Document

        paragraphs = Document(BytesIO(data)).paragraphs
        assert [p.text for p in paragraphs] == [
            "Status",
            "வணக்கம்",
            "Progress & costs <weekly>",
        ]
    if fmt == "pptx":
        from pptx import Presentation

        deck = Presentation(BytesIO(data))
        values = [s.text for s in deck.slides[0].shapes]
        assert (
            "Status" in values
            and "- வணக்கம்" in values
            and "- Progress & costs <weekly>" in values
        )
    stamp = path.stat().st_mtime_ns
    assert save(job)["verification"] == proof and path.stat().st_mtime_ns == stamp
    assert save(dict(job, format="txt"))["status"] == "conflict"
    path.write_bytes(b"manual edit")
    assert save(job)["status"] == "conflict" and path.read_bytes() == b"manual edit"


def test_format_restricted(save):
    for fmt in ("exe", "../file", "docm", "xlsm", None, ["txt"]):
        assert save(dict(packet(), format=fmt))["status"] == "invalid"


def test_pdf_reconnect_paginates_without_executing_markup(save, tmp_path):
    from pypdf import PdfReader

    text = "# Review\nவணக்கம்\n<img src='file:///nothing.png'>\n" + "\n".join(
        f"Item {i} complete" for i in range(115)
    )
    job = dict(packet(text), format="pdf")
    result = save(job)
    assert result["status"] == "saved"
    (path,) = tmp_path.rglob("*.pdf")
    data = path.read_bytes()
    assert result["verification"]["output_digest"] == hashlib.sha256(data).hexdigest()
    pages = PdfReader(path).pages
    assert len(pages) > 1
    content = "\n".join(page.extract_text() for page in pages)
    assert "வணக்கம்" in content and "file:///nothing.png" in content
    assert all(content.count(f"Item {i} complete") == 1 for i in range(115))
    assert all(not page.get("/Annots") for page in pages)
    modified = path.stat().st_mtime_ns
    assert save(job) == result and path.stat().st_mtime_ns == modified
    path.write_bytes(b"manual edits")
    assert save(job)["status"] == "conflict"
    assert path.read_bytes() == b"manual edits"


def test_renderer_upgrade_preserves_verified_file(save, tmp_path, monkeypatch):
    from nexora_os import aeris_office

    job = dict(packet(), format="pdf")
    original = save(job)
    assert original["status"] == "saved"
    (path,) = tmp_path.rglob("*.pdf")
    monkeypatch.setattr(aeris_office, "render", lambda *_: pytest.fail("regenerated"))
    assert save(job) == original
    with pytest.raises(PermissionError):
        save(job, allow=lambda _: False)
    path.write_bytes(b"!" + path.read_bytes()[1:])
    assert save(job)["status"] == "conflict"
    path.unlink()
    assert save(job)["status"] == "changed"


def test_pdf_tamil_clusters_and_wrapping():
    from nexora_os.aeris_office import render
    from io import BytesIO
    from pypdf import PdfReader

    phrase = "வணக்கம்! இந்த வாரம் திட்டம் தயாராக உள்ளது."
    clusters = " ".join(c + v for c in "கஙசஞடணதநபமயரலவழளறன" for v in "ாிீுூெேைொோௌ்")
    text = phrase + "\n" + clusters + "\n" + ("Tamil and English. " + phrase + " ") * 40
    data = render(text, "pdf")
    assert render(text, "pdf") == data
    pages = PdfReader(BytesIO(data)).pages
    assert len(pages) > 1
    content = " ".join(p.extract_text() for p in pages)
    assert phrase in content
    words = iter(content.split())
    assert all(word in words for word in text.split())
