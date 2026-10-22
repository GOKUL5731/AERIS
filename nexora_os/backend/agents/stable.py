"""Three-agent runtime for stabilization: planner, workflow, voice."""

from __future__ import annotations

import subprocess
import time
from abc import ABC, abstractmethod
from typing import Any

from ..core import DebugLogger, Event, EventBus
from ..nlp import NLPPipeline
from ..voice import VoiceRuntime


class StableAgent(ABC):
    """Lifecycle contract every agent must pass before expansion."""

    name = "agent"

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.log = DebugLogger(f"agent.{self.name}")
        self.started_at = 0.0
        self.events_processed = 0
        self.status = "created"

    def start(self) -> dict[str, Any]:
        self.started_at = time.time()
        self.status = "running"
        payload = self.health()
        self.bus.publish(f"agent.{self.name}.started", payload, source=self.name)
        self.log.started(**payload)
        return payload

    @abstractmethod
    def task(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Run one agent task."""

    def event(self, event: Event) -> None:
        self.events_processed += 1
        self.log.received(topic=event.topic, source=event.source)

    def shutdown(self) -> dict[str, Any]:
        self.status = "stopped"
        payload = self.health()
        self.bus.publish(f"agent.{self.name}.shutdown", payload, source=self.name)
        self.log.event("module_shutdown", **payload)
        return payload

    def health(self) -> dict[str, Any]:
        return {
            "module": self.name,
            "alive": self.status == "running",
            "status": self.status,
            "latency": 0,
            "memory": 0,
            "events_processed": self.events_processed,
        }


class PlannerAgent(StableAgent):
    name = "planner"

    def __init__(self, bus: EventBus, nlp: NLPPipeline) -> None:
        super().__init__(bus)
        self.nlp = nlp

    def task(self, payload: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        text = payload.get("text", "")
        self.log.running(task="plan", text=text)
        parsed = self.nlp.parse(text).to_dict()
        response = {
            "agent": self.name,
            "status": "ok",
            "route": parsed["route"],
            "intent": parsed["intent"],
            "entities": parsed["entities"],
            "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        self.events_processed += 1
        self.bus.publish("agent.planner.response", response, source=self.name)
        self.log.response(**response)
        return response


class VoiceAgent(StableAgent):
    name = "voice"

    def __init__(self, bus: EventBus, voice: VoiceRuntime) -> None:
        super().__init__(bus)
        self.voice = voice

    def task(self, payload: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        mode = payload.get("mode", "speak")
        self.log.running(task="voice", mode=mode)
        if mode == "microphones":
            result = self.voice.list_microphones()
        elif mode == "sample":
            result = self.voice.sample_microphone(seconds=float(payload.get("seconds", 2)))
        elif mode == "stt":
            result = self.voice.recognize_once(seconds=float(payload.get("seconds", 5)), language=payload.get("language", "en-IN"))
        else:
            result = self.voice.speak(payload.get("text", "Hello. Nexora systems online."))
        response = {
            "agent": self.name,
            "status": "ok" if result.get("ok") else "error",
            "result": result,
            "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        self.events_processed += 1
        self.bus.publish("agent.voice.response", response, source=self.name)
        self.log.response(status=response["status"], latency_ms=response["latency_ms"])
        return response


class WorkflowAgent(StableAgent):
    name = "workflow"

    APP_COMMANDS = {
        "chrome": ["cmd", "/c", "start", "", "chrome"],
        "spotify": ["cmd", "/c", "start", "", "spotify:"],
        "notepad": ["notepad"],
        "calculator": ["calc"],
        "settings": ["cmd", "/c", "start", "", "ms-settings:"],
    }

    def task(self, payload: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        intent = payload.get("intent", "")
        entities = payload.get("entities", {})
        self.log.running(task="workflow", intent=intent, entities=entities)
        try:
            if intent == "app.open":
                result = self._open_app(str(entities.get("app", "")))
            elif intent == "camera.start":
                self.bus.publish("workflow.camera.requested", {"action": "start_camera"}, source=self.name)
                result = {"ok": True, "action": "start_camera"}
            else:
                result = {"ok": True, "action": "noop", "reason": "workflow accepted for later execution"}
            response = {
                "agent": self.name,
                "status": "ok" if result.get("ok") else "error",
                "result": result,
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
            }
        except Exception as exc:
            response = {
                "agent": self.name,
                "status": "error",
                "error": str(exc),
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
            }
            self.log.error(exc, intent=intent)
        self.events_processed += 1
        self.bus.publish("agent.workflow.response", response, source=self.name)
        self.log.response(status=response["status"], latency_ms=response["latency_ms"])
        return response

    def _open_app(self, app: str) -> dict[str, Any]:
        command = self.APP_COMMANDS.get(app)
        if not command:
            return {"ok": False, "error": f"Unsupported app: {app}"}
        subprocess.Popen(command)
        return {"ok": True, "action": "app_open", "app": app}


class StableAgentRuntime:
    """Owns only PlannerAgent, WorkflowAgent, and VoiceAgent."""

    def __init__(self, bus: EventBus, nlp: NLPPipeline, voice: VoiceRuntime) -> None:
        self.bus = bus
        self.agents: dict[str, StableAgent] = {
            "planner": PlannerAgent(bus, nlp),
            "workflow": WorkflowAgent(bus),
            "voice": VoiceAgent(bus, voice),
        }
        self.log = DebugLogger("agents")
        self.bus.subscribe("agent.*", self._on_agent_event)

    def start(self) -> dict[str, Any]:
        payload = {"agents": {name: agent.start() for name, agent in self.agents.items()}}
        self.bus.publish("agents.started", payload, source="agents")
        self.log.started(active_agents=list(self.agents))
        return payload

    def run(self, text: str) -> dict[str, Any]:
        planner = self.agents["planner"].task({"text": text})
        route = planner.get("route", "planner")
        if route == "voice":
            response = self.agents["voice"].task({"mode": "speak", "text": text})
        elif route == "workflow":
            response = self.agents["workflow"].task(
                {"intent": planner.get("intent"), "entities": planner.get("entities", {})}
            )
        else:
            response = planner
        result = {"planner": planner, "response": response}
        self.bus.publish("agents.task.completed", result, source="agents")
        return result

    def shutdown(self) -> dict[str, Any]:
        payload = {"agents": {name: agent.shutdown() for name, agent in self.agents.items()}}
        self.bus.publish("agents.shutdown", payload, source="agents")
        return payload

    def health(self) -> list[dict[str, Any]]:
        return [agent.health() for agent in self.agents.values()]

    def _on_agent_event(self, event: Event) -> None:
        for agent in self.agents.values():
            agent.event(event)


__all__ = ["PlannerAgent", "StableAgentRuntime", "VoiceAgent", "WorkflowAgent"]
