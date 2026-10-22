from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any

from .features import HashingVectorizer, dot, sigmoid


@dataclass(slots=True)
class LinearModelState:
    name: str
    kind: str
    dimensions: int
    labels: list[str]
    weights: dict[str, list[float]] = field(default_factory=dict)
    bias: dict[str, float] = field(default_factory=dict)
    trained_samples: int = 0
    parameters: int = 0
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "LinearModelState":
        return cls(
            name=str(payload["name"]),
            kind=str(payload["kind"]),
            dimensions=int(payload["dimensions"]),
            labels=[str(label) for label in payload.get("labels", [])],
            weights={str(k): [float(v) for v in vals] for k, vals in payload.get("weights", {}).items()},
            bias={str(k): float(v) for k, v in payload.get("bias", {}).items()},
            trained_samples=int(payload.get("trained_samples", 0)),
            parameters=int(payload.get("parameters", 0)),
            created_at=float(payload.get("created_at") or time.time()),
        )


class BinaryLinearNetwork:
    kind = "binary_linear"

    def __init__(self, name: str, dimensions: int = 256) -> None:
        self.name = name
        self.vectorizer = HashingVectorizer(dimensions)
        self.weights = [0.0] * self.vectorizer.dimensions
        self.bias = 0.0
        self.trained_samples = 0

    def train(self, samples: list[tuple[dict[str, Any], int]], *, epochs: int = 12, lr: float = 0.18) -> dict[str, Any]:
        if not samples:
            return {"ok": False, "error": "no_samples"}
        for _ in range(max(1, epochs)):
            for payload, label in samples:
                vector = self.vectorizer.encode(payload)
                predicted = sigmoid(dot(self.weights, vector) + self.bias)
                error = float(label) - predicted
                for i, value in enumerate(vector):
                    self.weights[i] += lr * error * value
                self.bias += lr * error
        self.trained_samples += len(samples)
        return {"ok": True, "samples": len(samples), "epochs": epochs}

    def predict(self, payload: dict[str, Any]) -> dict[str, Any]:
        score = sigmoid(dot(self.weights, self.vectorizer.encode(payload)) + self.bias)
        return {"label": "positive" if score >= 0.5 else "negative", "score": score}

    def state(self) -> LinearModelState:
        return LinearModelState(
            name=self.name,
            kind=self.kind,
            dimensions=self.vectorizer.dimensions,
            labels=["negative", "positive"],
            weights={"positive": self.weights},
            bias={"positive": self.bias},
            trained_samples=self.trained_samples,
            parameters=len(self.weights) + 1,
        )

    @classmethod
    def from_state(cls, state: LinearModelState) -> "BinaryLinearNetwork":
        model = cls(state.name, state.dimensions)
        model.weights = list(state.weights.get("positive", [0.0] * state.dimensions))
        model.bias = float(state.bias.get("positive", 0.0))
        model.trained_samples = state.trained_samples
        return model


class MulticlassLinearNetwork:
    kind = "multiclass_linear"

    def __init__(self, name: str, labels: list[str], dimensions: int = 256) -> None:
        self.name = name
        self.labels = sorted(set(labels)) or ["UNKNOWN"]
        self.vectorizer = HashingVectorizer(dimensions)
        self.weights = {label: [0.0] * self.vectorizer.dimensions for label in self.labels}
        self.bias = {label: 0.0 for label in self.labels}
        self.trained_samples = 0

    def train(self, samples: list[tuple[dict[str, Any], str]], *, epochs: int = 14, lr: float = 0.14) -> dict[str, Any]:
        if not samples:
            return {"ok": False, "error": "no_samples"}
        for _, label in samples:
            if label not in self.weights:
                self.labels.append(label)
                self.weights[label] = [0.0] * self.vectorizer.dimensions
                self.bias[label] = 0.0
        for _ in range(max(1, epochs)):
            for payload, expected in samples:
                vector = self.vectorizer.encode(payload)
                predicted = self.predict(payload)["label"]
                if predicted == expected:
                    continue
                for i, value in enumerate(vector):
                    self.weights[expected][i] += lr * value
                    self.weights[predicted][i] -= lr * value
                self.bias[expected] += lr
                self.bias[predicted] -= lr
        self.trained_samples += len(samples)
        return {"ok": True, "samples": len(samples), "epochs": epochs, "labels": self.labels}

    def predict(self, payload: dict[str, Any]) -> dict[str, Any]:
        vector = self.vectorizer.encode(payload)
        scores = {
            label: dot(weights, vector) + self.bias.get(label, 0.0)
            for label, weights in self.weights.items()
        }
        label = max(scores, key=scores.get)
        ranked = sorted(scores.items(), key=lambda row: row[1], reverse=True)
        return {"label": label, "score": scores[label], "ranking": [{"label": k, "score": v} for k, v in ranked]}

    def state(self) -> LinearModelState:
        return LinearModelState(
            name=self.name,
            kind=self.kind,
            dimensions=self.vectorizer.dimensions,
            labels=self.labels,
            weights=self.weights,
            bias=self.bias,
            trained_samples=self.trained_samples,
            parameters=sum(len(row) for row in self.weights.values()) + len(self.bias),
        )

    @classmethod
    def from_state(cls, state: LinearModelState) -> "MulticlassLinearNetwork":
        model = cls(state.name, state.labels, state.dimensions)
        model.weights = {label: list(weights) for label, weights in state.weights.items()}
        model.bias = dict(state.bias)
        model.trained_samples = state.trained_samples
        return model


