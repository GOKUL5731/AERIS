import pytest
import json

from nexora_os.backend.computer import ComputerUseAgent
from nexora_os.backend.computer.intent import ComputerIntentInterpreter


@pytest.mark.parametrize(
    ("goal", "expected"),
    [
        ("Open File Explorer and bring its window to the foreground.", "explorer"),
        ("launch Microsoft Paint then draw a flower", "paint"),
        ("Focus Windows Settings and show the display page", "settings"),
        ("Start Task Manager", "task manager"),
    ],
)
def test_application_extraction_stops_before_follow_up_action(goal, expected):
    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()))
    assert agent._extract_app(goal) == expected
    assert ComputerIntentInterpreter._extract_app(goal) == expected


@pytest.mark.asyncio
async def test_repeated_goals_do_not_nest_execution_history_in_observations():
    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()))
    sizes = []
    for _ in range(18):
        result = await agent.run_goal("open notepad")
        sizes.append(len(json.dumps(result)))
        for observation in agent.session.observations:
            assert "evidence" not in (observation.get("current_task") or {})
    assert sizes[-1] < 300_000
    assert sizes[-1] < sizes[11] * 2


class FakeDesktop:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.window_title = "AERIS Test"

    def execute(self, action: str, params: dict) -> dict:
        self.calls.append((action, params))
        if action == "list_windows":
            return {
                "ok": True,
                "windows": [
                    {
                        "handle": 1,
                        "title": self.window_title,
                        "process_name": "notepad.exe",
                        "pid": 123,
                        "focused": True,
                        "visible": True,
                    }
                ],
            }
        if action == "list_monitors":
            return {"ok": True, "monitors": [{"id": "DISPLAY1", "width": 1920, "height": 1080}]}
        if action == "launch_app":
            self.window_title = str(params.get("app_name") or "App")
            return {
                "ok": True,
                "verification": {"verified": True, "window_detected": True},
                "observation": {"window": {"found": True}},
            }
        if action == "type_text":
            return {"ok": True, "verification": {"content_verified": True, "method": "test_editor_readback"}}
        if action == "evaluate_calculator_expression":
            return {"ok": True, "verification": {"verified": True, "method": "calculator_display_readback"}}
        if action == "select_first_profile":
            return {"ok": True, "verification": {"verified": True, "method": "observed_profile_picker_disappeared"}}
        if action == "focus_window":
            return {"ok": True, "verification": {"focused_after": True}, "window": {"title": params.get("title_contains")}}
        return {"ok": False, "error": action}


@pytest.mark.asyncio
async def test_recovery_cannot_replace_failed_typing_with_successful_launch():
    class FailingEditor(FakeDesktop):
        def execute(self, action, params):
            if action in {"type_text", "focus_window"}:
                self.calls.append((action, params))
                return {"ok": False, "input_sent": False, "error": "Target unavailable"}
            return super().execute(action, params)
    desktop = FailingEditor()
    agent = ComputerUseAgent(FakeConnectors(desktop))
    result = await agent.run_goal("open notepad and type hello")
    assert result["ok"] is False
    assert result["verification"]["verified"] is False
    assert result["steps"][-1]["action"]["action"] == "type_text"
    assert len([call for call in desktop.calls if call[0] == "launch_app"]) == 1


def test_recovery_requires_same_action_target_payload_and_postcondition():
    original = {"action": "type_text", "params": {"text": "hello", "app_name": "editor"}, "expected_result": "readback", "connector": "desktop"}
    check = ComputerUseAgent._preserves_step_effect
    assert check(original, {**original, "connector": "alternate"})
    assert not check(original, {**original, "action": "focus_window"})
    assert not check(original, {**original, "params": {"text": "other", "app_name": "editor"}})
    assert not check(original, {**original, "params": {"text": "hello", "app_name": "other"}})
    assert not check(original, {**original, "expected_result": "input dispatched"})


