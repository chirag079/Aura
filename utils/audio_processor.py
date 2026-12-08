import glob
import os
import subprocess
from pathlib import Path

import yt_dlp

# Keep downloaded and converted media in the configured data directory.
DOWNLOAD_DIR = os.getenv(
    "DOWNLOAD_DIR",
    os.path.join(os.getenv("AURA_DATA_DIR", "."), "downloads"),
)
os.makedirs(DOWNLOAD_DIR, exist_ok=True)


def download_youtube_audio(url: str) -> str:
    output_path = os.path.join(DOWNLOAD_DIR, "%(title)s.%(ext)s")
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": output_path,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "wav",
                "preferredquality": "192",
            }
        ],
        "quiet": True,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = ydl.prepare_filename(info)
        filename = os.path.splitext(filename)[0] + ".wav"

    return filename


def convert_to_wav(input_path: str) -> str:
    """Convert media to mono 16 kHz WAV using FFmpeg without loading it into RAM."""
    output_path = os.path.splitext(input_path)[0] + "_converted.wav"

    command = [
        "ffmpeg",
        "-y",
        "-i", input_path,
        "-vn",
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "pcm_s16le",
        output_path,
    ]
    try:
        subprocess.run(
            command,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or "Unknown FFmpeg error")[-2000:]
        raise RuntimeError(f"Could not convert the uploaded media: {details}") from exc

    return output_path


def chunk_audio(wav_path: str, chunk_mins: int = int(os.getenv("AUDIO_CHUNK_MINUTES", "8"))) -> list[str]:
    """Split WAV into fixed-duration chunks using FFmpeg's streaming segmenter."""
    chunk_pattern = os.path.splitext(wav_path)[0] + "_chunk_%03d.wav"
    command = [
        "ffmpeg",
        "-y",
        "-i", wav_path,
        "-f", "segment",
        "-segment_time", str(chunk_mins * 60),
        "-reset_timestamps", "1",
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "pcm_s16le",
        chunk_pattern,
    ]
    try:
        subprocess.run(
            command,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or "Unknown FFmpeg error")[-2000:]
        raise RuntimeError(f"Could not split the audio into chunks: {details}") from exc

    chunks = sorted(glob.glob(os.path.splitext(wav_path)[0] + "_chunk_*.wav"))
    if not chunks:
        raise RuntimeError("FFmpeg did not produce any audio chunks.")

    return chunks


def process_input(source: str) -> list[str]:
    if source.startswith(("http://", "https://")):
        print("Detected YouTube URL, downloading audio ...")
        wav_path = download_youtube_audio(source)
    else:
        print("Detected local file. Converting to WAV with FFmpeg ...")
        wav_path = convert_to_wav(source)

    print("Chunking audio with FFmpeg ...")
    chunks = chunk_audio(wav_path)
    print(f"Audio ready - {len(chunks)} chunk(s) created.")
    return chunks
