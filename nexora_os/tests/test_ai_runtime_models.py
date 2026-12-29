from nexora_os.backend.ai_runtime import CognitiveModelSystem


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
