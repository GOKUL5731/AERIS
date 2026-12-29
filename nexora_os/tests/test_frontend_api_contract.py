from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND_SRC = ROOT / "frontend" / "src"
PAGES_DIR = FRONTEND_SRC / "pages"
CLIENT = FRONTEND_SRC / "lib" / "api.ts"
VISION_PAGE = PAGES_DIR / "VisionGrounding.tsx"


def test_frontend_pages_do_not_hardcode_dev_api_origin():
    offenders: list[str] = []
    for path in PAGES_DIR.rglob("*.tsx"):
        text = path.read_text(encoding="utf-8")
        if "http://127.0.0.1:7474" in text or "http://localhost:7474" in text:
            offenders.append(str(path.relative_to(ROOT)))

    assert offenders == []


def test_api_client_owns_the_dev_backend_default():
    text = CLIENT.read_text(encoding="utf-8")

    assert "const BASE_URL = '/api'" in text
    assert "fetch(`${BASE_URL}${endpoint}`" in text


def test_vision_page_uses_central_api_client_for_vision_actions():
    text = VISION_PAGE.read_text(encoding="utf-8")

    assert "from '../lib/api'" in text
    assert "api.captureScreen()" in text
    assert "api.getLatestScreen" in text
    assert "fetch(" not in text
