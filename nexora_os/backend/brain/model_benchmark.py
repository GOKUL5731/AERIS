from __future__ import annotations

import time
from typing import Any


BENCHMARK_PROMPTS: dict[str, str] = {
    "FAST": "Reply with exactly: OK",
    "MAIN": "In one sentence, explain why verification after computer actions matters.",
    "CODING": "Write one Python expression that returns 25 * 47.",
    "VISION": "Reply with exactly: VISION_READY",
    "EMBEDDING": "Reply with exactly: EMBED_READY",
    "VERIFIER": "Return JSON: {\"verified\": true, \"reason\": \"ok\"}",
}


class ModelBenchmarkRunner:
    def __init__(self, llm: Any, router: Any) -> None:
        self.llm = llm
        self.router = router

    def run(self, role: str = "FAST", model: str = "") -> dict[str, Any]:
        role = role.upper()
        route = self.router.route(role.lower(), {"role": role})
        selected = model or route.get("selected_model") or ""
        if not selected:
            return {"ok": False, "role": role, "model": "", "error": "no_ready_model"}

        prompt = BENCHMARK_PROMPTS.get(role, BENCHMARK_PROMPTS["MAIN"])
        started = time.perf_counter()
        result = self.llm.generate(prompt, system="Be concise. Follow the instruction exactly.", model=selected)
        latency_ms = (time.perf_counter() - started) * 1000.0
        message = str(result.get("message") or "")
        approx_tokens = max(1, len(message.split()))
        tokens_per_sec = approx_tokens / max(0.001, latency_ms / 1000.0)
        quality = self._quality(role, message, bool(result.get("ok")))
        metrics = {
            "ok": bool(result.get("ok")) and quality >= 0.5,
            "role": role,
            "model": selected,
            "latency_ms": round(latency_ms, 2),
            "tokens_per_sec": round(tokens_per_sec, 2),
            "quality": quality,
            "message_sample": message[:240],
            "provider_result": {k: v for k, v in result.items() if k != "message"},
        }
        metrics["benchmark"] = self.router.record_benchmark(selected, role, metrics)
        return metrics

    @staticmethod
    def _quality(role: str, message: str, ok: bool) -> float:
        if not ok:
            return 0.0
        lowered = message.lower()
        if role == "FAST":
            return 1.0 if "ok" in lowered else 0.4
        if role == "CODING":
            return 1.0 if "25" in lowered and "47" in lowered or "1175" in lowered else 0.5
        if role == "VISION":
            return 1.0 if "vision" in lowered else 0.4
        if role == "EMBEDDING":
            return 1.0 if "embed" in lowered else 0.4
        if role == "VERIFIER":
            return 1.0 if "verified" in lowered and "true" in lowered else 0.5
        return 0.8 if message.strip() else 0.0
