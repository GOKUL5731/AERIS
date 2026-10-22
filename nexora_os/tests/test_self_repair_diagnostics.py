from pathlib import Path
from unittest.mock import patch
import subprocess
from nexora_os.self_repair_prompt import failure_summary, run_self_test


def test_reason_falls_back_to_message():
    assert "missing window" in failure_summary({"verification": {}, "message": "missing window"})


def test_missing_reason_is_not_unknown():
    result = failure_summary({"action": "window.focus", "verification": {"method": "window_lookup"}})
    assert "window.focus" in result and "window_lookup" in result
    assert "not verified" in result


def test_passing_tests_are_not_claimed_as_repair():
    with patch("nexora_os.self_repair_prompt.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "3 passed", "")):
        report = run_self_test(Path(__file__).parents[1])
    assert "no repair was applied" in report
    assert "Regression checks passed" in report


def test_timeout_is_reported():
    with patch("nexora_os.self_repair_prompt.subprocess.run", side_effect=subprocess.TimeoutExpired("test", 45)):
        report = run_self_test(Path(__file__).parents[1])
    assert "could not finish" in report
