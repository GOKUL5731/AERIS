import pytest
from backend import adaptive_data as data, presence

@pytest.fixture
def turn(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *a:pytest.fail("unexpected approval"))
    data._cache.clear()
    yield presence.routes().routes[0].endpoint
    data._cache.clear()

def test_learns_verified_method_and_uses_new_input(turn,monkeypatch):
    outputs=iter(['[[[2,3],5],[[0],0],[[2,2],4]]','def solve(value): return 0','def solve(value): return sum(value)'])
    def generate(task,system,key):
        assert "3748" not in task+system
        return next(outputs)
    monkeypatch.setattr(data.project,"generate",generate)
    result=turn(presence.Conversation(text="Compute the total of [3748,2]"))
    assert result["private"] and result["reply"].startswith("3750") and "Repaired" in result["reply"]
    follow=turn(presence.Conversation(text="Compute the total of [43,2]"))
    assert follow["reply"].startswith("45") and "Reused" in follow["reply"]

def test_failed_code_never_learned(turn,monkeypatch):
    def invalid(task,system,key):
        return '[[[1],2],[[2],4],[[3],6]]' if key=="cases" else 'def solve(value): return open("bad")'
    monkeypatch.setattr(data.project,"generate",invalid)
    result=turn(presence.Conversation(text="Double each element [4,5,6]"))
    assert result["verified"] is False and not data._cache

@pytest.mark.parametrize("q",["send [1,2]","sort files [1,2]","sort [1,2] then open paint",
                               "sort [true]","sort [1e999]","sort [1,{}]","do not sort [1,2]"])
def test_scope(q):
    assert not data.parse(q)

def test_unfamiliar_system_request(turn,monkeypatch):
    monkeypatch.setattr(presence,"propose",lambda body:"System health")
    result=turn(presence.Conversation(text="Investigate storage pressure on this machine"))
    assert "GiB free" in result["reply"]
    monkeypatch.setattr(presence,"propose",lambda body:"Open Paint")
    monkeypatch.setattr(presence,"launch",lambda *args:pytest.fail("unexpected launch"))
    result=turn(presence.Conversation(text="Investigate storage pressure on this machine"))
    assert result["suggestion"]=="Open Paint"

@pytest.mark.parametrize("q",["are you see me now","can you see me?","Kai, are you seeing me right now?","Naan theriyudha?"])
def test_camera_question_never_fabricates_view(turn,q):
    assert "don't have a camera" in turn(presence.Conversation(text=q))["reply"]

def test_handoff_is_local_draft_until_confirmed(turn,monkeypatch):
    from backend import tool_bridge
    monkeypatch.setattr(tool_bridge,"invoke",lambda *args:pytest.fail("unexpected transmission"))
    monkeypatch.setattr(tool_bridge,"codex_binary",lambda:"codex.exe")
    monkeypatch.setattr(tool_bridge,"signed_in",lambda *_:True)
    result=turn(presence.Conversation(text="Automate watercolor palette extraction"))
    assert not result["verified"] and result["private"]
    assert result["suggestion"].startswith("Ask Codex to build")
    prompts=[]
    monkeypatch.setattr(presence,"confirm",lambda source,msg:prompts.append(msg) or False)
    cancelled=turn(presence.Conversation(text=result["suggestion"]))
    assert len(prompts)==1 and "watercolor" in prompts[0]
    assert "Nothing sent" in cancelled["reply"]

@pytest.mark.parametrize("text",["Fix password reset","Build secret helper","Automate send mail","Fix C:/users/test","Do not automate it"])
def test_no_sensitive_draft(text):
    assert data.repair_offer(text) is None

def test_failed_calculation_draft_omits_data(turn,monkeypatch):
    monkeypatch.setattr(data.project,"generate",lambda *a:"invalid")
    result=turn(presence.Conversation(text='Sort ["private sample","test"]'))
    assert "private sample" not in str(result) and result["suggestion"].startswith("Ask Codex")

def test_real_storage_read(turn,monkeypatch):
    import shutil
    from pathlib import Path
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unnecessary model"))
    before=shutil.disk_usage(Path.home()).free
    result=turn(presence.Conversation(text="How much free storage remains on this machine?"))
    print(result["reply"])
    import re
    free=float(re.search(r"([0-9.]+) GiB free",result["reply"])[1])
    assert abs(before/2**30-free)<0.25

@pytest.mark.parametrize("question,expected",[
    ("Can I download a 45 GB video while keeping 10 GB free?","Yes."),
    ("Will a 45 GiB backup fit with 10 GiB free?","No."),
    ("How many 8 GB videos can I store on my laptop leaving 10 GB free?","Up to 5 "),
    ("Do I have enough space for 3 x 20 GB files?","No."),
    ("How many 1.5 GiB files will fit?","Up to 34 "),
])
def test_storage_headroom(turn,monkeypatch,question,expected):
    from backend import storage_check
    from types import SimpleNamespace
    monkeypatch.setattr(storage_check.shutil,"disk_usage",lambda path:SimpleNamespace(free=55_000_000_000))
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unexpected model"))
    result=turn(presence.Conversation(text=question))
    assert result["reply"].startswith(expected) and "No files were transferred" in result["reply"]

@pytest.mark.parametrize("task,expected",[
    ("Count delivery times above 30 minutes in [14,30,42,26,53]","2 of 5"),
    ("Count delivery times above 30 minutes in [30,31,38,55,41]","4 of 5"),
    ("Count transactions at least 500 rupees in [500,300,760]","2 of 3"),
    ("Count temperatures below -2 in [-3,-2,1]","1 of 3"),
])
def test_real_numeric_rules(turn,monkeypatch,task,expected):
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unnecessary model"))
    result=turn(presence.Conversation(text=task))
    assert result["verified"] and result["reply"].startswith(expected)
