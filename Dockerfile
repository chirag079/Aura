FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg git build-essential curl \
    && rm -rf /var/lib/apt/lists/*

COPY api-requirements.txt requirements.txt ./
RUN pip install --upgrade pip && pip install -r api-requirements.txt

COPY . .

RUN mkdir -p /app/data/uploads /app/vector_db /app/downloads

EXPOSE 8000
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT:-8000}"]
