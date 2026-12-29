from pathlib import Path
import sys

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import research_sources as research, live_skills, presence, learned_documents


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(live_skills, "DB", tmp_path/"test.db")
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(presence, "confirm", lambda *_:True)
    monkeypatch.setattr(learned_documents, "location", lambda: tmp_path/"library.db")
    monkeypatch.setattr(learned_documents, "embeddings", lambda texts,stop:[None]*len(texts))
    monkeypatch.setattr(presence, "answer", lambda prompt:"Model interpretation [1] and [2].")
    monkeypatch.setattr(research, "get_json", lambda url: pytest.fail("unexpected network"))


def ask(text, remote=False):
    return presence.routes(remote=remote).routes[0].endpoint(presence.Conversation(text=text))


def test_github_to_library(monkeypatch):
    data = {"items":[{"full_name":"demo/project","description":"Basic project"},
                     {"full_name":"demo/private","description":"Secret project","private":True},
                     {"full_name":"demo/other","description":"Advanced project"}]}
    monkeypatch.setattr(research,"get_json",lambda url:data)
    reply = ask("Search GitHub for projects")
    ref = reply["research"]["save"]
    assert "Model interpretation" in reply["reply"] and "demo/private" not in reply["reply"]
    assert ask("Show research history")["research"]["history"] == [ref]
    assert ask("Show "+ref)["research"]["save"] == ref
    assert "Learned" in ask("Save "+ref+" to my library")["reply"]
    retrieved = ask("Search my library for project")["reply"]
    assert "https://github.com/demo/project" in retrieved and "Model interpretation" not in retrieved


def test_doi_deduplication(monkeypatch):
    def fake(url):
        if "openalex" in url:
            return {"results":[{"title":"Cats", "doi":"https://doi.org/10.1234/A",
                                "abstract_inverted_index":{"animals":[1],"Small":[0]}}]}
        return {"message":{"items":[{"title":["Cats too"], "DOI":"10.1234/a","abstract":"Small mammals."}]}}
    monkeypatch.setattr(research, "get_json",fake)
    result = ask("Find papers on cats")["reply"]
    assert "Small animals" in result and "Only one" in result and "Small mammals" not in result


def test_missing_coverage(monkeypatch):
    def offline(url):
        raise OSError()
    monkeypatch.setattr(research,"get_json",offline)
    assert "No readable" in ask("Research computer vision")["reply"]
    assert "BLOCKED" in ask("Show research history")["reply"]


def test_citation_checks(monkeypatch):
    monkeypatch.setattr(presence, "answer", lambda prompt:"Fabrication [9] [2]")
    first = "This is a common statement that is repeated by both pages."
    def fake(_,url,article):
        return {"source":url,"excerpt":first+" "+url}
    monkeypatch.setattr(research, "fetch_public_text", fake)
    result = ask("Compare sources https://example.org and https://example.net")["reply"]
    assert "Fabrication" not in result and "Repeated wording" in result and "independence" in result


@pytest.mark.parametrize("text", ["Find papers on robots", "Search GitHub for FastAPI",
                                  "Compare sources https://example.org and https://example.net"])
def test_permissions(monkeypatch, text):
    monkeypatch.setattr(presence,"confirm",lambda *_: False)
    assert "declined" in ask(text)["reply"]
    with pytest.raises(HTTPException) as error:
        ask(text, True)
    assert error.value.status_code == 403
