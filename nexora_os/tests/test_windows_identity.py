from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from nexora_os.backend.computer.windows_identity import query_process_package, observed_hosted_scope
from nexora_os.backend.computer.application_profiles import ApplicationProfiles


def kernel(application="Example.Package!App", package="Example.Package_1.0.0_x64"):
    def reader(value):
        def read(handle, length, buffer):
            if buffer is None:
                length._obj.value = len(value) + 1
                return 122
            buffer.value = value
            return 0
        return Mock(side_effect=read)
    return SimpleNamespace(OpenProcess=Mock(return_value=77), CloseHandle=Mock(return_value=True),
                           GetApplicationUserModelId=reader(application), GetPackageFullName=reader(package))


def test_package_query_uses_limited_access_and_closes_handle():
    api = kernel()
    assert query_process_package(42, kernel32=api) == {
        "application": "Example.Package!App", "package": "Example.Package_1.0.0_x64"}
    api.OpenProcess.assert_called_once_with(0x1000, False, 42)
    api.CloseHandle.assert_called_once_with(77)


def test_access_denied_does_not_escalate():
    api = kernel()
    api.OpenProcess.return_value = None
    assert query_process_package(42, kernel32=api) is None
    api.OpenProcess.assert_called_once()
    api.CloseHandle.assert_not_called()


@pytest.mark.parametrize("code,size", [(15703, 0), (122, 100000), (122, 0)])
def test_missing_or_unbounded_identity_is_unavailable(code, size):
    api = kernel()
    def fail(handle, length, buffer):
        length._obj.value = size
        return code
    api.GetApplicationUserModelId.side_effect = fail
    assert query_process_package(42, kernel32=api) is None
    api.CloseHandle.assert_called_once_with(77)


def observation():
    return {"ok": True, "process": "ApplicationFrameHost", "pid": 1, "binary_identity": "a" * 64}, {
        "ok": True, "truncated": False, "controls": [
            {"process_id": 1, "role": "WindowControl"},
            {"process_id": 42, "role": "TextControl"}]}


def test_hosted_scope_and_package_upgrade_separate_profiles(tmp_path):
    window, inspection = observation()
    first = observed_hosted_scope(window, inspection, lookup=lambda pid: {
        "application": "Example.Package!App", "package": "Example.Package_1.0"})
    second = observed_hosted_scope(window, inspection, lookup=lambda pid: {
        "application": "Example.Package!App", "package": "Example.Package_2.0"})
    assert first["hosted_application_id"] == second["hosted_application_id"]
    assert first["hosted_binary_identity"] != second["hosted_binary_identity"]
    assert "Example" not in str(first)
    profiles = ApplicationProfiles(tmp_path / "profiles.db")
    assert profiles.observe({**window, **first}, inspection)["application_id"] != profiles.observe(
        {**window, **second}, inspection)["application_id"]
    profiles.close()


@pytest.mark.parametrize("change", ["partial", "no_children", "denied", "mixed", "many"])
def test_unproven_hosted_scope_is_not_guessed(change):
    window, inspection = observation()
    lookup = lambda pid: {"application": "Example!App", "package": "Example_1.0"}
    if change == "partial": inspection["truncated"] = True
    if change == "no_children": inspection["controls"] = [{"process_id": 1}]
    if change == "denied": lookup = lambda pid: None
    if change == "mixed":
        inspection["controls"].append({"process_id": 43})
        lookup = lambda pid: {"application": str(pid), "package": str(pid)}
    if change == "many": inspection["controls"] = [{"process_id": pid} for pid in range(2, 20)]
    assert observed_hosted_scope(window, inspection, lookup=lookup) is None
