from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from typing import Any


@dataclass(slots=True)
class CapabilityProvider:
    name: str
    kind: str
    capabilities: list[str]
    automation: list[str] = field(default_factory=list)
    file_types: list[str] = field(default_factory=list)
    installed: bool = False
    cost: str = "unknown"
    source: str = ""
    risk: str = "medium"
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CapabilityGraph:
    """Maps user goals to interchangeable tools instead of hardcoded functions.

    AERIS should ask "which capability is needed?" before asking "which exact
    app-specific function exists?". This graph is intentionally data-first so
    installed-app discovery, MCP tools, CLIs, and future learned procedures can
    all register as providers for the same capability.
    """

    def __init__(self) -> None:
        self._providers: dict[str, list[CapabilityProvider]] = {}
        self._seed_defaults()

    def _seed_defaults(self) -> None:
        self.register("video_editing", CapabilityProvider(
            name="DaVinci Resolve",
            kind="application",
            capabilities=["timeline_edit", "trim", "titles", "export"],
            automation=["window_control", "keyboard_shortcuts", "vision_grounding"],
            file_types=["mp4", "mov", "mkv", "avi", "webm"],
            cost="free-tier",
            source="https://www.blackmagicdesign.com/products/davinciresolve",
            notes="Powerful editor; automation depends on UI/profile availability.",
        ))
        self.register("video_editing", CapabilityProvider(
            name="FFmpeg",
            kind="cli",
            capabilities=["trim", "convert", "compress", "extract_audio"],
            automation=["cli"],
            file_types=["mp4", "mov", "mkv", "avi", "webm"],
            cost="free",
            source="https://ffmpeg.org/",
            notes="Best for deterministic simple transforms, not visual timeline design.",
        ))
        self.register("video_editing", CapabilityProvider(
            name="Shotcut",
            kind="application",
            capabilities=["timeline_edit", "trim", "titles", "export"],
            automation=["window_control", "keyboard_shortcuts"],
            file_types=["mp4", "mov", "mkv", "avi", "webm"],
            cost="free",
            source="https://shotcut.org/download/",
        ))
        self.register("image_editing", CapabilityProvider(
            name="GIMP",
            kind="application",
            capabilities=["crop", "resize", "layers", "export"],
            automation=["window_control", "keyboard_shortcuts", "script_fu"],
            file_types=["png", "jpg", "jpeg", "webp", "gif"],
            cost="free",
            source="https://www.gimp.org/downloads/",
        ))
        self.register("audio_editing", CapabilityProvider(
            name="Audacity",
            kind="application",
            capabilities=["trim", "noise_reduction", "volume", "export"],
            automation=["window_control", "keyboard_shortcuts"],
            file_types=["mp3", "wav", "m4a", "aac", "flac"],
            cost="free",
            source="https://www.audacityteam.org/download/",
        ))
        self.register("document_editing", CapabilityProvider(
            name="LibreOffice",
            kind="application",
            capabilities=["edit", "format", "export_pdf"],
            automation=["cli", "window_control"],
            file_types=["docx", "doc", "rtf", "txt", "pdf"],
            cost="free",
            source="https://www.libreoffice.org/download/download-libreoffice/",
        ))
        self.register("code_editing", CapabilityProvider(
            name="Visual Studio Code",
            kind="application",
            capabilities=["edit", "terminal", "debug", "extensions"],
            automation=["cli", "window_control"],
            file_types=["py", "ts", "tsx", "js", "json", "md"],
            cost="free",
            source="https://code.visualstudio.com/Download",
        ))

    def register(self, capability_id: str, provider: CapabilityProvider) -> None:
        self._providers.setdefault(capability_id, []).append(provider)

    def capabilities(self) -> list[str]:
        return sorted(self._providers)

    def providers_for(self, capability_id: str) -> list[dict[str, Any]]:
        return [provider.to_dict() for provider in self._providers.get(capability_id, [])]

    def resolve(self, capability_id: str, installed_names: list[str] | None = None) -> dict[str, Any]:
        installed = {name.strip().casefold() for name in installed_names or []}
        providers = self._providers.get(capability_id, [])
        ranked: list[CapabilityProvider] = []
        for provider in providers:
            # Discovery evidence belongs to this resolution, not the shared registry.
            ranked.append(replace(provider, installed=provider.name.casefold() in installed))
        ranked.sort(key=lambda item: (item.installed, "cli" in item.automation, item.cost == "free"), reverse=True)
        return {
            "capability": capability_id,
            "available": any(item.installed for item in ranked),
            "selected": ranked[0].to_dict() if ranked else None,
            "providers": [item.to_dict() for item in ranked],
        }
