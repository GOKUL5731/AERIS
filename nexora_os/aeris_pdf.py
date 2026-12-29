"""Print untrusted plain text to a paginated PDF in an isolated Qt process."""

from io import BytesIO
import sys
import re


def shaped_line(layout, line, origin, source):
    """Retain the logical Unicode of each visual cluster including split vowels."""
    start = line.textStart()
    end = start + line.textLength()
    text = source.encode("utf-16-be")
    if not re.search(r"[\u0b80-\u0bff]", text[2 * start : 2 * end].decode("utf-16-be")):
        return None
    positions = (
        [start]
        + [i for i in range(start + 1, end) if layout.isValidCursorPosition(i)]
        + [end]
    )
    baseline = line.y() + line.ascent()
    clusters = []
    for i, j in zip(positions, positions[1:]):
        x = line.cursorToX(i)[0]
        width = line.cursorToX(j)[0] - x
        if width < 0:
            return None  # Preserve Qt's native bidi rendering.
        commands = []
        for run in line.glyphRuns(i, j - i):
            raw = run.rawFont()
            for glyph, pos in zip(run.glyphIndexes(), run.positions()):
                path = raw.pathForGlyph(glyph)
                points = []
                for k in range(path.elementCount()):
                    element = path.elementAt(k)
                    points.append(
                        f"{element.x + pos.x() - x:.4f} {baseline - pos.y() - element.y:.4f}"
                    )
                    if element.isMoveTo() or element.isLineTo() or len(points) == 3:
                        op = (
                            "m"
                            if element.isMoveTo()
                            else "l"
                            if element.isLineTo()
                            else "c"
                        )
                        commands.append(" ".join(points) + " " + op)
                        points = []
                if path.elementCount():
                    commands.append("f")
        value = text[2 * i : 2 * j]
        if len(value) > 128 or (
            not commands and not value.decode("utf-16-be").isspace()
        ):
            return None
        clusters.append((value, width, "\n".join(commands)))
    return (origin.x() + line.cursorToX(start)[0], origin.y() + baseline, clusters)


def embed_lines(pdf, page, rows):
    """Use one PDF character per shaped cluster. Only replace our own marker runs."""
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
        FloatObject,
    )

    def stream(data):
        obj = DecodedStreamObject()
        obj.set_data(data)
        return pdf._add_object(obj.flate_encode())

    def dictionary(**items):
        return DictionaryObject(
            {NameObject("/" + key): value for key, value in items.items()}
        )

    fonts = page["/Resources"]["/Font"]
    banks = []
    lookup = {}
    replacements = []
    for x, y, clusters in rows:
        chunks = []
        for cluster in clusters:
            if cluster not in lookup:
                if not banks or len(banks[-1]) >= 96:
                    banks.append([])
                banks[-1].append(cluster)
                lookup[cluster] = (len(banks), len(banks[-1]))
            bank, code = lookup[cluster]
            if not chunks or chunks[-1][0] != bank:
                chunks.append((bank, bytearray()))
            chunks[-1][1].append(code)
        tokens = [f"BT 1 0 0 -1 {x:.4f} {y:.4f} Tm"]
        for bank, codes in chunks:
            tokens.append(f"/Tamil{bank} 24 Tf <{codes.hex()}> Tj")
        replacements.append(("\n".join(tokens) + "\nET").encode("ascii"))
    for bank, entries in enumerate(banks, 1):
        procs = DictionaryObject()
        names = ArrayObject([NumberObject(1)])
        widths = ArrayObject()
        cmap = [
            "/CIDInit /ProcSet findresource begin",
            "12 dict begin",
            "begincmap",
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
            "/CMapName /AerisUnicode def",
            "/CMapType 2 def",
            "1 begincodespacerange",
            "<00> <FF>",
            "endcodespacerange",
            f"{len(entries)} beginbfchar",
        ]
        for code, (value, width, commands) in enumerate(entries, 1):
            name = NameObject(f"/g{code}")
            names.append(name)
            widths.append(FloatObject(width))
            procs[name] = stream(f"{width:.4f} 0 d0\n{commands}\n".encode("ascii"))
            cmap.append(f"<{code:02X}> <{value.hex()}>")
        cmap.extend(
            [
                "endbfchar",
                "endcmap",
                "CMapName currentdict /CMap defineresource pop",
                "end",
                "end",
            ]
        )
        fonts[NameObject(f"/Tamil{bank}")] = pdf._add_object(
            dictionary(
                Type=NameObject("/Font"),
                Subtype=NameObject("/Type3"),
                FontBBox=ArrayObject(map(NumberObject, [-100, -100, 300, 100])),
                FontMatrix=ArrayObject(map(FloatObject, [1 / 24, 0, 0, 1 / 24, 0, 0])),
                Encoding=dictionary(Type=NameObject("/Encoding"), Differences=names),
                CharProcs=procs,
                Resources=DictionaryObject(),
                FirstChar=NumberObject(1),
                LastChar=NumberObject(len(entries)),
                Widths=widths,
                ToUnicode=stream(("\n".join(cmap) + "\n").encode("ascii")),
            )
        )
    data = page.get_contents().get_data()
    marker = rb"BT\s+/F\d+ 7 Tf\b.*?\bET\b"
    if len(re.findall(marker, data, re.S)) != len(rows):
        raise ValueError("Unexpected PDF text layout")
    iterator = iter(replacements)
    page[NameObject("/Contents")] = stream(
        re.sub(marker, lambda m: next(iterator), data, flags=re.S)
    )


