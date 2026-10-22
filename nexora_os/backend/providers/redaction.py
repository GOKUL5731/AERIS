from __future__ import annotations

import re
from typing import Any


SECRET_PATTERNS = [
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[A-Za-z0-9._\-+/=]+"),
    re.compile(r"(?i)(api[ _-]?key[\"'\s:=]+)[A-Za-z0-9._\-+/=]{8,}"),
    re.compile(r"(?i)(token[\"'\s:=]+)[A-Za-z0-9._\-+/=]{8,}"),
    re.compile(r"(?i)((?:password|passcode|client_secret|device_token|secret)(?:\s+is)?[\"'\s:=]+)[^\s\"',;]+"),
    re.compile(r"\bgsk_[A-Za-z0-9]{12,}\b"),
    re.compile(r"\bsk-or-v1-[A-Za-z0-9._\-]{12,}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
]


def redact_text(value: str) -> str:
    redacted = value
    for pattern in SECRET_PATTERNS:
        if pattern.groups >= 1:
            redacted = pattern.sub(lambda m: f"{m.group(1)}[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def redact(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    if isinstance(value, dict):
        output: dict[Any, Any] = {}
        for key, item in value.items():
            key_text = str(key).lower()
            if any(part in key_text for part in ("secret", "token", "api_key", "apikey", "authorization", "password")):
                output[key] = "[REDACTED]" if item else item
            else:
                output[key] = redact(item)
        return output
    return value
