"""Collect legacy scenarios without silently running hardware or desktop actions."""
import asyncio
import importlib
import inspect

import pytest


SUITES = {
    "test_backend_integration": "TestBackendIntegration",
    "test_integration_automation": "TestAutomationIntegration",
    "test_integration_vision": "TestVisionIntegration",
    "test_integration_voice": "TestVoiceIntegration",
    "test_performance": "TestPerformance",
}
SAFE = {
    "test_automation_engine_initialization", "test_automation_engine_status",
    "test_automation_list_actions", "test_system_status_action", "test_time_action",
    "test_vision_engine_initialization", "test_vision_engine_health",
    "test_voice_engine_initialization", "test_voice_engine_health", "test_language_detection",
}


def scenarios():
    for module_name, class_name in SUITES.items():
        suite = getattr(importlib.import_module(f"nexora_os.tests.{module_name}"), class_name)
        for name, method in vars(suite).items():
            if name.startswith("test_") and callable(method):
                marks = []
                if name not in SAFE:
                    reason = "Requires separate live backend, hardware, side-effect, or benchmark acceptance; not a passing unit check"
                    marks = [pytest.mark.skip(reason=reason)]
                yield pytest.param(suite, name, id=f"{module_name}.{name}", marks=marks)


@pytest.mark.parametrize("suite,name", list(scenarios()))
def test_legacy_contract(suite, name, tmp_path):
    runner = suite()
    runner.root = tmp_path
    result = getattr(runner, name)()
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    assert result is True, runner.results
    assert runner.results and all(row["passed"] is True for row in runner.results)
