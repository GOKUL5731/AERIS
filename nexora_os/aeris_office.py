"""Local Office exports. Only plain text enters the document renderers."""

import csv
from datetime import datetime
from io import BytesIO, StringIO
import re
import textwrap
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

NAVY = "162435"
EMBER = "C14B21"


def word(text, stream, *, literal=False):
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    doc.core_properties.author = "Aeris"
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(12)
    normal.font.color.rgb = RGBColor.from_string(NAVY)
    normal.paragraph_format.space_after = Pt(6)
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(0.9)
    section.header.paragraphs[0].add_run(
        "AERIS    /    NOTES"
    ).font.color.rgb = RGBColor.from_string(EMBER)
    for line in text.split("\n"):
        if literal:
            doc.add_paragraph(line)
            continue
        heading = re.fullmatch(r"(#{1,3}) (.+)", line)
        if heading:
            doc.add_heading(heading[2], level=len(heading[1]))
        elif line.startswith(("- ", "* ")):
            doc.add_paragraph(line[2:], style="List Bullet")
        else:
            doc.add_paragraph(line)
    doc.save(stream)


def table_rows(text):
    lines = [line for line in text.splitlines() if line.strip()]
    if lines and all("|" in line for line in lines):
        rows = [
            [cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in lines
        ]
        if len(rows) > 1 and all(re.fullmatch(r":?-{3,}:?", c) for c in rows[1]):
            del rows[1]
        return rows
    for delimiter in ("\t", ",", ";"):
        try:
            rows = list(csv.reader(StringIO(text), delimiter=delimiter, strict=True))
        except csv.Error:
            continue
        rows = [row for row in rows if row]
        if (
            len(rows) > 1
            and len(rows[0]) > 1
            and all(len(r) == len(rows[0]) for r in rows)
        ):
            return rows
    return [["Notes"], *[[line] for line in lines]]


def workbook(text, stream):
    from xlsxwriter import Workbook

    rows = table_rows(text)
    width = max(map(len, rows))
    if width > 128:
        raise ValueError("Too many columns")
    with Workbook(
        stream,
        {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False},
    ) as book:
        book.set_properties({"author": "Aeris", "created": datetime(2000, 1, 1)})
        sheet = book.add_worksheet("Report")
        sheet.hide_gridlines(2)
        sheet.freeze_panes(1, 0)
        sheet.set_tab_color("#" + EMBER)
        styles = [
            book.add_format(
                {
                    "bold": i == 0,
                    "font_color": "#FFFFFF" if not i else "#" + NAVY,
                    "bg_color": bg,
                    "text_wrap": True,
                    "valign": "vcenter",
                }
            )
            for i, bg in enumerate(("#" + NAVY, "#F0F4F8", "#FFFFFF"))
        ]
        sizes = [
            min(75, max(14, max(len(r[c]) for r in rows if len(r) > c) + 5))
            for c in range(width)
        ]
        for c, size in enumerate(sizes):
            sheet.set_column(c, c, size)
        for i, row in enumerate(rows):
            height = 1
            for c, value in enumerate(row):
                fmt = styles[0 if not i else 1 + i % 2]
                height = max(
                    height,
                    sum(1 + len(line) // (sizes[c] - 3) for line in value.split("\n")),
                )
                if (
                    i
                    and re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?", value)
                    and len(value) <= 15
                ):
                    sheet.write_number(i, c, float(value), fmt)
                else:
                    sheet.write_string(i, c, value, fmt)
            sheet.set_row(i, min(400, 12 + 17 * height))
        if len(rows) > 1:
            sheet.autofilter(0, 0, len(rows) - 1, width - 1)


def slides(text, stream):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    deck = Presentation()
    deck.core_properties.author = "Aeris"
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    pages = []
    title, body = "Notes", []

    def flush():
        if body:
            pages.append((title, body.copy()))
            body.clear()

    for line in text.splitlines():
        if not line.strip():
            continue
        heading = re.fullmatch(r"#{1,3} (.{1,44})", line)
        if heading:
            flush()
            title = heading[1]
            pages.append((title, []))
            continue
        if pages and pages[-1] == (title, []):
            pages.pop()
        for part in textwrap.wrap(line, width=54, replace_whitespace=False):
            if len(body) == 8:
                flush()
            body.append(part)
    flush()
    if len(pages) > 80:
        raise ValueError("Too many slides")
    for index, (label, lines) in enumerate(pages, 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(NAVY)

        def add(value, y, size, color, bold=False):
            frame = slide.shapes.add_textbox(
                Inches(0.8), Inches(y), Inches(11.8), Inches(0.6)
            ).text_frame
            frame.word_wrap = False
            run = frame.paragraphs[0].add_run()
            run.text = value
            run.font.name = "Calibri"
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = RGBColor.from_string(color)

        add(
            f"AERIS     /     {index:02}  OF  {len(pages):02}", 0.35, 14, "FFAC76", True
        )
        add(label, 0.88, 29 if len(label) < 34 else 23, "FFFFFF", True)
        for n, line in enumerate(lines):
            add(line, 1.95 + n * 0.61, 20 if len(line) < 45 else 18, "E4EBF3")
    deck.save(stream)


def render(text, fmt):
    """Fix archive timestamps so reconnects can compare the exact original bytes."""
    if fmt == "pdf":
        import subprocess
        import sys
        from pathlib import Path

        return subprocess.run(
            [sys.executable, "-I", str(Path(__file__).with_name("aeris_pdf.py"))],
            input=text.encode("utf8"), capture_output=True, check=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    raw = BytesIO()
    {"docx": word, "xlsx": workbook, "pptx": slides}[fmt](
        text.replace("\r\n", "\n").replace("\r", "\n"), raw
    )
    output = BytesIO()
    with ZipFile(raw) as source, ZipFile(output, "w") as dest:
        for name in sorted(source.namelist()):
            dest.writestr(ZipInfo(name), source.read(name), compress_type=ZIP_DEFLATED)
    return output.getvalue()
