import pytest
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from backend.computer.app_adapters.codex import CodexAdapter


@pytest.mark.asyncio
async def test_split_utf8_output_survives_final_drain():
    adapter = CodexAdapter()
    text = "x" * 4095 + "மீரா ✓"
    stream = asyncio.StreamReader()
    stream.feed_data(text.encode()[:4096])
    proc = SimpleNamespace(stdout=stream, returncode=None, communicate=AsyncMock(return_value=(text.encode()[4096:], None)))
    adapter.prompt_process = proc
    assert (await adapter.observe_output())["output"] == "x" * 4095
    proc.returncode = 0
    stream.feed_eof()
    assert (await adapter.observe_output())["output"] == text
    assert (await adapter.observe_output())["output"] == text
    proc.communicate.assert_awaited_once()


@pytest.mark.asyncio
async def test_codex_adapter_requires_real_workspace_before_prompt(monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", lambda _: "C:/codex.exe")
    adapter = CodexAdapter()
    result = await adapter.send_prompt("inspect")
    assert result["ok"] is False
    assert result["error"] == "workspace_not_attached"


def test_codex_cli_capability_is_reported(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: "C:/codex.exe")
    result = CodexAdapter().discover()
    assert result["codex_cli"] is True
    assert result["capabilities"]["send_prompt"] is True


def test_bundled_cli_is_detected_without_path(monkeypatch,tmp_path):
    monkeypatch.setenv("APPDATA",str(tmp_path))
    monkeypatch.setattr("shutil.which",lambda _:None)
    adapter=CodexAdapter()
    monkeypatch.setattr(adapter,"_running",lambda:[])
    binary=tmp_path/"npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x64/bin/codex.exe"
    binary.parent.mkdir(parents=True)
    binary.touch()
    info=adapter.discover()
    assert info["installed"] and not info["running"]
    assert info["capabilities"]["launch"] and info["capabilities"]["send_prompt"]
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("APPDATA")
    assert not adapter.discover()["codex_cli"]
