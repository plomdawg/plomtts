"""Pydantic models for PlomTTS client."""

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

BackendName = Literal["omnivoice", "fish"]


class VoiceResponse(BaseModel):
    """Response model for voice information."""

    id: str = Field(..., description="Unique voice identifier")
    name: str = Field(..., description="Voice name")
    has_transcript: bool = Field(..., description="Whether voice has a transcript file")
    audio_format: str = Field(..., description="Audio file format (mp3, wav, etc.)")
    created_at: Optional[str] = Field(None, description="Creation timestamp")
    avatar_url: Optional[str] = Field(None, description="Avatar image URL")


class VoiceListResponse(BaseModel):
    """Response model for listing voices."""

    voices: list[VoiceResponse] = Field(..., description="List of available voices")
    total: int = Field(..., description="Total number of voices")


class TTSRequest(BaseModel):
    """Request model for TTS generation.

    Give `voice_id` to clone a stored voice, or `instruct` (omnivoice backend) to
    design a voice from attributes such as "female, low pitch, british accent".
    """

    text: str = Field(
        ..., description="Text to convert to speech", min_length=1, max_length=2500
    )
    voice_id: Optional[str] = Field(None, description="Voice ID to clone")
    instruct: Optional[str] = Field(
        None, description="[omnivoice] Voice-design attributes", max_length=200
    )
    backend: Optional[BackendName] = Field(
        None, description="TTS engine (default: the server's default)"
    )
    speed: Optional[float] = Field(
        None, description="[omnivoice] Speaking speed", ge=0.5, le=2.0
    )
    num_step: Optional[int] = Field(
        None, description="[omnivoice] Diffusion steps", ge=4, le=64
    )

    # Fish-speech specific parameters
    max_new_tokens: int = Field(0, description="Maximum new tokens (0 for auto)")
    chunk_length: int = Field(200, description="Chunk length for processing")
    top_p: float = Field(0.7, description="Top-p sampling parameter", ge=0.0, le=1.0)
    repetition_penalty: float = Field(
        1.2, description="Repetition penalty", ge=1.0, le=2.0
    )
    temperature: float = Field(
        0.7, description="Temperature for sampling", ge=0.1, le=2.0
    )
    seed: int = Field(0, description="Random seed (0 for random)")

    @model_validator(mode="after")
    def _voice_or_instruct(self) -> "TTSRequest":
        if bool(self.voice_id) == bool(self.instruct):
            raise ValueError("Provide exactly one of voice_id or instruct")
        return self


class DialogueTurn(BaseModel):
    """One turn in a multi-speaker dialogue."""

    voice_id: str = Field(..., description="Voice ID for this turn")
    text: str = Field(
        ...,
        description="Text for this turn (may include [emotion] tags)",
        min_length=1,
        max_length=2500,
    )


class MultiTTSRequest(BaseModel):
    """Request model for multi-speaker dialogue generation."""

    turns: list[DialogueTurn] = Field(
        ..., description="Ordered dialogue turns", min_length=1
    )
    backend: Optional[BackendName] = Field(
        None, description="TTS engine (default: the server's default)"
    )
    speed: Optional[float] = Field(
        None, description="[omnivoice] Speaking speed", ge=0.5, le=2.0
    )
    num_step: Optional[int] = Field(
        None, description="[omnivoice] Diffusion steps", ge=4, le=64
    )
    max_new_tokens: int = Field(0, description="Maximum new tokens (0 for auto)")
    chunk_length: int = Field(200, description="Chunk length for processing")
    top_p: float = Field(0.7, description="Top-p sampling parameter", ge=0.0, le=1.0)
    repetition_penalty: float = Field(
        1.2, description="Repetition penalty", ge=1.0, le=2.0
    )
    temperature: float = Field(
        0.7, description="Temperature for sampling", ge=0.1, le=2.0
    )
    seed: int = Field(0, description="Random seed (0 for random)")


class TTSResponse(BaseModel):
    """Response model for TTS generation."""

    voice_id: str = Field(..., description="Voice ID used")
    text: str = Field(..., description="Generated text")
    audio_format: str = Field(..., description="Audio format (mp3, wav, etc.)")
    duration_seconds: Optional[float] = Field(
        None, description="Audio duration in seconds"
    )


class HealthResponse(BaseModel):
    """Response model for health check."""

    status: str = Field(..., description="Service status")
    default_backend: Optional[str] = Field(None, description="Server's default backend")
