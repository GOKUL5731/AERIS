from nexora_os.backend.brain.model_router import ModelRouter


def test_model_router_excludes_corrupt_models_and_assigns_roles() -> None:
    router = ModelRouter(lambda: {
        "provider": "ollama",
        "ready": True,
        "models": [
            {"name": "broken-llama:latest", "status": "CORRUPT"},
            {"name": "deepseek-coder:latest", "status": "READY", "size": 4_000_000_000},
            {"name": "nomic-embed-text:latest", "status": "READY", "size": 300_000_000},
        ],
    })

    coding = router.route("coding", {})
    embedding = router.route("embedding", {})
    registry = router.discover_models()

    assert coding["selected_model"] == "deepseek-coder:latest"
    assert embedding["selected_model"] == "nomic-embed-text:latest"
    assert "broken-llama:latest" not in coding["all_models"]
    assert registry["roles"]["CODING"]["model"] == "deepseek-coder:latest"


def test_benchmark_history_overrides_name_heuristics() -> None:
    router = ModelRouter(lambda: {
        "provider": "ollama",
        "ready": True,
        "models": [
            {"name": "qwen-main:latest", "status": "READY"},
            {"name": "mistral-main:latest", "status": "READY"},
        ],
    })

    router.record_benchmark("mistral-main:latest", "MAIN", {
        "ok": True,
        "latency_ms": 500,
        "tokens_per_sec": 40,
        "quality": 1.0,
    })

    route = router.route("reasoning", {})

    assert route["selected_model"] == "mistral-main:latest"
    assert route["reason"] == "best_benchmark"
