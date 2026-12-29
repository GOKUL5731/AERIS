"""One-shot PDF text extractor for the local automation worker."""

import json
import sys
import asyncio
import time


class ScanReader:
    """Lazy, local recognition in the existing isolated PDF process."""

    def __init__(self, source):
        self.source = source
        self.deadline = time.monotonic() + 14
        self.remaining = 12
        self.document = None
        self.recognized = []
        self.empty = []

    def open(self):
        from PySide6.QtCore import QBuffer, QCoreApplication, QIODevice
        from PySide6.QtPdf import QPdfDocument
        from winrt.windows.media.ocr import OcrEngine

        self.app = QCoreApplication.instance() or QCoreApplication([])
        self.limit = min(2000, OcrEngine.max_image_dimension)
        self.engine = OcrEngine.try_create_from_user_profile_languages()
        if not self.engine:
            raise RuntimeError("Windows OCR unavailable")
        self.document = QPdfDocument(None)
        if isinstance(self.source, bytes):
            self.device = QBuffer()
            self.device.setData(self.source)
            self.device.open(QIODevice.OpenModeFlag.ReadOnly)
            self.document.load(self.device)
        else:
            self.document.load(str(self.source))
        if self.document.status() != QPdfDocument.Status.Ready:
            raise ValueError("Unable to render PDF")

    async def read(self, index):
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QImage
        from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
        from winrt.windows.storage.streams import Buffer

        size = self.document.pagePointSize(index)
        if size.isEmpty():
            return ""
        scale = self.limit / max(
            size.width(), size.height()
        )
        width = max(4, int(size.width() * scale) // 4 * 4)
        height = max(1, int(size.height() * scale))
        image = self.document.render(index, QSize(width, height))
        if image.isNull():
            return ""
        # Composite transparent PDF backgrounds on white before recognition.
        from PySide6.QtGui import QPainter

        paper = QImage(width, height, QImage.Format.Format_RGB32)
        paper.fill(0xFFFFFFFF)
        with QPainter(paper) as painter:
            painter.drawImage(0, 0, image)
        gray = paper.convertToFormat(QImage.Format.Format_Grayscale8)
        buf = Buffer(width * height)
        buf.length = width * height
        memoryview(buf)[:] = gray.constBits()
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            buf, BitmapPixelFormat.GRAY8, width, height
        )
        try:
            result = await asyncio.wait_for(self.engine.recognize_async(bitmap), 3)
            return " ".join(result.text.split())
        finally:
            bitmap.close()

    def fallback(self, index):
        text = ""
        if self.remaining and time.monotonic() < self.deadline:
            self.remaining -= 1
            try:
                if self.document is None:
                    self.open()
                text = asyncio.run(self.read(index))
            except (ImportError, RuntimeError, OSError, ValueError, TimeoutError):
                # Keep the readable pages even on machines without OCR.
                pass
        if text:
            self.recognized.append(index + 1)
        else:
            self.empty.append(index + 1)
        return text


def extract(path, page_number=None, *, lookup=False):
    from io import BytesIO
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    reader = PdfReader(BytesIO(path) if isinstance(path,bytes) else path)
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF")
    count = len(reader.pages)
    # Spread the budget across the whole document, including the final page.
    n = min(count,500 if lookup else 120)
    indexes = [round(i*(count-1)/max(1,n-1)) for i in range(n)]
    if page_number is not None:
        if not 1<=page_number<=count:
            return {"pages":count,"out_of_range":True}
        indexes=[page_number-1]
    scans = ScanReader(path)
    snippets = []
    clipped = []
    for i in indexes:
        try:
            text = " ".join((reader.pages[i].extract_text() or "").split())
        except (ValueError, KeyError, TypeError, IndexError, PdfReadError):
            text = ""
        text = text or scans.fallback(i)
        if not text:
            continue
        parts=[text]
        if page_number and len(text)>120000:
            clipped.append(i+1)
            parts=[text[:60000],text[-60000:]]
        elif not page_number and len(text)>16000:
            clipped.append(i+1)
            parts=[text[:8000],text[-8000:]]
        snippets.extend(f"[Page {i + 1}] {part}" for part in parts)
    return {
        "text": "\n".join(snippets),
        "clipped": clipped,
        "sampled": len(indexes),
        "pages": count,
        "ocr": scans.recognized,
        "empty": scans.empty,
    }


def pages(data):
    from io import BytesIO
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 120:
        raise ValueError("Select an unencrypted PDF with up to 120 pages.")
    result = []
    length = 0
    scans = ScanReader(data)
    for index, page in enumerate(reader.pages):
        text = " ".join((page.extract_text() or "").split())
        if not text:
            scan = scans.fallback(index)
            if scan:
                text = "[OCR] " + scan
        length += len(text)
        if length > 120000:
            raise ValueError("Choose a shorter PDF.")
        result.append(text)
    return result


if __name__ == "__main__":
    if sys.argv[1] in ("--summary","--lookup"):
        data=extract(sys.stdin.buffer.read(),int(sys.argv[2]) if len(sys.argv)>2 else None,lookup=sys.argv[1]=="--lookup")
    elif sys.argv[1]=="--pages":
        data=pages(sys.stdin.buffer.read())
    else:
        data=extract(sys.argv[1])
    print(json.dumps(data, ensure_ascii=True))
