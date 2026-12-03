"""TTS generation API endpoints."""

import pathlib
import tempfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from server.core.backends import (
    BackendError,
    OmniVoiceBackend,
    SynthesisOptions,
    get_backend,
)
from server.core.voice_manager import VoiceManager
from server.models.tts import MultiTTSRequest, TTSRequest, _SamplingParams
from server.utils.audio import get_audio_duration

router = APIRouter(prefix="/tts", tags=["tts"])
voice_manager = VoiceManager()

MAX_DIALOGUE_SPEAKERS = 10


def _options(req: _SamplingParams, instruct: str | None = None) -> SynthesisOptions:
    return SynthesisOptions(
        seed=req.seed,
        instruct=instruct,
        speed=req.speed,
        num_step=req.num_step,
        max_new_tokens=req.max_new_tokens,
        chunk_length=req.chunk_length,
        top_p=req.top_p,
        repetition_penalty=req.repetition_penalty,
        temperature=req.temperature,
    )


def _temp_mp3() -> pathlib.Path:
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as temp_file:
        return pathlib.Path(temp_file.name)


# Plain `def` endpoints: FastAPI runs them in a threadpool, so a long generation
# doesn't block the event loop (and other requests) while it waits on the engine.
@router.post("", response_class=FileResponse)
def generate_speech(request: TTSRequest):
    """Generate speech: clone `voice_id`, or design a voice with `instruct`."""
    if request.voice_id and not voice_manager.voice_exists(request.voice_id):
        raise HTTPException(404, f"Voice '{request.voice_id}' not found")

    output_path = _temp_mp3()
    try:
        backend = get_backend(request.backend)
        backend.generate_to_file(
            request.text,
            request.voice_id,
            output_path,
            _options(request, request.instruct),
        )
    except BackendError as e:
        output_path.unlink(missing_ok=True)
        raise HTTPException(e.status_code, str(e)) from e
    except Exception as e:
        output_path.unlink(missing_ok=True)
        raise HTTPException(500, f"TTS generation failed: {e}") from e

    label = request.voice_id or "design"
    return FileResponse(
        path=str(output_path),
        media_type="audio/mpeg",
        filename=f"{label}_{hash(request.text) % 10000}.mp3",
        headers={
            "X-Voice-ID": request.voice_id or "",
            "X-Backend": backend.name,
            "X-Text-Length": str(len(request.text)),
            "X-Audio-Duration": str(get_audio_duration(output_path)),
        },
    )


@router.post("/multi", response_class=FileResponse)
def generate_dialogue(request: MultiTTSRequest):
    """Generate a multi-speaker dialogue from ordered turns."""
    unique_voices: list[str] = []
    for turn in request.turns:
        if not voice_manager.voice_exists(turn.voice_id):
            raise HTTPException(404, f"Voice '{turn.voice_id}' not found")
        if turn.voice_id not in unique_voices:
            unique_voices.append(turn.voice_id)
    if len(unique_voices) > MAX_DIALOGUE_SPEAKERS:
        raise HTTPException(
            400,
            f"Too many distinct voices ({len(unique_voices)}); "
            f"max {MAX_DIALOGUE_SPEAKERS} per dialogue.",
        )

    output_path = _temp_mp3()
    try:
        backend = get_backend(request.backend)
        backend.generate_dialogue_to_file(
            [(t.voice_id, t.text) for t in request.turns],
            output_path,
            _options(request),
        )
    except BackendError as e:
        output_path.unlink(missing_ok=True)
        raise HTTPException(e.status_code, str(e)) from e
    except Exception as e:
        output_path.unlink(missing_ok=True)
        raise HTTPException(500, f"Dialogue generation failed: {e}") from e

    turns_key = tuple((t.voice_id, t.text) for t in request.turns)
    return FileResponse(
        path=str(output_path),
        media_type="audio/mpeg",
        filename=f"dialogue_{hash(turns_key) % 10000}.mp3",
        headers={
            "X-Voices": ",".join(unique_voices),
            "X-Backend": backend.name,
            "X-Turns": str(len(request.turns)),
            "X-Audio-Duration": str(get_audio_duration(output_path)),
        },
    )


@router.get("/instruct-options")
def instruct_options():
    """Voice-design attributes accepted by `instruct` (omnivoice backend)."""
    backend = get_backend("omnivoice")
    assert isinstance(backend, OmniVoiceBackend)
    try:
        return backend.instruct_options()
    except BackendError as e:
        raise HTTPException(e.status_code, str(e)) from e
