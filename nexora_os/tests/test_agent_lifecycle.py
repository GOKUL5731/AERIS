"""Exercise actual async agents with synthetic handlers only."""
import asyncio
import pytest
from types import SimpleNamespace

from backend.agents.runtime import AgentRuntime, DelegateAgent


class Bus:
    def __init__(self):
        self.events = []
        self.state = {}

    def publish(self, topic, data, source):
        self.events.append((topic, data))

    def set_state(self, key, data, source):
        self.state[key] = data


def make(handler):
    return DelegateAgent("test", Bus(), SimpleNamespace(search=lambda *_: []), handler)


def test_withdrawn_queued_work_never_starts():
    async def run():
        gate = asyncio.Event()
        calls = []

        async def work(task):
            calls.append(task["id"])
            await gate.wait()
            return {"ok": True}

        agent = make(work)
        first = asyncio.create_task(agent.submit({"id": 1}))
        second = asyncio.create_task(agent.submit({"id": 2}))
        await asyncio.sleep(0)
        second.cancel()
        await asyncio.gather(second, return_exceptions=True)
        gate.set()
        await first
        await asyncio.wait_for(agent.queue.join(), 1)
        await agent.stop()
        assert calls == [1]
        assert agent.health.completed == 1 and agent.health.queued == 0

    asyncio.run(run())


def test_cancelling_running_operation_keeps_worker_usable():
    async def run():
        entered = asyncio.Event()
        aborted = asyncio.Event()

        async def work(task):
            if task["wait"]:
                entered.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    aborted.set()
            return {"ok": True}

        agent = make(work)
        try:
            request = asyncio.create_task(agent.submit({"wait": True}))
            await asyncio.wait_for(entered.wait(), 1)
            request.cancel()
            await asyncio.gather(request, return_exceptions=True)
            await asyncio.wait_for(aborted.wait(), .4)
            assert (await asyncio.wait_for(agent.submit({"wait": False}), 1))["ok"]
            assert agent.health.completed == 1
        finally:
            await agent.stop()

    asyncio.run(run())


def test_negative_result_is_not_completed_or_retried():
    async def run():
        async def work(task):
            return {"ok": False, "error": "camera unavailable", "agent": "incorrect", "task_id": "bad"}

        agent = make(work)
        result = await agent.submit({})
        await agent.stop()
        assert agent.health.completed == 0 and agent.health.failed == 1
        assert agent.health.last_error == "camera unavailable"
        assert result["agent"] == "test" and result["task_id"] != "bad"
        assert [topic for topic, _ in agent.bus.events] == ["agent.queued", "agent.started", "agent.failed"]

    asyncio.run(run())


def test_shutdown_resolves_all_requests_and_does_not_restart_monitor():
    async def run():
        started = asyncio.Event()
        calls = []

        async def work(task):
            calls.append(task["id"])
            started.set()
            await asyncio.Event().wait()

        runtime = AgentRuntime(Bus(), SimpleNamespace(search=lambda *_: []), work, work, work)
        runtime.sync()
        pending = [asyncio.create_task(runtime.submit("VoiceAgent", {"id": n})) for n in range(3)]
        await asyncio.wait_for(started.wait(), 1)
        await runtime.shutdown()
        await asyncio.sleep(0)
        assert all(task.done() for task in pending)
        assert all(not task.result()["ok"] for task in pending)
        assert calls == [0]
        assert not runtime._monitor_task or runtime._monitor_task.done()
        assert not (await runtime.submit("VisionAgent", {"id": 3}))["ok"]
        assert all(row["status"] == "stopped" and not row["queued"] for row in runtime.health())
        await asyncio.wait_for(runtime.agents["VoiceAgent"].queue.join(), .5)

    asyncio.run(run())


