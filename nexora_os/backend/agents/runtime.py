from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any, Awaitable, Callable

from ..core.event_bus import EventBus
from ..memory.engine import MemoryEngine

log = logging.getLogger("AERIS.agents")


@dataclass(slots=True)
class AgentHealth:
    name: str
    status: str = "idle"
    queued: int = 0
    completed: int = 0
    failed: int = 0
    last_error: str = ""
    last_run_at: float = 0.0


@dataclass(slots=True)
class _Request:
    id: str
    task: dict[str, Any]
    future: asyncio.Future
    deadline: float
    operation: asyncio.Task | None = None
    timer: asyncio.TimerHandle | None = None
    settled: bool = False


class BaseAgent:
    def __init__(self, name: str, bus: EventBus, memory: MemoryEngine, heartbeat_interval: int = 30, task_timeout: int = 60) -> None:
        self.name = name
        self.bus = bus
        self.memory = memory
        self.queue: asyncio.Queue[_Request] = asyncio.Queue()
        self._stopping = False
        self.consecutive_faults = 0
        self.health = AgentHealth(name)
        self._worker: asyncio.Task | None = None
        self._heartbeat_task: asyncio.Task | None = None
        self._heartbeat_interval = heartbeat_interval
        self._task_timeout = task_timeout

    def start(self) -> None:
        if self._stopping:
            return
        if not self._worker or self._worker.done():
            self._worker = asyncio.create_task(self._run(), name=f"agent:{self.name}")
        if not self._heartbeat_task or self._heartbeat_task.done():
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name=f"heartbeat:{self.name}")

    async def stop(self) -> None:
        self._stopping = True
        try:
            active = [t for t in (self._worker, self._heartbeat_task) if t and not t.done()]
            for worker in active:
                worker.cancel()
            while not self.queue.empty():
                item = self.queue.get_nowait()
                try:
                    self._cancel(item, "Agent stopped before execution.")
                finally:
                    self.queue.task_done()
            if active:
                await asyncio.gather(*active, return_exceptions=True)
        finally:
            self.health.status = "stopped"
            self._stopping = False

    async def _heartbeat_loop(self) -> None:
        """Publish periodic heartbeat events for monitoring"""
        while True:
            await asyncio.sleep(self._heartbeat_interval)
            self.bus.publish(
                "agent.heartbeat",
                {
                    "agent": self.name,
                    "status": self.health.status,
                    "queued": self.health.queued,
                    "completed": self.health.completed,
                    "failed": self.health.failed,
                    "last_error": self.health.last_error,
                    "last_run_at": self.health.last_run_at,
                    "timestamp": time.time()
                },
                self.name
            )

    async def submit(self, task: dict[str, Any]) -> dict[str, Any]:
        if self._stopping:
            return {"ok": False, "error": "Agent is stopping."}
        self.start()
        loop = asyncio.get_running_loop()
        item = _Request(uuid.uuid4().hex, task, loop.create_future(), loop.time() + self._task_timeout)
        item.timer = loop.call_at(item.deadline, self._expire, item)
        self.health.queued += 1
        try:
            self.bus.publish("agent.queued", {"agent": self.name, "task_id": item.id}, self.name)
        except Exception:
            self._finish(item, {"ok": False, "error": "Queue event failed. Task did not start."}, fault=True)
        else:
            self.queue.put_nowait(item)
        try:
            return await item.future
        except asyncio.CancelledError:
            self._cancel(item, "Caller cancelled the request.")
            raise

    def _finish(self, item: _Request, result: dict[str, Any], *, fault=False, cancelled=False):
        if item.settled:
            return
        item.settled = True
        if item.timer:
            item.timer.cancel()
        if item.operation is None:
            self.health.queued -= 1
        identity = {"agent": self.name, "task_id": item.id}
        event = dict(identity)
        if cancelled or item.future.cancelled():
            topic = "agent.cancelled"
        elif result.get("ok") is True:
            self.health.completed += 1
            self.consecutive_faults = 0
            self.health.last_error = ""
            topic = "agent.completed"
        else:
            self.health.failed += 1
            self.consecutive_faults = self.consecutive_faults + 1 if fault else 0
            self.health.last_error = str(result.get("error") or result.get("message") or "No success confirmation.")
            result = {**result, "ok": False, "error": self.health.last_error}
            event["error"] = self.health.last_error
            topic = "agent.failed"
        if not item.future.done():
            item.future.set_result({**result, **identity})
        try:
            self.bus.publish(topic, event, self.name)
        except Exception:
            # A terminal event failure must not replay work or strand the next request.
            log.exception("Could not publish %s for %s", topic, self.name)

    def _cancel(self, item, reason):
        if item.settled:
            return
        if item.operation and not item.operation.done():
            item.operation.cancel()
        self._finish(item, {"ok": False, "cancelled": True, "error": reason}, cancelled=True)

    def _expire(self, item):
        if item.settled:
            return
        running = item.operation is not None
        if running and not item.operation.done():
            item.operation.cancel()
        error = ("Task timed out during execution. Its outcome is unverified." if running
                 else "Task timed out in the queue before execution.")
        self._finish(item, {"ok": False, "error": error}, fault=running)

    async def _execute_request(self, item):
        if item.future.done() or self._stopping:
            raise asyncio.CancelledError
        # Delegate handlers do not consume memory. In particular, avoid a
        # blocking database search for each video frame and audio request.
        context = [] if isinstance(self, DelegateAgent) else self.memory.search(str(item.task), 5)
        if asyncio.get_running_loop().time() >= item.deadline:
            self._expire(item)
            return {}
        return await self.execute(item.task, context)

    async def _run(self) -> None:
        while True:
            item = await self.queue.get()
            try:
                if item.future.done():
                    self._cancel(item, "Request withdrawn before execution.")
                    continue
                loop = asyncio.get_running_loop()
                if loop.time() >= item.deadline:
                    self._expire(item)
                    continue
                self.bus.publish("agent.started", {"agent": self.name, "task_id": item.id}, self.name)
                item.operation = asyncio.create_task(self._execute_request(item))
                self.health.queued -= 1
                self.health.status = "running"
                self.health.last_run_at = time.time()
                # Keep this worker serial until the handler's cleanup finishes.
                # Cancellation of a child must not terminate the worker.
                await asyncio.wait({item.operation})
                if item.operation.cancelled():
                    self._cancel(item, "Task cancelled during execution.")
                    continue
                result = item.operation.result()
                if loop.time() >= item.deadline:
                    self._expire(item)
                else:
                    if not isinstance(result, dict):
                        raise TypeError("Agent returned an invalid result")
                    self._finish(item, result)
            except asyncio.CancelledError:
                self._cancel(item, "Agent stopped during execution. Outcome unverified.")
                if item.operation:
                    await asyncio.gather(item.operation, return_exceptions=True)
                raise
            except Exception as exc:
                self._finish(item, {"ok": False, "error": str(exc)}, fault=True)
            finally:
                self.health.status = "idle"
                self.queue.task_done()

    async def execute(self, task: dict[str, Any], context: list[dict[str, Any]]) -> dict[str, Any]:
        return {"ok": True, "message": f"{self.name} accepted the task.", "context_count": len(context)}


