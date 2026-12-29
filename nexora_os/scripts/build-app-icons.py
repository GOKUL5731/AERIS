"""Rasterize Aeris's vector logo on an opaque app tile for Home Screen installs."""
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QColor, QRadialGradient
from PySide6.QtSvg import QSvgRenderer

root = Path(__file__).resolve().parents[1] / "frontend"
svg = QSvgRenderer(str(root / "src/aeris.svg"))
assert svg.isValid()
tile = QImage(1024, 1024, QImage.Format_RGB32)
paint = QPainter(tile)
paint.setRenderHint(QPainter.Antialiasing)
bg = QRadialGradient(500, 400, 700)
bg.setColorAt(0, QColor("#391909"))
bg.setColorAt(.66, QColor("#160e0b"))
bg.setColorAt(1, QColor("#090807"))
paint.fillRect(tile.rect(), bg)
svg.render(paint, QRectF(125, 154, 774, 774))
paint.end()
for size, name in [(180, "apple-touch-icon.png"),(192,"aeris-192.png"),(512,"aeris-512.png"),(48,"aeris-48.png")]:
    scaled = tile.scaled(size,size,Qt.KeepAspectRatio,Qt.SmoothTransformation)
    assert scaled.save(str(root / "public" / name))

