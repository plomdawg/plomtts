"""plomtts-omnivoice — a small HTTP worker around the OmniVoice TTS model.

plomtts (the API server) talks to this worker when its `omnivoice` backend is selected.
The worker is deliberately generic: it knows nothing about plomtts voices. Each request
carries the reference audio inline; the encoded voice prompt is cached by content hash
(memory + disk), so repeat requests for the same voice skip the expensive encode step.

Endpoints:
    GET  /health                -> 200 once the model is loaded, 503 while loading
    GET  /v1/instruct-options   -> valid voice-design attributes
    POST /v1/tts (multipart)    -> audio/wav (24 kHz mono)
"""

from __future__ import annotations

import copy
import hashlib
import io
import logging
import os
import re
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

import numpy as np
import soundfile as sf
import torch
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from omnivoice import OmniVoice
from omnivoice.models import omnivoice as ov_module

log = logging.getLogger("plomtts-omnivoice")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

MODEL_ID = os.getenv("OMNIVOICE_MODEL", "k2-fsa/OmniVoice")
DEVICE = os.getenv("OMNIVOICE_DEVICE", "cuda:0")
# Whisper (auto-transcribes references) runs once per new voice; CPU keeps it off the GPU.
ASR_DEVICE = os.getenv("OMNIVOICE_ASR_DEVICE", "cpu")
# A smaller Whisper (e.g. openai/whisper-small) transcribes a new voice much faster on CPU.
ASR_MODEL = os.getenv("OMNIVOICE_ASR_MODEL", "openai/whisper-large-v3-turbo")
CACHE_DIR = Path(os.getenv("OMNIVOICE_CACHE_DIR", "/cache/prompts"))
# Encoding a reference is by far the memory peak (~4.3 GiB on GPU for a 10 s clip vs
# ~2 GiB to generate). It happens once per voice, so by default it runs on a CPU copy of
# the audio tokenizer (+~0.8 GB RAM) and never touches VRAM. Set to the GPU device to
# encode there instead (faster, but needs the headroom).
ENCODE_DEVICE = os.getenv("OMNIVOICE_ENCODE_DEVICE", "cpu")
# The model recommends 3-10 s references; longer clips cost memory and quality.
REF_MAX_SECONDS = float(os.getenv("OMNIVOICE_REF_MAX_SECONDS", "10"))
MEMORY_CACHE_SIZE = int(os.getenv("OMNIVOICE_MEMORY_CACHE_SIZE", "64"))
SAMPLE_RATE = 24000

# Tags OmniVoice understands natively (kept in sync with the installed package).
_SUPPORTED_TAG = ov_module._NONVERBAL_PATTERN  # pylint: disable=protected-access
# CMU pronunciation overrides, e.g. [B EY1 S] — passed through untouched.
_PHONEME_TAG = re.compile(r"^\[[A-Z]{1,3}[0-2]?(?: [A-Z]{1,3}[0-2]?)*\]$")
# Common tags from other engines (Fish Audio S2, ElevenLabs) mapped to an equivalent.
_TAG_ALIASES = {
    "laugh": "laughter",
    "laughs": "laughter",
    "laughing": "laughter",
    "chuckle": "laughter",
    "chuckles": "laughter",
    "giggle": "laughter",
    "sighs": "sigh",
    "sighing": "sigh",
    "surprised": "surprise-oh",
    "gasp": "surprise-ah",
    "gasps": "surprise-ah",
    "hmm": "dissatisfaction-hnn",
}
_ANY_TAG = re.compile(r"\[[^\[\]]{1,40}\]")

app = FastAPI(title="plomtts-omnivoice", version="0.1.0")

_model: Optional[OmniVoice] = None
_encode_tokenizer: Any = (
    None  # audio tokenizer copy on ENCODE_DEVICE (None = use model's)
)
_load_error: Optional[str] = None
_gpu_lock = threading.Lock()
_prompts: "OrderedDict[str, Any]" = OrderedDict()


def _load_model() -> None:
    global _model, _encode_tokenizer, _load_error  # pylint: disable=global-statement
    try:
        log.info("Loading %s on %s ...", MODEL_ID, DEVICE)
        model = OmniVoice.from_pretrained(
            MODEL_ID,
            device_map=DEVICE,
            dtype=torch.float16,
            asr_device=ASR_DEVICE,
            asr_model_name=ASR_MODEL,
        )
        if ENCODE_DEVICE != DEVICE:
            _encode_tokenizer = copy.deepcopy(model.audio_tokenizer).to(ENCODE_DEVICE)
            torch.cuda.empty_cache()
            log.info("Reference encoding on %s", ENCODE_DEVICE)
        _model = model
        log.info("Model ready.")
    except Exception as e:  # pylint: disable=broad-except
        _load_error = repr(e)
        log.exception("Model failed to load")


@app.on_event("startup")
def _startup() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=_load_model, daemon=True).start()


def normalize_tags(text: str) -> str:
    """Map foreign emotion tags onto OmniVoice's set; drop ones it can't voice.

    Unknown tags would otherwise be read aloud literally ("bracket whispers bracket").
    """

    def fix(match: re.Match) -> str:
        tag = match.group(0)
        if _SUPPORTED_TAG.fullmatch(tag) or _PHONEME_TAG.match(tag):
            return tag
        name = tag[1:-1].strip().lower()
        alias = _TAG_ALIASES.get(name)
        if alias:
            return f"[{alias}]"
        if _SUPPORTED_TAG.fullmatch(f"[{name}]"):
            return f"[{name}]"
        return ""

    return re.sub(r"\s{2,}", " ", _ANY_TAG.sub(fix, text)).strip()