class ActionPolicyNetwork(MulticlassLinearNetwork):
    def __init__(self, labels: list[str] | None = None, dimensions: int = 256) -> None:
        super().__init__("action_policy", labels or ["launch_app", "focus_window", "type_text", "mouse_click"], dimensions)


class ToolRouterNetwork(MulticlassLinearNetwork):
    def __init__(self, labels: list[str] | None = None, dimensions: int = 256) -> None:
        super().__init__("tool_router", labels or ["API", "MCP", "CLI", "DOM", "UIA", "keyboard", "vision", "mouse", "skill"], dimensions)


class ModelRouterNetwork(MulticlassLinearNetwork):
    def __init__(self, labels: list[str] | None = None, dimensions: int = 256) -> None:
        super().__init__("model_router", labels or ["LOCAL_OLLAMA", "CLOUD_LLM", "VISION", "MISSING"], dimensions)


class FailureClassifier(MulticlassLinearNetwork):
    def __init__(self, labels: list[str] | None = None, dimensions: int = 256) -> None:
        super().__init__(
            "failure_classifier",
            labels
            or [
                "WRONG_TARGET",
                "FOCUS_CHANGED",
                "WINDOW_MOVED",
                "DPI_ERROR",
                "APPLICATION_CHANGED",
                "CONTROL_NOT_FOUND",
                "TIMEOUT",
                "MODEL_ERROR",
                "PROVIDER_ERROR",
                "INSUFFICIENT_PERMISSION",
                "CAPABILITY_MISSING",
                "UNKNOWN",
            ],
            dimensions,
        )


class SuccessPredictor(BinaryLinearNetwork):
    def __init__(self, dimensions: int = 256) -> None:
        super().__init__("success_predictor", dimensions)


def model_from_state(payload: dict[str, Any]) -> BinaryLinearNetwork | MulticlassLinearNetwork:
    state = LinearModelState.from_dict(payload)
    if state.name == "success_predictor":
        model = SuccessPredictor(state.dimensions)
        model.weights = list(state.weights.get("positive", [0.0] * state.dimensions))
        model.bias = float(state.bias.get("positive", 0.0))
        model.trained_samples = state.trained_samples
        return model
    if state.name == "action_policy":
        model = ActionPolicyNetwork(state.labels, state.dimensions)
    elif state.name == "tool_router":
        model = ToolRouterNetwork(state.labels, state.dimensions)
    elif state.name == "model_router":
        model = ModelRouterNetwork(state.labels, state.dimensions)
    elif state.name == "failure_classifier":
        model = FailureClassifier(state.labels, state.dimensions)
    elif state.kind == "binary_linear":
        return BinaryLinearNetwork.from_state(state)
    else:
        model = MulticlassLinearNetwork(state.name, state.labels, state.dimensions)
    model.weights = {label: list(weights) for label, weights in state.weights.items()}
    model.bias = dict(state.bias)
    model.trained_samples = state.trained_samples
    return model
