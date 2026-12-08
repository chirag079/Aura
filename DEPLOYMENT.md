# Deploying Aura

## Architecture

- **Frontend:** React + Vite in `frontend/` (deploy to Vercel).
- **API and AI pipeline:** FastAPI in `api.py` (deploy using the root `Dockerfile`, e.g. Render).
- **AI providers:** Groq for meeting analysis; Sarvam AI for Hinglish transcription; local Whisper for English transcription.

## 1. Deploy the API to Render

1. Push this repository to GitHub.
2. In Render, create a new Blueprint and select this repository. Render reads `render.yaml`.
3. Add the secret values for `GROQ_API_KEY`, `SARVAM_API_KEY`, and `CORS_ORIGINS`. Set `CORS_ORIGINS` to your Vercel frontend origin, for example `https://your-aura-app.vercel.app` (comma-separated origins are supported).
4. Wait for the Docker build and deployment. Check `https://YOUR-API.onrender.com/api/health`.

The first build downloads Python dependencies and the first English analysis downloads the configured Whisper model. The default deployment config uses the smaller `base` model to reduce startup and memory pressure; change `WHISPER_MODEL` to `small` if your instance has sufficient memory.

## 2. Deploy the frontend to Vercel

1. Import the same GitHub repository into Vercel.
2. Set **Root Directory** to `frontend`.
3. Framework preset: **Vite**; build command: `npm run build`; output directory: `dist`.
4. Add environment variable `VITE_API_URL=https://YOUR-API.onrender.com`.
5. Deploy or redeploy after setting the variable.

## 3. Local development

API (from the repository root):

```bash
uv pip install -r api-requirements.txt
uv run uvicorn api:app --reload --port 8000
```

Frontend:

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173`. Configure `GROQ_API_KEY` and (for Hinglish) `SARVAM_API_KEY` in a root `.env` file.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| POST | `/api/analysis` | Start YouTube analysis (JSON: `url`, `language`) |
| POST | `/api/analysis/upload` | Start uploaded audio/video analysis (multipart: `file`, `language`) |
| GET | `/api/analysis/{id}` | Poll status and progress |
| GET | `/api/analysis/{id}/results` | Fetch summary, transcript, action items, decisions and questions |
| POST | `/api/analysis/{id}/chat` | Ask a question (JSON: `question`) |
| GET | `/api/analysis/{id}/export?format=txt|pdf` | Download transcript |

## Important current limitations

This is the first deployable API integration, not yet a multi-user production architecture. Analysis jobs and live RAG chains are held in the API process memory. Keep **one API instance and one worker**; jobs disappear on restart or redeploy. The Render disk preserves uploaded/intermediate data but does not make in-memory jobs durable. For production scale, the next step is PostgreSQL for job/result metadata plus Redis-backed workers and object storage for uploads. Add authentication and per-user authorization before exposing private meeting data publicly.

The existing Chroma store is still shared by the current pipeline, so this deployment is intended for a single-user prototype. Multi-user isolation needs a per-recording vector collection and access controls before public launch.