@pytest.mark.asyncio
async def test_literal_payload_cannot_become_visual_or_window_commands():
    desktop = FakeDesktop()
    agent = ComputerUseAgent(FakeConnectors(desktop))
    text = "click maximize choose account canva screen"
    result = await agent.run_goal(f'open notepad and type "{text}"')
    assert result["ok"] is True
    assert [step["action"]["action"] for step in result["steps"]] == ["launch_app", "type_text"]
    assert ("type_text", {"text": text, "app_name": "notepad"}) in desktop.calls


@pytest.mark.asyncio
async def test_missing_cursor_does_not_silently_launch_vscode():
    class MissingCursor(FakeDesktop):
        def execute(self, action, params):
            if action == "launch_app" and params.get("app_name") == "cursor":
                self.calls.append((action, params))
                return {"ok": False, "input_sent": False, "error": "Application not found: cursor"}
            return super().execute(action, params)
    desktop = MissingCursor()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal("open cursor")
    assert result["ok"] is False
    assert result["verification"]["reason"] == "application_substitution_requires_choice"
    assert result["verification"]["suggested_alternative"]["params"]["app_name"] == "vscode"
    assert not any(params.get("app_name") == "vscode" for _, params in desktop.calls)


class RepairingDesktop(FakeDesktop):
    def execute(self, action: str, params: dict) -> dict:
        self.calls.append((action, params))
        if action == "list_windows":
            return {"ok": True, "windows": [{"title": "Notepad", "process_name": "notepad.exe", "pid": 123, "focused": True}]}
        if action == "list_monitors":
            return {"ok": True, "monitors": [{"id": "DISPLAY1"}]}
        if action == "launch_app":
            app_name = str(params.get("app_name") or "")
            if app_name != "notepad":
                return {"ok": False, "error": f"Application not found: {app_name}"}
            return {"ok": True, "verification": {"verified": True, "window_detected": True}, "observation": {"window": {"found": True}}}
        if action == "type_text":
            return {"ok": True, "verification": {"content_verified": True, "method": "test_editor_readback"}}
        return {"ok": False, "error": action}


class FocusThenTypeDesktop(FakeDesktop):
    def __init__(self) -> None:
        super().__init__()
        self.focused = False

    def execute(self, action: str, params: dict) -> dict:
        self.calls.append((action, params))
        if action == "list_windows":
            return {"ok": True, "windows": [{"title": "Notepad", "process_name": "notepad.exe", "pid": 123, "focused": self.focused}]}
        if action == "list_monitors":
            return {"ok": True, "monitors": [{"id": "DISPLAY1"}]}
        if action == "launch_app":
            return {"ok": True, "verification": {"verified": True, "window_detected": True}, "observation": {"window": {"found": True}}}
        if action == "type_text":
            if not self.focused:
                return {"ok": False, "input_sent": False, "error": "focused control unavailable"}
            return {"ok": True, "verification": {"content_verified": True, "method": "test_editor_readback"}}
        if action == "focus_window":
            self.focused = True
            return {"ok": True, "verification": {"focused_after": True}, "window": {"title": params.get("title_contains")}}
        return {"ok": False, "error": action}


class FakeConnectors:
    def __init__(self, desktop: FakeDesktop, browser=None) -> None:
        self.desktop = desktop
        self.browser = browser

    def get(self, name: str):
        if name == "desktop":
            return self.desktop
        if name == "browser":
            return self.browser
        return None


class FakeBrowser:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def execute(self, action: str, params: dict) -> dict:
        self.calls.append((action, params))
        return {"ok": True, "url": params.get("url"), "message": "opened", "verification": {"verified": True, "method": "test_url_readback"}}


class FakeVision:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def screen(self, ocr: bool = True) -> dict:
        self.calls.append({"ocr": ocr})
        return {
            "ok": True,
            "ocr": ocr,
            "summary": "Visible Chrome account chooser or app workspace",
            "controls": [{"name": "Account", "role": "button"}],
        }

    async def act(self, command: str, target: str = "") -> dict:
        self.calls.append({"command": command, "target": target})
        return {"ok": True, "verification": {"verified": True, "method": "test_visible_control_readback"}}