def _decode_reference(data: bytes, trim: bool) -> tuple[torch.Tensor, int]:
    try:
        audio, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    except Exception as e:  # pylint: disable=broad-except
        raise HTTPException(400, f"Could not decode ref_audio (send WAV/FLAC/OGG): {e}")
    mono = audio.mean(axis=1)
    if trim:
        mono = mono[: int(sr * REF_MAX_SECONDS)]
    return torch.from_numpy(np.ascontiguousarray(mono)), int(sr)


def _get_prompt(data: bytes, ref_text: Optional[str]) -> Any:
    """Return a cached VoiceClonePrompt for this reference (encode on first use)."""
    assert _model is not None
    key = hashlib.sha256(data + b"\0" + (ref_text or "").encode()).hexdigest()[:32]
    if key in _prompts:
        _prompts.move_to_end(key)
        return _prompts[key]
    path = CACHE_DIR / f"{key}.pt"
    if path.exists():
        prompt = ov_module.VoiceClonePrompt.load(str(path), map_location=DEVICE)
    else:
        # A user-supplied transcript must match the audio, so only trim when we'll
        # transcribe the (trimmed) clip ourselves.
        waveform, sr = _decode_reference(data, trim=ref_text is None)
        if ref_text is None and getattr(_model, "_asr_pipe", None) is None:
            _model.load_asr_model(model_name=ASR_MODEL, device=ASR_DEVICE)
        # Callers hold _gpu_lock, so nothing decodes while the tokenizer is swapped.
        gpu_tokenizer = _model.audio_tokenizer
        if _encode_tokenizer is not None:
            _model.audio_tokenizer = _encode_tokenizer
        try:
            prompt = _model.create_voice_clone_prompt(
                ref_audio=(waveform, sr), ref_text=ref_text
            )
        finally:
            _model.audio_tokenizer = gpu_tokenizer
        prompt.ref_audio_tokens = prompt.ref_audio_tokens.to(DEVICE)
        prompt.save(str(path))
        torch.cuda.empty_cache()
        log.info("Encoded new voice prompt %s (%r)", key, prompt.ref_text[:60])
    _prompts[key] = prompt
    while len(_prompts) > MEMORY_CACHE_SIZE:
        _prompts.popitem(last=False)
    return prompt


def _synthesize(
    text: str,
    ref_audio: Optional[bytes],
    ref_text: Optional[str],
    instruct: Optional[str],
    speed: Optional[float],
    num_step: int,
    language: Optional[str],
) -> bytes:
    assert _model is not None
    kwargs: dict[str, Any] = {"num_step": num_step}
    if speed:
        kwargs["speed"] = speed
    if language:
        kwargs["language"] = language
    with _gpu_lock:
        if ref_audio:
            kwargs["voice_clone_prompt"] = _get_prompt(ref_audio, ref_text)
        if instruct:
            kwargs["instruct"] = instruct
        try:
            audio = _model.generate(text=text, **kwargs)[0]
        except ValueError as e:  # e.g. unsupported instruct items (with suggestions)
            raise HTTPException(400, str(e)) from e
    buf = io.BytesIO()
    sf.write(buf, audio, SAMPLE_RATE, format="WAV")
    return buf.getvalue()


@app.get("/health")
def health() -> JSONResponse:
    """Cheap readiness probe (no GPU work)."""
    if _model is not None:
        return JSONResponse({"status": "ok", "model": MODEL_ID, "device": DEVICE})
    if _load_error:
        return JSONResponse({"status": "error", "error": _load_error}, status_code=500)
    return JSONResponse({"status": "loading", "model": MODEL_ID}, status_code=503)


@app.get("/v1/instruct-options")
def instruct_options() -> dict:
    """Voice-design attributes accepted in `instruct` (comma-separated)."""
    return {
        "en": sorted(ov_module._INSTRUCT_VALID_EN),  # pylint: disable=protected-access
        "zh": sorted(ov_module._INSTRUCT_VALID_ZH),  # pylint: disable=protected-access
        "separator": ", ",
        "example": "female, low pitch, british accent",
    }


@app.post("/v1/tts")
async def tts(
    text: str = Form(..., min_length=1, max_length=5000),
    ref_audio: Optional[UploadFile] = File(None),
    ref_text: Optional[str] = Form(None),
    instruct: Optional[str] = Form(None),
    speed: Optional[float] = Form(None, ge=0.5, le=2.0),
    num_step: int = Form(32, ge=4, le=64),
    language: Optional[str] = Form(None),
) -> Response:
    """Synthesize speech. Voice clone (ref_audio), voice design (instruct), or auto."""
    if _model is None:
        raise HTTPException(503, "Model is still loading")
    clean = normalize_tags(text)
    if not clean:
        raise HTTPException(400, "Text is empty after removing unsupported tags")
    ref_bytes = await ref_audio.read() if ref_audio is not None else None
    wav = await run_in_threadpool(
        _synthesize,
        clean,
        ref_bytes,
        ref_text or None,
        instruct or None,
        speed,
        num_step,
        language or None,
    )
    return Response(content=wav, media_type="audio/wav")
