"""Run a full isolated local benchmark, then exercise automatic model rollback."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import live_models, live_skills, presence


def exercise():
    with tempfile.TemporaryDirectory() as scratch:
        live_skills.DB = Path(scratch)/"trials.db"
        presence.DATA = Path(scratch)
        stop = presence.check_stop
        base = build_opener(ProxyHandler({}),presence.NoRedirect())
        before = presence.local_candidates(base,"fast")
        print("Baseline",before,flush=True)
        print(live_models.manage("measure",stop),flush=True)
        assert not presence.local_candidates(base,"fast").ticket
        proposed = live_models.dashboard()["review"]
        assert proposed["can_apply"]
        print(live_models.manage("review",stop),flush=True)
        assert "Active selection" in live_models.manage("apply",stop,lambda _:True)
        trial = presence.local_candidates(base,"fast")
        assert trial.ticket, "No measured model available for short requests"
        print("Trial",trial,flush=True)
        assert presence.answer(presence.Conversation(text="Say hello briefly."))
        assert any(row["calls"] for row in live_models.dashboard()["review"]["health"])

        class Failure:
            def open(self, req, timeout):
                if isinstance(req,str):
                    return base.open(req,timeout=timeout)
                if json.loads(req.data)["model"]==trial[0]:
                    raise URLError("Test failure")
                return base.open(req,timeout=timeout)
        with patch.object(presence,"build_opener",lambda *_:Failure()):
            for _ in range(3):
                assert presence.answer(presence.Conversation(text="Say hello briefly."))
        assert presence.local_candidates(base,"fast")==before
        status = live_models.dashboard()["review"]
        assert not status["active"] and not status["can_apply"]
        assert status["events"][0]["action"]=="automatic rollback"
        print("Live fallback and isolated rollback passed",flush=True)


if __name__=="__main__":
    exercise()
