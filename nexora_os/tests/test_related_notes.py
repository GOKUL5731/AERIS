from io import BytesIO
import json

from backend import live_skills, presence, related_notes


class Local:
    remote = False

    def open(self, request, timeout):
        if isinstance(request, str):
            assert request == related_notes.API + "tags"
            return BytesIO(
                json.dumps(
                    {"models": [{"name": related_notes.MODEL, "size": 500000000, "remote_host": self.remote}]}
                ).encode()
            )
        assert not self.remote and request.full_url == related_notes.API + "embed"
        assert json.loads(request.data)["input"] == ["transport", "bread recipe", "train ticket"]
        return BytesIO(b'{"embeddings":[[1,0],[0,1],[1,0]]}')


def test_local_retrieval(tmp_path, monkeypatch):
    monkeypatch.setattr(live_skills, "DB", tmp_path / "notes.db")
    for text in ("remember train ticket", "add task private", "remember bread recipe"):
        live_skills.notebook(live_skills.plan(text)[0])
    steps = live_skills.plan("Find related notes about transport")
    assert steps[0].kind == "related" and steps[0].kind in live_skills.LOCAL_ACTIONS
    assert not presence.needs_confirmation(steps, "the local dashboard")
    client = Local()
    assert related_notes.search("transport", client, lambda: None).splitlines()[1] == "#1 train ticket"
    client.remote = True
    result = related_notes.search("bread", client, lambda: None)
    assert "Exact matches only" in result and "bread recipe" in result and "ticket" not in result
