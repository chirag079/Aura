"""Groq-hosted speech transcription for Aura.

English audio is transcribed in English. Hinglish audio is translated to
English, preserving the previous Sarvam pipeline's English-output behaviour.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

GROQ_STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo")
GROQ_TRANSLATION_MODEL = os.getenv("GROQ_TRANSLATION_MODEL", "whisper-large-v3")
MAX_GROQ_AUDIO_BYTES = int(os.getenv("MAX_GROQ_AUDIO_BYTES", str(24 * 1024 * 1024)))

_client = None


def _get_client() -> Groq:
    """Create the API client lazily so importing the pipeline needs no key."""
    global _client
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not configured. Add it to the Render environment variables."
        )
    if _client is None:
        _client = Groq(api_key=api_key, timeout=180.0, max_retries=3)
    return _client


def transcribe_chunk_groq(chunk_path: str, language: str = "english") -> str:
    """Transcribe one bounded-size WAV chunk through Groq's hosted Whisper API."""
    path = Path(chunk_path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio chunk not found: {path.name}")

    size_bytes = path.stat().st_size
    if size_bytes > MAX_GROQ_AUDIO_BYTES:
        raise ValueError(
            f"Audio chunk is {size_bytes / (1024 * 1024):.1f} MB; "
            f"the configured Groq upload limit is "
            f"{MAX_GROQ_AUDIO_BYTES / (1024 * 1024):.0f} MB. "
            "Reduce AUDIO_CHUNK_MINUTES and retry."
        )

    client = _get_client()
    normalized_language = language.strip().lower()

    try:
        # Pass the open file handle: avoid reading the entire audio file into
        # an additional Python bytes object before the SDK uploads it.
        with path.open("rb") as audio_file:
            if normalized_language == "hinglish":
                # The previous Sarvam path returned English translations.
                # Groq's translation endpoint keeps that output contract.
                response = client.audio.translations.create(
                    file=(path.name, audio_file),
                    model=GROQ_TRANSLATION_MODEL,
                    response_format="json",
                    temperature=0.0,
                )
            else:
                response = client.audio.transcriptions.create(
                    file=(path.name, audio_file),
                    model=GROQ_STT_MODEL,
                    language="en" if normalized_language == "english" else None,
                    response_format="json",
                    temperature=0.0,
                )
    except Exception as exc:
        # Keep provider failures actionable without logging credentials or
        # audio contents.
        raise RuntimeError(
            f"Groq {'translation' if normalized_language == 'hinglish' else 'transcription'} "
            f"request failed ({type(exc).__name__}): {exc}"
        ) from exc

    text = getattr(response, "text", "")
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("Groq returned an empty transcription for an audio chunk.")
    return text.strip()


def transcribe_chunk(chunk_path: str, language: str = "english") -> str:
    """Compatibility wrapper used by the existing Aura pipeline."""
    if language.strip().lower() not in {"english", "hinglish"}:
        raise ValueError("Unsupported language. Choose 'english' or 'hinglish'.")
    return transcribe_chunk_groq(chunk_path, language)


def transcribe_all(chunks: list[str], language: str = "english") -> str:
    """Transcribe chunks sequentially and clean temporary audio files afterward."""
    if not chunks:
        raise ValueError("No audio chunks were generated for transcription.")

    engine = "Groq Whisper translation" if language.lower() == "hinglish" else "Groq Whisper"
    print(f"Using {engine} for transcription.")

    transcript_parts = []
    try:
        for index, chunk in enumerate(chunks, start=1):
            print(f"Transcribing chunk {index}/{len(chunks)}...")
            transcript_parts.append(transcribe_chunk(chunk, language=language))

        transcript = " ".join(part for part in transcript_parts if part).strip()
        if not transcript:
            raise RuntimeError("Transcription completed but no speech was detected.")
        print("Transcription complete.")
        return transcript
    finally:
        # Chunk files and the intermediate WAV are temporary. The uploaded
        # original is separately removed by the API worker.
        wav_path = None
        if chunks:
            first_chunk = Path(chunks[0])
            marker = "_chunk_"
            if marker in first_chunk.name:
                wav_path = first_chunk.with_name(first_chunk.name.split(marker, 1)[0] + ".wav")

        for chunk in chunks:
            try:
                Path(chunk).unlink(missing_ok=True)
            except OSError as exc:
                print(f"Could not remove temporary chunk {Path(chunk).name}: {exc}")

        if wav_path is not None:
            try:
                wav_path.unlink(missing_ok=True)
            except OSError as exc:
                print(f"Could not remove intermediate WAV {wav_path.name}: {exc}")
