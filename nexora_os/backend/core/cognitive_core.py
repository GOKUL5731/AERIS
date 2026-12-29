"""Central Cognitive Core orchestration runtime."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from ..agents import AgentRegistry, AgentSpec, StableAgentRuntime
from ..knowledge import KnowledgeEngine
from ..memory import CognitiveMemory
from ..models import ModelRouter
from ..nlp import NLPPipeline
from ..planning import GoalManager
from ..response import ResponseContextBuilder
from ..vision import VisionPipeline
from ..voice import NaturalVoiceLoop, VoiceRuntime
from ..workflows import WorkflowEngine
from ..skills import SkillRegistry
from .debug_log import DebugLogger
from .event_bus import EventBus
from .llm import OllamaClient


class CognitiveCoreRuntime:
    """Implements perceive->understand->remember->reason->plan->execute->verify->reflect->learn loop."""

    def __init__(self, root: Path, bus: EventBus | None = None) -> None:
        self.root = Path(root)
        self.bus = bus or EventBus()
        self.log = DebugLogger("cognitive_core")
        self.llm = OllamaClient()
        
        from .state_machine import StateMachine, AERISState
        self.state = StateMachine(self.bus)
        self.state.transition(AERISState.STARTING)
        
        self.nlp = NLPPipeline(self.bus)
        self.voice = VoiceRuntime(self.bus)
        self.agents = StableAgentRuntime(self.bus, self.nlp, self.voice)
        self.agent_registry = AgentRegistry(self.bus)
        self.workflow_engine = WorkflowEngine(self.bus, self.agent_registry)
        self.memory = CognitiveMemory(self.root / "data" / "cognitive_memory.db", self.bus)
        self.knowledge = KnowledgeEngine(self.root / "data" / "knowledge.db", self.bus)
        self.skills = SkillRegistry(self.root / "skills")
        self.skills.load()
        self.router = ModelRouter(self.bus)
        self.goals = GoalManager(self.bus)
        self.responses = ResponseContextBuilder(self.bus, memory=None)
        self.vision = VisionPipeline(self.bus)
        self.voice_loop = NaturalVoiceLoop(self.bus, self.voice, self.nlp)
        self.agents.start()
        self.log.started(root=str(self.root))
        self.bus.publish("cognitive_core.started", {"root": str(self.root)}, source="cognitive_core")
        self.state.transition(AERISState.IDLE)

    def process(self, session_id: str, text: str, *, source: str = "text") -> dict[str, Any]:
        from .state_machine import AERISState
        self.state.transition(AERISState.LISTENING if source == "voice" else AERISState.UNDERSTANDING)
        
        started = time.perf_counter()

        perceive = {"source": source, "text": text, "timestamp": time.time()}
        self.bus.publish("cognitive.perceive", perceive, source="cognitive_core")

        understood = self.nlp.parse(text).to_dict()
        matched_skills = self.skills.search(text)
        understood["matched_skills"] = matched_skills
        self.bus.publish("cognitive.understand", understood, source="cognitive_core")
        self.bus.publish(
            "cognitive.skills",
            {"query": text, "matched_skill_ids": [skill["id"] for skill in matched_skills]},
            source="cognitive_core",
        )
        
        self.state.transition(AERISState.RECALLING)
        self.memory.store(
            memory_type="working",
            session_id=session_id,
            title="Incoming user request",
            content=text,
            metadata={"language": understood.get("language"), "intent": understood.get("intent")},
            confidence=0.9,
        )

        self.state.transition(AERISState.THINKING)

        model_decision = self.router.route(
            task_type=self._task_type(understood),
            requires_vision=understood.get("intent") == "camera.start",
            requires_low_latency=source == "voice",
        ).to_dict()
        self.bus.publish("cognitive.reason", model_decision, source="cognitive_core")

        self.state.transition(AERISState.PLANNING)
        plan = self.goals.create_plan(text, understood).to_dict()
        self.bus.publish("cognitive.plan", plan, source="cognitive_core")

        self.state.transition(AERISState.EXECUTING)
        execution = self._execute(understood, text, plan)
        self.bus.publish("cognitive.execute", execution, source="cognitive_core")

        self.state.transition(AERISState.VERIFYING)
        verification = self._verify(execution)
        self.bus.publish("cognitive.verify", verification, source="cognitive_core")

        self.state.transition(AERISState.OBSERVING)
        reflection = self._reflect(understood, execution, verification)
        self.bus.publish("cognitive.reflect", reflection, source="cognitive_core")

        self.state.transition(AERISState.LEARNING)
        learning = self._learn(session_id, text, understood, execution, verification)
        self.bus.publish("cognitive.learn", learning, source="cognitive_core")

        response_context = self.responses.build(session_id, text, understood)
        result = {
            "perceive": perceive,
            "understand": understood,
            "skills": matched_skills,
            "remember": {"memory_type": "working", "stored": True},
            "reason": model_decision,
            "plan": plan,
            "execute": execution,
            "verify": verification,
            "reflect": reflection,
            "learn": learning,
            "response_context": response_context,
            "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        self.log.response(intent=understood.get("intent"), latency_ms=result["latency_ms"])
        
        # Determine end state
        if execution.get("status") in ["error", "failed"]:
            self.state.transition(AERISState.ERROR)
        elif execution.get("status") == "degraded":
            self.state.transition(AERISState.DEGRADED)
        else:
            self.state.transition(AERISState.SUCCESS)
            
        time.sleep(0.5) # Brief pause before returning to IDLE
        self.state.transition(AERISState.IDLE)
        
        return result

    def run_multimodal_cycle(self, session_id: str, *, interruption_rms: float | None = None) -> dict[str, Any]:
        """Run one continuous multimodal cycle using the natural voice loop."""
        started = time.perf_counter()
        activation = self.voice_loop.activate() if not self.voice_loop.listening else {"ok": True, "state": "listening"}
        cycle = self.voice_loop.step(respond_with_tts=False)
        interruption: dict[str, Any] = {"ok": True, "interrupted": False}
        if interruption_rms is not None:
            interruption = self.voice_loop.on_audio_level(interruption_rms)

        recognized_text = str(cycle.get("recognized_text", "")).strip()
        if not cycle.get("ok") or not cycle.get("speech_detected") or not recognized_text:
            payload = {
                "ok": bool(cycle.get("ok")),
                "mode": "listening",
                "activation": activation,
                "cycle": cycle,
                "interruption": interruption,
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
            }
            self.bus.publish("cognitive.multimodal.cycle", payload, source="cognitive_core")
            return payload

        processing = self.process(session_id=session_id, text=recognized_text, source="voice")
        payload = {
            "ok": True,
            "mode": "processed",
            "activation": activation,
            "cycle": cycle,
            "interruption": interruption,
            "processing": processing,
            "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        self.bus.publish("cognitive.multimodal.cycle", payload, source="cognitive_core")
        return payload

    def shutdown(self) -> dict[str, Any]:
        agents = self.agents.shutdown()
        voice_loop = self.voice_loop.shutdown()
        self.memory.close()
        self.knowledge.close()
        self.bus.publish("cognitive_core.shutdown", {"ok": True}, source="cognitive_core")
        return {"ok": True, "agents": agents, "voice_loop": voice_loop}

    def _task_type(self, understood: dict[str, Any]) -> str:
        intent = str(understood.get("intent", "conversation.answer"))
        if intent in {"app.open", "camera.start", "workflow.run", "agent.create"}:
            return "automation"
        if intent in {"weather.query", "conversation.answer"}:
            return "general_reasoning"
        return "analysis"

    def _execute(self, understood: dict[str, Any], text: str, plan: dict[str, Any]) -> dict[str, Any]:
        intent = str(understood.get("intent", ""))
        
        # Action intents use the model-backed command planner. Learning and
        # perception requests stay in their dedicated pipelines.
        command_intents = {
            "app.open",
            "app.close",
            "computer.action",
            "system.install",
            "system.control",
            "code.generate",
            "general.task",
        }
        use_command_processor = intent in command_intents and not text.lower().strip().startswith("learn ")
        try:
            if not use_command_processor:
                raise LookupError("dedicated_pipeline")
            from .command_processor import CommandProcessor
            from .action_executor import ActionExecutor
            from ..computer.app_manager import ApplicationManager
            from ..computer.window_manager import WindowManager
            from ..computer.mouse import MouseController
            from ..computer.keyboard import KeyboardController
            
            app_mgr = ApplicationManager()
            win_mgr = WindowManager()
            mouse_ctrl = MouseController()
            kb_ctrl = KeyboardController()
            
            executor = ActionExecutor(app_mgr, win_mgr, mouse_ctrl, kb_ctrl)
            cmd_processor = CommandProcessor(self.nlp, app_mgr, win_mgr, executor, self.llm)
            
            # Use session default for now
            res = cmd_processor.process(text, "default")
            if res.get("status") in ["success", "failed"]:
                return {"status": "ok" if res["status"] == "success" else "error", "mode": "command_processor", "result": res}
        except LookupError as e:
            if str(e) != "dedicated_pipeline":
                self.log.error(f"CommandProcessor routing error: {e}")
        except Exception as e:
            self.log.error(f"CommandProcessor error: {e}")

        # Fallback to old behavior
        if intent == "agent.create":
            spec = self._build_agent_spec(text)
            created = self.agent_registry.create_agent(spec)
            agent_result = self.agent_registry.run_agent(created["agent_id"], {"project": "current project"})
            return {"status": "ok" if agent_result.get("ok") else "failed", "mode": "agent_create", "result": {"created": created, "execution": agent_result}}
        if intent == "workflow.run":
            workflow = self.workflow_engine.create_from_text(text)
            registered = self.workflow_engine.register_workflow(workflow)
            executed = self.workflow_engine.execute_workflow(workflow.workflow_id, {"text": text})
            return {"status": "ok" if executed.get("ok") else "failed", "mode": "workflow", "result": {"registered": registered, "execution": executed}}
        if str(understood.get("intent", "")).startswith("vision"):
            vision_result = self.vision.analyze_current_view(
                intent_hint=str(understood.get("intent", "")),
                enable_ocr=understood.get("intent") == "vision.ocr",
            )
            return {"status": "ok", "mode": "vision", "result": vision_result}
        if plan.get("complexity") == "simple":
            runtime_result = self.agents.run(text)
            return {"status": "ok", "mode": "direct", "result": runtime_result}
        return {
            "status": "queued",
            "mode": "multi-step",
            "result": {"summary": "Complex task accepted for agent/workflow orchestration."},
        }

    @staticmethod
    def _verify(execution: dict[str, Any]) -> dict[str, Any]:
        if execution["status"] == "ok":
            return {"ok": True, "verification": "Execution returned success status."}
        return {"ok": execution["status"] == "queued", "verification": "Task queued for asynchronous execution."}

    @staticmethod
    def _reflect(understood: dict[str, Any], execution: dict[str, Any], verification: dict[str, Any]) -> dict[str, Any]:
        return {
            "intent": understood.get("intent"),
            "outcome": execution["status"],
            "verified": verification.get("ok", False),
            "next_action": "store_experience_and_continue",
        }

    def _learn(
        self,
        session_id: str,
        text: str,
        understood: dict[str, Any],
        execution: dict[str, Any],
        verification: dict[str, Any],
    ) -> dict[str, Any]:
        intent = str(understood.get("intent", "conversation.answer"))
        self.memory.store(
            memory_type="experience",
            session_id=session_id,
            title=f"Execution outcome: {intent}",
            content=execution["status"],
            metadata={"verified": verification.get("ok", False), "intent": intent},
            confidence=0.75,
        )

        lowered = text.lower().strip()
        if lowered.startswith("learn "):
            topic = text[6:].strip() or "general"
            concept_id = self.knowledge.store_concept(
                topic=topic.title(),
                concept=topic,
                summary=f"Learning request captured for topic '{topic}'.",
                source="user_request",
                confidence=0.6,
                provenance="conversation_intent",
            )
            return {"knowledge_captured": True, "topic": topic, "concept_id": concept_id}
        return {"knowledge_captured": False}

    @staticmethod
    def _build_agent_spec(text: str) -> AgentSpec:
        lowered = text.lower()
        monitor_project = "monitor" in lowered and "project" in lowered
        objective = "Monitor project health and report issues." if monitor_project else "Execute user-assigned specialized objective."
        capabilities = ["project.monitor", "status.report"] if monitor_project else ["task.execute"]
        tools = ["filesystem.read", "terminal.read"] if monitor_project else ["memory.read"]
        return AgentSpec(
            name="ProjectMonitorAgent" if monitor_project else "DynamicAgent",
            objective=objective,
            capabilities=capabilities,
            tools=tools,
            memory_access=["project", "experience"],
            triggers=["manual", "schedule.daily"] if monitor_project else ["manual"],
            permissions=["read", "execute"],
            model="assistant-general",
            testing_requirements=["unit-check", "dry-run"],
        )


__all__ = ["CognitiveCoreRuntime"]
