"""Local responsiveness checks without microphone or model access."""
import pytest
from nexora_os.backend.core.human_response import HumanResponseEngine
from nexora_os.backend.core.event_bus import EventBus
from nexora_os.backend.memory.engine import MemoryEngine


@pytest.mark.parametrize("phrase", ["test", "Testing one two three!", "Mira, are you there?", "Can you hear me?", "ping"])
def test_connection_check(phrase):
    reply = HumanResponseEngine().respond(phrase, {}, None, None)
    assert reply.handled and not reply.background and "received" in reply.message


@pytest.mark.parametrize("phrase", ["test the microphone", "run tests", "hey explain gravity", "hi what's new"])
def test_substantive_request_is_not_a_ping(phrase):
    reply = HumanResponseEngine().respond(phrase, {}, None, None)
    assert "received your message" not in reply.message and "here and ready" not in reply.message


def test_empty_memory_does_not_start_embedding_engine(tmp_path,monkeypatch):
    memory=MemoryEngine(tmp_path/"memory.db",EventBus())
    monkeypatch.setattr(memory,"_embed",lambda _:pytest.fail("unnecessary embedding"))
    assert memory.search("unseen input")==[]


def test_launch_salutation_reaches_permission_router():
    import asyncio
    from unittest.mock import Mock,AsyncMock
    from nexora_os.backend.core.runtime import AERISRuntime
    runtime=object.__new__(AERISRuntime)
    runtime.conversation=Mock()
    runtime.conversation.get_recent.return_value=[]
    runtime.skills=Mock()
    runtime.brain=Mock()
    runtime.brain.tool_router.select_tool.return_value={"requires_approval":True}
    runtime._process_with_brain=AsyncMock(return_value={"type":"confirmation"})
    runtime._schedule_speech=runtime._remember_task_result=Mock()
    result=asyncio.run(runtime.process("Hey Mira, open Chrome"))
    assert result["type"]=="confirmation"
    runtime.brain.tool_router.select_tool.assert_called_once_with("open Chrome",[])


def test_no_duplicate_memory_lookup():
    import asyncio
    from unittest.mock import Mock
    from nexora_os.backend.core.runtime import AERISRuntime
    runtime=object.__new__(AERISRuntime)
    runtime.llm=Mock(system_prompt="system")
    runtime.llm.chat.return_value={"ok":True,"message":"reply"}
    runtime.memory=Mock()
    prompt="hey explain gravity"
    ctx={"request":prompt,"relevant_memories":[{"summary":"teaching"}]}
    reply=asyncio.run(runtime._execute_command(prompt,ctx))
    runtime.memory.search.assert_not_called()
    assert reply["message"]=="reply" and "teaching" in runtime.llm.chat.call_args.kwargs["system"]


@pytest.mark.parametrize("remote", [False, True])
def test_live_voice_check_without_model(remote, monkeypatch, tmp_path):
    from backend import presence
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(presence, "answer", lambda *_:pytest.fail("unexpected generation"))
    turn=next(r.endpoint for r in presence.routes(remote=remote,registered=True).routes if r.path.endswith("/turn"))
    response=turn(presence.Conversation(text="Mira, can you hear me?",conversation_only=True))
    assert "heard you" in response["reply"]


def test_windows_process_check():
    import asyncio
    from backend import server
    result=asyncio.run(server.process_command(server.ProcessRequest(input="Are you there?")))
    assert result["execution"]["mode"]=="connection_check"
