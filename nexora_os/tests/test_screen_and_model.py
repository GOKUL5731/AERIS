import json
import pytest
from backend import screen_ink as ink,free_chat,presence

@pytest.fixture
def ask(monkeypatch,tmp_path):
    monkeypatch.setattr(free_chat,"_retry_at",0)
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"launch",lambda *a:pytest.fail("Unexpected desktop action"))
    monkeypatch.setattr(presence,"answer",lambda body:"offline "+body.text)
    monkeypatch.setattr(free_chat,"SETTINGS",tmp_path/"config.json")
    free_chat.SETTINGS.write_text(json.dumps({"allowed_cloud_providers":["GROQ"],"groq_account_plan":"owner_confirmed_free"}))
    monkeypatch.setattr(free_chat.CredentialVault,"has_secret",lambda *a:True)
    endpoint=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    return lambda text,**kw:endpoint(presence.Conversation(text=text,**kw))

def test_explicit_provider(ask,monkeypatch):
    sent=[]
    def post(adapter,method,path,payload):
        sent.append(payload)
        return {"model":free_chat.MODEL,"choices":[{"message":{"content":"Example"},"finish_reason":"stop"}]}
    monkeypatch.setattr(free_chat.GroqProvider,"_request_json",post)
    result=ask("Ask Groq, explain photosynthesis",history=[dict(role="user",content="private history")])
    assert result["reply"]=="Example" and result["private"]
    assert len(sent)==1 and "private history" not in str(sent) and "tools" not in sent[0]
    assert sent[0]["messages"][-1]["content"]=="explain photosynthesis"
    for phrase,opts in [("my password",{}),("email a@example.org",{}),("a topic",dict(conversation_only=True)),
                        ("read this",dict(document="local document"))]:
        assert "Nothing sent" in ask("Ask Groq "+phrase,**opts)["reply"]
    free_chat.SETTINGS.write_text("{}")
    assert "offline open calculator" in ask("Ask cloud AI open calculator")["reply"]
    assert len(sent)==1

@pytest.mark.parametrize("failure",["tool","length","missing","offline"])
def test_no_execution_from_provider(ask,monkeypatch,failure):
    def post(*a):
        if failure=="offline":raise TimeoutError()
        choice=dict(message={"content":"Click Send","tool_calls":["send"] if failure=="tool" else []},
                    finish_reason="length" if failure=="length" else "stop")
        return dict(model=free_chat.MODEL,choices=[] if failure=="missing" else [choice])
    monkeypatch.setattr(free_chat.GroqProvider,"_request_json",post)
    assert "offline explain trees" in ask("Ask Groq explain trees")["reply"]

@pytest.mark.parametrize("command,shape",[
    ("Write “Hello” on my screen at the top right","text"),
    ("Draw a red circle on screen","circle"),
    ("Draw an arrow on the screen near the cursor","arrow"),
    ("Clear screen marks","clear")])
def test_ink(ask,monkeypatch,command,shape):
    seen=[]
    monkeypatch.setattr(ink,"show",lambda mark,stop:(seen.append(mark) is None,"Rendered"))
    assert ask(command)["verified"] and seen[0].shape==shape
    assert not ask(command,conversation_only=True).get("verified") and len(seen)==1

def test_not_screen_ink():
    assert ink.parse("Draw a red rectangle in Paint") is None
    assert ink.parse("Do not draw a circle on my screen") is None
    assert ink.parse("Write hello on screen then click Send").shape=="unsupported"
    assert ink.parse('Write "on screen" in Notepad') is None
    assert ink.parse("Show me the buttons on the screen") is None
    assert ink.parse("Put a circle around the submit button on screen").shape=="unsupported"

@pytest.mark.parametrize("line",[
    "Write Hello at the top right in blue on screen",
    'Display "Hello" in blue on my screen at the top right',
    'Show on screen: "Hello" at the top right in blue',
])
def test_annotation_modifiers(line):
    assert ink.parse(line)==ink.Ink("text","Hello","blue","top right")

@pytest.mark.parametrize("line",["Show me what is on screen","Tell me what's on my screen right now",
                                "Show me what is currently on the screen"])
def test_inspection_is_not_an_annotation(ask,monkeypatch,tmp_path,line):
    from backend import live_workbench,live_skills
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(ink,"show",lambda *a:pytest.fail("Misrouted to drawing"))
    seen=[]
    monkeypatch.setattr(live_workbench,"run",lambda kind,stop:seen.append(kind) or "Local screen estimate. Test")
    result=ask(line)
    assert seen==["screen_describe"] and result["private"] and result["verified"]

def test_quota_fallback(ask,monkeypatch):
    from urllib.error import HTTPError
    calls=[]
    def limited(*args):
        calls.append(args[3]["model"])
        raise HTTPError("https://example.invalid",429,"quota",{"Retry-After":"90"},None)
    monkeypatch.setattr(free_chat.GroqProvider,"_request_json",limited)
    for text in ("explain seasons","explain rain"):
        result=ask("Ask the free API "+text)
        assert result["model"]=="Local" and result["reply"].endswith("offline "+text)
    assert calls==[free_chat.MODEL]

@pytest.mark.parametrize("plan",["calculate 9*7","hello, open mail","yes","write Python code","don't send it"])
def test_short_tasks_are_not_social(plan):
    assert presence.quick_dialogue("Hello, Mira!")
    assert not presence.quick_dialogue(plan)

@pytest.mark.parametrize("phrase",["Chrome open panna vendam","Kai, email send panna venam",
    "அதை திறக்க வேண்டாம்","அனுப்பாதே","Hey, please don’t open the app","Do not click OK"])
def test_declined_actions_never_reach_model(ask,phrase):
    assert "haven’t taken" in ask(phrase)["reply"]

@pytest.mark.parametrize("phrase",["Open Calculator. Don't close other apps.",'Type "open panna vendam"',
                                   "Chrome open pannu","Open a new draft and don't save"])
def test_keep_positive_goals(phrase):
    assert not presence.declines_action(phrase)
