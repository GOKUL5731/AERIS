import asyncio
from pathlib import Path

from nexora_os.backend.core.runtime import NexoraRuntime


def test_process_creates_file_with_verified_side_effect(tmp_path: Path):
    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            result = await runtime.process(
                'Create a file called test.py containing print("hello from regression")',
                {"speak": False},
            )
            if result.get("type") == "confirmation_required":
                result = await runtime.confirm(result["task_id"], True)
        finally:
            await runtime.shutdown()
        return result

    result = asyncio.run(run())
    target = tmp_path / "test.py"

    assert result["ok"] is True
    assert target.exists()
    assert target.read_text(encoding="utf-8") == 'print("hello from regression")\n'
    assert result["permission_checked"] is True
    assert result["verification"]["exists"] is True
    assert result["verification"]["is_file"] is True
    assert result["verification"]["content_matches"] is True


def test_filesystem_connector_blocks_paths_outside_runtime_root(tmp_path: Path):
    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            connector = runtime.connector_manager.get("filesystem")
            return connector.execute(
                "write_file",
                {
                    "path": str(tmp_path.parent / "outside-jarvis-regression.txt"),
                    "content": "blocked",
                },
            )
        finally:
            await runtime.shutdown()

    result = asyncio.run(run())
    assert result["ok"] is False
    assert "outside allowed project root" in result["error"]


def test_runtime_remembers_created_file_for_followup_open(tmp_path: Path, monkeypatch):
    opened: list[str] = []

    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            monkeypatch.setattr("nexora_os.backend.core.runtime.os.startfile", lambda path: opened.append(str(path)))
            created = await runtime.process(
                'Create a file called gokul.txt containing hello',
                {"speak": False, "session_id": "followup"},
            )
            if created.get("type") == "confirmation_required":
                created = await runtime.confirm(created["task_id"], True)
            summary = await runtime.process(
                "what did we do",
                {"speak": False, "session_id": "followup"},
            )
            opened_result = await runtime.process(
                "open the created file",
                {"speak": False, "session_id": "followup"},
            )
        finally:
            await runtime.shutdown()
        return created, summary, opened_result

    created, summary, opened_result = asyncio.run(run())

    target = tmp_path / "gokul.txt"
    assert created["ok"] is True
    assert target.exists()
    assert summary["ok"] is True
    assert "Create a file called gokul.txt" in summary["message"]
    assert opened_result["ok"] is True
    assert opened == [str(target)]


def test_runtime_opens_chatgpt_and_types_without_ui_action_failure(tmp_path: Path):
    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            browser = runtime.connector_manager.get("browser")
            original_execute = browser.execute

            def fake_browser_execute(action, params):
                if action == "open_url":
                    return {"ok": True, "url": params["url"], "message": f"Opened {params['url']}"}
                return original_execute(action, params)

            browser.execute = fake_browser_execute
            runtime.automation._type_text_keyboard_fallback = lambda text: {"ok": True}
            compact = await runtime.process(
                "open chatgpt and type hi",
                {"speak": False, "session_id": "chatgpt"},
            )
            spaced = await runtime.process(
                "open chat gpt and type hi",
                {"speak": False, "session_id": "chatgpt"},
            )
            return compact, spaced
        finally:
            await runtime.shutdown()

    compact, spaced = asyncio.run(run())

    for result in (compact, spaced):
        assert result["ok"] is True
        assert result["url"] == "https://chatgpt.com"
        assert result["typed_text"] == "hi"
        assert result["verification"]["typed_text_sent"] is True
        assert "execute_ui_action" not in result["message"]