class FakeMemory:
    def __init__(self) -> None:
        self.procedures: list[dict] = []

    def upsert_procedure(self, **kwargs):
        self.procedures.append(kwargs)
        return {"ok": True, "procedure": kwargs}


def test_followup_window_state_uses_an_arbitrary_remembered_application():
    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()))
    agent.session.active_app = "acme editor"
    plan = agent.plan("make it bigger")
    sequence = agent._execution_sequence(plan)
    assert plan["app"] == "acme editor"
    assert [step["action"] for step in sequence] == ["maximize_window"]
    assert sequence[0]["params"]["title_contains"] == "acme editor"


def test_exact_followup_typing_keeps_context_out_of_document_text():
    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()))
    agent.session.active_app = "notepad"
    plan = agent.plan("type EXACT TEXT")
    assert plan["app"] == "notepad"
    assert plan["type_text"] == "EXACT TEXT"
    assert [step["action"] for step in agent._execution_sequence(plan)] == ["focus_window", "type_text"]


@pytest.mark.asyncio
async def test_generic_app_selection_uses_screen_grounded_action() -> None:
    vision = FakeVision()
    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()), vision=vision)

    result = await agent.run_goal("select the first visible profile")

    assert result["ok"] is True
    assert [step["action"]["action"] for step in result["steps"]] == ["observe_screen", "visual_autonomous"]
    assert {"command": "select the first visible profile", "target": ""} in vision.calls


@pytest.mark.asyncio
async def test_uncertain_visual_click_does_not_replan_into_success() -> None:
    class UncertainVision(FakeVision):
        async def act(self, command: str, target: str = "") -> dict:
            return {"ok": False, "input_sent": True, "verification": {"verified": False, "screen_changed": True}}

    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()), vision=UncertainVision())
    result = await agent.run_goal("select the first visible profile")

    assert result["ok"] is False
    assert result["status"] == "FAILED"
    assert result["steps"][-1]["action"]["action"] == "visual_autonomous"
    assert result["verification"]["verified"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("input_state", [None, True, "false", 0])
async def test_typing_with_uncertain_dispatch_is_never_repeated(input_state):
    class UncertainDesktop(FakeDesktop):
        def execute(self, action, params):
            if action == "type_text":
                self.calls.append((action, params))
                return {"ok": False, "input_sent": input_state, "verification": {"content_verified": False}}
            return super().execute(action, params)
    desktop = UncertainDesktop()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal("open notepad and type hello")
    assert result["ok"] is False
    assert result["verification"]["verified"] is False
    assert sum(action == "type_text" for action, _ in desktop.calls) == 1
    assert not any(action == "focus_window" for action, _ in desktop.calls)


@pytest.mark.asyncio
async def test_step_limit_is_not_success():
    desktop = FakeDesktop()
    agent = ComputerUseAgent(FakeConnectors(desktop))
    result = await agent.run_goal("open notepad and type hello", max_steps=1)
    assert result["ok"] is False
    assert result["status"] == "STEP_LIMIT"
    assert result["verification"]["verified"] is False
    assert not any(action == "type_text" for action, _ in desktop.calls)


@pytest.mark.asyncio
async def test_topic_generation_without_model_does_not_launch_or_type():
    desktop = FakeDesktop()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal("open notepad and write about planets")
    assert result["status"] == "MODEL_REQUIRED"
    assert result["verification"]["verified"] is False
    assert not any(action in {"type_text", "launch_app", "focus_window"} for action, _ in desktop.calls)
    assert result["plan"]["type_text"] == ""


@pytest.mark.asyncio
async def test_async_provider_content_is_typed_only_with_readback():
    desktop = FakeDesktop()
    requests = []
    async def generate(request):
        requests.append(request)
        return "Generated fixture paragraph."
    agent = ComputerUseAgent(FakeConnectors(desktop), content_generator=generate)
    result = await agent.run_goal("open notepad and write about planets")
    assert requests == ["about planets"]
    assert result["ok"] is True
    assert result["verification"]["verified"] is True
    assert ("type_text", {"text": "Generated fixture paragraph.", "app_name": "notepad"}) in desktop.calls


@pytest.mark.asyncio
async def test_failed_async_generation_performs_no_desktop_action():
    desktop = FakeDesktop()
    async def generate(request):
        raise RuntimeError("Quota exhausted")
    result = await ComputerUseAgent(FakeConnectors(desktop), content_generator=generate).run_goal("open notepad and write about planets")
    assert result["status"] == "MODEL_REQUIRED"
    assert not any(action in {"launch_app", "type_text"} for action, _ in desktop.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("action,expected", [("launch_app", ["launch_app"]), ("focus_window", ["focus_window"])])
async def test_provider_interprets_unfamiliar_request_without_ollama(action, expected):
    desktop = FakeDesktop()
    async def interpret(goal):
        return {"app": "notepad", "action": action, "confidence": 0.9, "protected": False}
    result = await ComputerUseAgent(FakeConnectors(desktop), intent_generator=interpret).run_goal("Bring up my simple text editor please")
    assert result["ok"] is True
    assert [step["action"]["action"] for step in result["steps"]] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("proposal", [{"app": "cmd.exe", "action": "launch_app", "confidence": 0.9},
    {"app": "notepad & calc", "action": "launch_app", "confidence": 0.9},
    {"app": "notepad", "action": "shell", "confidence": 0.9},
    {"app": "notepad", "action": "launch_app", "confidence": float('nan')},
    {"app": "notepad", "action": "launch_app", "confidence": True}])
async def test_invalid_provider_intent_never_dispatches(proposal):
    desktop = FakeDesktop()
    async def interpret(goal): return proposal
    result = await ComputerUseAgent(FakeConnectors(desktop), intent_generator=interpret).run_goal("Bring up my simple text editor please")
    assert result["ok"] is False
    assert not any(action in {"launch_app", "focus_window", "type_text"} for action, _ in desktop.calls)


@pytest.mark.parametrize("ok,verified,step_verified", [(True, False, True), ("true", True, True), (True, True, False)])
def test_unverified_results_never_become_procedure_candidates(ok, verified, step_verified):
    memory = FakeMemory()
    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()), memory=memory)
    agent._record({"ok": ok, "verification": {"verified": verified}, "steps": [
        {"action": {"action": "type_text", "connector": "desktop", "params": {"text": "PRIVATE"}},
         "verification": {"verified": step_verified, "method": "readback"}}
    ]})
    assert memory.procedures == []


