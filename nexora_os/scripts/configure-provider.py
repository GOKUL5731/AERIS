"""Store a provider key locally, then test permitted inference without paid fallback."""
from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import sys
import warnings
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nexora_os.backend.providers.base import ProviderRequest
from nexora_os.backend.providers.credential_vault import CredentialVault
from nexora_os.backend.providers.groq_provider import GroqProvider
from nexora_os.backend.providers.openrouter_provider import OpenRouterProvider


async def probe(provider):
    response = await provider.generate(ProviderRequest(
        messages=[{"role": "user", "content": "Reply exactly AERIS_OK and nothing else."}],
        free_only=True,
    ))
    verified = response.status == "OK" and response.output.strip() == "AERIS_OK"
    return {"provider": provider.provider_id,
            "status": "READY" if verified else "PROBE_MISMATCH" if response.status == "OK" else response.status,
            "inference_verified": verified, "model": response.model,
            "latency_ms": response.latency_ms, "free_only": True,
            "vision_verified": False, "structured_actions_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=["openrouter", "groq"])
    parser.add_argument("--check-only", action="store_true", help="Use an existing key; never prompt or change credentials")
    parser.add_argument("--use-saved-key", action="store_true", help="Verify and enable the key already in Windows Credential Manager")
    parser.add_argument("--free-plan-confirmed", action="store_true", help="Owner confirms this Groq organization is on the Free plan")
    args = parser.parse_args()
    name = args.provider.upper()
    vault = CredentialVault()
    if not args.check_only and not args.use_saved_key:
        if not sys.stdin.isatty():
            parser.error("Run this interactively in your terminal; do not put the key in command arguments")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass(f"{name} API key (hidden, stored in Windows Credential Manager): ").strip()
        if not key:
            parser.error("Empty key; nothing was saved")
        vault.set_secret(name, "api_key", key)
        del key
        print("Credential stored locally. This is not yet proof of working inference.")
    if not vault.has_secret(name, "api_key"):
        print(json.dumps({"provider": name, "status": "UNCONFIGURED", "inference_verified": False}))
        return 2
    settings_path = Path(__file__).resolve().parents[2] / '.g' / 'runtime-settings.json'
    try:
        settings = json.loads(settings_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        settings = {}
    plan = 'owner_confirmed_free' if args.free_plan_confirmed else settings.get('groq_account_plan', '')
    provider = (OpenRouterProvider if name == "OPENROUTER" else GroqProvider)(vault=vault,
        config={'account_plan': plan} if name == 'GROQ' else {})
    try:
        report = asyncio.run(probe(provider))
    except urllib.error.HTTPError as exc:
        report = {'provider': name, 'status': 'AUTH_FAILED' if exc.code in {401, 403} else 'RATE_LIMITED' if exc.code == 429 else 'PROBE_FAILED',
                  'http_status': exc.code, 'inference_verified': False, 'free_only': True}
    except Exception as exc:
        # Provider errors may embed server response text; never print it beside credentials.
        report = {"provider": name, "status": "PROBE_FAILED", "inference_verified": False,
                  "error_type": type(exc).__name__, "free_only": True}
    if not report["inference_verified"]:
        report["next_step"] = (
            "Check the key, provider quota, and zero-cost model eligibility. "
            "OpenRouter requires a discoverable zero-priced model. "
            "Groq remains blocked when account/model cost eligibility cannot be verified; no paid retry occurs."
        )
    print(json.dumps(report, indent=2))
    if report['inference_verified'] and not args.check_only:
        settings['allowed_cloud_providers'] = sorted(set(settings.get('allowed_cloud_providers', [])) | {name})
        if name == 'GROQ':
            settings['groq_account_plan'] = plan
        settings_path.parent.mkdir(exist_ok=True)
        pending = settings_path.with_suffix('.tmp')
        pending.write_text(json.dumps(settings, indent=2), encoding='utf-8')
        pending.replace(settings_path)
        print('Provider enabled for the local app. Desktop captures remain local unless separately approved.')
    return 0 if report["inference_verified"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
