"""Restrict the embedded Windows save dialog to Aeris scanner blobs."""
from pathlib import Path

NAMES = frozenset({"Aeris-document."+ext for ext in ("pdf","docx","pptx","txt")} | {"Aeris-scan.pdf"})


def attach(view, origin):
    from PySide6.QtWidgets import QFileDialog

    def save(item):
        name = item.suggestedFileName()
        if (item.page() != view.page() or name not in NAMES or item.url().scheme() != "blob"
                or not item.url().toString().startswith("blob:"+origin.rstrip("/")+"/")):
            return
        ext = Path(name).suffix
        chosen, _ = QFileDialog.getSaveFileName(view, "Save Aeris document",
                                                str(Path.home()/"Downloads"/name), "Document (*"+ext+")")
        if chosen and Path(chosen).suffix.lower() == ext:
            item.setDownloadDirectory(str(Path(chosen).parent))
            item.setDownloadFileName(Path(chosen).name)
            item.accept()

    view.page().profile().downloadRequested.connect(save)