class AutonomousAgent(BaseAgent):
    """
    Fully autonomous agent using a ReAct (Reasoning + Acting) loop.
    It thinks, picks a tool, executes it, observes the result,
    and loops until the task is complete or it hits the step limit.
    Errors are automatically fed back to the LLM for self-correction.
    """

    SYSTEM_PROMPT = """You are AERIS, a fully autonomous AI agent. You can accomplish any task by reasoning step-by-step and using tools.

You MUST respond with a JSON object only. No extra text outside the JSON.

Available tools:
- run_command   : Run a shell/PowerShell command. params: {"command": "<cmd>"}
- read_file     : Read a file. params: {"path": "<absolute_path>"}
- write_file    : Write/create a file. params: {"path": "<absolute_path>", "content": "<text>"}
- launch_app    : Open any application by name. params: {"app_name": "<name>"}
- open_url      : Open a URL in the browser. params: {"url": "<url>"}
- search_web    : Search the internet. params: {"query": "<q>"}
- ask_user      : Ask the user a question when stuck. params: {"question": "<q>"}
- complete      : Task is fully done. params: {"result": "<final answer or summary>"}

Response format:
{
  "thought": "<your reasoning about what to do next>",
  "action": "<tool_name>",
  "params": { ... }
}

Rules:
- Always think before acting.
- If a command fails, read the error, adjust, and try a different approach.
- Never give up without at least 3 retries with different approaches.
- Use 'complete' only when the task is truly finished.
- Keep thoughts concise (1-2 sentences).
"""

    MAX_STEPS = 15

    async def execute(self, task: dict[str, Any], context: list[dict[str, Any]]) -> dict[str, Any]:
        from ..staging.llm import OllamaClient
        import json as _json
        import re as _re

        llm = OllamaClient()
        if not llm.ready():
            # Fallback: produce a structured plan without execution
            return await self._fallback_plan(task, context)

        goal = str(task.get("goal") or task.get("input") or task.get("message") or "").strip()
        if not goal:
            return {"ok": False, "message": "No goal provided to the autonomous agent."}

        history: list[str] = []
        steps_log: list[dict[str, Any]] = []

        for step in range(1, self.MAX_STEPS + 1):
            # Build the current prompt with goal + all history
            history_text = "\n".join(history) if history else "No actions taken yet."
            messages = [
                {
                    "role": "user",
                    "content": (
                        f"Goal: {goal}\n\n"
                        f"Action history:\n{history_text}\n\n"
                        f"What do you do next? Respond with JSON only."
                    )
                }
            ]

            llm_result = await asyncio.to_thread(
                llm.chat, messages, self.SYSTEM_PROMPT, True
            )

            if not llm_result.get("ok"):
                return {"ok": False, "message": f"LLM error: {llm_result.get('message')}"}

            raw = llm_result.get("message", "")

            # Parse JSON from the LLM response
            action_data = None
            try:
                # Find JSON block even if there is surrounding text
                json_match = _re.search(r'\{.*\}', raw, _re.DOTALL)
                if json_match:
                    action_data = _json.loads(json_match.group())
            except Exception:
                pass

            if not action_data or "action" not in action_data:
                history.append(f"Step {step}: LLM returned malformed JSON, retrying...\nRaw: {raw[:200]}")
                continue

            thought = action_data.get("thought", "")
            action = action_data.get("action", "")
            params = action_data.get("params", {})

            self.bus.publish("agent.step", {
                "agent": self.name, "step": step, "thought": thought,
                "action": action, "params": params
            }, self.name)

            step_entry: dict[str, Any] = {"step": step, "thought": thought, "action": action, "params": params}

            # ── Execute the chosen tool ──────────────────────────────────────
            if action == "complete":
                result_text = params.get("result", "Task completed.")
                steps_log.append({**step_entry, "result": result_text})
                self.memory.store(goal, "episodic", ["autonomous", "goal"])
                self.memory.store(result_text, "semantic", ["autonomous", "result"])
                return {
                    "ok": True,
                    "message": result_text,
                    "steps": steps_log,
                    "total_steps": step,
                }

            observation = await self._execute_tool(action, params)
            step_entry["result"] = observation
            steps_log.append(step_entry)

            obs_text = _json.dumps(observation) if isinstance(observation, dict) else str(observation)
            history.append(
                f"Step {step}:\n  Thought: {thought}\n  Action: {action}\n  Params: {_json.dumps(params)}\n  Observation: {obs_text}"
            )

        return {
            "ok": True,
            "message": f"Reached the maximum of {self.MAX_STEPS} steps. Here is what was accomplished so far.",
            "steps": steps_log,
            "total_steps": self.MAX_STEPS,
        }

    async def _execute_tool(self, action: str, params: dict[str, Any]) -> Any:
        """Execute a named tool and return its observation."""
        import subprocess as _sp
        import os as _os

        try:
            if action == "run_command":
                cmd = params.get("command", "")
                proc = await asyncio.create_subprocess_shell(
                    cmd,
                    stdout=_sp.PIPE, stderr=_sp.PIPE
                )
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
                out = stdout.decode("utf-8", errors="replace")
                err = stderr.decode("utf-8", errors="replace")
                if proc.returncode == 0:
                    return {"ok": True, "output": out or "(no output)"}
                else:
                    return {"ok": False, "error": err or out or f"Exit code {proc.returncode}"}

            elif action == "read_file":
                path = params.get("path", "")
                if not _os.path.exists(path):
                    return {"ok": False, "error": f"File not found: {path}"}
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                return {"ok": True, "content": content[:8000]}  # limit to 8k chars

            elif action == "write_file":
                path = params.get("path", "")
                content = params.get("content", "")
                _os.makedirs(_os.path.dirname(_os.path.abspath(path)), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
                return {"ok": True, "message": f"Written {len(content)} chars to {path}"}

            elif action == "launch_app":
                app_name = params.get("app_name", "")
                import subprocess
                subprocess.Popen(f'start "" "{app_name}"', shell=True)
                return {"ok": True, "message": f"Launched {app_name}"}

            elif action == "open_url":
                import webbrowser
                url = params.get("url", "")
                webbrowser.open(url)
                return {"ok": True, "message": f"Opened {url}"}

            elif action == "search_web":
                import webbrowser
                query = params.get("query", "")
                url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
                webbrowser.open(url)
                return {"ok": True, "message": f"Searched for: {query}"}

            elif action == "ask_user":
                question = params.get("question", "I need more information.")
                # Publish event so the frontend can show this question to user
                self.bus.publish("agent.ask_user", {"question": question}, self.name)
                return {"ok": True, "message": f"Question sent to user: {question}"}

            else:
                return {"ok": False, "error": f"Unknown tool: {action}"}

        except asyncio.TimeoutError:
            return {"ok": False, "error": "Tool execution timed out after 30 seconds."}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def _fallback_plan(self, task: dict[str, Any], context: list[dict[str, Any]]) -> dict[str, Any]:
        """Return a structured plan when the LLM is offline."""
        goal = str(task.get("goal") or task.get("input") or "Unnamed goal").strip()
        steps = [
            {"id": 1, "action": "analyze", "description": f"Analyze goal: {goal}"},
            {"id": 2, "action": "research", "description": "Search memory for relevant context"},
            {"id": 3, "action": "execute", "description": "Execute the required operations"},
            {"id": 4, "action": "verify", "description": "Verify and report the result"},
        ]
        return {
            "ok": True,
            "message": f"Plan ready for: {goal}. Note: LLM is offline, so this is a static plan. Start Ollama to enable autonomous execution.",
            "plan": steps,
            "context_count": len(context),
            "autonomous": False,
        }


class PlannerAgent(BaseAgent):
    """LLM-powered planner that creates a structured execution plan.

    Falls back to a static bounded plan when the LLM is offline.
    """

    SYSTEM_PROMPT = """You are a planning assistant. Given a user goal, respond with a JSON object:
{
  "plan": [
    {"id": "step_1", "action": "<action_name>", "description": "<what this step does>", "dependencies": []},
    {"id": "step_2", "action": "<action_name>", "description": "<what this step does>", "dependencies": ["step_1"]}
  ],
  "summary": "<one sentence summary of the plan>"
}
Use at most eight steps and refer only to earlier step IDs.
Output JSON only. No extra text."""

    @staticmethod
    def valid_plan(plan):
        if not isinstance(plan,list) or not 1<=len(plan)<=8:
            return False
        seen=set()
        for step in plan:
            if not isinstance(step,dict) or not all(
                isinstance(step.get(k),str) and step[k].strip() and len(step[k])<=limit
                for k,limit in (("id",64),("action",100),("description",600))
            ):
                return False
            dependencies=step.get("dependencies")
            if (step["id"] in seen or not isinstance(dependencies,list) or len(dependencies)>8 or
                    any(not isinstance(dep,str) or dep not in seen for dep in dependencies)):
                return False
            seen.add(step["id"])
        return True

    async def execute(self, task: dict[str, Any], context: list[dict[str, Any]]) -> dict[str, Any]:
        from ..staging.llm import OllamaClient
        import json as _json
        import re as _re

        goal = str(task.get("goal") or task.get("input") or task.get("message") or "Unnamed goal").strip()

        llm = OllamaClient()
        if llm.ready():
            try:
                result = await asyncio.to_thread(
                    llm.chat,
                    [{"role": "user", "content": f"Goal: {goal}"}],
                    self.SYSTEM_PROMPT,
                    True,
                )
                raw = result.get("message", "")
                json_match = _re.search(r'\{.*\}', raw, _re.DOTALL)
                if json_match:
                    parsed = _json.loads(json_match.group())
                    plan = parsed.get("plan", [])
                    summary = parsed.get("summary", f"Plan ready for: {goal}")
                    if self.valid_plan(plan):
                        self.memory.store(goal, "episodic", ["planner", "goal"])
                        return {
                            "ok": True,
                            "message": f"Plan ready for {goal}",
                            "summary": str(summary)[:600],
                            "verification_required": True,
                            "plan": plan,
                            "context_count": len(context),
                            "llm_powered": True,
                        }
            except Exception:
                pass

        # Static fallback when LLM is offline
        steps = [
            {"id": "understand", "action": "understand_goal",   "description": f"Clarify and normalize the goal: {goal}", "dependencies": []},
            {"id": "retrieve",  "action": "retrieve_memory",    "description": "Search memory for relevant prior context.", "dependencies": ["understand"]},
            {"id": "select",    "action": "select_capability",  "description": "Choose the safest available agent, workflow, or tool.", "dependencies": ["retrieve"]},
            {"id": "verify",    "action": "verify_result",      "description": "Verify the result before reporting success.", "dependencies": ["select"]},
        ]
        self.memory.store(goal, "episodic", ["planner", "goal"])
        return {
            "ok": True,
            "message": f"Plan ready for: {goal}",
            "plan": steps,
            "context_count": len(context),
            "llm_powered": False,
            "verification_required": True,
        }


# ResearchAgent and CodingAgent are not registered in AgentRuntime
# per recovery requirements to reduce agent count to 4.
# These can be re-enabled only if their real task execution is proven.



class DelegateAgent(BaseAgent):
    def __init__(
        self,
        name: str,
        bus: EventBus,
        memory: MemoryEngine,
        handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
    ) -> None:
        super().__init__(name, bus, memory)
        self.handler = handler

    async def execute(self, task: dict[str, Any], context: list[dict[str, Any]]) -> dict[str, Any]:
        return await self.handler(task)


class AgentRuntime:
    def __init__(
        self,
        bus: EventBus,
        memory: MemoryEngine,
        voice_handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
        vision_handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
        workflow_handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
        recovery_enabled: bool = True,
        max_failures: int = 3,
    ) -> None:
        self.bus = bus
        self.memory = memory
        self.agents: dict[str, BaseAgent] = {
            "PlannerAgent": PlannerAgent("PlannerAgent", bus, memory, task_timeout=60),
            "VoiceAgent": DelegateAgent("VoiceAgent", bus, memory, voice_handler),
            "VisionAgent": DelegateAgent("VisionAgent", bus, memory, vision_handler),
            "WorkflowAgent": DelegateAgent("WorkflowAgent", bus, memory, workflow_handler),
        }
        # Note: AutonomousAgent, ResearchAgent and CodingAgent are not registered
        # until their tool execution, permissions and side effects are proven.
        
        # Recovery settings
        self._recovery_enabled = recovery_enabled
        self._max_failures = max_failures
        self._failure_counts = {name: 0 for name in self.agents}
        self._monitor_task: asyncio.Task | None = None
        self._closed = False

    def start(self):
        if self._closed:
            for agent in self.agents.values():
                # asyncio queues bind to the event loop on their first wait.
                agent.queue = asyncio.Queue()
                agent.health.status = "idle"
                agent.consecutive_faults = 0
            self._closed = False

    async def submit(self, agent: str, task: dict[str, Any]) -> dict[str, Any]:
        if self._closed:
            return {"ok": False, "error": "Agent runtime is shut down."}
        if agent not in self.agents:
            return {"ok": False, "error": f"Unknown agent: {agent}"}
        result = await self.agents[agent].submit(task)
        self.sync()
        return result

    def health(self) -> list[dict[str, Any]]:
        return [asdict(agent.health) for agent in self.agents.values()]

    def sync(self) -> None:
        self.bus.set_state("agents", {"tool_agents": self.health(), "runtime_agents": self.health()}, "agent_runtime")
        # Start monitor task if not already running
        if not self._closed and self._recovery_enabled and (not self._monitor_task or self._monitor_task.done()):
            self._monitor_task = asyncio.create_task(self._monitor_agents(), name="agent_monitor")

    async def _monitor_agents(self) -> None:
        """Monitor agent health and recover failed agents"""
        while True:
            await asyncio.sleep(10)  # Check every 10 seconds
            for name, agent in self.agents.items():
                if agent.consecutive_faults >= self._max_failures:
                    self._failure_counts[name] += 1
                    log.warning("Agent %s has %d failures, attempting recovery", name, agent.health.failed)
                    if self._recovery_enabled:
                        await self._recover_agent(name)

    async def _recover_agent(self, name: str) -> None:
        """Attempt to recover a failed agent"""
        if name not in self.agents:
            return
        
        agent = self.agents[name]
        if self._closed or agent.health.status == "running" or agent.health.queued:
            return
        log.info("Recovering agent %s", name)
        
        # Stop the agent
        await agent.stop()
        
        agent.consecutive_faults = 0
        if self._closed:
            return
        agent.health.status = "idle"

        # Restart the agent
        agent.start()
        
        # Publish recovery event
        self.bus.publish("agent.recovered", {"agent": name}, "agent_runtime")
        log.info("Agent %s recovered successfully", name)

    async def shutdown(self) -> None:
        self._closed = True
        # Stop monitor task
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        
        # Stop all agents
        await asyncio.gather(*(agent.stop() for agent in self.agents.values()), return_exceptions=True)
        self.sync()
