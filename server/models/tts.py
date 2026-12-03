"""Pydantic models for TTS requests."""

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

BackendName = Literal["omnivoice", "fish"]


class _SamplingParams(BaseModel):
    """Knobs shared by /tts and /tts/multi. Each backend uses the ones it supports."""

    backend: Optional[BackendName] = Field(
        None, description="TTS engine to use (default: server's PLOMTTS_BACKEND)"
    )
    # OmniVoice
    speed: Optional[float] = Field(
        None, description="[omnivoice] Speaking speed (>1 faster)", ge=0.5, le=2.0
    )
    num_step: Optional[int] = Field(
        None,
        description="[omnivoice] Diffusion steps (16 = faster, 32 = default)",
        ge=4,
        le=64,
    )
    # Fish-speech
    max_new_tokens: int = Field(0, description="[fish] Maximum new tokens (0 = auto)")
    chunk_length: int = Field(200, description="[fish] Chunk length for processing")
    top_p: float = Field(0.7, description="[fish] Top-p sampling", ge=0.0, le=1.0)
    repetition_penalty: float = Field(
        1.2, description="[fish] Repetition penalty", ge=1.0, le=2.0
    )
    temperature: float = Field(0.7, description="[fish] Temperature", ge=0.1, le=2.0)
    seed: int = Field(0, description="Random seed (0 for random)")


class TTSRequest(_SamplingParams):
    """Request model for TTS generation.

    Give `voice_id` to clone a stored voice, or `instruct` (omnivoice only) to design
    a voice from attributes, e.g. "female, low pitch, british accent" — see
    GET /tts/instruct-options for the valid attributes.
    """

    text: str = Field(
        ...,
        description="Text to convert to speech (may include [tags])",
        min_length=1,
        max_length=2500,
    )
    voice_id: Optional[str] = Field(None, description="Voice ID to clone")
    instruct: Optional[str] = Field(
        None,
        description="[omnivoice] Voice-design attributes (no voice_id)",
        max_length=200,
    )

    @model_validator(mode="after")
    def _voice_or_instruct(self) -> "TTSRequest":
        if bool(self.voice_id) == bool(self.instruct):
            raise ValueError(
                "Provide exactly one of voice_id (clone) or instruct (design)"
            )
        return self


class DialogueTurn(BaseModel):
    """One turn in a multi-speaker dialogue."""

    voice_id: str = Field(..., description="Voice ID for this turn")
    text: str = Field(
        ...,
        description="Text for this turn (may include [tags])",
        min_length=1,
        max_length=2500,
    )


class MultiTTSRequest(_SamplingParams):
    """Multi-speaker dialogue: turns are rendered in order and stitched together."""

    turns: list[DialogueTurn] = Field(
        ..., description="Ordered dialogue turns", min_length=1
    )
