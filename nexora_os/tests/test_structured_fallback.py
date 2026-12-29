import json
from io import BytesIO
from fastapi import HTTPException
import pytest
from backend import presence,live_models,live_skills,routing_review


@pytest.fixture
def local(tmp_path,monkeypatch):
    monkeypatch.setattr(routing_review,"_recoveries",{})
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"samples.db")
    monkeypatch.setattr(presence,"perform",lambda *_a,**_k:pytest.fail("Unexpected execution"))
    calls=[]
    outputs=[]
    class Client:
        def open(self,req,timeout):
            if isinstance(req,str):
                assert req=="http://127.0.0.1:11434/api/tags"
                return BytesIO(json.dumps({"models":[
                    {"name":"first","size":3200000000,"digest":"a"},
                    {"name":"backup","size":1500000000,"digest":"b"},
                    {"name":"cloud","size":4400000000,"remote_host":"outside"}
                ]}).encode())
            assert req.full_url=="http://127.0.0.1:11434/api/chat"
            calls.append(json.loads(req.data))
            value=outputs.pop(0)
            if isinstance(value,str):
                value={"message":{"content":value}}
            return BytesIO(json.dumps(value).encode())
    monkeypatch.setattr(presence,"build_opener",lambda *_:Client())
    return outputs,calls


@pytest.mark.parametrize("bad",[
    '{"commands":"Open Notepad"}','{"commands":["List tasks"],"extra":true}',
    '{"commands":["List tasks then List reminders"]}','{"commands":["unsupported xyz"]}',
    '{"commands":[],"commands":["List tasks"]}',"not JSON",
    {"message":{"content":'{"commands":["Open Notepad"]}'},"done_reason":"length"},
])
def test_plan_fallback_without_execution(local,bad):
    outputs,calls=local
    outputs.extend([bad,'{"commands":["List tasks","List reminders"]}'])
    assert presence.propose(presence.Conversation(text="Review my day"))=="List tasks then List reminders"
    assert [r["model"] for r in calls]==["first","backup"]
    assert calls[0]["format"]["properties"]["commands"]["maxItems"]==5
    with live_models.store() as db:
        assert db.execute("SELECT model,success FROM response_times ORDER BY id").fetchall()==[("first",0),("backup",1)]


def test_empty_plan_is_intentional_and_never_retried(local):
    outputs,calls=local
    outputs.append('{"commands":[]}')
    with pytest.raises(HTTPException) as exc:
        presence.propose(presence.Conversation(text="Unrelated request"))
    assert exc.value.status_code==422 and len(calls)==1


@pytest.mark.parametrize("mode,bad,valid",[
    ("control_plan","[1,1]","[1,2]"),
    ("control_plan","[1,1e309]","[1,2]"),
    ("coding","[1,true]","[1,2]"),
    ("drawing",'{"shapes":[]}',json.dumps({"shapes":[{"kind":"line","color":"#ffffff","points":[0,0,20,20]}]*2})),
    ("dialogue",'{"tone":"warm","reply":"  "}','{"tone":"focused","reply":"Ready"}'),
])
def test_invalid_structured_output(local,mode,bad,valid):
    outputs,calls=local
    outputs.extend([bad,valid])
    schema={"type":"array","uniqueItems":True,"items":{"type":"integer"}}
    opts={} if mode=="dialogue" else {mode:True if mode=="drawing" else ("Choose two",schema)}
    result=presence.answer(presence.Conversation(text="Test"),**opts)
    assert result==("Ready" if mode=="dialogue" else valid)
    assert len(calls)==2


def test_pinned_model_does_not_silently_switch(local):
    outputs,calls=local
    outputs.append("invalid")
    with pytest.raises(HTTPException):
        presence.answer(presence.Conversation(text="hello"),requested_model="first")
    assert len(calls)==1


def test_stop_during_inference_is_not_model_failure(local,monkeypatch):
    outputs,calls=local
    outputs.append('{"tone":"bright","reply":"ready"}')
    def stop():
        if calls:
            raise HTTPException(423,"Emergency stop")
    monkeypatch.setattr(presence,"check_stop",stop)
    with pytest.raises(HTTPException) as exc:
        presence.answer(presence.Conversation(text="hello"))
    assert exc.value.status_code==423 and len(calls)==1
    with live_models.store() as db:
        assert db.execute("SELECT count(*) FROM response_times").fetchone()==(0,)


def test_short_term_recovery_is_scoped_and_reversible(local,monkeypatch):
    from types import SimpleNamespace
    now=1000
    monkeypatch.setattr(routing_review,"time",SimpleNamespace(monotonic=lambda:now,time=lambda:now))
    outputs,calls=local
    good='{"commands":["List tasks"]}'
    body=presence.Conversation(text="List my private tasks")
    for _ in range(2):
        outputs.extend(["invalid",good])
        assert presence.propose(body)=="List tasks"
    assert "private" not in str(routing_review._recoveries)
    outputs.append(good)
    assert presence.propose(body)=="List tasks"
    assert [r["model"] for r in calls]==["first","backup","first","backup","backup"]
    outputs.append('{"tone":"warm","reply":"Ready"}')
    assert presence.answer(body)=="Ready" and calls[-1]["model"]=="first"
    for generation,digests in [(1,["a","b"]),(None,["a","changed"]),(None,["","b"])]:
        pool=routing_review.Candidates(["first","backup"],generation,"MAIN",digests)
        assert routing_review.recovery_order(pool,"reasoning","plan")[0][0]=="first"
    now+=121
    outputs.append(good)
    assert presence.propose(body)=="List tasks" and calls[-1]["model"]=="first"
    assert not routing_review._recoveries


def test_no_recovery_preference_when_both_fail(local):
    outputs,calls=local
    for _ in range(3):
        outputs.extend(["invalid","invalid"])
        with pytest.raises(HTTPException):
            presence.propose(presence.Conversation(text="test"))
    assert [r["model"] for r in calls]==["first","backup"]*3
    assert not routing_review._recoveries
