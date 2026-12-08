"""Aura HTTP API.

The current job registry and RAG chains are process-local. Run one API instance
with one worker until a durable queue/database is introduced.
"""
import os
import shutil
import tempfile
import threading
import uuid
import json
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

load_dotenv()

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("AURA_DATA_DIR", APP_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(500 * 1024 * 1024)))
ALLOWED_EXTENSIONS = {".mp3", ".mp4", ".wav", ".m4a", ".mov", ".mkv", ".webm"}

app = FastAPI(title="Aura API", version="1.0.0", description="Meeting and video intelligence API")
origins = [item.strip() for item in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def require_supabase_user(request, call_next):
    if request.url.path.startswith("/api/analysis") and request.method != "OPTIONS":
        supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
        anon_key = os.getenv("SUPABASE_ANON_KEY", "")
        authorization = request.headers.get("authorization", "")
        if not supabase_url or not anon_key:
            return Response(content=json.dumps({"detail": "Authentication is not configured on the API."}), status_code=503, media_type="application/json")
        if not authorization.startswith("Bearer "):
            return Response(content=json.dumps({"detail": "Sign in to use Aura."}), status_code=401, media_type="application/json")
        token = authorization.split(" ", 1)[1].strip()
        validation = urllib.request.Request(f"{supabase_url}/auth/v1/user", headers={"apikey": anon_key, "Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(validation, timeout=8) as response:
                if response.status != 200:
                    raise ValueError("Invalid session")
                user_payload = json.loads(response.read().decode("utf-8"))
                request.state.user_id = user_payload.get("id")
        except Exception:
            return Response(content=json.dumps({"detail": "Your session is invalid or expired. Please sign in again."}), status_code=401, media_type="application/json")
    return await call_next(request)

_jobs: dict[str, dict[str, Any]] = {}
_rag_chains: dict[str, Any] = {}
_lock = threading.RLock()


class YouTubeAnalysis(BaseModel):
    url: str = Field(min_length=10, max_length=2048)
    language: str = Field(default="english", pattern="^(english|hinglish)$")


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


def _public_job(job: dict) -> dict:
    return {key: value for key, value in job.items() if key not in {"source_path", "user_id"}}


def _create_job(language: str, source_type: str, source_path: str, user_id: str) -> str:
    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        _jobs[job_id] = {
            "id": job_id, "status": "queued", "progress": 0,
            "stage": "Queued for analysis", "language": language,
            "source_type": source_type, "created_at": now,
            "updated_at": now, "source_path": source_path, "user_id": user_id,
        }
    return job_id


def _update_job(job_id: str, **changes):
    with _lock:
        if job_id in _jobs:
            _jobs[job_id].update(changes)
            _jobs[job_id]["updated_at"] = datetime.now(timezone.utc).isoformat()


def _run_analysis(job_id: str):
    with _lock:
        job = _jobs.get(job_id)
    if not job:
        return
    _update_job(job_id, status="processing", progress=5, stage="Preparing audio")
    try:
        # Imported inside the worker so the lightweight API can start before
        # the ML stack and model weights are loaded.
        from pipeline import run_pipeline

        result = run_pipeline(job["source_path"], job["language"], analysis_id=job_id)
        rag_chain = result.pop("rag_chain", None)
        with _lock:
            if rag_chain is not None:
                _rag_chains[job_id] = rag_chain
        result["word_count"] = len(result.get("transcript", "").split())
        result["character_count"] = len(result.get("transcript", ""))
        _update_job(
            job_id, status="completed", progress=100, stage="Analysis complete",
            result=result, error=None,
        )
    except Exception as exc:
        _update_job(job_id, status="failed", progress=100, stage="Analysis failed",
                    error=f"{type(exc).__name__}: {exc}")
    finally:
        source_path = job.get("source_path")
        if source_path and os.path.isfile(source_path):
            try:
                os.remove(source_path)
            except OSError:
                pass


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "aura-api"}


def _normalize_youtube_url(raw_url: str) -> str:
    """Validate supported YouTube URL forms and return a canonical watch URL."""
    try:
        parsed = urlparse(raw_url.strip())
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("Unsupported URL scheme")

        video_id = None
        if host in {"youtu.be", "www.youtu.be"}:
            video_id = parsed.path.strip("/").split("/")[0]
        elif host in {
            "youtube.com", "www.youtube.com", "m.youtube.com",
            "music.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com",
        }:
            parts = [part for part in parsed.path.split("/") if part]
            if parsed.path.rstrip("/") == "/watch":
                video_id = parse_qs(parsed.query).get("v", [None])[0]
            elif len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
                video_id = parts[1]

        # YouTube video IDs are 11 URL-safe characters.
        if not video_id or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            raise ValueError("Missing or invalid video ID")
        return f"https://www.youtube.com/watch?v={video_id}"
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="Enter a valid YouTube video URL (youtube.com/watch, youtu.be, Shorts, or live link).",
        )


@app.post("/api/analysis", status_code=202)
def create_youtube_analysis(payload: YouTubeAnalysis, background_tasks: BackgroundTasks, request: Request):
    normalized_url = _normalize_youtube_url(payload.url)
    job_id = _create_job(payload.language, "youtube", normalized_url, request.state.user_id)
    background_tasks.add_task(_run_analysis, job_id)
    return {"id": job_id, "status": "queued"}


@app.post("/api/analysis/upload", status_code=202)
async def create_upload_analysis(
    background_tasks: BackgroundTasks,
    request: Request,
    file: UploadFile = File(...),
    language: str = Form("english"),
):
    if language not in {"english", "hinglish"}:
        raise HTTPException(status_code=400, detail="Language must be english or hinglish.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Unsupported file type.")
    job_id = str(uuid.uuid4())
    destination = UPLOAD_DIR / f"{job_id}{suffix}"
    size = 0
    try:
        with destination.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="File exceeds the upload size limit.")
                output.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    _create_job_with_id(job_id, language, "upload", str(destination), request.state.user_id)
    background_tasks.add_task(_run_analysis, job_id)
    return {"id": job_id, "status": "queued"}


