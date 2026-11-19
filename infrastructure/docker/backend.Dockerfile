FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements/base.txt requirements/rag.txt /app/requirements/
RUN pip install --no-cache-dir --default-timeout=1000 -r requirements/base.txt -r requirements/rag.txt

ARG EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
ENV EMBEDDING_MODEL=${EMBEDDING_MODEL}

ARG PRELOAD_EMBEDDING_MODEL=1
RUN if [ "$PRELOAD_EMBEDDING_MODEL" = "1" ]; then \
        python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('${EMBEDDING_MODEL}')"; \
    fi

COPY backend /app/backend
COPY pipeline /app/pipeline

ARG INDEX_DIR=infrastructure/docker/empty-index
COPY ${INDEX_DIR}/ /app/data/index/chroma/

ENV PYTHONPATH=/app \
    DATA_DIR=/app/data \
    CHROMA_PATH=/app/data/index/chroma

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
