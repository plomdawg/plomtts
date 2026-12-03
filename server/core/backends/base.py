"""Backend interface: every TTS engine plomtts can drive implements TTSBackend."""

from __future__ import annotations

import pathlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from pydub import AudioSegment

# Silence inserted between turns when a dialogue is stitched from per-turn clips.
DIALOGUE_GAP_MS = 350


class BackendError(RuntimeError):
    """A backend failed; `status_code` is what the API should return."""

    status_code = 500


class BackendBadRequest(BackendError):
    """The request can't be served by this backend (bad params, unsupported feature)."""

    status_code = 400


class BackendUnavailable(BackendError):
    """The backend is down or still loading."""

    status_code = 503


@dataclass
class SynthesisOptions:  # pylint: disable=too-many-instance-attributes
    """Per-request knobs. Each backend reads the ones it understands."""

    seed: int = 0
    # OmniVoice
    instruct: Optional[str] = None
    speed: Optional[float] = None
    num_step: Optional[int] = None
    # Fish-speech sampling
    max_new_tokens: int = 0
    chunk_length: int = 200
    top_p: float = 0.7
    repetition_penalty: float = 1.2
    temperature: float = 0.7


class TTSBackend(ABC):
    """A TTS engine. Implementations return pydub AudioSegments."""

    name: str = ""
    supports_instruct: bool = False

    @abstractmethod
    def synthesize(
        self, text: str, voice_id: Optional[str], opts: SynthesisOptions
    ) -> AudioSegment:
        """Render `text` in `voice_id` (or a designed voice via opts.instruct)."""

    @abstractmethod
    def health(self) -> bool:
        """True if the backend can serve requests right now."""

    def synthesize_dialogue(
        self, turns: list[tuple[str, str]], opts: SynthesisOptions
    ) -> AudioSegment:
        """Render (voice_id, text) turns in order, stitched with short pauses."""
        gap = AudioSegment.silent(duration=DIALOGUE_GAP_MS)
        out = AudioSegment.empty()
        for i, (voice_id, text) in enumerate(turns):
            if i:
                out += gap
            out += self.synthesize(text, voice_id, opts)
        return out

    def generate_to_file(
        self,
        text: str,
        voice_id: Optional[str],
        output_path: pathlib.Path,
        opts: SynthesisOptions,
    ) -> pathlib.Path:
        """Synthesize and write an mp3."""
        self.synthesize(text, voice_id, opts).export(str(output_path), format="mp3")
        return output_path

    def generate_dialogue_to_file(
        self,
        turns: list[tuple[str, str]],
        output_path: pathlib.Path,
        opts: SynthesisOptions,
    ) -> pathlib.Path:
        """Synthesize a dialogue and write an mp3."""
        self.synthesize_dialogue(turns, opts).export(str(output_path), format="mp3")
        return output_path
