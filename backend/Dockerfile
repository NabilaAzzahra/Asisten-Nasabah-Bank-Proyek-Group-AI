# Backend image: API + retrieval + baked embedding model.
# Chunks and embeddings live in Supabase Postgres; the image keeps no local data.

FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models \
    EMBEDDING_DEVICE=cpu \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app

# libgomp is needed by torch's CPU kernels.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt

# CPU-only torch first: the default wheels drag in several GB of CUDA.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r backend/requirements.txt

# Bake only the safetensors weights + tokenizer files (skip duplicate .bin/.onnx/.h5
# files in the HF repo, saving >2.2 GB) and avoid chowning /models in a later layer
# (which would duplicate the entire directory in overlayfs).
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-base', ignore_patterns=['*.bin', '*.onnx*', '*.h5', '*.ot', '*.msgpack'])" \
    && chmod -R a+rwX /models

ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

COPY content ./content
COPY backend ./backend

RUN useradd --create-home --uid 10001 app

USER app

WORKDIR /app/backend

EXPOSE 8000

# CI bakes the commit SHA here so /api/health can prove which build is live.
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=5 \
    CMD python -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
