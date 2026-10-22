from unittest.mock import patch

from PIL import Image, ImageDraw

from nexora_os import screen_perception


def test_ocr_elements_returns_absolute_word_and_line_bounds():
    rows = [
        {"text": "File", "conf": "96", "left": "10", "top": "20", "width": "40", "height": "20",
         "page_num": "1", "block_num": "1", "par_num": "1", "line_num": "1"},
        {"text": "Edit", "conf": "91", "left": "60", "top": "20", "width": "40", "height": "20",
         "page_num": "1", "block_num": "1", "par_num": "1", "line_num": "1"},
    ]
    with patch.object(screen_perception, "_ocr_rows", return_value=(rows, "tesseract.exe")):
        result = screen_perception.ocr_elements(Image.new("RGB", (200, 100)), 300, 400)
    assert result["available"] is True
    assert result["word_count"] == 2
    assert result["elements"][0]["left"] == 310
    assert result["elements"][0]["top"] == 420
    assert any(item["name"] == "File Edit" and item["role"] == "OcrLine" for item in result["elements"])


def test_visual_change_ignores_only_cursor_area():
    before = Image.new("RGB", (300, 200), "black")
    cursor_only = before.copy()
    ImageDraw.Draw(cursor_only).rectangle((140, 90, 155, 110), fill="white")
    assert screen_perception.visual_change_score(before, cursor_only, ignore_point=(150, 100)) == 0.0

    changed = before.copy()
    ImageDraw.Draw(changed).rectangle((10, 10, 100, 80), fill="white")
    assert screen_perception.visual_change_score(before, changed, ignore_point=(150, 100)) > 0.002