def test_queue_wait_counts_against_timeout():
    async def run():
        calls = []
        started = asyncio.Event()
        release = asyncio.Event()

        async def work(task):
            calls.append(task)
            started.set()
            await release.wait()
            return {"ok": True}

        agent = make(work)
        first = asyncio.create_task(agent.submit({"id": 1}))
        await started.wait()
        agent._task_timeout = .04
        later = asyncio.create_task(agent.submit({"id": 2}))
        await asyncio.sleep(.12)
        expired = later.done()
        release.set()
        await first
        result = await later
        await agent.stop()
        assert expired and not result["ok"] and "queue" in result["error"].lower()
        assert calls == [{"id": 1}]

    asyncio.run(run())


def test_timeout_resists_late_success_and_never_overlaps_cleanup():
    async def run():
        entered = asyncio.Event()
        cleanup = asyncio.Event()
        released = asyncio.Event()
        trace = []

        async def work(task):
            trace.append(task["id"])
            if task["id"] == 1:
                entered.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    cleanup.set()
                    await released.wait()
            return {"ok": True}

        agent = make(work)
        agent._task_timeout = .08
        first = asyncio.create_task(agent.submit({"id": 1}))
        await asyncio.wait_for(entered.wait(), 1)
        await asyncio.wait_for(cleanup.wait(), 1)
        timed_out = await asyncio.wait_for(first, .5)
        assert timed_out["ok"] is False and "unverified" in timed_out["error"]
        agent._task_timeout = 1
        second = asyncio.create_task(agent.submit({"id": 2}))
        await asyncio.sleep(.02)
        assert trace == [1]
        released.set()
        assert (await asyncio.wait_for(second, 1))["ok"]
        await agent.stop()
        assert trace == [1, 2]
        assert agent.health.failed == agent.health.completed == 1
        assert agent.consecutive_faults == 0
        assert sum(t == "agent.completed" for t, _ in agent.bus.events) == 1

    asyncio.run(run())


def test_explicit_restart_does_not_resurrect_previous_work():
    async def handler(task):
        return {"ok": True, "value": task["value"]}

    runtime = AgentRuntime(Bus(), None, handler, handler, handler)

    async def cycle(n):
        runtime.start()
        agent = runtime.agents["WorkflowAgent"]
        result = await runtime.submit("WorkflowAgent", {"value": n})
        assert result["ok"] and result["value"] == n
        assert agent.health.completed == n
        await runtime.shutdown()
        assert agent._worker.done() and agent._heartbeat_task.done()
        assert runtime._monitor_task.done()

    asyncio.run(cycle(1))
    asyncio.run(cycle(2))


def test_registered_failure_changes_health_and_never_accepts_truthy_text():
    from backend.agents.registry import RuntimeAgent, AgentSpec
    spec = AgentSpec("notes", "Read notes", [], ["notes"], [])
    agent = RuntimeAgent("local", spec)
    assert not agent.run({})["ok"]
    assert agent.health()["health_state"] == "failed"
    assert agent.health()["tools"] == ["notes"]
    agent._worker = lambda _: {"ok": "false", "agent_id": "another"}
    outcome = agent.run({})
    assert outcome["ok"] is False and outcome["agent_id"] == "local"
    assert agent.health()["health_state"] == "failed"
    agent._worker = lambda _: {"ok": True}
    assert agent.run({})["ok"]
    assert agent.health()["health_state"] == "ready"


@pytest.mark.parametrize("failed_topic", ["agent.queued", "agent.started"])
def test_queue_event_failure_never_leaves_a_detached_operation(failed_topic):
    async def run():
        calls = []

        async def handler(task):
            calls.append(task)
            return {"ok": True}

        agent = make(handler)
        def fail(topic, *_):
            if topic == failed_topic:
                raise OSError("event unavailable")
        agent.bus.publish = fail
        try:
            result = await asyncio.wait_for(agent.submit({}), .5)
            assert not result["ok"]
            await asyncio.wait_for(agent.queue.join(), .5)
            assert not calls and not agent.health.queued
        finally:
            await agent.stop()

    asyncio.run(run())