@pytest.mark.asyncio
async def test_quoted_topic_is_literal_text_and_works_without_model():
    desktop = FakeDesktop()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal('open notepad and type "about planets"')
    assert result["ok"] is True
    assert ("type_text", {"text": "about planets", "app_name": "notepad"}) in desktop.calls


class FakeLLM:
    def ready(self) -> bool:
        return True

    def generate(self, prompt: str, system: str = "", json_format: bool = False, model: str | None = None):
        if json_format:
            return {
                "ok": True,
                "json": {
                    "intent": "write a useful paragraph in notepad",
                    "app": "notepad",
                    "action": "launch_and_type",
                    "content_request": "about neural networks",
                    "direct_text": "",
                    "protected": False,
                    "confidence": 0.91,
                    "reason": "The user wants Notepad opened and content written.",
                },
            }
        return {"ok": True, "message": "Neural networks are computing systems inspired by connected nodes that learn patterns from data."}


@pytest.mark.asyncio
async def test_observe_builds_world_state_from_desktop_connector() -> None:
    desktop = FakeDesktop()
    agent = ComputerUseAgent(FakeConnectors(desktop))

    world = await agent.observe()

    assert world["active_window"]["title"] == "AERIS Test"
    assert world["last_observation"]["channels"] == ["windows_uia", "monitors"]


