from nexora_os.backend.ai_runtime import CognitiveModelSystem
import pytest


@pytest.mark.parametrize("cost",["paid","PAID","unknown",None])
def test_request_cannot_relax_cost_policy(monkeypatch,cost):
    runtime=object.__new__(CognitiveModelSystem)
    snapshot={"privacy_policy":{"privacy_mode":"LOCAL_PREFERRED","zero_cost_only":True,"allow_paid_usage":False},
              "model_role_assignments":{"GENERAL":{"provider":"EXTERNAL","status":"READY","cost_mode":cost}}}
    monkeypatch.setattr(runtime,"snapshot",lambda refresh:snapshot)
    result=runtime.route(requirements={"zero_cost_only":False,"allow_paid_usage":True})
    assert not result["ok"] and result["blocked"]
    assert runtime.routes_for_ui()[0]["status"]=="BLOCKED"


def test_local_only_is_a_floor(monkeypatch):
    runtime=object.__new__(CognitiveModelSystem)
    snapshot={"privacy_policy":{"privacy_mode":"LOCAL_ONLY","zero_cost_only":True,"allow_paid_usage":False},
              "model_role_assignments":{"GENERAL":{"provider":"EXTERNAL","status":"READY","cost_mode":"free_verified"}}}
    monkeypatch.setattr(runtime,"snapshot",lambda refresh:snapshot)
    result=runtime.route(requirements={"privacy_mode":"LOCAL_PREFERRED"})
    assert not result["ok"] and result["blocked"]
    assert runtime.routes_for_ui()[0]["status"]=="BLOCKED"
    snapshot["privacy_policy"]["privacy_mode"]="LOCAL_PREFERRED"
    assert runtime.route()["selected"]["provider"]=="EXTERNAL"


def test_missing_models_are_not_local_capabilities(monkeypatch):
    runtime=object.__new__(CognitiveModelSystem)
    snapshot={"privacy_policy":{"privacy_mode":"LOCAL_ONLY","zero_cost_only":True},
              "model_role_assignments":runtime._role_assignments({"models":[]})}
    monkeypatch.setattr(runtime,"snapshot",lambda refresh:snapshot)
    for task in ("image generation","image editing","vision","coding","general"):
        result=runtime.route(task)
        assert not result["ok"] and result["selected"]["status"]=="MISSING"
    assert runtime.route("computer use")["selected"]["provider"]=="DETERMINISTIC"


def ready(name: str) -> dict:
    return {
        "name": name,
        "status": "READY",
        "capabilities": CognitiveModelSystem._infer_model_capabilities(name),
    }


def test_recommended_models_are_selected_for_compatible_roles(monkeypatch) -> None:
    monkeypatch.setenv("AERIS_OLLAMA_MODEL", "qwen3.5:4b")
    monkeypatch.setenv("AERIS_OLLAMA_VISION_MODEL", "qwen3.5:4b")
    monkeypatch.setenv("AERIS_OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b")
    models = [
        ready("deepseek-coder:latest"),
        ready("llava:latest"),
        ready("nomic-embed-text:latest"),
        ready("qwen3.5:4b"),
        ready("qwen3-embedding:0.6b"),
    ]

    assert CognitiveModelSystem._select_local_model("GENERAL", models)["name"] == "qwen3.5:4b"
    assert CognitiveModelSystem._select_local_model("CODING_ADVANCED", models)["name"] == "qwen3.5:4b"
    assert CognitiveModelSystem._select_local_model("VISION", models)["name"] == "qwen3.5:4b"
    assert CognitiveModelSystem._select_local_model("COMPUTER_USE", models)["name"] == "qwen3.5:4b"
    assert CognitiveModelSystem._select_local_model("EMBEDDING", models)["name"] == "qwen3-embedding:0.6b"


def test_embedding_model_is_not_assigned_to_conversation() -> None:
    models = [ready("qwen3-embedding:0.6b")]

    assert CognitiveModelSystem._select_local_model("GENERAL", models) is None
    assert CognitiveModelSystem._select_local_model("EMBEDDING", models)["name"] == "qwen3-embedding:0.6b"


def test_compact_fallback_only_for_images():
    models = [ready("qwen3.5:2b")]
    for role in ("VISION", "OCR"):
        assert CognitiveModelSystem._select_local_model(role, models) == models[0]
    for role in ("COMPUTER_USE", "FAST", "GENERAL"):
        assert CognitiveModelSystem._select_local_model(role, models) is None
