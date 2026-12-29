from datetime import datetime,timedelta,timezone
import json
import pytest
from backend import presence,outcome_review as review,report_chat,live_skills


@pytest.fixture
def local(tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"isolated.db")
    def unexpected(*args,**kwargs):
        pytest.fail("No model, desktop action or confirmation expected")
    for name in ("answer","launch","confirm"):
        monkeypatch.setattr(presence,name,unexpected)
    def turn(text,remote=False,**kw):
        return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=text,**kw))
    return turn,tmp_path/"security_audit.jsonl"


def test_actual_checks(local):
    ask,log=local
    result=ask("Aeris, what keeps failing?",conversation_only=True)
    assert result["private"] and result["verified"] and "0 flagged outcomes" in result["reply"]
    assert not log.exists()
    assert all(review.check(action)=="passed" for action in review.CHECKS)


def test_repeated_failure_then_recovery(local,monkeypatch):
    ask,log=local
    with monkeypatch.context() as patch:
        patch.setattr(report_chat,"metrics",lambda *_:"first reading only")
        for status in ("unverified","denied","cancelled","missing_input","error","error"):
            presence.audit(review.LOCAL,"automation_report",status)
        bad=ask("review your failures")
        assert not bad["verified"] and "Investigate Saved reports" in bad["reply"]
    rows=list(map(json.loads,log.read_text().splitlines()))
    assert [row.get("self_check") for row in rows]==[None]*4+["failed",None]
    fresh=ask("show your improvement plan")
    assert fresh["verified"] and "Earlier automatic checks · 0 passed, 1 failed" in fresh["reply"]
    assert "3 flagged, 0 completed or verified, 1 missing inputs" in fresh["reply"]


def test_irrelevant_and_old(local):
    ask,log=local
    for source in ("a registered device","untrusted"):
        presence.audit(source,"open","error")
    presence.audit(review.LOCAL,"sensitive command","failed")
    old=dict(event="presence",source=review.LOCAL,action="open",result="error",
             at=(datetime.now(timezone.utc)-timedelta(days=31)).isoformat())
    with log.open("a") as output:
        output.write(json.dumps(old)+"\ninvalid\n[]\n")
    answer=ask("show your recent failures")["reply"]
    assert "0 flagged outcomes" in answer and "sensitive command" not in answer


def test_boundaries(local):
    ask,_=local
    for options in (dict(remote=True),dict(document="other"),dict(choice="chrome")):
        with pytest.raises(presence.HTTPException) as error:
            ask("review your failures",**options)
        assert error.value.status_code==403
    assert not ask("what keeps failing",conversation_only=True)["verified"]


def test_no_inputs(local):
    ask,log=local
    assert not ask("Show my latest daily report")["verified"]
    assert json.loads(log.read_text())["result"]=="missing_input"
    assert "0 flagged outcomes" in ask("review your reliability")["reply"]


def test_exception_does_not_break_action(local,monkeypatch):
    ask,log=local
    def broken(action):
        raise RuntimeError("sensitive")
    monkeypatch.setattr(review,"probe",broken)
    for _ in range(2):
        presence.audit(review.LOCAL,"open","error")
    assert "unavailable" in log.read_text() and "sensitive" not in log.read_text()
    assert not ask("run your self checks")["verified"]


def test_snapshot_comparison():
    text=report_chat.metrics("CPU 75% / 0% / 0% · memory 12% / 60% / 60%",
                             "CPU 50% / 50% / 50% · memory 40% / 40% / 40%")
    assert "25% → 50% (+25 percentage points)" in text
    assert "44% → 40% (-4 percentage points)" in text
    assert "20% → 40%" in report_chat.metrics("CPU 20%","CPU 30% / 50%")