def test_plan_scores_app_launch_and_marks_protected_goals() -> None:
    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()))

    plan = agent.plan("open notepad and type hello")
    no_and_plan = agent.plan("open notepad type about you")
    write_plan = agent.plan("open notepad and write about python")
    description_plan = agent.plan("open notepad write discription of python")
    protected = agent.plan("submit this application")

    assert plan["selected"]["action"] == "launch_app"
    assert plan["app"] == "notepad"
    assert plan["type_text"] == "hello"
    assert no_and_plan["app"] == "notepad"
    assert no_and_plan["blocked_reason"] == "MODEL_REQUIRED"
    assert write_plan["app"] == "notepad"
    assert write_plan["type_text"] == ""
    assert write_plan["blocked_reason"] == "MODEL_REQUIRED"
    assert description_plan["app"] == "notepad"
    assert description_plan["blocked_reason"] == "MODEL_REQUIRED"
    assert protected["protected"] is True


def test_plan_uses_llm_intent_before_fallback_rules() -> None:
    agent = ComputerUseAgent(FakeConnectors(FakeDesktop()), llm=FakeLLM())

    plan = agent.plan("please do the thing we discussed in the simple text editor")

    assert plan["understood_intent"]["source"] == "llm"
    assert plan["app"] == "notepad"
    assert "Neural networks are computing systems" in plan["type_text"]
    assert [candidate["action"] for candidate in plan["candidates"]] == ["launch_app", "type_text"]


@pytest.mark.asyncio
async def test_run_goal_executes_launch_then_type_with_verification() -> None:
    desktop = FakeDesktop()
    memory = FakeMemory()
    agent = ComputerUseAgent(FakeConnectors(desktop), memory=memory)

    result = await agent.run_goal("open notepad and type hello")

    assert result["ok"] is True
    assert result["status"] == "DONE"
    assert [step["action"]["action"] for step in result["steps"]] == ["launch_app", "type_text"]
    assert ("launch_app", {"app_name": "notepad", "wait_seconds": 6.0}) in desktop.calls
    assert ("type_text", {"text": "hello", "app_name": "notepad"}) in desktop.calls
    assert memory.procedures
    assert memory.procedures[0]["tags"] == ["computer_use", "observed_candidate", "shadow_only"]
    assert memory.procedures[0]["confidence"] == 0.0
    assert "hello" not in str(memory.procedures)


@pytest.mark.asyncio
async def test_protected_goal_requires_confirmation_before_execution() -> None:
    desktop = FakeDesktop()
    agent = ComputerUseAgent(FakeConnectors(desktop))

    result = await agent.run_goal("send email to boss")

    assert result["ok"] is False
    assert result["status"] == "READY_TO_EXECUTE"
    assert not any(call[0] in {"launch_app", "type_text"} for call in desktop.calls)


@pytest.mark.asyncio
async def test_failed_app_launch_repairs_app_name_and_retries() -> None:
    desktop = RepairingDesktop()
    agent = ComputerUseAgent(FakeConnectors(desktop))
    bad_plan = {
        "goal": "open notepad and write about python",
        "protected": False,
        "app": "notepad and write about python",
        "type_text": "python text",
        "candidates": [
            {
                "action": "launch_app",
                "connector": "desktop",
                "params": {"app_name": "notepad and write about python", "wait_seconds": 6.0},
                "expected_result": "bad app launches",
            },
            {
                "action": "type_text",
                "connector": "desktop",
                "params": {"text": "python text", "app_name": "notepad"},
                "expected_result": "text typed",
            },
        ],
        "selected": None,
    }
    agent.plan = lambda goal: bad_plan

    result = await agent.run_goal("open notepad and write about python")

    assert result["ok"] is True
    assert ("launch_app", {"app_name": "notepad and write about python", "wait_seconds": 6.0}) in desktop.calls
    assert ("launch_app", {"app_name": "notepad", "wait_seconds": 6.0}) in desktop.calls
    assert result["steps"][0]["action"]["action"] == "recover"


@pytest.mark.asyncio
async def test_failed_type_focuses_window_and_retries() -> None:
    desktop = FocusThenTypeDesktop()
    agent = ComputerUseAgent(FakeConnectors(desktop))

    result = await agent.run_goal("open notepad and type hello")

    assert result["ok"] is True
    assert any(call[0] == "focus_window" for call in desktop.calls)
    type_calls = [call for call in desktop.calls if call[0] == "type_text"]
    assert len(type_calls) == 2


