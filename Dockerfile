# Production image for the AI receptionist API (Cloud Run, or any container host).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies first so this layer is cached when only code changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the semantic search model into the image so cold starts don't download it (~70 MB).
ENV FASTEMBED_CACHE=/app/models
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/app/models')"

COPY app ./app
COPY data ./data

# Don't run as root.
RUN useradd --create-home --uid 1000 appuser && chown -R appuser /app/models
USER appuser
# Semantic-only won the retrieval eval (see README); hybrid stays available via RETRIEVAL_MODE.
ENV EMBEDDER=fastembed RETRIEVAL_MODE=semantic

# Cloud Run sets $PORT (default 8080). exec makes uvicorn PID 1 so it receives shutdown signals.
ENV PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
