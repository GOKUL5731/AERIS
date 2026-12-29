import json
import sys
from pathlib import Path
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_models as models, live_skills as skills, presence
from backend.brain.model_benchmark import ModelBenchmarkRunner
from backend.brain.model_router import ModelRouter


def test_measurement_does_not_self_reference():
    class Local:
        def generate(self, *args, **kw):
            return {"ok": True, "message": "OK"}

    router = ModelRouter(lambda: {"models": [{"name": "local-model"}]})
    data = ModelBenchmarkRunner(Local(), router).run("FAST")
    assert json.loads(json.dumps(data))["benchmark"]["ok"]
    assert router.record_benchmark("model", "FAST", {"quality": 0, "ok": True})["quality"] == 0


def test_benchmark_rollout_and_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "DB", tmp_path / "data.db")
    available = [
        {"name": "large", "size": 480000000, "digest": "a"},
        {"name": "small", "size": 250000000, "digest": "b"},
    ]
    monkeypatch.setattr(presence, "local_models", lambda *a: list(available))
    answers = {text: expected for cases in models.CASES.values() for text, expected in cases}

    def probe(opener, name, prompt):
        return (answers.get(prompt, "ok") if name == "small" else "bad", 20.0, 50.0)

    monkeypatch.setattr(models, "probe", probe)

    def stop():
        pass

    assert "Proposed selection" in models.manage("measure", stop)
    assert presence.local_candidates(None, "chat") == ["large", "small"]
    assert "Active selection" in models.manage("apply", stop)
    assert presence.local_candidates(None, "chat") == ["small", "large"]
    available[1]["digest"] = "c"
    assert presence.local_candidates(None, "chat")[0] == "large"
    available[1]["digest"] = "b"
    assert "restored" in models.manage("rollback", stop)
    assert presence.local_candidates(None, "chat")[0] == "large"
    models.log_time("chat", "small", time.perf_counter(), False)
    assert "1 failed of 1" in models.manage("timing", stop)
    for text in ("apply model recommendations", "rollback model selection"):
        (step,) = skills.plan(text)
        assert step.kind in skills.LOCAL_ACTIONS and presence.needs_confirmation(
            [step], "the local dashboard"
        )


def test_stop_never_publishes_partial_result(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "DB", tmp_path / "items.db")
    monkeypatch.setattr(presence, "local_models", lambda *a: [{"name": "test", "digest": "a"}])
    monkeypatch.setattr(models, "probe", lambda *args: ("ok", 10, 1))
    count = 0

    def stop():
        nonlocal count
        count += 1
        if count == 4:
            raise InterruptedError

    with pytest.raises(InterruptedError):
        models.manage("measure", stop)
    with models.store() as db:
        assert db.execute("SELECT count(*) FROM model_tests").fetchone()[0] == 0


def test_direct_local_answer_uses_only_requested_model(tmp_path,monkeypatch):
    from io import BytesIO
    from fastapi import HTTPException
    from urllib.error import URLError
    monkeypatch.setattr(skills,"DB",tmp_path/"models.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    calls=[]
    class Local:
        def open(self,req,timeout):
            if isinstance(req,str):
                rows=[{"name":"qwen3.5:4b","size":3300000000},
                      {"name":"granite4:micro","size":2100000000},
                      {"name":"remote:1b","size":1200000000,"remote_host":"outside"},
                      {"name":"abc-embed:1b","size":1100000000}]
                return BytesIO(json.dumps({"models":rows}).encode())
            body=json.loads(req.data)
            calls.append((body["model"],body["messages"][-1]["content"]))
            if body["model"]=="qwen3.5:4b":
                raise URLError("unavailable")
            return BytesIO(json.dumps({"message":{"content":json.dumps({"tone":"warm","reply":"Sample"})}}).encode())
    monkeypatch.setattr(presence,"build_opener",lambda *_:Local())
    post=presence.routes().routes[0].endpoint
    assert post(presence.Conversation(text="Mira, ask Granite Open Chrome"))["model"]=="granite4:micro"
    assert calls==[("granite4:micro","Open Chrome")]
    for name in ["remote:1b","abc-embed:1b","missing:1b"]:
        with pytest.raises(HTTPException) as exc:
            post(presence.Conversation(text=f"Ask {name} hello"))
        assert exc.value.status_code==422
    with pytest.raises(HTTPException) as exc:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text="ask granite hello"))
    assert exc.value.status_code==403
    assert len(calls)==1
    assert presence.answer(presence.Conversation(text="Hi"))=="Sample"
    assert calls[-2:]==[("qwen3.5:4b","Hi"),("granite4:micro","Hi")]


def test_local_model_display_rejects_stale_scores(tmp_path,monkeypatch):
    monkeypatch.setattr(skills,"DB",tmp_path/"data.db")
    available=[{"name":"granite4:micro","size":2100000000,"digest":"current"}]
    monkeypatch.setattr(presence,"local_models",lambda *_:available)
    row=dict(suite=2,model="granite4:micro",digest="current",role="MAIN",passed=9,total=9,latency_ms=445)
    with models.store() as db:
        db.execute("INSERT INTO model_tests(stamp,results) VALUES(?,?)",(1,json.dumps([row])))
    assert models.dashboard()["models"][0]["scores"][0]["total"]==9
    available[0]["digest"]="changed"
    assert not models.dashboard()["models"][0]["scores"]