def test_runtime_routes_notepad_write_goal_to_computer_agent(tmp_path: Path):
    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            desktop = runtime.connector_manager.get("desktop")
            runtime.computer.intent.llm = None
            async def generated_content(request):
                return "Python routing fixture text."
            runtime.computer.content_generator = generated_content

            def fake_desktop_execute(action, params):
                if action == "list_windows":
                    return {"ok": True, "windows": [{"title": "Notepad", "process_name": "notepad.exe", "pid": 1, "focused": True}]}
                if action == "list_monitors":
                    return {"ok": True, "monitors": [{"id": "DISPLAY1"}]}
                if action == "launch_app":
                    return {"ok": True, "verification": {"verified": True, "window_detected": True}, "observation": {"window": {"found": True}}}
                if action == "type_text":
                    return {"ok": True, "verification": {"content_verified": True, "method": "test_editor_readback"}, "text": params["text"], "app_name": params["app_name"]}
                return {"ok": False, "error": action}

            desktop.execute = fake_desktop_execute
            result = await runtime.process(
                "open notepad and write about python",
                {"speak": False, "session_id": "notepad-regression"},
            )
            return result
        finally:
            await runtime.shutdown()

    result = asyncio.run(run())

    assert result["ok"] is True
    assert result["status"] == "DONE"
    assert [step["action"]["action"] for step in result["steps"]] == ["launch_app", "type_text"]
    assert "python" in result["steps"][1]["action"]["params"]["text"].lower()
    assert "execute_ui_action" not in result["message"]


def test_execute_command_routes_notepad_description_goal_to_computer_agent(tmp_path: Path):
    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            runtime.computer.intent.llm = None
            async def generated_content(request):
                return "Python routing fixture text."
            runtime.computer.content_generator = generated_content
            desktop = runtime.connector_manager.get("desktop")

            def fake_desktop_execute(action, params):
                if action == "list_windows":
                    return {"ok": True, "windows": [{"title": "Notepad", "process_name": "notepad.exe", "pid": 1, "focused": True}]}
                if action == "list_monitors":
                    return {"ok": True, "monitors": [{"id": "DISPLAY1"}]}
                if action == "launch_app":
                    return {"ok": True, "verification": {"verified": True, "window_detected": True}, "observation": {"window": {"found": True}}}
                if action == "type_text":
                    return {"ok": True, "verification": {"content_verified": True, "method": "test_editor_readback"}, "text": params["text"], "app_name": params["app_name"]}
                return {"ok": False, "error": action}

            desktop.execute = fake_desktop_execute
            return await runtime._execute_command(
                "open notepad write discription of python",
                {"speak": False},
            )
        finally:
            await runtime.shutdown()

    result = asyncio.run(run())

    assert result["ok"] is True
    assert result["status"] == "DONE"
    assert [step["action"]["action"] for step in result["steps"]] == ["launch_app", "type_text"]
    assert "python" in result["steps"][1]["action"]["params"]["text"].lower()


def test_brain_ui_action_failure_self_heals_to_computer_agent(tmp_path: Path, monkeypatch):
    async def run():
        runtime = NexoraRuntime(tmp_path)
        await runtime.start()
        try:
            runtime.computer.intent.llm = None
            async def generated_content(request):
                return "Python routing fixture text."
            runtime.computer.content_generator = generated_content
            desktop = runtime.connector_manager.get("desktop")

            def fake_desktop_execute(action, params):
                if action == "list_windows":
                    return {"ok": True, "windows": [{"title": "Notepad", "process_name": "notepad.exe", "pid": 1, "focused": True}]}
                if action == "list_monitors":
                    return {"ok": True, "monitors": [{"id": "DISPLAY1"}]}
                if action == "launch_app":
                    return {"ok": True, "verification": {"verified": True, "window_detected": True}, "observation": {"window": {"found": True}}}
                if action == "type_text":
                    return {"ok": True, "verification": {"content_verified": True, "method": "test_editor_readback"}, "text": params["text"], "app_name": params["app_name"]}
                return {"ok": False, "error": action}

            async def fake_process_request(*args, **kwargs):
                return {
                    "ok": False,
                    "type": "error",
                    "message": "Failed on action: execute_ui_action - Error: Application not found: notepad and write about python details",
                }

            desktop.execute = fake_desktop_execute
            monkeypatch.setattr(runtime.brain, "process_request", fake_process_request)
            return await runtime._process_with_brain(
                "open notepad and write about python details",
                {"speak": False},
                "self-heal",
            )
        finally:
            await runtime.shutdown()

    result = asyncio.run(run())

    assert result["ok"] is True
    assert result["self_healed"] is True
    assert "Application not found" in result["original_error"]
    assert [step["action"]["action"] for step in result["steps"]] == ["launch_app", "type_text"]
