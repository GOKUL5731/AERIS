from __future__ import annotations

import ctypes
import os
import platform
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable


CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2


class CredentialVaultError(RuntimeError):
    pass


@dataclass(slots=True)
class CredentialStatus:
    configured: bool
    source: str
    masked: str = ""
    last_verified: str = ""


class CredentialVault:
    """Secret accessor for AERIS providers.

    Priority is Windows Credential Manager first, then environment variables.
    Environment-provided secrets are never written back to disk or the OS vault.
    """

    ENV_ALIASES: dict[str, tuple[str, ...]] = {
        "GEMINI:api_key": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "GROQ:api_key": ("GROQ_API_KEY",),
        "OPENROUTER:api_key": ("OPENROUTER_API_KEY",),
        "HUGGINGFACE:api_key": ("HF_TOKEN", "HUGGINGFACE_API_KEY"),
        "CLOUDFLARE:api_token": ("CLOUDFLARE_API_TOKEN",),
        "CLOUDFLARE:account_id": ("CLOUDFLARE_ACCOUNT_ID",),
        "EDGE:client_id": ("CF_ACCESS_CLIENT_ID",),
        "EDGE:client_secret": ("CF_ACCESS_CLIENT_SECRET",),
        "EDGE:device_token": ("AERIS_EDGE_DEVICE_TOKEN",),
    }

    def __init__(self, namespace: str = "AERIS") -> None:
        self.namespace = namespace

    def get_secret(self, provider: str, key_name: str) -> str | None:
        target = self._target(provider, key_name)
        if self._windows_available():
            secret = self._win_read(target)
            if secret:
                return secret
        for env_name in self._env_names(provider, key_name):
            value = os.environ.get(env_name)
            if value:
                return value
        return None

    def set_secret(self, provider: str, key_name: str, value: str) -> None:
        if not value:
            raise CredentialVaultError("Secret value is empty.")
        if not self._windows_available():
            raise CredentialVaultError("Secure OS credential storage is unavailable on this platform.")
        self._win_write(self._target(provider, key_name), value)

    def delete_secret(self, provider: str, key_name: str) -> None:
        if self._windows_available():
            self._win_delete(self._target(provider, key_name))

    def has_secret(self, provider: str, key_name: str) -> bool:
        return bool(self.get_secret(provider, key_name))

    def list_configured(self, provider: str) -> dict[str, CredentialStatus]:
        keys = sorted({name.split(":", 1)[1] for name in self.ENV_ALIASES if name.startswith(f"{provider.upper()}:")})
        if provider.upper() == "CUSTOM":
            keys = ["api_key"]
        return {key: self.status(provider, key) for key in keys}

    def status(self, provider: str, key_name: str) -> CredentialStatus:
        target = self._target(provider, key_name)
        if self._windows_available() and self._win_read(target):
            return CredentialStatus(True, "windows_credential_manager", "••••••••", "")
        for env_name in self._env_names(provider, key_name):
            if os.environ.get(env_name):
                return CredentialStatus(True, f"environment:{env_name}", "••••••••", "")
        return CredentialStatus(False, "none", "", "")

    def _env_names(self, provider: str, key_name: str) -> Iterable[str]:
        return self.ENV_ALIASES.get(f"{provider.upper()}:{key_name}", ())

    def _target(self, provider: str, key_name: str) -> str:
        clean_provider = provider.upper().replace(" ", "_")
        clean_key = key_name.lower().replace(" ", "_")
        return f"{self.namespace}/{clean_provider}/{clean_key}"

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _windows_available() -> bool:
        return platform.system().lower() == "windows"

    @staticmethod
    def _win_read(target: str) -> str | None:
        class CREDENTIAL(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD),
                ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
                ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR),
            ]

        advapi = ctypes.windll.advapi32
        cred_ptr = ctypes.POINTER(CREDENTIAL)()
        if not advapi.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr)):
            return None
        try:
            blob = ctypes.string_at(cred_ptr.contents.CredentialBlob, cred_ptr.contents.CredentialBlobSize)
            return blob.decode("utf-16-le")
        finally:
            advapi.CredFree(cred_ptr)

    @staticmethod
    def _win_write(target: str, value: str) -> None:
        class CREDENTIAL(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD),
                ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.c_void_p),
                ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR),
            ]

        blob = value.encode("utf-16-le")
        credential = CREDENTIAL(
            0,
            CRED_TYPE_GENERIC,
            target,
            None,
            wintypes.FILETIME(),
            len(blob),
            ctypes.cast(ctypes.create_string_buffer(blob), ctypes.c_void_p),
            CRED_PERSIST_LOCAL_MACHINE,
            0,
            None,
            None,
            "AERIS",
        )
        if not ctypes.windll.advapi32.CredWriteW(ctypes.byref(credential), 0):
            raise CredentialVaultError("Windows Credential Manager rejected the secret.")

    @staticmethod
    def _win_delete(target: str) -> None:
        ctypes.windll.advapi32.CredDeleteW(target, CRED_TYPE_GENERIC, 0)
