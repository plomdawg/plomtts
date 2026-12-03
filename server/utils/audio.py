"""Audio processing utilities."""

import pathlib
import subprocess

from pydub import AudioSegment


def get_audio_duration(file_path: pathlib.Path) -> float:
    """Get audio duration in seconds."""
    try:
        audio = AudioSegment.from_file(str(file_path))
        return len(audio) / 1000.0  # Convert from milliseconds to seconds
    except (FileNotFoundError, OSError, ValueError):
        return 0.0


def get_audio_format(file_path: pathlib.Path) -> str:
    """Get audio format from file extension."""
    return file_path.suffix.lower().lstrip(".")


def validate_audio_file(file_path: pathlib.Path) -> bool:
    """Validate audio file size and format."""
    if not file_path.exists():
        return False

    # Check format
    format_ext = get_audio_format(file_path)
    supported_formats = ["mp3", "wav", "flac", "ogg"]

    return format_ext in supported_formats


def convert_to_format(
    input_path: pathlib.Path,
    output_path: pathlib.Path,
    audio_format: str = "mp3",
) -> bool:
    """Convert audio file to specified format."""
    try:
        audio = AudioSegment.from_file(str(input_path))
        audio.export(str(output_path), format=audio_format)
        return True
    except (FileNotFoundError, OSError, ValueError) as e:
        print(f"❌ Audio conversion failed: {e}")
        return False


def find_reference_audio(voice_dir: pathlib.Path, voice_id: str) -> pathlib.Path:
    """Locate a voice's reference sample (prefers WAV)."""
    for ext in ("wav", "mp3", "flac", "ogg"):
        candidate = voice_dir / f"{voice_id}.{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Reference audio not found for voice: {voice_id}")


def reference_clip(source: pathlib.Path, seconds: float, sample_rate: int = 0) -> bytes:
    """Return the first `seconds` of `source` as mono WAV bytes (via ffmpeg).

    Voice samples can be minutes long; engines clone from a short clip. Trimming on
    the fly means the stored (often LFS-tracked) samples never need editing. The
    output is deterministic for a given input, so engines can cache by content hash.
    """
    cmd = ["ffmpeg", "-v", "error", "-i", str(source), "-t", str(seconds), "-ac", "1"]
    if sample_rate:
        cmd += ["-ar", str(sample_rate)]
    cmd += ["-map_metadata", "-1", "-fflags", "+bitexact", "-f", "wav", "-"]
    result = subprocess.run(cmd, capture_output=True, check=True)
    return result.stdout
