import json
import sys
import time
from pathlib import Path
import pytest
from fastapi import HTTPException

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import live_skills, live_models as models, presence, routing_review


@pytest.fixture(autouse=True)
def state(tmp_path,monkeypatch):
    monkeypatch.setattr(live_skills,"DB",tmp_path/"trial.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    weights = [dict(name="large",size=2900000000,digest="a"),dict(name="small",size=500000000,digest="b")]
    monkeypatch.setattr(presence,"local_models",lambda *args:[dict(m) for m in weights])
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    answers = {question:expected for group in models.CASES.values() for question,expected in group}
    def probe(opener,name,prompt):
        return answers.get(prompt,"ok"), 300 if name=="large" else 100, 12
    monkeypatch.setattr(models,"probe",probe)
    manage("measure")
    return weights


def manage(action,confirm=None):
    return models.manage(action,presence.check_stop,confirm)


def say(message, remote=False):
    return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=message))["reply"]


def log(ticket,success=False):
    models.log_time("fast",ticket[2],time.perf_counter(),success,ticket)


def test_verified_preview_and_consent(monkeypatch):
    before=presence.local_candidates(None,"fast")
    assert "200 ms faster" in say("Review model selection")
    assert "declined" in say("Apply model recommendations")
    assert not models.dashboard()["review"]["active"]
    assert presence.local_candidates(None,"fast")==before
    with pytest.raises(HTTPException) as failure:
        say("Apply model recommendations",remote=True)
    assert failure.value.status_code==403
    prompts=[]
    monkeypatch.setattr(presence,"confirm",lambda _,msg:prompts.append(msg) or True)
    assert "Active selection" in say("Apply model recommendations")
    assert len(prompts)==1 and "200 ms faster" in prompts[0] and "rollback" in prompts[0]


def test_failure_isolation_and_reset():
    manage("apply")
    fast=presence.local_candidates(None,"fast").ticket
    main=presence.local_candidates(None,"chat").ticket
    assert fast and main and fast[1]!=main[1]
    for _ in range(2):
        log(fast)
        log(main)
    models.log_time("fast",fast[2],time.perf_counter(),False)
    models.log_time("fast","large",time.perf_counter(),False,fast)
    log(fast,True)
    log(fast)
    assert models.dashboard()["review"]["active"]
    log(fast)
    assert models.dashboard()["review"]["active"]
    log(fast)
    review=models.dashboard()["review"]
    assert not review["active"] and not review["can_apply"]
    assert review["events"][0]["action"]=="automatic rollback"
    assert "fresh benchmark" in manage("apply")
    assert presence.local_candidates(None,"fast")[0]=="large"


def test_rolls_back_one_generation():
    manage("apply")
    old=presence.local_candidates(None,"fast").ticket
    manage("measure")
    manage("apply")
    current=presence.local_candidates(None,"fast").ticket
    for _ in range(3):
        log(old)
    assert models.dashboard()["review"]["active"]==2
    for _ in range(3):
        log(current)
    assert models.dashboard()["review"]["active"]==1
    restored=presence.local_candidates(None,"fast").ticket
    assert restored[0] not in (old[0],current[0])
    for _ in range(3):
        log(current)
    assert models.dashboard()["review"]["active"]==1


def test_late_manual_rollback_cannot_remove_previous_profile():
    manage("apply")
    manage("measure")
    manage("apply")
    ticket=presence.local_candidates(None,"fast").ticket
    def failure(_):
        for _ in range(3):
            log(ticket)
        return True
    assert "changed" in manage("rollback",failure)
    assert models.dashboard()["review"]["active"]==1


def test_fallback_or_manual_choice_does_not_count(monkeypatch):
    from urllib.error import URLError
    manage("apply")
    class Fake:
        def open(self,*args,**kwargs):
            raise URLError("offline")
    monkeypatch.setattr(presence,"build_opener",lambda *_:Fake())
    for _ in range(3):
        with pytest.raises(HTTPException):
            presence.answer(presence.Conversation(text="hello"),requested_model="small")
    assert models.dashboard()["review"]["health"]==[]
    assert models.dashboard()["review"]["active"]==1


def test_model_change_during_approval(state):
    def change(_):
        state[1]["digest"]="different"
        return True
    assert "changed" in manage("apply",change)
    assert models.dashboard()["review"]["active"] is None


@pytest.mark.parametrize("mutation",[{"ok":False},{"passed":0},{"failed_cases":[1]},{"suite":1},
                                    {"digest":"other"},{"latency_ms":-2},{"quality":0},{"attempted":1}])
def test_incomplete_benchmark_blocked(mutation):
    with models.store() as db:
        results=json.loads(db.execute("SELECT results FROM model_tests").fetchone()[0])
        db.execute("UPDATE model_tests SET results=?",(json.dumps([dict(r,**mutation) for r in results]),))
    assert not models.dashboard()["review"]["can_apply"]
    assert "No changes" in manage("apply")


def test_detect_slow_responses():
    for _ in range(5):
        models.log_time("coding","slow",time.perf_counter()-6,True)
    assert "6.0 seconds" in manage("review")
