"""AERIS provider runtime package.

The provider layer is intentionally credential-safe: registry/state files may
store provider health and model metadata, but never raw API keys.
"""

from .provider_manager import ProviderManager

__all__ = ["ProviderManager"]
