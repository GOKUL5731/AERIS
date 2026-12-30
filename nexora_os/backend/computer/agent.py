from __future__ import annotations

import re
import asyncio
import time
import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any

from .decision import CandidateAction, DecisionEngine
from .intent import ComputerIntentInterpreter, extract_application_name
from .world_model import TaskState, WindowState, WorldState


PROTECTED_PATTERNS = (
    r"\bsubmit\b",
    r"\bsend\s+(email|message|application|post)\b",
    r"\bbuy\b",
    r"\bpurchase\b",
    r"\bdelete\b",
    r"\bremove\b",
    r"\bclose\b",
    r"\binstall\b",
    r"\badmin\b",
    r"\bpay\b",
)


@dataclass(slots=True)
class DesktopWorkSession:
    """Continuing desktop mission state shared across user turns."""

    session_id: str = "default"
    active_app: str = ""
    active_goal: str = ""
    active_window_title: str = ""
    pending_steps: list[dict[str, Any]] = field(default_factory=list)
    completed_steps: list[dict[str, Any]] = field(default_factory=list)
    failed_steps: list[dict[str, Any]] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)

    def update(self, **changes: Any) -> None:
        for key, value in changes.items():
            if hasattr(self, key):
                setattr(self, key, value)
        self.updated_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ComputerUseAgent:
    """Observe → decide → act → verify layer for desktop application work.

    This is deliberately capability-first. It uses deterministic connector
    actions when available, then falls back to weaker methods only when needed.
    Raw coordinate clicking is not selected unless a future visual-grounding
    adapter explicitly proposes it.
    """

    def __init__(
        self,
        connector_manager: Any,
        vision: Any | None = None,
        bus: Any | None = None,
        memory: Any | None = None,
        llm: Any | None = None,
        content_generator: Any | None = None,
        intent_generator: Any | None = None,
        illustration_generator: Any | None = None,
    ) -> None:
        self.connectors = connector_manager
        self.vision = vision
        self.bus = bus
        self.memory = memory
        self.intent = ComputerIntentInterpreter(llm)
        self.content_generator = content_generator
        self.intent_generator = intent_generator
        self.illustration_generator = illustration_generator
        self.decision = DecisionEngine()
        self.world = WorldState()
        self.history: list[dict[str, Any]] = []
        self.session = DesktopWorkSession()

    async def observe(self, include_screen: bool = False) -> dict[str, Any]:
        desktop = self.connectors.get("desktop") if self.connectors else None
        windows: list[WindowState] = []
        monitors: list[dict[str, Any]] = []
        observation: dict[str, Any] = {"channels": []}

        if desktop:
            list_windows = await asyncio.to_thread(desktop.execute, "list_windows", {})
            if list_windows.get("ok"):
                windows = [WindowState.from_raw(row) for row in list_windows.get("windows", [])]
                observation["channels"].append("windows_uia")
            list_monitors = await asyncio.to_thread(desktop.execute, "list_monitors", {})
            if list_monitors.get("ok"):
                monitors = list_monitors.get("monitors", [])
                observation["channels"].append("monitors")

        if include_screen and self.vision:
            try:
                observe=getattr(self.vision,"observe_screen",None) or self.vision.screen
                screen = await observe(ocr=True)
                if screen.get("ok"):
                    observation["screen"] = screen
                    observation["channels"].append("screen_ocr")
                else:
                    observation["screen_error"]=screen.get("error") or "Screen unavailable"
            except Exception as exc:
                observation["screen_error"] = str(exc)

        active = next((window for window in windows if window.focused), None)
        self.world.windows = windows
        self.world.monitors = monitors
        self.world.active_window = active
        self.world.last_observation = observation
        self.world.updated_at = time.time()
        if active:
            self.session.update(active_window_title=active.title)
        self.session.observations.append(self.world.observation_dict())
        self.session.observations = self.session.observations[-12:]
        return self.world.observation_dict()

    def plan(self, goal: str, *, generated_content: str | None = None, understood_intent: dict[str, Any] | None = None) -> dict[str, Any]:
        goal = str(goal or "").strip()
        contextual_goal = self._contextualize_goal(goal)
        protected = self._is_protected(goal)
        is_inspect_goal = bool(re.search(r'\b(see|look|inspect|view|analyze|check|watch)\b', goal, re.I))
        if not protected and not is_inspect_goal and re.search(r'\b(draw|illustrate|sketch)\b', goal, re.I) and re.search(r'\bpaint\b', goal, re.I):
            action = {'action': 'create_illustration', 'connector': 'illustration', 'params': {'goal': goal},
                      'expected_result': 'A colored drawing made with native Paint strokes is visible on a separate canvas.', 'permission_level': 2}
            return {'goal': goal, 'raw_goal': goal, 'understood_intent': {'action': 'create_illustration'},
                    'protected': False, 'app': 'paint', 'type_text': '', 'blocked_reason': '' if self.illustration_generator else 'WORKFLOW_REQUIRED',
                    'subtasks': [], 'candidates': [action], 'selected': action, 'session': self.session.to_dict()}
        observed_app = self._extract_app(goal) or (self.session.active_app if self._is_continuation(goal) else '')
        if (observed_app == "chrome"
                and re.search(r"\b(?:choose|select)\s+(?:the\s+)?first(?:\s+(?:chrome|google))?\s+(?:account|profile)\b", goal, re.I)
                and not protected):
            action = {
                "action": "select_first_profile", "connector": "desktop", "params": {"app_name": "chrome", "ordinal": 1},
                "expected_result": "The first observed Chrome profile picker card is selected and the picker disappears.", "permission_level": 2,
            }
            return {"goal": contextual_goal, "raw_goal": goal, "understood_intent": {"action": "select_first_profile"},
                    "protected": False, "app": "chrome", "type_text": "", "blocked_reason": "",
                    "subtasks": [], "candidates": [action], "selected": action, "session": self.session.to_dict()}
        instruction = re.split(r'\b(?:type|write)\s+', goal, maxsplit=1, flags=re.I)[0]
        ui_request = re.search(r'\b(click|select|choose|press|tap|navigate|switch|toggle|expand|collapse|close)\b', instruction, re.I)
        if observed_app and ui_request and not protected:
            return self._visual_plan(goal, observed_app)
        if not protected and re.search(r'\bnew\s+tab\b', goal, re.I) and ('notepad' in goal.casefold() or self.session.active_app == 'notepad'):
            action = {'action': 'new_tab', 'connector': 'desktop', 'params': {'app_name': 'notepad'},
                      'expected_result': 'Notepad tab count increases by one.', 'permission_level': 2}
            actions = [action]
            if not any('notepad' in window.title.casefold() for window in self.world.windows):
                actions.insert(0, {'action': 'launch_app', 'connector': 'desktop', 'params': {'app_name': 'notepad'},
                                   'expected_result': 'Notepad has a verified foreground window.', 'permission_level': 2})
            return {'goal': goal, 'raw_goal': goal, 'understood_intent': {'action': 'new_tab'},
                    'protected': False, 'app': 'notepad', 'type_text': '', 'blocked_reason': '',
                    'subtasks': [], 'candidates': actions, 'selected': action, 'session': self.session.to_dict()}
        understood = understood_intent if understood_intent is not None else self.intent.interpret(goal, {**self.world.observation_dict(), "active_application": self.session.active_app})
        protected = protected or bool(understood.get("protected"))
        app_name = self._normalize_app(str(understood.get("app") or self._extract_app(contextual_goal)
                                          or (self.session.active_app if self._is_continuation(goal) else "")))
        calculator_expression = self._extract_calculator_expression(goal) if app_name == "calculator" else ""
        if calculator_expression and not protected:
            action = {
                "action": "evaluate_calculator_expression",
                "connector": "desktop",
                "params": {"expression": calculator_expression, "app_name": "calculator"},
                "expected_result": f"Calculator visibly displays the result of {calculator_expression}.",
                "permission_level": 1,
            }
            launch = {
                "action": "launch_app", "connector": "desktop", "params": {"app_name": "calculator", "wait_seconds": 6.0},
                "expected_result": "calculator has a verified foreground window.", "permission_level": 2,
            }
            return {"goal": contextual_goal, "raw_goal": goal, "understood_intent": {"action": "evaluate_calculator_expression"},
                    "protected": False, "app": "calculator", "type_text": "", "blocked_reason": "",
                    "subtasks": [], "candidates": [launch, action], "selected": action, "session": self.session.to_dict()}
        if app_name and understood.get('action') == 'ui_action' and not protected:
            return self._visual_plan(goal, app_name)
        direct_text = str(understood.get("direct_text") or "")
        content_request = str(understood.get("content_request") or "")
        text = (direct_text or (generated_content if generated_content is not None else self.intent.expand_content(content_request))) if content_request else (
            direct_text or self._extract_type_text(goal))
        blocked_reason = "MODEL_REQUIRED" if content_request and not text else ""
        # Opening an application or typing a paraphrase is not proof of the
        # requested calculation, design, edit, or exported artifact.
        operation_prefix = re.split(r"\b(?:type|write)\s+", goal, maxsplit=1, flags=re.I)[0]
        if re.search(r"(?:^|\band\s+|\bthen\s+)(?:design|draw|calculate|compute|export|edit|create|work\s+on|do)\b",
                     operation_prefix, flags=re.I):
            blocked_reason = "WORKFLOW_REQUIRED"
        candidate_goal = "focus " + app_name if understood.get("source") == "provider" and understood.get("action") in {"focus_window", "type_text"} else contextual_goal
        candidates = self._candidate_actions(candidate_goal, app_name, text, protected)
        if understood.get("source") == "provider":
            allowed = {"launch_app": {"launch_app"}, "focus_window": {"focus_window"},
                       "type_text": {"focus_window", "type_text"}, "launch_and_type": {"launch_app", "type_text"}}
            candidates = [candidate for candidate in candidates if candidate.action in allowed.get(understood["action"], set())]
        ranked = [candidate.to_dict() for candidate in self.decision.rank(candidates)]
        selected = self.decision.choose(candidates)
        subtasks = self._subtasks(contextual_goal, app_name, text)
        return {
            "goal": contextual_goal,
            "raw_goal": goal,
            "understood_intent": understood,
            "protected": protected,
            "app": app_name,
            "type_text": text,
            "blocked_reason": blocked_reason,
            "subtasks": subtasks,
            "candidates": ranked,
            "selected": selected.to_dict() if selected else None,
            "session": self.session.to_dict(),
        }

    def _visual_plan(self, goal, application):
        action = {'action': 'visual_autonomous', 'connector': 'vision', 'params': {'command': goal, 'target': application},
                  'expected_result': 'The requested UI transition is independently observed.', 'permission_level': 2}
        observe = {'action': 'observe_screen', 'connector': 'vision', 'params': {'ocr': True, 'app_name': application},
                   'expected_result': 'Fresh screen evidence is available.', 'permission_level': 1}
        focus = {'action': 'focus_window', 'connector': 'desktop', 'params': {'title_contains': application},
                 'expected_result': 'The requested window is verified in the foreground.', 'permission_level': 2}
        return {'goal': goal, 'raw_goal': goal, 'understood_intent': {'action': 'visual_autonomous'},
                'protected': False, 'app': application, 'type_text': '', 'blocked_reason': '',
                'subtasks': [], 'candidates': [focus, observe, action], 'selected': action, 'session': self.session.to_dict()}

    async def run_goal(self, goal: str, *, confirmed: bool = False, max_steps: int = 5,
                       resume_actions: list[dict[str, Any]] | None = None,
                       reference_image_path: str | None = None) -> dict[str, Any]:
        task = TaskState(goal=goal)
        self.world.current_task = task
        await self.observe(include_screen=False)
        plan = await asyncio.to_thread(self.plan, goal)
        if resume_actions is None and self.intent_generator and not plan.get("protected") and plan.get("understood_intent", {}).get("action") == "unknown":
            try:
                proposal = await self.intent_generator(goal)
                understood = self.intent.accept_provider_intent(proposal, goal)
                if understood:
                    plan = self.plan(goal, generated_content="", understood_intent=understood)
            except Exception:
                pass
        if resume_actions is None and plan.get("blocked_reason") == "MODEL_REQUIRED" and self.content_generator and not plan.get("protected"):
            try:
                generated = await self.content_generator(str(plan.get("understood_intent", {}).get("content_request") or ""))
                if isinstance(generated, str) and generated.strip():
                    plan = self.plan(goal, generated_content=generated.strip()[:1200], understood_intent=plan["understood_intent"])
            except Exception:
                # A provider failure cannot become permission to type placeholder text.
                pass
        self.session.update(
            active_goal=plan["goal"],
            active_app=plan.get("app") or self.session.active_app,
            pending_steps=plan.get("subtasks", []),
        )
        task.record("planned", {"plan": plan})

        if plan.get("blocked_reason") and resume_actions is None:
            result = {"ok": False, "status": plan["blocked_reason"],
                      "message": ("This operation needs an application workflow with an independently checked result. No application action was performed."
                                  if plan["blocked_reason"] == "WORKFLOW_REQUIRED" else
                                  "Content generation requires a working model. No application action was performed."),
                      "task": task.to_dict(), "plan": plan, "verification": {"verified": False},
                      "session": self.session.to_dict()}
            self._record(result)
            return result

        if plan["protected"] and not confirmed:
            task.status = "READY_TO_EXECUTE"
            result = {
                "ok": False,
                "status": "READY_TO_EXECUTE",
                "message": "This goal includes a protected action. Review and confirm before execution.",
                "task": task.to_dict(),
                "plan": plan,
                "world": self.world.to_dict(),
                "session": self.session.to_dict(),
            }
            self._record(result)
            return result

        self.reference_image_path = reference_image_path
        sequence = resume_actions if resume_actions is not None else self._execution_sequence(plan)
        if not sequence:
            result = {
                "ok": False,
                "status": "NO_ACTION",
                "message": "No supported computer action matched this goal.",
                "task": task.to_dict(),
                "plan": plan,
                "session": self.session.to_dict(),
            }
            self._record(result)
            return result

        max_steps = max(1, min(int(max_steps or 5), 12))
        checkpoint = getattr(self, "checkpoint", None)
        if checkpoint:
            checkpoint("plan", sequence)
        steps: list[dict[str, Any]] = []
        overall_verified = True
        for index, selected in enumerate(sequence[:max_steps]):
            control_check = getattr(self, "control_check", None)
            if control_check:
                blocker = control_check()
                if blocker:
                    result = {"ok": False, "status": "CANCELLED" if blocker == "GOAL_CANCELLED" else "BLOCKED",
                              "message": blocker, "steps": steps, "task": task.to_dict(),
                              "verification": {"verified": False, "error_type": blocker}, "session": self.session.to_dict()}
                    self._record(result)
                    return result
            if checkpoint:
                checkpoint("before", index)
            action_result = await self._execute_selected(selected)
            task.record("acted", {"action": selected, "result": action_result})
            await self.observe(include_screen=False)
            verification = self._verify(selected, action_result)
            if not verification.get("verified"):
                blocker = control_check() if control_check else None
                recovery = {"ok": False, "error": blocker} if blocker else await self._recover_step(goal, plan, selected, action_result, verification)
                if recovery.get("requires_application_choice"):
                    task.record("recovery_requires_choice", recovery)
                    verification = {**verification, "verified": False,
                                    "reason": "application_substitution_requires_choice",
                                    "suggested_alternative": recovery.get("suggested_alternative")}
                if recovery.get("ok") and recovery.get("action"):
                    task.record("recovered", recovery)
                    selected = recovery["action"]
                    action_result = await self._execute_selected(selected)
                    task.record("acted_after_recovery", {"action": selected, "result": action_result})
                    await self.observe(include_screen=False)
                    verification = self._verify(selected, action_result)
                    steps.append({"action": recovery["recovery_action"], "result": recovery, "verification": {"verified": True, "method": "recovery_planning"}})
            task.record("verified", {"action": selected.get("action"), **verification})
            verified = verification.get("verified") is True
            if checkpoint:
                checkpoint("after", (index, verified))
            overall_verified = overall_verified and verified
            steps.append({"action": selected, "result": action_result, "verification": verification})
            self._update_session_after_step(selected, action_result, verification)
            if not verified:
                break

        # Reaching a step budget is not completion of the remaining plan.
        budget_exhausted = overall_verified and len(sequence) > max_steps
        overall_verified = overall_verified and not budget_exhausted
        task.status = "STEP_LIMIT" if budget_exhausted else "DONE" if overall_verified else "FAILED"
        result = {
            "ok": overall_verified,
            "status": task.status,
            "message": "Step limit reached; remaining actions were not executed." if budget_exhausted else self._message_for_sequence(steps, overall_verified),
            "task": task.to_dict(),
            "plan": plan,
            "steps": steps,
            "action_result": steps[-1]["result"] if steps else {},
            "verification": {"verified": False, "reason": "step_limit"} if budget_exhausted else steps[-1]["verification"] if steps else {"verified": False},
            "world": self.world.to_dict(),
            "session": self.session.to_dict(),
        }
        self._record(result)
        return result

    def status(self) -> dict[str, Any]:
        return {
            "ok": True,
            "world": self.world.to_dict(),
            "history": self.history[-20:],
            "session": self.session.to_dict(),
            "capabilities": [
                "observe_windows",
                "observe_monitors",
                "launch_app",
                "focus_window",
                "type_text",
                "protected_action_gate",
                "score_candidate_actions",
                "action_contracts",
            "procedural_memory_on_success",
            "llm_intent_interpreter",
            "deterministic_fallback_parser",
            "recover_and_retry_failed_steps",
            "continuous_desktop_session",
            "browser_app_url_fallbacks",
            "screen_observation_between_steps",
            "alternate_approach_recovery",
            ],
        }

    def _candidate_actions(self, goal: str, app_name: str, text: str, protected: bool) -> list[CandidateAction]:
        candidates: list[CandidateAction] = []
        instruction = re.split(r"\b(?:type|write)\s+", goal, maxsplit=1, flags=re.I)[0] if text else goal
        lowered = instruction.lower()
        url = self._app_url(app_name, instruction)
        operation = ("maximize_window" if re.search(r"\b(bigger|maximi[sz]e)\b", lowered)
                     else "minimize_window" if re.search(r"\b(smaller|minimi[sz]e)\b", lowered)
                     else "restore_window" if re.search(r"\brestore\b", lowered) else "")
        if operation and app_name:
            candidates.append(CandidateAction(action=operation, connector="desktop",
                params={"title_contains": app_name}, expected_result=f"{app_name} window state matches {operation}",
                reliability=0.9, expected_success=0.9, reversibility=1.0, verification_quality=0.95,
                risk=0.02, cost=0.01, latency=0.01, reason="Verify native window state", permission_level=1))
        if url:
            candidates.append(CandidateAction(
                action="open_url",
                connector="browser",
                params={"url": url},
                reliability=0.84,
                expected_success=0.78,
                reversibility=0.9,
                verification_quality=0.62,
                risk=0.06,
                cost=0.05,
                latency=0.1,
                reason="Open a browser-native application or web workspace.",
                expected_result=f"{url} opens in the browser.",
                permission_level=2,
            ))
        if app_name:
            candidates.append(CandidateAction(
                action="launch_app",
                connector="desktop",
                params={"app_name": app_name, "wait_seconds": 6.0},
                reliability=0.88,
                expected_success=0.86,
                reversibility=0.88,
                verification_quality=0.82,
                risk=0.08,
                cost=0.08,
                latency=0.12,
                reason="Use Windows app discovery/launch and verify process/window.",
                expected_result=f"{app_name} has an observed process or window.",
                permission_level=4,
            ))
        if text:
            candidates.append(CandidateAction(
                action="type_text",
                connector="desktop",
                params={"text": text, "app_name": app_name},
                reliability=0.7,
                expected_success=0.68,
                reversibility=0.45,
                verification_quality=0.38,
                risk=0.18 if not protected else 0.65,
                cost=0.08,
                latency=0.08,
                reason="Keyboard input into focused app; weaker verification than app/window actions.",
                expected_result="Requested text is sent to the active focused control.",
                permission_level=2,
            ))
        continuing_app = app_name and self.session.active_app == app_name and not re.search(r"\b(open|launch|start)\b", lowered)
        if ("focus" in lowered or continuing_app) and app_name:
            candidates.append(CandidateAction(
                action="focus_window",
                connector="desktop",
                params={"title_contains": app_name},
                reliability=0.82,
                expected_success=0.78,
                reversibility=0.95,
                verification_quality=0.85,
                risk=0.04,
                cost=0.04,
                latency=0.06,
                reason="Focus an existing window before other actions.",
                expected_result=f"A window matching {app_name} is focused.",
                permission_level=2,
            ))
        if self._needs_screen_observation(instruction):
            candidates.append(CandidateAction(
                action="observe_screen",
                connector="vision",
                params={"ocr": True, "app_name": app_name},
                reliability=0.74,
                expected_success=0.72,
                reversibility=1.0,
                verification_quality=0.78,
                risk=0.02,
                cost=0.04,
                latency=0.12,
                reason="Observe the real screen before choosing UI targets or account/design controls.",
                expected_result="A fresh screen observation is available for the next action.",
                permission_level=1,
            ))
        if re.search(r"\b(click|select|choose|press|tap)\b", lowered):
            candidates.append(CandidateAction(
                action="visual_autonomous",
                connector="vision",
                params={"command": goal, "target": app_name},
                reliability=0.62,
                expected_success=0.6,
                reversibility=0.5,
                verification_quality=0.8,
                risk=0.18,
                cost=0.1,
                latency=0.2,
                reason="Ground a control in fresh UI Automation and screen OCR before acting.",
                expected_result="The requested control reaches an observed postcondition.",
                permission_level=2,
            ))
        return candidates

    def _execution_sequence(self, plan: dict[str, Any]) -> list[dict[str, Any]]:
        if plan.get("blocked_reason"):
            return []
        candidates = [candidate for candidate in plan.get("candidates", []) if isinstance(candidate, dict)]
        app_name = str(plan.get("app") or "")
        type_text = str(plan.get("type_text") or "")
        sequence: list[dict[str, Any]] = []

        def find(action: str) -> dict[str, Any] | None:
            return next((candidate for candidate in candidates if candidate.get("action") == action), None)

        focus = find("focus_window")
        launch = find("launch_app")
        open_url = find("open_url")
        typing = find("type_text")
        observe = find("observe_screen")
        visual = find("visual_autonomous")
        calculator = find("evaluate_calculator_expression")
        profile = find("select_first_profile")
        window_action = next((find(name) for name in ("maximize_window", "minimize_window", "restore_window") if find(name)), None)
        if find('new_tab'):
            return ([launch] if launch else []) + [find('new_tab')]
        if calculator:
            return ([launch] if launch else []) + [calculator]
        if profile:
            return [profile]
        if window_action:
            return [window_action]
        if open_url:
            sequence.append(open_url)
        if focus:
            sequence.append(focus)
        elif launch and not open_url:
            sequence.append(launch)
        elif launch and self._should_launch_native_after_url(app_name):
            sequence.append(launch)
        if observe:
            sequence.append(observe)
        if visual:
            sequence.append(visual)
        if type_text and typing:
            sequence.append(typing)
        if not sequence and candidates:
            sequence.append(candidates[0])
        if app_name and type_text and launch and typing and len(sequence) == 1:
            sequence.append(typing)
        return sequence

    async def _execute_selected(self, selected: dict[str, Any]) -> dict[str, Any]:
        connector_name = str(selected.get("connector"))
        if connector_name == 'illustration':
            if not self.illustration_generator:
                return {'ok': False, 'error': 'Illustration provider is not configured'}
            return await self.illustration_generator(
                str(selected.get('params', {}).get('goal') or ''),
                getattr(self, 'control_check', None),
                reference_image_path=getattr(self, 'reference_image_path', None),
            )
        if connector_name == "vision":
            if selected.get("action") == "visual_autonomous":
                if self.vision is None or not hasattr(self.vision, "act"):
                    return {"ok": False, "verification": {"verified": False, "reason": "Local visual control is unavailable."}}
                params = selected.get("params") or {}
                return await self.vision.act(str(params.get("command") or ""), str(params.get("target") or ""))
            return await self._observe_screen_action(selected)
        connector = self.connectors.get(connector_name) if self.connectors else None
        if connector is None:
            return {"ok": False, "error": f"Connector unavailable: {selected.get('connector')}"}
        result = await asyncio.to_thread(connector.execute, str(selected.get("action")), dict(selected.get("params") or {}))
        if hasattr(result, "__await__"):
            result = await result
        return result if isinstance(result, dict) else {"ok": bool(result)}

    async def _recover_step(
        self,
        goal: str,
        plan: dict[str, Any],
        selected: dict[str, Any],
        action_result: dict[str, Any],
        verification: dict[str, Any],
    ) -> dict[str, Any]:
        action = str(selected.get("action") or "")
        error = str(action_result.get("error") or action_result.get("message") or "")
        if action in {"visual_autonomous", "type_text"} and action_result.get("input_sent") is not False:
            return {"ok": False, "strategy": "uncertain_side_effect_requires_observation", "error": error}
        if self.bus:
            self.bus.publish(
                "computer.recovery.started",
                {"goal": goal, "action": selected, "error": error, "verification": verification},
                "computer_use_agent",
            )

        if action == "launch_app":
            repaired_app = self._repair_app_name(str(selected.get("params", {}).get("app_name") or ""), goal, error)
            if repaired_app and repaired_app != selected.get("params", {}).get("app_name"):
                repaired = dict(selected)
                repaired["params"] = {**dict(selected.get("params") or {}), "app_name": repaired_app}
                repaired["expected_result"] = f"{repaired_app} has an observed process or window."
                return {
                    "ok": True,
                    "strategy": "repair_app_name_and_retry",
                    "from_app": selected.get("params", {}).get("app_name"),
                    "to_app": repaired_app,
                    "action": repaired,
                    "recovery_action": {
                        "action": "recover",
                        "connector": "computer",
                        "params": {"strategy": "repair_app_name_and_retry", "from": selected.get("params", {}).get("app_name"), "to": repaired_app},
                    },
                }
            fallback = self._fallback_action_for_app(str(selected.get("params", {}).get("app_name") or ""), goal)
            if fallback:
                return {
                    "ok": False,
                    "strategy": "application_choice_required",
                    "requires_application_choice": True,
                    "suggested_alternative": fallback,
                    "error": "The requested application was not opened. A different application or interface requires an explicit choice.",
                }

        if action == "type_text":
            app_name = str(selected.get("params", {}).get("app_name") or plan.get("app") or "")
            if app_name:
                focus_action = {
                    "action": "focus_window",
                    "connector": "desktop",
                    "params": {"title_contains": app_name},
                    "expected_result": f"A window matching {app_name} is focused.",
                    "reason": "Recovery: focus the target app before retrying text input.",
                }
                focus_result = await self._execute_selected(focus_action)
                focus_verification = self._verify(focus_action, focus_result)
                if focus_verification.get("verified"):
                    return {
                        "ok": True,
                        "strategy": "focus_before_retry_type",
                        "focus_result": focus_result,
                        "focus_verification": focus_verification,
                        "action": selected,
                        "recovery_action": {
                            "action": "recover",
                            "connector": "computer",
                            "params": {"strategy": "focus_before_retry_type", "app": app_name},
                        },
                    }

        repaired_plan = self.plan(goal)
        repaired_sequence = self._execution_sequence(repaired_plan)
        if not repaired_plan.get("protected") and not repaired_plan.get("blocked_reason"):
            for repaired in repaired_sequence:
                # A prerequisite is not a replacement for the failed effect.
                if repaired == selected or not self._preserves_step_effect(selected, repaired):
                    continue
                return {
                    "ok": True,
                    "strategy": "replan_and_retry",
                    "plan": repaired_plan,
                    "action": repaired,
                    "recovery_action": {
                        "action": "recover",
                        "connector": "computer",
                        "params": {"strategy": "replan_and_retry"},
                    },
                }

        return {"ok": False, "strategy": "no_safe_recovery", "error": error}

    @staticmethod
    def _preserves_step_effect(original: dict[str, Any], candidate: dict[str, Any]) -> bool:
        return (
            bool(original.get("action"))
            and candidate.get("action") == original.get("action")
            and candidate.get("params") == original.get("params")
            and candidate.get("expected_result") == original.get("expected_result")
        )

    @staticmethod
    def _repair_app_name(app_name: str, goal: str, error: str = "") -> str:
        value = str(app_name or "").strip()
        for marker in (" and type ", " and write ", " type ", " write ", " then type ", " then write "):
            if marker in value.lower():
                index = value.lower().find(marker)
                value = value[:index].strip()
                break
        value = re.sub(r"\b(app|application|window)\b", "", value, flags=re.IGNORECASE).strip()
        if value:
            return value
        match = re.search(r"\b(?:open|launch|start|focus)\s+([a-z0-9 ._-]+)", goal, flags=re.IGNORECASE)
        if match:
            candidate = match.group(1)
            for marker in (" and ", " type ", " write ", " then "):
                if marker in candidate.lower():
                    candidate = candidate[: candidate.lower().find(marker)]
            return candidate.strip()
        not_found = re.search(r"Application not found:\s*(.+)$", error, flags=re.IGNORECASE)
        if not_found:
            return ComputerUseAgent._repair_app_name(not_found.group(1), goal, "")
        return value

    def _verify(self, selected: dict[str, Any], action_result: dict[str, Any]) -> dict[str, Any]:
        action = selected.get("action")
        result_verification = action_result.get("verification") if isinstance(action_result.get("verification"), dict) else {}
        if action == "launch_app":
            verified = action_result.get("ok") is True and result_verification.get("verified") is True
            return {
                "verified": verified,
                "method": "process_or_window_observation",
                "evidence": result_verification or action_result.get("observation", {}),
                "expected_state": selected.get("expected_result"),
                "observed_state": action_result.get("observation") or action_result.get("verification") or {},
                "confidence": 0.92 if verified else 0.25,
            }
        if action == "focus_window":
            return {
                "verified": action_result.get("ok") is True and result_verification.get("focused_after") is True,
                "method": "window_focus_observation",
                "evidence": action_result.get("window", {}),
                "expected_state": selected.get("expected_result"),
                "observed_state": action_result.get("window", {}),
                "confidence": 0.86 if action_result.get("ok") else 0.2,
            }
        if action == "type_text":
            content_verified = result_verification.get("content_verified") is True
            verified = action_result.get("ok") is True and content_verified
            return {
                "verified": verified,
                "method": result_verification.get("method") or "content_readback_required",
                "content_verified": content_verified,
                "note": "" if content_verified else "Text focus/content cannot be guaranteed without an application-specific adapter.",
                "expected_state": selected.get("expected_result"),
                "observed_state": result_verification,
                "confidence": 0.82 if content_verified else (0.55 if action_result.get("ok") else 0.1),
            }
        return {
            "verified": action_result.get("ok") is True and result_verification.get("verified") is True,
            "method": "connector_result",
            "expected_state": selected.get("expected_result"),
            "observed_state": action_result,
            "confidence": 0.5 if action_result.get("ok") else 0.1,
        }

    async def _observe_screen_action(self, selected: dict[str, Any]) -> dict[str, Any]:
        if not self.vision:
            return {
                "ok": False,
                "error": "vision_engine_unavailable",
                "verification": {"verified": False, "method": "screen_observation"},
            }
        try:
            screen = await self.vision.screen(bool(selected.get("params", {}).get("ocr", True)))
            observed = bool(screen.get("ok"))
            return {
                "ok": observed,
                "screen": screen,
                "verification": {"verified": observed, "method": "screen_observation"},
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc), "verification": {"verified": False, "method": "screen_observation"}}

    def _update_session_after_step(self, selected: dict[str, Any], action_result: dict[str, Any], verification: dict[str, Any]) -> None:
        entry = {
            "action": selected,
            "ok": bool(action_result.get("ok")),
            "verification": verification,
            "timestamp": time.time(),
        }
        if verification.get("verified"):
            self.session.completed_steps.append(entry)
            self.session.completed_steps = self.session.completed_steps[-30:]
        else:
            self.session.failed_steps.append(entry)
            self.session.failed_steps = self.session.failed_steps[-30:]
        params = selected.get("params") if isinstance(selected.get("params"), dict) else {}
        app_name = str(params.get("app_name") or self.session.active_app or "")
        if selected.get("action") in {"launch_app", "focus_window", "open_url"} and app_name:
            self.session.update(active_app=self._normalize_app(app_name))
        self.session.pending_steps = self.session.pending_steps[1:] if self.session.pending_steps else []

    def _message_for(self, selected: dict[str, Any], verification: dict[str, Any]) -> str:
        if verification.get("verified"):
            return f"Computer action verified: {selected.get('action')}"
        return f"Computer action was attempted but not verified: {selected.get('action')}"

    def _message_for_sequence(self, steps: list[dict[str, Any]], verified: bool) -> str:
        if not steps:
            return "No computer action was executed."
        actions = " → ".join(str(step.get("action", {}).get("action", "unknown")) for step in steps)
        if verified:
            return f"Computer sequence verified: {actions}"
        if steps[-1].get("verification", {}).get("reason") == "application_substitution_requires_choice":
            alternative = steps[-1]["verification"].get("suggested_alternative", {}).get("params", {})
            target = alternative.get("app_name") or alternative.get("url") or "another interface"
            return f"The requested application was not opened. Available alternative: {target}. It was not opened; choosing it requires your explicit instruction."
        return f"Computer sequence stopped because verification failed: {actions}"

    def _is_protected(self, goal: str) -> bool:
        return any(re.search(pattern, goal, flags=re.IGNORECASE) for pattern in PROTECTED_PATTERNS)

    def _contextualize_goal(self, goal: str) -> str:
        if self._is_continuation(goal) and self.session.active_app and not self._extract_app(goal):
            return f"{goal} in {self.session.active_app}"
        return goal

    @staticmethod
    def _is_continuation(goal: str) -> bool:
        lowered = goal.lower()
        return bool(re.search(r"\b(that|there|it|this|current|same|continue|choose|select)\b", lowered)
                    or re.match(r"^type\s+", lowered))

    def _extract_app(self, goal: str) -> str:
        lowered = goal.lower()
        explicit = re.search(r'^\s*(?:in|inside|using)\s+(.+?)\s+(?:click|select|choose|press|tap|navigate|switch|toggle|expand|collapse|close)\b', goal, re.I)
        if not explicit:
            explicit = re.search(r'^\s*close\s+(?:the\s+)?(.+?)(?:\s+(?:app|application|window))?\s*$', goal, re.I)
        if explicit:
            return self._normalize_app(explicit.group(1).strip())
        return self._normalize_app(extract_application_name(goal))

    def _extract_type_text(self, goal: str) -> str:
        match = re.search(r"\b(?:type|write)\s+(.+)$", goal, flags=re.IGNORECASE)
        if not match:
            return ""
        raw = match.group(1).strip().strip("\"'")
        about = re.match(r"about\s+(.+)$", raw, flags=re.IGNORECASE)
        if about:
            return self.intent.expand_content(raw)
        return raw

    @staticmethod
    def _extract_calculator_expression(goal: str) -> str:
        """Accept a narrowly-defined arithmetic expression for Calculator."""
        normalized = str(goal or "").lower().replace("×", "*").replace("÷", "/")
        normalized = re.sub(r"\bplus\b", "+", normalized)
        normalized = re.sub(r"\bminus\b", "-", normalized)
        normalized = re.sub(r"\b(?:times|multiplied by)\b", "*", normalized)
        normalized = re.sub(r"\b(?:divided by|over)\b", "/", normalized)
        match = re.search(r"(?:calculate|compute|evaluate|solve)?\s*([0-9.()\s+*/-]{3,})", normalized)
        if not match:
            return ""
        expression = re.sub(r"\s+", "", match.group(1))
        if not re.fullmatch(r"[0-9.()+*/-]{3,120}", expression):
            return ""
        return expression

    def _extract_work_instruction(self, goal: str, app_name: str) -> str:
        patterns = [
            r"\b(?:design|create|make)\s+(.+)$",
            r"\bwork\s+on\s+(.+)$",
            r"\bdo\s+(.+)$",
        ]
        for pattern in patterns:
            match = re.search(pattern, goal, flags=re.IGNORECASE)
            if match:
                raw = match.group(1).strip().strip("\"'")
                if raw and raw.lower() not in {"that", "this", "it"}:
                    prefix = "Design" if app_name == "canva" else "Work on"
                    return f"{prefix} {raw}"
        if app_name == "canva" and re.search(r"\bdesign\b", goal, flags=re.IGNORECASE):
            return "Create a clean professional design based on the user's current request."
        return ""

    @staticmethod
    def _normalize_app(app_name: str) -> str:
        value = " ".join(str(app_name or "").lower().strip().split())
        if "coding agent" in value or "code agent" in value:
            return "coding_agents"
        if "canva" in value:
            return "canva"
        if "chrome" in value:
            return "chrome"
        if "cursor" in value:
            return "cursor"
        if "codex" in value:
            return "codex"
        aliases = {
            "google chrome": "chrome",
            "browser": "chrome",
            "visual studio code": "vscode",
            "vs code": "vscode",
            "code": "vscode",
            "coding agent": "coding_agents",
            "coding agents": "coding_agents",
            "code agents": "coding_agents",
            "file explorer": "explorer",
            "windows explorer": "explorer",
            "ms paint": "paint",
            "microsoft paint": "paint",
            "windows settings": "settings",
        }
        return aliases.get(value, value)

    @staticmethod
    def _app_url(app_name: str, goal: str) -> str:
        lowered = goal.lower()
        if app_name == "canva":
            return "https://www.canva.com/"
        if app_name == "codex":
            return "https://chatgpt.com/codex"
        if app_name == "coding_agents":
            return "https://chatgpt.com/codex"
        if "canva" in lowered:
            return "https://www.canva.com/"
        return ""

    @staticmethod
    def _needs_screen_observation(goal: str) -> bool:
        lowered = goal.lower()
        return any(token in lowered for token in ("choose", "select", "account", "design", "canva", "screen", "click", "current"))

    @staticmethod
    def _should_launch_native_after_url(app_name: str) -> bool:
        return app_name in {"coding_agents"}

    def _fallback_action_for_app(self, app_name: str, goal: str) -> dict[str, Any] | None:
        app_name = self._normalize_app(app_name)
        if app_name == "cursor":
            return {
                "action": "launch_app",
                "connector": "desktop",
                "params": {"app_name": "vscode", "wait_seconds": 6.0},
                "expected_result": "VS Code opens as a coding-agent fallback.",
            }
        if app_name in {"canva", "coding_agents", "codex"}:
            url = self._app_url(app_name, goal)
            if url:
                return {
                    "action": "open_url",
                    "connector": "browser",
                    "params": {"url": url},
                    "expected_result": f"{url} opens in the browser.",
                }
        if app_name == "coding_agents":
            return {
                "action": "launch_app",
                "connector": "desktop",
                "params": {"app_name": "vscode", "wait_seconds": 6.0},
                "expected_result": "A coding workspace opens.",
            }
        return None

    def _subtasks(self, goal: str, app_name: str, text: str) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = []
        if app_name:
            steps.append({"kind": "open_or_focus_app", "app": app_name})
        if self._needs_screen_observation(goal):
            steps.append({"kind": "observe_screen", "reason": "choose visible target and verify state"})
        if text:
            steps.append({"kind": "apply_instruction", "text": text})
        if re.search(r"\b(if it fail|if it fails|wrong|another approach|try again|recover)\b", goal, flags=re.IGNORECASE):
            steps.append({"kind": "recover_on_failure", "strategy": "alternate_connector_or_focused_retry"})
        return steps

    def _record(self, result: dict[str, Any]) -> None:
        self.history.append({"timestamp": time.time(), "result": result})
        self.history = self.history[-100:]
        if result.get("ok") is True and result.get("verification", {}).get("verified") is True and self.memory:
            self._store_procedure(result)
        if self.bus:
            self.bus.publish("computer.goal", result, "computer_use_agent")

    def _store_procedure(self, result: dict[str, Any]) -> None:
        try:
            steps = []
            evidence = []
            for step in result.get("steps", []) if isinstance(result.get("steps"), list) else []:
                action = step.get("action", {}) if isinstance(step, dict) else {}
                verification = step.get("verification", {}) if isinstance(step, dict) else {}
                if action.get("action") == "recover":
                    continue
                if verification.get("verified") is not True:
                    return
                name = action.get("action")
                connector = action.get("connector")
                if name not in {"launch_app", "focus_window", "type_text", "maximize_window", "minimize_window", "restore_window", "observe_screen", "open_url", "visual_autonomous", "evaluate_calculator_expression", "select_first_profile"}:
                    return
                if connector not in {"desktop", "browser", "vision"}:
                    return
                method = str(verification.get("method") or "unknown")
                if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", method):
                    method = "unknown"
                steps.append(f"{name} via {connector}; verify with {method}")
                evidence.append({"action": name, "connector": connector, "method": method,
                                 "verified": True, "training_eligible": False, "independently_audited": False})
            if not steps:
                return
            self.memory.upsert_procedure(
                name="computer:candidate:" + hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()[:24],
                description="Observed method sequence; requires fresh targeting and evaluation before reuse.",
                steps=steps,
                validators=["observe_after_action", "verify_expected_state"],
                source_evidence=evidence,
                confidence=0.0,
                tags=["computer_use", "observed_candidate", "shadow_only"],
            )
        except Exception as exc:
            if self.bus:
                self.bus.publish("computer.procedure_store_failed", {"error": str(exc)}, "computer_use_agent")