@pytest.mark.asyncio
async def test_continuation_uses_active_application_session() -> None:
    desktop = FakeDesktop()
    vision = FakeVision()
    agent = ComputerUseAgent(FakeConnectors(desktop), vision=vision)

    opened = await agent.run_goal("open chrome", max_steps=3)
    followup = await agent.run_goal("choose that account", max_steps=3)

    assert opened["session"]["active_app"] == "chrome"
    assert followup["plan"]["app"] == "chrome"
    assert any(step["action"]["action"] == "observe_screen" for step in followup["steps"])
    assert vision.calls


@pytest.mark.asyncio
async def test_canva_design_is_not_replaced_with_typing_a_paraphrase() -> None:
    desktop = FakeDesktop()
    browser = FakeBrowser()
    vision = FakeVision()
    agent = ComputerUseAgent(FakeConnectors(desktop, browser), vision=vision)

    result = await agent.run_goal("open canva and design a product poster", max_steps=5)

    assert result["ok"] is False
    assert result["status"] == "WORKFLOW_REQUIRED"
    assert browser.calls == []
    assert not any(action == "type_text" for action, _ in desktop.calls)
    assert result["plan"]["type_text"] == ""


@pytest.mark.asyncio
async def test_coding_bug_fix_requires_more_than_launch_and_typing() -> None:
    desktop = RepairingDesktop()
    browser = FakeBrowser()
    vision = FakeVision()
    agent = ComputerUseAgent(FakeConnectors(desktop, browser), vision=vision)

    result = await agent.run_goal("open my coding agents and work on the payment bug", max_steps=5)

    assert result["session"]["active_app"] == "coding_agents"
    assert result["status"] == "WORKFLOW_REQUIRED"
    assert result["verification"]["verified"] is False
    assert browser.calls == []
    assert result["plan"]["type_text"] == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("goal", ["draw a circle in Paint", "export a PDF in Word", "open an editor then edit my document"])
async def test_unsupported_output_workflow_never_succeeds_from_launch_only(goal):
    desktop = FakeDesktop()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal(goal)
    assert result["status"] == "WORKFLOW_REQUIRED"
    assert result["ok"] is False
    assert result["verification"]["verified"] is False
    assert all(action in {"list_windows", "list_monitors"} for action, _ in desktop.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("goal,expression", [
    ("calculate 40+80 in calculator", "40+80"),
    ("open calculator and calculate 67 plus 85 divided by 7", "67+85/7"),
])
async def test_calculator_expression_requires_calculator_display_readback(goal, expression):
    desktop = FakeDesktop()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal(goal)
    assert result["ok"] is True
    assert [step["action"]["action"] for step in result["steps"]] == ["launch_app", "evaluate_calculator_expression"]
    assert ("evaluate_calculator_expression", {"expression": expression, "app_name": "calculator"}) in desktop.calls


@pytest.mark.asyncio
async def test_first_chrome_profile_uses_the_profile_picker_verifier_not_generic_clicking():
    desktop = FakeDesktop()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal("choose the first Chrome profile")
    assert result["ok"] is True
    assert [step["action"]["action"] for step in result["steps"]] == ["select_first_profile"]
    assert ("select_first_profile", {"app_name": "chrome", "ordinal": 1}) in desktop.calls


@pytest.mark.asyncio
async def test_closing_an_application_requires_confirmation_before_input():
    desktop = FakeDesktop()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal("close calculator")
    assert result["status"] == "READY_TO_EXECUTE"
    assert desktop.calls == [("list_windows", {}), ("list_monitors", {})]


@pytest.mark.asyncio
async def test_literal_text_with_workflow_words_remains_literal_typing():
    desktop = FakeDesktop()
    result = await ComputerUseAgent(FakeConnectors(desktop)).run_goal('open notepad and type "design and calculate"')
    assert result["ok"] is True
    assert ("type_text", {"text": "design and calculate", "app_name": "notepad"}) in desktop.calls
