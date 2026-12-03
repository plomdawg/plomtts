"""Fish-speech backend — talks to a self-hosted fish-speech REST server (`/v1/tts`).

Works with fish-speech 1.5 and Fish Audio S2 (`tools/api_server.py`), which share the
msgpack `ServeTTSRequest` schema. The voice's reference clip is sent inline (trimmed)
along with its transcript.
"""

from __future__ import annotations

import io
import urllib.error
import urllib.request
from typing import Optional

import msgpack
from pydub import AudioSegment

from server.core.backends.base import (
    BackendBadRequest,
    BackendUnavailable,
    SynthesisOptions,
    TTSBackend,
)
from server.core.config import settings
from server.utils.audio import find_reference_audio, reference_clip

# Fish clones from a short reference (10-30 s recommended); longer wastes context.
REFERENCE_TRIM_SECONDS = 24


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


class FishBackend(TTSBackend):
    """Fish-speech over its REST API."""

    name = "fish"
    supports_instruct = False

    def __init__(self) -> None:
        self.url = settings.fish_speech_url

    def _reference(self, voice_id: str) -> dict:
        voice_dir = settings.VOICES_DIR / voice_id
        if not voice_dir.is_dir():
            raise BackendBadRequest(f"Voice not found: {voice_id}")
        transcript = voice_dir / f"{voice_id}.txt"
        if not transcript.exists():
            raise BackendBadRequest(
                f"Voice '{voice_id}' has no transcript (required by the fish backend)"
            )
        source = find_reference_audio(voice_dir, voice_id)
        return {
            "audio": reference_clip(source, REFERENCE_TRIM_SECONDS),
            "text": transcript.read_text().strip(),
        }

    def synthesize(
        self, text: str, voice_id: Optional[str], opts: SynthesisOptions
    ) -> AudioSegment:
        if opts.instruct:
            raise BackendBadRequest("The fish backend does not support `instruct`")
        if not voice_id:
            raise BackendBadRequest("The fish backend requires a voice_id")

        payload = {
            "text": text,
            "references": [self._reference(voice_id)],
            "format": "wav",
            "chunk_length": int(_clamp(opts.chunk_length, 100, 300)),
            "max_new_tokens": opts.max_new_tokens if opts.max_new_tokens > 0 else 1024,
            "top_p": _clamp(opts.top_p, 0.1, 1.0),
            "repetition_penalty": _clamp(opts.repetition_penalty, 0.9, 2.0),
            "temperature": _clamp(opts.temperature, 0.1, 1.0),
            "seed": opts.seed or None,
            "use_memory_cache": "on",
            "normalize": True,
            "streaming": False,
        }
        request = urllib.request.Request(
            f"{self.url}/v1/tts",
            data=msgpack.packb(payload, use_bin_type=True),
            headers={"Content-Type": "application/msgpack"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                body = response.read()
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            raise BackendUnavailable(
                f"Fish generation failed ({e.code}): {detail}"
            ) from e
        except (urllib.error.URLError, OSError) as e:
            raise BackendUnavailable(f"Fish server unreachable: {e}") from e
        if not body:
            raise BackendUnavailable("Fish returned empty audio")
        return AudioSegment.from_file(io.BytesIO(body), format="wav")

    def health(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.url}/v1/health", timeout=5) as r:
                return bool(r.status == 200)
        except (urllib.error.URLError, OSError):
            return False
