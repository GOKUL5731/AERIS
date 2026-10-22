from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.providers.credential_vault import CredentialVault


def main() -> int:
    vault = CredentialVault()
    for key, label in (
        ("client_id", "Cloudflare Access service-token client ID"),
        ("client_secret", "Cloudflare Access service-token client secret"),
        ("device_token", "AERIS device token (same value as Worker EDGE_DEVICE_TOKEN)"),
    ):
        value = getpass.getpass(f"{label}: ").strip()
        if not value:
            print("Empty value; no credentials were changed.")
            return 2
        vault.set_secret("EDGE", key, value)
    print("Edge credentials stored in Windows Credential Manager.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
