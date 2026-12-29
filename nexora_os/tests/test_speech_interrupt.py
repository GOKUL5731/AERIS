import asyncio
import pytest
from fastapi import HTTPException
from backend import live_language, live_listen, presence


@pytest.mark.parametrize("words, action", [
    ("Mira, stop talking!", "stop_speech"),
    ("Hey G, pause.", "pause_speech"),
    ("Mira, pause pannunga", "pause_speech"),
    ("மீரா கொஞ்சம் பொறு", "pause_speech"),
    ("Kai, hold on", "pause_speech"),
    ("Mira pause the movie", ""),
    ("Kai pause and delete it", ""),
    ("மீரா நிறுத்து", "stop_speech"),
    ("Kai podhum", "stop_speech"),
    ("Aeris stop listening.", "end_talk"),
    ("stop", ""),
    ("Mira stop and open chrome", ""),
    ("Tell Kai stop", ""),
    ("Goodbye", ""),
    ("Mira stop the movie", ""),
])
def test_interruption(words, action):
    assert live_listen.interruption(words) == action


def test_tamil_chrome():
    for words in ("குரோம் ஓபன் பண்ணு", "க்ரோம் திற", "chrome open pannunga"):
        assert live_language.normalize_command(words) == "Open chrome"


def test_private_interrupt(monkeypatch, tmp_path):
    assert not any(r.path.endswith("/interrupt") for r in presence.routes(remote=True).routes)
    endpoint = next(r.endpoint for r in presence.routes().routes if r.path.endswith("/interrupt"))
    monkeypatch.setattr(live_listen, "MODEL", tmp_path)
    (tmp_path / "model.bin").touch()

    class Request:
        async def is_disconnected(self):
            return False

    async def capture(request, check_stop, short):
        assert short and presence.microphone.locked()
        return [1]

    monkeypatch.setattr(live_listen, "capture", capture)
    monkeypatch.setattr(live_listen, "transcribe", lambda *args: "Mira open files")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(endpoint(Request(), "other"))
    assert exc.value.status_code == 403
    assert asyncio.run(endpoint(Request(), "live")) == {"action": ""}
    assert not presence.microphone.locked()
    assert not presence.interrupt_decoder.locked()


@pytest.mark.parametrize("words, expected",[
    ("குரோம், ஓபன் பண்ணு.", "Open chrome"),
    ("லாஸ்ட் ப்ராஜெக்ட, தெஸ்ட் பண்ணு.", "Test my previous project"),
    ("கடைசித்திருத்தத்தைக் காட்டு.", "Review last repair"),
    ("கடைசித் திருத்தத்திக் காட்டு.", "Review last repair"),
    ("கடைசித் திருத்தத்தைக் காட்டு.", "Review last repair"),
    ("கால்குலேட்டர், திறக்கவும்.", "Open calculator"),
])
def test_command_pauses(words,expected):
    assert live_language.normalize_command(words)==expected
    assert live_language.normalize_command(words+" வேண்டாம்")!=expected


def test_dictation_and_approval(monkeypatch,tmp_path):
    from backend import live_skills
    monkeypatch.setattr(live_skills,"DB",tmp_path/"memory.sqlite")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("No native dialog expected"))
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    def heard(text):
        return turn(presence.Conversation(text=text,conversation_only=True))
    review=heard("கடைசித் திருத்தத்தைக் காட்டு.")
    assert review["private"] and review["silent"] and not review["verified"]
    for words in ("Apply last repair", "Undo last repair", "லாஸ்ட் ப்ராஜெக்ட, தெஸ்ட் பண்ணு."):
        assert heard(words)["suggestion"]==words
    assert not live_skills.DB.exists()


def test_spoken_task_real_dispatch(monkeypatch,tmp_path):
    from backend import live_skills
    monkeypatch.setattr(live_skills,"DB",tmp_path/"tasks.sqlite")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("No approval needed for a task"))
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    def heard(words):
        return turn(presence.Conversation(text=words,conversation_only=True))["reply"]
    assert "Saved task" in heard("Add a task to buy bread.")
    assert "Saved task" in heard("Create a task to review my project")
    assert "buy bread" in heard("Show my tasks.")
    assert "review my project" in heard("Show my tasks.")
    assert live_skills.plan("at a task to buy bread")==[]
    unclear=turn(presence.Conversation(text="at a task to pay rent.",conversation_only=True))
    assert unclear["suggestion"]=="Add a task to pay rent"
    assert "pay rent" not in heard("Show my tasks.")
    multiple=turn(presence.Conversation(text="at a task to pay rent then open Chrome",conversation_only=True))
    assert not multiple.get("suggestion")


