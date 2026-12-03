# 🎤 plomtts

A self-hosted voice-cloning Text-to-Speech server with pluggable engines, designed for
seamless integration across multiple projects.

## 🚀 Features

### 🧠 Engines (backends)
- **[OmniVoice](https://github.com/k2-fsa/OmniVoice)** (default) — zero-shot cloning from a
  short clip, **voice design** from attributes, inline non-verbal tags (`[laughter]`,
  `[sigh]`, …), speed control, 600+ languages. ~2.5 GB VRAM while speaking.
- **[fish-speech](https://github.com/fishaudio/fish-speech)** — fish-speech 1.5 / Fish Audio
  S2 REST server (`tools/api_server.py`).

The server default comes from `PLOMTTS_BACKEND`; any request can pick another with
`"backend": "fish"` / `"omnivoice"`.

### 🎵 Voice Management
- **Voice Library**: Add, remove, and list voices via REST API — a voice is just an audio
  sample (and, for fish, a `.txt` transcript) in `voices/<name>/`
- **Any length sample**: references are trimmed on the fly (10 s for OmniVoice, 24 s for
  fish); OmniVoice transcribes its clip itself, so no transcript is required

### 🌐 REST API
- **OpenAPI/Swagger**: Auto-generated documentation and client SDKs
- **Multi-speaker dialogue** (`/tts/multi`), voice design (`instruct`), per-request engine choice

## 🏗️ Architecture

```
clients ──HTTP──▶ plomtts (server/, CPU, :8420) ──HTTP──▶ omnivoice-worker (GPU, :8080)
                                                └─msgpack─▶ fish-speech api_server (GPU, optional)
```

- `server/` — the FastAPI API: voices, request validation, reference trimming, mp3 output.
  Backends live in `server/core/backends/` (`omnivoice.py`, `fish.py`, base interface).
- `omnivoice-worker/` — a small FastAPI wrapper that owns the OmniVoice model on the GPU.
  It is generic (reference audio arrives with each request) and caches each encoded voice
  by content hash in `/cache`, so only the first request per voice pays the encode cost.

## 🔧 Quick Start

### Prerequisites
- Docker and Docker Compose, NVIDIA GPU + driver with the NVIDIA Container Toolkit
- Python 3.12+ (for client development)

### Run with Docker Compose

```bash
cd server
mkdir -p voices          # one folder per voice: voices/<name>/<name>.wav
docker compose up -d --build
curl http://localhost:8420/health
```

The worker downloads the OmniVoice weights on its first start; `GET /health/backends`
reports `"omnivoice": true` once it is ready.

## 📚 API Documentation

Once running, visit `http://localhost:8420/docs` for interactive API documentation.

### Core Endpoints

#### Voice Management
- `GET /voices` - List all available voices
- `POST /voices` - Upload a new voice (MP3 + optional transcript)
- `DELETE /voices/{voice_id}` - Remove a voice
- `GET /voices/{voice_id}` - Get voice details

#### Text-to-Speech
- `POST /tts` - Generate speech: `voice_id` (clone) **or** `instruct` (voice design)
- `POST /tts/multi` - Multi-speaker dialogue from ordered `{voice_id, text}` turns
- `GET /tts/instruct-options` - Valid voice-design attributes

#### Health
- `GET /health` - Liveness (static)
- `GET /health/backends` - Readiness of each engine

#### Request options
| Field | Backend | Notes |
|---|---|---|
| `backend` | all | `omnivoice` or `fish` (default: `PLOMTTS_BACKEND`) |
| `instruct` | omnivoice | e.g. `"female, low pitch, british accent"` — instead of `voice_id` |
| `speed` | omnivoice | 0.5–2.0 |
| `num_step` | omnivoice | 4–64 (16 = faster, 32 = default quality) |
| `top_p`, `temperature`, `repetition_penalty`, `chunk_length`, `max_new_tokens` | fish | sampling |
| `seed` | all | 0 = random |

**Tags (omnivoice):** `[laughter]`, `[sigh]`, `[surprise-oh]`, `[surprise-ah]`,
`[question-en]`, `[dissatisfaction-hnn]`, … plus CMU pronunciation overrides like
`[B EY1 S]`. Common tags from other engines are mapped (`[laugh]` → `[laughter]`);
tags OmniVoice can't voice are dropped instead of being read aloud.

### Example Usage

```bash
# Upload a new voice with transcript
curl -X POST "http://localhost:8420/voices" \
  -F "audio=@sample.mp3" \
  -F "transcript=$(cat transcript.txt)" \
  -F "name=my_voice"

# Generate TTS (clone a stored voice)
curl -X POST "http://localhost:8420/tts" \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello world! [laughter]", "voice_id": "my_voice"}' \
  --output output.mp3

# Voice design: no sample needed
curl -X POST "http://localhost:8420/tts" \
  -H "Content-Type: application/json" \
  -d '{"text": "Good evening.", "instruct": "male, elderly, british accent"}' \
  --output designed.mp3
```

## 🐍 Python Client

The Python client is available on PyPI as `plomtts-client`.

### Installation
```bash
pip install plomtts-client
```

### Usage
```python
from plomtts import TTSClient

client = TTSClient("http://localhost:8420")

# Upload a voice with transcript
with open("sample.mp3", "rb") as audio, open("transcript.txt", "r") as transcript:
    voice = client.create_voice(
        name="my_voice",
        audio=audio,
        transcript=transcript.read()
    )

# Upload a voice without transcript (auto-generated)
with open("sample.mp3", "rb") as audio:
    voice = client.create_voice(
        name="my_voice",
        audio=audio
    )

# Generate speech
audio_bytes = client.generate_speech(
    text="Hello, this is AI-generated speech!",
    voice_id=voice.id
)

# Save audio
with open("output.mp3", "wb") as f:
    f.write(audio_bytes)

# Voice design (omnivoice) and per-request engine choice
designed = client.generate_speech("Good evening.", instruct="female, whisper")
print(client.get_instruct_options()["en"])
fish_audio = client.generate_speech("Hello!", voice_id=voice.id, backend="fish")
```

## 🐳 Docker Configuration

### plomtts (server)
- `PLOMTTS_BACKEND`: default engine, `omnivoice` (default) or `fish`
- `OMNIVOICE_URL`: worker URL (default `http://omnivoice:8080`)
- `OMNIVOICE_REF_SECONDS`: reference clip length sent to OmniVoice (default 10)
- `FISH_SPEECH_HOST` / `FISH_SPEECH_PORT`: fish-speech REST server (default `fish-speech:8080`)
- `PLOMTTS_VOICES_DIR`: voices directory (default `/app/voices`)
- `PLOMTTS_PORT` / `PLOMTTS_HOST`: bind address (default `0.0.0.0:8420`)

### omnivoice-worker
- `OMNIVOICE_MODEL` (default `k2-fsa/OmniVoice`), `OMNIVOICE_DEVICE` (default `cuda:0`)
- `OMNIVOICE_ASR_DEVICE`: where Whisper transcribes new references (default `cpu`)
- `OMNIVOICE_REF_MAX_SECONDS`: hard cap on reference length (default 10; encoding the
  reference is the VRAM peak — ~4.3 GiB at 10 s, ~6.5 GiB at 20 s)
- Mount `/cache` to keep model weights and encoded voices across restarts.

## 🔗 Integration Projects

plomtts is designed to power TTS functionality across multiple projects:

- **[discord-bots](https://github.com/plomdawg/discord-bots)**: Discord TTS voicebot integration
- **[plomtts-hass](https://github.com/plomdawg/plomtts-hass)**: Home Assistant TTS client  
- **[plomtts-twitch](https://github.com/plomdawg/plomtts-twitch)**: Twitch stream TTS integration