def _create_job_with_id(job_id: str, language: str, source_type: str, source_path: str, user_id: str):
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        _jobs[job_id] = {
            "id": job_id, "status": "queued", "progress": 0,
            "stage": "Queued for analysis", "language": language,
            "source_type": source_type, "created_at": now,
            "updated_at": now, "source_path": source_path, "user_id": user_id,
        }


@app.get("/api/analysis")
def list_analyses(request: Request):
    """List analyses owned by the authenticated user (newest first)."""
    with _lock:
        owned = [job for job in _jobs.values() if job.get("user_id") == request.state.user_id]
    owned.sort(key=lambda job: job.get("created_at", ""), reverse=True)
    return {"items": [_public_job(job) for job in owned]}


def _require_owned_job(job_id: str, user_id: str):
    with _lock:
        job = _jobs.get(job_id)
    if not job or job.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    return job


@app.get("/api/analysis/{job_id}")
def get_analysis(job_id: str, request: Request):
    _require_owned_job(job_id, request.state.user_id)
    with _lock:
        job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis not found. Jobs are currently stored in memory.")
    return _public_job(job)


@app.get("/api/analysis/{job_id}/results")
def get_analysis_results(job_id: str, request: Request):
    _require_owned_job(job_id, request.state.user_id)
    with _lock:
        job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    if job["status"] != "completed":
        raise HTTPException(status_code=409, detail=f"Analysis is {job['status']}.")
    return job["result"]


@app.post("/api/analysis/{job_id}/chat")
def chat_with_analysis(job_id: str, payload: ChatRequest, request: Request):
    _require_owned_job(job_id, request.state.user_id)
    with _lock:
        job = _jobs.get(job_id)
        rag_chain = _rag_chains.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    if job["status"] != "completed" or rag_chain is None:
        raise HTTPException(status_code=409, detail="This recording is not ready for questions.")
    try:
        from core.rag_engine import ask_question
        answer = ask_question(rag_chain, payload.question.strip())
        return {"answer": answer}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not answer the question: {exc}") from exc


@app.get("/api/analysis/{job_id}/export")
def export_transcript(job_id: str, request: Request, format: str = "txt"):
    _require_owned_job(job_id, request.state.user_id)
    with _lock:
        job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    if job["status"] != "completed":
        raise HTTPException(status_code=409, detail="Analysis is not complete.")
    result = job["result"]
    transcript = result.get("transcript", "")
    title = result.get("title", "Aura transcript")
    safe_title = "".join(c if c.isalnum() or c in "-_" else "_" for c in title)[:60] or "transcript"
    if format == "txt":
        return Response(transcript, media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{safe_title}.txt"'})
    if format == "pdf":
        from core.export import build_analysis_report_pdf
        pdf = build_analysis_report_pdf(title, result, job.get("language", "English"))
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{safe_title}.pdf"'})
    raise HTTPException(status_code=400, detail="Supported export formats: txt, pdf.")