def test_standby_keeps_desktop_available(monkeypatch,tmp_path):
    from backend import live_skills
    monkeypatch.setattr(live_skills,"DB",tmp_path/"tasks.sqlite")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_listen,"MODEL",tmp_path)
    (tmp_path/"model.bin").touch()
    routes=presence.routes().routes
    listen=next(r.endpoint for r in routes if r.path.endswith("/listen"))
    turn=next(r.endpoint for r in routes if r.path.endswith("/turn"))

    async def check():
        started=asyncio.Event()
        finish=asyncio.Event()
        async def fake_audio(*args):
            started.set()
            await finish.wait()
            return "Show my tasks"
        monkeypatch.setattr(live_listen,"listen",fake_audio)
        with pytest.raises(HTTPException) as refused:
            await listen(None,"untrusted")
        assert refused.value.status_code==403 and not started.is_set()
        pending=asyncio.create_task(listen(None,"live"))
        await asyncio.wait_for(started.wait(),timeout=2)
        try:
            assert presence.microphone.locked() and not presence.desktop.locked()
            with pytest.raises(HTTPException) as duplicate:
                await listen(None,"live")
            assert duplicate.value.status_code==409
            result=turn(presence.Conversation(text="Add task before speech ends"))
            assert "Saved task" in result["reply"]
            assert presence.microphone.locked()
        finally:
            finish.set()
            result=await pending
        assert result["text"]=="Show my tasks"
        assert not presence.microphone.locked() and not presence.desktop.locked()

    asyncio.run(check())

@pytest.mark.parametrize("speech,expected",[
    ("Mira, profile two.", "2"), ("Kai, the second one", "2"),
    ("Aeris, open 2 profile", "2"), ("மீரா, இரண்டு", "2"),
    ("Kai rendu open pannu", "2"), ("Aeris, cancel", "cancel"),
    ("Mira profile two then delete", ""), ("two", ""), ("Mira two one", ""),
    ("Mira, open Chrome", ""), ("Kai, 0", ""), ("Kai, 100", "")
])
def test_profile_interruption_scope(speech,expected):
    assert live_listen.interruption_result(speech)["action"]!="profile"
    result=live_listen.interruption_result(speech,profile=True)
    assert result==({"action":"profile","text":expected} if expected else {"action":""})


@pytest.mark.parametrize("prefix",["chrome","flow","mouse"])
def test_choice_side_question(monkeypatch,tmp_path,prefix):
    from backend import app_continuation,live_pointer
    monkeypatch.setattr(presence,"DATA",tmp_path)
    def reject(*a,**kw):
        pytest.fail("An interruption attempted task execution")
    monkeypatch.setattr(app_continuation,"resume",reject)
    monkeypatch.setattr(live_pointer,"resume",reject)
    def answer(body):
        assert not body.history and not body.choice and not body.document
        assert body.conversation_only
        return "A local workspace."
    monkeypatch.setattr(presence,"answer",answer)
    turn=presence.routes().routes[0].endpoint
    for text in ["What is a profile?","Profile na enna?","எப்படி வேலை செய்யும்?","What time is it?"]:
        result=turn(presence.Conversation(text=text,choice=prefix+"-"+"f"*32,
                    history=[dict(role="user",content="Private window name")]))
        assert result["aside"] and result["private"] and result["delivery"]
        assert "Private window" not in str(result)
        assert "choice" not in result