def make_pdf(text):
    import os

    os.environ["QT_HASH_SEED"] = "0"
    os.environ["QT_QPA_PLATFORM"] = (
        "windows" if sys.platform == "win32" else "offscreen"
    )
    from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSizeF, QUuid, Qt
    from PySide6.QtGui import (
        QGuiApplication,
        QPdfWriter,
        QPageSize,
        QPageLayout,
        QPainter,
        QFont,
        QTextDocument,
        QTextOption,
        QColor,
        QTextCursor,
        QTextCharFormat,
        QTextBlockFormat,
    )
    from pypdf import PdfReader, PdfWriter

    _app = QGuiApplication.instance() or QGuiApplication(["Aeris"])
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pdf = QPdfWriter(buffer)
    pdf.setResolution(144)
    pdf.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    pdf.setPageMargins(QMarginsF(19, 14, 19, 14), QPageLayout.Unit.Millimeter)
    pdf.setDocumentId(QUuid("{d772a941-a0b2-455f-9004-5d1675a4968f}"))
    pdf.setCreator("Aeris")
    pdf.setTitle("Aeris report")
    width, height = pdf.width(), pdf.height()
    inset = 84
    body = height - inset * 2
    doc = QTextDocument()
    doc.documentLayout().setPaintDevice(pdf)
    doc.setDocumentMargin(0)
    doc.setPageSize(QSizeF(width, body))
    options = doc.defaultTextOption()
    options.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    doc.setDefaultTextOption(options)
    cursor = QTextCursor(doc)
    for number, line in enumerate(text.splitlines()):
        heading = re.fullmatch(r"(#{1,3})\s+(.+)", line)
        block = QTextBlockFormat()
        block.setBottomMargin(14 if heading else 9)
        if number:
            cursor.insertBlock(block)
        else:
            cursor.setBlockFormat(block)
        style = QTextCharFormat()
        style.setFontFamilies(["Segoe UI", "Nirmala UI"])
        style.setFontPointSize((20, 16, 14)[len(heading[1]) - 1] if heading else 11.5)
        style.setFontWeight(600 if heading else 400)
        style.setForeground(QColor("#162435"))
        cursor.insertText(heading[2] if heading else line, style)
    count = doc.pageCount()
    if not 1 <= count <= 32:
        raise ValueError("Too many pages")
    # Draw each shaped line once. A clipped document paint can leave invisible
    # duplicates at page boundaries in copied and searchable PDF text.
    lines = [[] for _ in range(count)]
    block = doc.begin()
    while block.isValid():
        layout = block.layout()
        origin = layout.position()
        for n in range(layout.lineCount()):
            line = layout.lineAt(n)
            page = int((origin.y() + line.y() + line.height() / 2) // body)
            lines[page].append(
                (line, origin, shaped_line(layout, line, origin, block.text()))
            )
        block = block.next()
    painter = QPainter(pdf)
    try:
        for index in range(count):
            if index and not pdf.newPage():
                raise ValueError("Page unavailable")
            painter.setPen(QColor("#bc471c"))
            painter.setFont(QFont("Segoe UI", 10, 600))
            painter.drawText(0, 35, "AERIS    /    REPORT")
            painter.setPen(QColor("#dae0e6"))
            painter.drawLine(0, 55, width, 55)
            painter.drawLine(0, height - 55, width, height - 55)
            painter.setPen(QColor("#536575"))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(
                QRectF(0, height - 43, width, 36),
                Qt.AlignmentFlag.AlignRight,
                f"{index + 1}   /   {count}",
            )
            painter.save()
            painter.translate(0, inset - index * body)
            painter.setPen(QColor("#162435"))
            marker = QFont("Segoe UI")
            marker.setPixelSize(7)
            painter.setFont(marker)
            for line, origin, shaped in lines[index]:
                if shaped:
                    painter.drawText(
                        origin.x(), origin.y() + line.y() + line.ascent(), "X"
                    )
                else:
                    line.draw(painter, origin)
            painter.restore()
    finally:
        painter.end()
    buffer.close()
    source = PdfReader(BytesIO(bytes(buffer.data())))
    if len(source.pages) != count or not all(
        "AERIS" in page.extract_text() for page in source.pages
    ):
        raise ValueError("PDF incomplete")
    # Rebuild the page tree without volatile timestamps or document identifiers.
    result = PdfWriter()
    result.add_metadata({"/Title": "Aeris report", "/Creator": "Aeris"})
    for index, page in enumerate(source.pages):
        target = result.add_page(page, excluded_keys=("/Annots",))
        rows = [entry for _, _, entry in lines[index] if entry]
        if rows:
            embed_lines(result, target, rows)
    out = BytesIO()
    result.write(out)
    return out.getvalue()


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(8001)
    if not 0 < len(raw) <= 8000:
        raise ValueError("Invalid report size")
    sys.stdout.buffer.write(make_pdf(raw.decode("utf8")))
