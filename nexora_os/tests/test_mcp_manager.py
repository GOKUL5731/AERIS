import asyncio
from pathlib import Path
import sys

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import mcp, presence, live_skills


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp, "PLUGIN", tmp_path/"marker")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"data.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:False)


def say(text,remote=False):
    return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=text))["reply"]


def test_real_stdio_and_legacy_grants():
    mcp.PLUGIN.write_text("memory_status",encoding="ascii")
    assert [t["name"] for t in mcp.MCPManager(None).get_all_tools()] == ["memory_status"]
    assert "disabled" in say("Run diagnostics tool disk_status")
    assert "RAM" in say("Run diagnostics plugin")
    assert "CPU" not in say("Run diagnostics tool cpu_status")
    assert mcp.inventory()[0]["tools"][0]["schema"]["type"]=="object"
    assert "enabled" in mcp.manage("enable diagnostics cpu_status")
    assert "CPU" in say("Run diagnostics tool cpu_status")
    assert "disabled" in say("Disable diagnostics plugin")
    assert "Stopped" in say("Run diagnostics plugin")
    assert "updated" in mcp.manage("update diagnostics")
    assert not mcp.inventory()[0]["enabled"]
    assert mcp.read("diagnostics")["tools"] == ["cpu_status","memory_status"]


def test_grant_denied_and_remote():
    assert "memory_status" in say("Show MCP tools")
    assert "declined" in say("Install GitHub plugin")
    assert not mcp.path("github").exists()
    with pytest.raises(HTTPException) as e:
        say("Install diagnostics plugin",True)
    assert e.value.status_code==403


def test_config_cannot_supply_command_or_grant_unknown_tool():
    mcp.PLUGIN.write_text('{"tools":["execute"],"enabled":true,"command":"cmd"}')
    assert "Stopped" in mcp.manage("run diagnostics execute")
    assert "Stopped" in mcp.manage("enable diagnostics")
    assert not mcp.inventory()[0]["enabled"]


def test_changed_script_fails_before_execution(monkeypatch,tmp_path):
    target = tmp_path/"substitute.py"
    target.write_text("raise RuntimeError()")
    monkeypatch.setattr(mcp,"script",lambda key:target)
    monkeypatch.setattr(mcp,"exchange",lambda *_:pytest.fail())
    assert "does not match" in mcp.manage("install diagnostics")
    assert not mcp.PLUGIN.exists()


def test_timeout_and_failed_install(monkeypatch):
    async def unavailable(*args):
        raise asyncio.TimeoutError()
    monkeypatch.setattr(mcp,"exchange",unavailable)
    assert "timed out" in mcp.manage("install github")
    assert not mcp.path("github").exists()
    mcp.PLUGIN.write_text("memory_status")
    assert "timed out" in mcp.manage("run diagnostics")
    assert mcp.inventory()[0]["status"] == "ERROR"
    assert "disabled" in mcp.manage("remove diagnostics")


def test_external_approval_input_and_configuration(monkeypatch):
    assert "verified" in mcp.manage("install github")
    assert "declined" in say("Run GitHub tool repository_info fastapi/fastapi")
    assert "declined" in say("Set GitHub timeout 30")
    assert "20" in str(mcp.read("github")["timeout"])
    monkeypatch.setattr(mcp,"exchange",lambda *_:pytest.fail())
    for value in ("https://example.org","a/..","b/c/d","user/token?password=x"):
        assert "Stopped" in mcp.manage("run github repository_info "+value)
    assert "Stopped" in mcp.manage("run github unknown")
    assert "Stopped" in mcp.manage("timeout github 1")
    assert "30" in mcp.manage("timeout github 30")
    assert mcp.read("github")["timeout"]==30


def test_stop_before_install_commit():
    def stop():
        raise HTTPException(423)
    with pytest.raises(HTTPException):
        mcp.manage("install diagnostics",stop)
    assert not mcp.PLUGIN.exists()
