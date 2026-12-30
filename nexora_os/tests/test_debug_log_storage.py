import json
from concurrent.futures import ThreadPoolExecutor

from nexora_os.backend.core import debug_log


def test_shared_log_rotates_without_partial_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(debug_log, "MAX_LOG_BYTES", 480)
    writers = [debug_log.DebugLogger(str(n), tmp_path) for n in range(3)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda i: writers[i % 3].running(i=i, text="தமிழ்"), range(40)))
    files = list(tmp_path.iterdir())
    assert len(files) == 2
    for path in files:
        assert 0 < path.stat().st_size <= 480
        for line in path.read_text("utf8").splitlines():
            assert json.loads(line)["text"] == "தமிழ்"


def test_oversize_event_keeps_response_and_bounds_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(debug_log, "MAX_LOG_BYTES", 300)
    logger = debug_log.DebugLogger("test", tmp_path)
    result = logger.response(data="a" * 1000)
    assert len(result["data"]) == 1000
    assert json.loads(logger.path.read_bytes())["action"] == "oversized_event"
    assert logger.path.stat().st_size <= 300
