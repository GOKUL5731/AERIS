from __future__ import annotations

import hashlib
import json
import math
from typing import Any


class HashingVectorizer:
    """Small deterministic feature encoder for AERIS action-learning models."""

    def __init__(self, dimensions: int = 256) -> None:
        self.dimensions = max(32, int(dimensions))

    def encode(self, payload: dict[str, Any] | str) -> list[float]:
        text = payload if isinstance(payload, str) else json.dumps(payload, sort_keys=True, default=str)
        vector = [0.0] * self.dimensions
        for token in self._tokens(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            index = value % self.dimensions
            sign = -1.0 if value & 1 else 1.0
            vector[index] += sign
        norm = math.sqrt(sum(item * item for item in vector)) or 1.0
        return [item / norm for item in vector]

    @staticmethod
    def _tokens(text: str) -> list[str]:
        current: list[str] = []
        tokens: list[str] = []
        for char in text.lower():
            if char.isalnum() or char in {"_", "-", "."}:
                current.append(char)
            elif current:
                tokens.append("".join(current))
                current = []
        if current:
            tokens.append("".join(current))
        return tokens or ["empty"]


def dot(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


def sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-value)
        return 1.0 / (1.0 + z)
    z = math.exp(value)
    return z / (1.0 + z)

