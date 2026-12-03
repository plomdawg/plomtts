"""OmniVoice backend — calls the plomtts-omnivoice worker (see /omnivoice in this repo).

The worker owns the GPU model; this side just picks the reference clip and relays the
request. References are trimmed to a short clip here (deterministically, so the
worker's content-hash prompt cache hits on every repeat request for a voice) and sent
without a transcript: the worker transcribes the clip itself with Whisper, once.
"""

from __future__ import annotations

import io
from typing import Any, Optional

import httpx
from pydub import AudioSegment

from server.core.backends.base import (
    BackendBadRequest,
    BackendError,
    BackendUnavailable,
    SynthesisOptions,
    TTSBackend,
)
from server.core.config import settings
from server.utils.audio import find_reference_audio, reference_clip


class OmniVoiceBackend(TTSBackend):
    """Zero-shot cloning, voice design (`instruct`) and non-verbal tags."""

    name = "omnivoice"
    supports_instruct = True

    def __init__(self) -> None:
        self.url = settings.OMNIVOICE_URL.rstrip("/")
        # Long texts / first encode of a new voice can take a while.
        self._client = httpx.Client(timeout=httpx.Timeout(300.0, connect=5.0))

    def _reference(self, voice_id: str) -> bytes:
        voice_dir = settings.VOICES_DIR / voice_id
        if not voice_dir.is_dir():
            raise BackendBadRequest(f"Voice not found: {voice_id}")
        source = find_reference_audio(voice_dir, voice_id)
        return reference_clip(source, settings.OMNIVOICE_REF_SECONDS, 24000)

    def synthesize(
        self, text: str, voice_id: Optional[str], opts: SynthesisOptions
    ) -> AudioSegment:
        data: dict[str, Any] = {"text": text}
        if opts.instruct:
            data["instruct"] = opts.instruct
        if opts.speed:
            data["speed"] = str(opts.speed)
        if opts.num_step:
            data["num_step"] = str(opts.num_step)
        files = None
        if voice_id:
            files = {"ref_audio": ("ref.wav", self._reference(voice_id), "audio/wav")}

        try:
            resp = self._client.post(f"{self.url}/v1/tts", data=data, files=files)
        except httpx.HTTPError as e:
            raise BackendUnavailable(f"OmniVoice worker unreachable: {e}") from e

        if resp.status_code == 400:
            raise BackendBadRequest(_detail(resp))
        if resp.status_code == 503:
            raise BackendUnavailable("OmniVoice worker is still loading the model")
        if resp.status_code != 200:
            raise BackendError(
                f"OmniVoice failed ({resp.status_code}): {_detail(resp)}"
            )
        return AudioSegment.from_file(io.BytesIO(resp.content), format="wav")

    def health(self) -> bool:
        try:
            return self._client.get(f"{self.url}/health", timeout=5).status_code == 200
        except httpx.HTTPError:
            return False

    def instruct_options(self) -> dict:
        """Valid voice-design attributes, straight from the worker."""
        try:
            resp = self._client.get(f"{self.url}/v1/instruct-options", timeout=10)
            resp.raise_for_status()
            return dict(resp.json())
        except httpx.HTTPError as e:
            raise BackendUnavailable(f"OmniVoice worker unreachable: {e}") from e


def _detail(resp: httpx.Response) -> str:
    try:
        return str(resp.json().get("detail", resp.text))
    except ValueError:
        return resp.text
