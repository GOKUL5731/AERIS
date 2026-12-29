import asyncio
from datetime import datetime, timedelta
from threading import Event
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from backend import (
    server,
    briefing_schedule as schedule,
    live_graphs,
    live_skills,
    live_watch,
)


def stamp(day=0, hour=9, minute=0):
    return (datetime(2026, 12, 21, hour, minute) + timedelta(days=day)).timestamp()


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "EMERGENCY_STOP_FILE", tmp_path / "stop")
    monkeypatch.setattr(live_skills, "DB", tmp_path / "tasks")
    monkeypatch.setattr(live_watch, "BACKGROUND_PAUSED", tmp_path / "pause")
    monkeypatch.setattr(live_watch, "AUTO_SETTING", tmp_path / "setting")
    monkeypatch.setattr(
        live_graphs,
        "summarize",
        lambda prompt, inputs, stop: {
            "ok": True,
            "text": inputs["list_tasks"],
            "model": "fixture",
        },
    )
    client = TestClient(server.app)
    spec = {
        "name": "Morning",
        "graph": {
            "nodes": [
                {"id": "list_tasks", "type": "list_tasks"},
                {"id": "summary", "type": "llm", "data": {"prompt": "Plan"}},
            ],
            "edges": [{"source": "list_tasks", "target": "summary"}],
        },
    }
    assert client.post("/workflows/graph/save", json=spec).status_code == 200
    return client


def tick(at, stop=lambda: None):
    return asyncio.run(schedule.tick(server.DATA_DIR, server.bus, stop, at))


def enable(rule="daily at 09:00"):
    schedule.configure(server.DATA_DIR, "Morning", rule, stamp(hour=8))


def history(client):
    return client.get("/workflows/briefing/Morning/reports").json()["reports"]


def test_catch_up_dedup_reopen_and_history_limit(setup):
    live_skills.notebook(live_skills.Step("task", "Write slides"))
    assert not tick(stamp())
    enable()
    assert not tick(stamp(hour=8, minute=59))
    assert "ready" in tick(stamp(hour=17))
    assert not tick(stamp(hour=22))
    assert "Write slides" in history(setup)[0]["result"]["outputs"]["summary"]["text"]
    for day in range(1, 10):
        assert tick(stamp(day))
    assert [row["date"] for row in history(setup)] == [
        datetime.fromtimestamp(stamp(d)).date().isoformat() for d in range(9, 2, -1)
    ]
    assert (
        setup.post(
            "/workflows/briefing/Morning/schedule", json={"rule": None}
        ).status_code
        == 200
    )
    assert not tick(stamp(10)) and len(history(setup)) == 7


def test_calendar_and_no_retroactive_runs(setup):
    enable("weekdays at 09:00")
    assert not tick(stamp(5)) and not tick(stamp(6))
    assert tick(stamp(7))
    enable("every wednesday at 09:00")
    assert not tick(stamp(8)) and tick(stamp(9))
    schedule.configure(server.DATA_DIR, "Morning", "daily at 09:00", stamp(10, 10))
    assert not tick(stamp(10, 11))
    assert tick(stamp(11))


def test_api_rejects_invalid_and_disables_changed_spec(setup):
    url = "/workflows/briefing/Morning/schedule"
    for rule in (
        "daily at 24:00",
        "every fun at 11:11",
        "weekdays at 12:60",
        {},
        False,
    ):
        assert setup.post(url, json={"rule": rule}).status_code == 422
    assert setup.post(url, json={"rule": "every friday at 11:35"}).status_code == 200
    assert (
        setup.get("/workflows/graphs").json()["graphs"][0]["schedule"]
        == "every friday at 11:35"
    )
    enable()
    spec = setup.get("/workflows/graph/Morning").json()
    spec["graph"]["nodes"][1]["data"]["prompt"] = "changed"
    setup.post("/workflows/graph/save", json=spec)
    assert not tick(stamp()) and not history(setup)
    spec["graph"]["nodes"][0]["type"] = "notify"
    setup.post("/workflows/graph/save", json=spec)
    assert setup.post(url, json={"rule": "daily at 10:30"}).status_code == 422


def test_stop_resume_and_interrupted_claim(setup):
    enable()

    def stop():
        raise InterruptedError()

    with pytest.raises(InterruptedError):
        tick(stamp(), stop)
    assert not history(setup)
    assert schedule.claim(server.DATA_DIR, stamp())
    assert not tick(stamp(minute=12))
    assert "Interrupted" in history(setup)[0]["result"]["error"]
    assert tick(stamp(1))


def test_parallel_ticks_and_cancel_while_running(setup, monkeypatch):
    ready, finish = Event(), Event()

    def delayed(*args):
        ready.set()
        assert finish.wait(5)
        return {"ok": True, "text": "late"}

    monkeypatch.setattr(live_graphs, "summarize", delayed)
    enable()
    with ThreadPoolExecutor() as pool:
        future = pool.submit(tick, stamp())
        assert ready.wait(5)
        assert not tick(stamp())
        schedule.configure(server.DATA_DIR, "Morning", None)
        finish.set()
        with pytest.raises(InterruptedError):
            future.result()
    report = history(setup)[0]["result"]
    assert not report["ok"] and not report["outputs"]
