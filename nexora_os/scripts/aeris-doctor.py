"""Read-only setup checks. Report missing names and steps, never secret values."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nexora_os.backend.providers.credential_vault import CredentialVault
from nexora_os.backend.runtime_revision import probe_running_revision


def report(cloud: str = "") -> dict:
    vault = CredentialVault()
    local_only = os.environ.get("AERIS_LOCAL_ONLY", "0").lower() in {"1", "true", "yes", "on"}
    edge_names = {"client_id": "CF_ACCESS_CLIENT_ID", "client_secret": "CF_ACCESS_CLIENT_SECRET",
                  "device_token": "AERIS_EDGE_DEVICE_TOKEN"}
    missing = [name for key, name in edge_names.items() if not vault.has_secret("EDGE", key)]
    providers = {provider: {"credential_present": vault.has_secret(provider, "api_key")}
                 for provider in ("GROQ", "OPENROUTER", "GEMINI", "HUGGINGFACE")}
    modules = {name: importlib.util.find_spec(name) is not None for name in
               ("fastapi", "uvicorn", "uiautomation", "PIL", "psutil", "transformers", "llama_cpp", "playwright", "faster_whisper")}
    binaries = {name: shutil.which(name) is not None for name in ("llama-server", "tesseract", "ffmpeg")}
    binaries["tesseract"] = binaries["tesseract"] or any(Path(value).is_file() for value in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"))
    result = {"mode": "LOCAL_ONLY" if local_only else "EXISTING_INSTALLATIONS_ONLY", "modules": modules, "binaries": binaries,
              "running_runtime": probe_running_revision(),
              "local_compatible": {"configured": bool(os.environ.get("AERIS_LOCAL_BASE_URL")), "inference_verified": False},
              "edge": {"configured": not missing, "missing": missing}, "providers": providers,
              "huggingface_hosted_cost": "CREDITS_REQUIRED", "installs_performed": False,
              "zero_cost_only": os.environ.get("AERIS_ZERO_COST_ONLY", "true").lower() not in {"0", "false", "no"},
              "cloud_disabled": local_only}
    if cloud:
        from nexora_os.edge_agent import get_json
        try:
            status = get_json(cloud, "/api/edge/emergency-status")
            result["edge"]["authenticated_json_verified"] = type(status.get("active")) is bool
            result["edge"]["emergency_stop"] = status.get("active") is True
        except Exception as exc:
            result["edge"]["authenticated_json_verified"] = False
            result["edge"]["error_type"] = type(exc).__name__
            if hasattr(exc, "owner_action_required"):
                result["edge"].update(http_status=exc.http_status, cloudflare_code=exc.cloudflare_code,
                                       rejection_layer=exc.rejection_layer, ray_id=exc.ray_id,
                                       owner_action_required=exc.owner_action_required, retryable=exc.retryable)
    steps = []
    if result["edge"].get("rejection_layer") == "WORKER_DEVICE":
        steps.append("The Worker rejected device authorization: synchronize EDGE_DEVICE_ID, EDGE_ACCESS_CLIENT_ID and EDGE_DEVICE_TOKEN with the connector configuration. Do not disable Access or share secret values.")
    elif result["edge"].get("rejection_layer") == "WORKER_JWT":
        steps.append("The Worker rejected the Access assertion: verify ACCESS_TEAM_DOMAIN and ACCESS_AUD against the hostname application's configuration.")
    if missing and not local_only:
        steps.append("Run scripts/configure-edge-auth.py and enter credentials locally; do not share values in chat.")
    if not result["local_compatible"]["configured"]:
        steps.append("Set AERIS_LOCAL_BASE_URL to an existing loopback OpenAI-compatible server to enable the non-Ollama local route.")
    if not local_only and not any(providers[name]["credential_present"] for name in ("GROQ", "OPENROUTER")):
        steps.append("An alternate cloud route needs a locally stored provider credential and verified zero-cost model eligibility.")
    steps.append("Desktop screen capture and control stay on this PC in local-only mode.")
    result["next_steps"] = steps
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cloud", default="", help="Optionally verify the authenticated cloud safety endpoint")
    args = parser.parse_args()
    print(json.dumps(report(args.cloud), indent=2))
