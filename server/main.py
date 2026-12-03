"""Main FastAPI application for plomtts."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from server.api import tts, voices
from server.core.backends import BACKENDS, get_backend
from server.core.config import settings
from server.core.voice_manager import VoiceManager

app = FastAPI(
    title="plomtts",
    description="🎤 Self-hosted voice-cloning TTS server (OmniVoice / fish-speech)",
    version="0.2.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Add CORS middleware to allow requests from all origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(voices.router)
app.include_router(tts.router)

voice_manager = VoiceManager()


@app.get("/", tags=["root"])
async def root():
    """Root endpoint with basic info."""
    return {
        "name": "plomtts",
        "description": "🎤 Self-hosted voice-cloning TTS server",
        "version": "0.2.0",
        "default_backend": settings.BACKEND,
        "backends": list(BACKENDS),
        "docs": "/docs",
    }


@app.get("/health", tags=["health"])
async def health():
    """Liveness check. Static on purpose: it never touches the engines."""
    return {"status": "ok", "default_backend": settings.BACKEND}


@app.get("/health/backends", tags=["health"])
def backend_health():
    """Readiness of each configured backend (pings the engines)."""
    return {name: get_backend(name).health() for name in BACKENDS}


@app.on_event("startup")
async def startup_event():
    """Application startup event."""
    print("🚀 Starting plomtts server...")
    print(f"📁 Voices directory: {settings.VOICES_DIR}")
    print(f"🎛️  Default backend: {settings.BACKEND}")
    print(f"🧠 OmniVoice worker: {settings.OMNIVOICE_URL}")
    print(f"🐟 Fish-speech endpoint: {settings.fish_speech_url}")
    settings.VOICES_DIR.mkdir(parents=True, exist_ok=True)
    all_voices = voice_manager.list_voices()
    print(f"🎵 Found {len(all_voices)} voices")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "server.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=True,
    )
