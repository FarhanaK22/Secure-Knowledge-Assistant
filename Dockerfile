FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf \
    PYTHONPATH=/app/src

WORKDIR /app

# CPU-only torch first (avoids multi-GB CUDA wheels), then the pinned rest.
COPY requirements.txt requirements-dev.txt ./
RUN pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements-dev.txt

# Bake the embedding and reranker models into the image so the stack runs
# without internet access at runtime.
ARG SKA_EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
ARG SKA_RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('${SKA_EMBEDDING_MODEL}'); CrossEncoder('${SKA_RERANKER_MODEL}')"
# The server drops to uid 10001 and must still be able to read the baked models.
RUN chmod -R a+rX /opt/hf
ENV HF_HUB_OFFLINE=1

COPY src ./src
COPY scripts ./scripts
COPY tests ./tests
COPY sample_docs ./sample_docs
COPY evaluation ./evaluation
COPY pyproject.toml ./

# Named volumes are root-owned. The entrypoint fixes that, then drops to ska.
RUN useradd --create-home --uid 10001 ska \
    && mkdir -p /app/storage /app/logs \
    && chown -R ska:ska /app/storage /app/logs

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=180s --retries=8 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)"

ENTRYPOINT ["python", "/app/scripts/docker_entrypoint.py"]
CMD ["uvicorn", "ska.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
