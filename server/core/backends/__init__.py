"""TTS backend registry. Pick one per request, or default via PLOMTTS_BACKEND."""

from __future__ import annotations

from typing import Optional

from server.core.backends.base import (
    BackendBadRequest,
    BackendError,
    BackendUnavailable,
    SynthesisOptions,
    TTSBackend,
)
from server.core.backends.fish import FishBackend
from server.core.backends.omnivoice import OmniVoiceBackend
from server.core.config import settings

BACKENDS: dict[str, type[TTSBackend]] = {
    OmniVoiceBackend.name: OmniVoiceBackend,
    FishBackend.name: FishBackend,
}
_instances: dict[str, TTSBackend] = {}


def get_backend(name: Optional[str] = None) -> TTSBackend:
    """Return the named backend (default: settings.BACKEND), created on first use."""
    name = name or settings.BACKEND
    if name not in BACKENDS:
        raise BackendBadRequest(
            f"Unknown backend '{name}'. Available: {', '.join(BACKENDS)}"
        )
    if name not in _instances:
        _instances[name] = BACKENDS[name]()
    return _instances[name]


__all__ = [
    "BACKENDS",
    "BackendBadRequest",
    "BackendError",
    "BackendUnavailable",
    "FishBackend",
    "OmniVoiceBackend",
    "SynthesisOptions",
    "TTSBackend",
    "get_backend",
]
