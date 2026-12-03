"""Configuration management for plomtts."""

import os
from pathlib import Path


class Settings:
    """Application settings."""

    # Server configuration
    HOST: str = os.getenv("PLOMTTS_HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PLOMTTS_PORT", "8420"))

    # Default TTS backend: "omnivoice" or "fish" (requests may override per call)
    BACKEND: str = os.getenv("PLOMTTS_BACKEND", "omnivoice")

    # OmniVoice worker (the /omnivoice service in this repo)
    OMNIVOICE_URL: str = os.getenv("OMNIVOICE_URL", "http://omnivoice:8080")
    # Seconds of each voice sample used as the cloning reference (OmniVoice: 3-10 s)
    OMNIVOICE_REF_SECONDS: float = float(os.getenv("OMNIVOICE_REF_SECONDS", "10"))

    # Fish-speech REST server (fish-speech 1.5 or Fish Audio S2 `api_server.py`)
    FISH_SPEECH_HOST: str = os.getenv("FISH_SPEECH_HOST", "fish-speech")
    FISH_SPEECH_PORT: int = int(os.getenv("FISH_SPEECH_PORT", "8080"))

    @property
    def fish_speech_url(self) -> str:
        """Get the fish-speech API base URL."""
        return f"http://{self.FISH_SPEECH_HOST}:{self.FISH_SPEECH_PORT}"

    # Voice storage
    VOICES_DIR: Path = Path(os.getenv("PLOMTTS_VOICES_DIR", "/app/voices"))

    # Audio processing
    SUPPORTED_AUDIO_FORMATS: list[str] = ["mp3", "wav", "flac", "ogg"]

    def __init__(self):
        """Initialize settings and create directories."""
        self.VOICES_DIR.mkdir(parents=True, exist_ok=True)


settings = Settings()
