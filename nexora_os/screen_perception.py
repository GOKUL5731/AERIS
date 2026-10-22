from __future__ import annotations

import csv
import hashlib
import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageGrab


TESSERACT_PATHS = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)


def _tesseract_executable() -> str | None:
    discovered = shutil.which("tesseract")
    if discovered:
        return discovered
    return next((str(path) for path in TESSERACT_PATHS if path.exists()), None)


def capture_frame(bounds: dict[str, Any]) -> Image.Image:
    left = int(bounds.get("left") or 0)
    top = int(bounds.get("top") or 0)
    right = int(bounds.get("right") or 0)
    bottom = int(bounds.get("bottom") or 0)
    if right <= left or bottom <= top:
        raise ValueError("A visible window rectangle is required for screen perception")
    return ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True).convert("RGB")


def frame_fingerprint(image: Image.Image) -> str:
    thumbnail = image.convert("L").resize((64, 64))
    return hashlib.sha256(thumbnail.tobytes()).hexdigest()


def _ocr_rows(image: Image.Image) -> tuple[list[dict[str, Any]], str | None]:
    executable = _tesseract_executable()
    if not executable:
        return [], None
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
        image_path = Path(handle.name)
    try:
        image.save(image_path)
        completed = subprocess.run(
            [executable, str(image_path), "stdout", "--oem", "3", "--psm", "11", "-l", "eng", "tsv"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode != 0:
            return [], executable
        return list(csv.DictReader(io.StringIO(completed.stdout), delimiter="\t")), executable
    except (OSError, subprocess.SubprocessError):
        return [], executable
    finally:
        image_path.unlink(missing_ok=True)


def ocr_elements(image: Image.Image, origin_x: int, origin_y: int) -> dict[str, Any]:
    rows, executable = _ocr_rows(image)
    words: list[dict[str, Any]] = []
    lines: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        text = str(row.get("text") or "").strip()
        try:
            confidence = float(row.get("conf") or -1)
            left = int(row.get("left") or 0) + origin_x
            top = int(row.get("top") or 0) + origin_y
            width = int(row.get("width") or 0)
            height = int(row.get("height") or 0)
        except (TypeError, ValueError):
            continue
        if not text or confidence < 35 or width < 2 or height < 2:
            continue
        item = {
            "name": text[:200],
            "role": "OcrText",
            "enabled": True,
            "left": left,
            "top": top,
            "right": left + width,
            "bottom": top + height,
            "confidence": round(confidence, 1),
            "source": "ocr",
        }
        words.append(item)
        key = tuple(str(row.get(part) or "") for part in ("page_num", "block_num", "par_num", "line_num"))
        lines.setdefault(key, []).append(item)

    phrases: list[dict[str, Any]] = []
    for line_words in lines.values():
        ordered = sorted(line_words, key=lambda item: (item["left"], item["top"]))
        text = " ".join(str(item["name"]) for item in ordered).strip()
        if len(ordered) < 2 or not text:
            continue
        phrases.append({
            "name": text[:300],
            "role": "OcrLine",
            "enabled": True,
            "left": min(item["left"] for item in ordered),
            "top": min(item["top"] for item in ordered),
            "right": max(item["right"] for item in ordered),
            "bottom": max(item["bottom"] for item in ordered),
            "confidence": round(sum(float(item["confidence"]) for item in ordered) / len(ordered), 1),
            "source": "ocr",
        })
    return {
        "available": executable is not None,
        "engine": executable or "missing",
        "elements": (words + phrases)[:500],
        "word_count": len(words),
        "line_count": len(phrases),
    }


def perceive_window(bounds: dict[str, Any], *, ocr: bool = True) -> tuple[dict[str, Any], Image.Image]:
    image = capture_frame(bounds)
    left = int(bounds.get("left") or 0)
    top = int(bounds.get("top") or 0)
    ocr_result = ocr_elements(image, left, top) if ocr else {"available": False, "engine": "skipped", "elements": [], "word_count": 0, "line_count": 0}
    return {
        "ok": True,
        "bounds": {key: int(bounds.get(key) or 0) for key in ("left", "top", "right", "bottom")},
        "width": image.width,
        "height": image.height,
        "fingerprint": frame_fingerprint(image),
        "ocr": ocr_result,
    }, image


def visual_change_score(
    before: Image.Image,
    after: Image.Image,
    *,
    ignore_point: tuple[int, int] | None = None,
    origin: tuple[int, int] = (0, 0),
) -> float:
    if before.size != after.size:
        return 1.0
    first = before.convert("RGB").copy()
    second = after.convert("RGB").copy()
    if ignore_point:
        local_x = int(ignore_point[0] - origin[0])
        local_y = int(ignore_point[1] - origin[1])
        box = (local_x - 48, local_y - 48, local_x + 64, local_y + 72)
        draw = ImageDraw.Draw(first)
        draw.rectangle(box, fill=(0, 0, 0))
        draw = ImageDraw.Draw(second)
        draw.rectangle(box, fill=(0, 0, 0))
    difference = ImageChops.difference(first, second).convert("L")
    histogram = difference.histogram()
    changed = sum(count for value, count in enumerate(histogram) if value >= 12)
    return round(changed / max(1, first.width * first.height), 6)