def test_model_busy_during_question(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    def busy(*a,**k):
        raise HTTPException(429,"busy")
    monkeypatch.setattr(presence,"answer",busy)
    turn=presence.routes().routes[0].endpoint
    result=turn(presence.Conversation(text="What is this?",choice="flow-"+"a"*32))
    assert result["aside"] and "earlier choice" in result["reply"]


def test_pending_progress_private(monkeypatch,tmp_path):
    from backend import app_continuation as flow
    import time
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("Unexpected model call"))
    token="flow-"+"f"*32
    state=flow.Checkpoint(("Use Editor to fill Name with Private","Use Studio to check Preview then select tab Details"),
                          1,flow.Question((),labels=("Sensitive item",),offset=1),time.monotonic()+30)
    monkeypatch.setitem(flow._pending,token,state)
    ask=presence.routes().routes[0].endpoint
    result=ask(presence.Conversation(text="Which step are we on?",choice=token))
    assert result["aside"] and "step 3 of 3" in result["reply"]
    assert "Sensitive item" not in str(result) and "Private" not in str(result)
    assert flow._pending[token] is state


@pytest.mark.parametrize("text",[
    "G, open Chrome.",
    "Hey G, open Paint.",
    "Kai, open Chrome.",
    "Hey, Aeris, open Paint.",
    "Mira, could you bring up Calculator?",
    "Aeris, open calculator and add five plus ten",
    "Aeris, check my laptop storage.",
    "Mira, chrome open pannu",
])
def test_bounded_playback_command(text):
    assert live_listen.interruption_result(text,commands=True)=={"action":"command","text":text.split(", ")[-1]}
    assert live_listen.interruption_result(text,commands=True,profile=True)["action"]!="command"
    assert live_listen.interruption_result(text)["action"]!="command"


@pytest.mark.parametrize("text",[
    "Open Chrome", "G open Chrome", "Aeris, don't open Paint", "Mira, stop and open Chrome",
    "Aeris, open Calculator and add five plus ten then delete files",
    "Kai, open Chrome and send a message", "Mira, open files", "Kai, yes",
    "Aeris, run my script", "Mira, open the terminal", "Mira, erase my history",
])
def test_no_playback_approval_or_chaining(text):
    assert live_listen.interruption_result(text,commands=True)=={"action":""}


@pytest.mark.parametrize("samples,language,beam", [
    (64000, "auto", 2), (64001, "auto", 3),
    (32000, "tanglish", 3), (32000, "english", 3),
])
def test_command_decoder_scope(samples, language, beam):
    from types import SimpleNamespace
    def transcribe(audio, **options):
        assert options["beam_size"] == beam
        assert options["vad_filter"] and not options["condition_on_previous_text"]
        assert ("Pause, stop" in options["initial_prompt"]) == (beam == 2)
        return [SimpleNamespace(text="Mira, don't open Chrome.", no_speech_prob=.01,
                                avg_logprob=-.1)], SimpleNamespace(language="en")
    result = live_listen.decode(range(samples), language, False,
                               lambda: SimpleNamespace(transcribe=transcribe))
    assert result == "Mira, don't open Chrome."
    assert live_listen.interruption_result(result, commands=True) == {"action":""}


@pytest.mark.parametrize("text", ["Mira, Kai, Aeris", "Mira, " + "A"*80])
def test_short_decoder_ignores_prompt_echo_and_repetition(text):
    from types import SimpleNamespace
    def transcribe(audio, **options):
        return [SimpleNamespace(text=text, no_speech_prob=.01, avg_logprob=-.1)], SimpleNamespace(language="en")
    assert not live_listen.decode(range(32000), "auto", False, lambda: SimpleNamespace(transcribe=transcribe))

def test_foreground_standby_requests_idle_handoff(monkeypatch,tmp_path):
    from types import SimpleNamespace
    monkeypatch.setattr(live_listen,"MODEL",tmp_path)
    (tmp_path/"model.bin").touch()
    class Request:
        headers={}
        def __init__(self):
            self.state=SimpleNamespace()
        async def is_disconnected(self):
            return False
    idle,active=Request(),Request()
    listen=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/listen"))
    async def listen_stub(request,check,language,standby,release):
        assert standby and presence.microphone.locked()
        if request is idle:
            while not request.state.yield_idle():
                await asyncio.sleep(.005)
            release()
            return ""
        assert request is active
        assert not presence._manual_waiters
        return "hello"
    monkeypatch.setattr(live_listen,"listen",listen_stub)
    async def check():
        bg=asyncio.create_task(listen(idle,"live",standby=True))
        await asyncio.sleep(0)
        assert presence.microphone.locked()
        assert await listen(active,"live",standby=True,foreground=True)=={"text":"hello"}
        assert await bg=={"text":""}
        assert not presence.microphone.locked()
    asyncio.run(asyncio.wait_for(check(),2))


