"""Exercise the actual local backup with a bad first response and no tool dispatch."""
from io import BytesIO
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import live_models, live_skills, presence

client=presence.build_opener(presence.ProxyHandler({}),presence.NoRedirect())
calls=[]

class BrokenPrimary:
    def open(self,req,timeout):
        if isinstance(req,str):
            assert req=="http://127.0.0.1:11434/api/tags"
            return client.open(req,timeout=timeout)
        assert req.full_url=="http://127.0.0.1:11434/api/chat"
        calls.append(json.loads(req.data)["model"])
        if len(calls)==1:
            return BytesIO(b'{"message":{"content":"not a valid plan"}}')
        return client.open(req,timeout=timeout)

with TemporaryDirectory() as folder, patch.object(live_skills,"DB",Path(folder)/"results.db"), \
     patch.object(presence,"build_opener",lambda *_:BrokenPrimary()), \
     patch.object(presence,"perform",side_effect=AssertionError("Unexpected dispatch")):
    draft=presence.propose(presence.Conversation(text="List tasks, then list reminders."))
    print("Draft",draft)
    with live_models.store() as db:
        rows=db.execute("SELECT model,success,latency FROM response_times ORDER BY id").fetchall()
    print("Attempts (model, accepted, ms)",rows)
    assert len(calls)==2 and calls[0]!=calls[1] and [r[1] for r in rows]==[0,1]
    assert [s.kind for s in live_skills.plan(draft)]==["list tasks","list reminders"]
    print("PASS real local fallback preserved the requested order without dispatch")