def test_listener_handoff(monkeypatch,tmp_path):
    from backend import live_voice
    monkeypatch.setattr(live_listen,"MODEL",tmp_path)
    (tmp_path/"model.bin").touch()
    monkeypatch.setattr(live_voice,"prepare_for_listening",lambda _:None)
    listen=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/listen"))
    class Request:
        async def is_disconnected(self):
            return False
    async def captured(*args,**kwargs):
        assert presence.microphone.locked()
        return [1]
    def decode(*args):
        assert presence.microphone.acquire(False)
        return "test"
    monkeypatch.setattr(live_listen,"capture",captured)
    monkeypatch.setattr(live_listen,"transcribe",decode)
    async def check():
        presence.microphone.acquire()
        asyncio.get_running_loop().call_later(.04,presence.microphone.release)
        try:
            assert await listen(Request(),"live")=={"text":"test"}
            assert presence.microphone.locked()
        finally:
            if presence.microphone.locked():
                presence.microphone.release()
    asyncio.run(check())


@pytest.mark.parametrize("words,expected",[
    ("the value is Lyon",{}),
    ("Hey, Mira, the value is Central Library",{"action":"field_answer","text":"the value is Central Library"}),
    ("Kai the text is Oslo then press enter",{}),
    ("Mira cancel",{"action":"field_answer","text":"cancel"}),
    ("Mira open Calculator",{}),
    ("Mira stop talking",{"action":"stop_speech"}),
    ("Kai what time is it",{}),
])
def test_field_interruptions(words,expected):
    assert live_listen.interruption_result(words,field=True)==(expected or {"action":""})
    assert live_listen.interruption_result(words,commands=True)["action"]!="field_answer"


def test_field_interrupt_expiry(monkeypatch,tmp_path):
    from backend import control_context as context,guided_input
    from unittest.mock import AsyncMock
    monkeypatch.setattr(context,"_recent",{})
    key="1"*32
    context._recent[key]=context.Binding(guided_input.InputPlan("survey","point","City"),None,float("inf"),"2"*32)
    endpoint=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/interrupt"))
    class Request:
        headers={"x-aeris-field":key}
        async def is_disconnected(self):
            return False
    monkeypatch.setattr(live_listen,"MODEL",tmp_path)
    (tmp_path/"model.bin").touch()
    capture=AsyncMock(return_value=[1])
    monkeypatch.setattr(live_listen,"capture",capture)
    def replace_question(*args):
        context._recent[key]=context.replace(context._recent[key],anchor="3"*32)
        return "Mira the value is Oslo"
    monkeypatch.setattr(live_listen,"transcribe",replace_question)
    for options in [dict(commands=True),dict(profile=True),dict(task=key)]:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(endpoint(Request(),"live",**options))
        assert exc.value.status_code==400
    capture.assert_not_awaited()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(endpoint(Request(),"live"))
    assert exc.value.status_code==409
    context._recent.clear()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(endpoint(Request(),"live"))
    assert exc.value.status_code==409 and capture.await_count==1
    assert not presence.microphone.locked() and not presence.interrupt_decoder.locked()


@pytest.mark.parametrize("words,spoken,expected",[
    ("The value, is Central Library.",True,("answer","Central Library")),
    ("The value is West St.",False,("answer","West St.")),
    ('The value is "West St.".',True,("answer","West St.")),
    ("The text is: 25.75.",True,("answer","25.75")),
    ("The text is Salt Lake City.",True,("answer","Salt Lake City")),
    ("Kansel.",True,("cancel","")),
    ("Kansel.",False,None),
    ("The value is Kansel.",True,("answer","Kansel")),
])
def test_field_answer_punctuation(words,spoken,expected):
    from backend.control_context import answer
    assert answer(words,spoken=spoken)==expected
