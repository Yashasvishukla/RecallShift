FROM python:3.13-slim-bookworm AS backend

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

RUN groupadd --gid 10001 recallshift \
    && useradd --uid 10001 --gid 10001 --create-home recallshift

COPY backend/requirements*.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend ./backend
COPY docker/migrate.py ./docker/

USER recallshift
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8147", "--no-access-log"]

FROM backend AS embeddings

USER root
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.9.1 \
    && pip install --no-cache-dir -r backend/requirements-embeddings.txt \
    && install -d -o recallshift -g recallshift /home/recallshift/.cache/huggingface

COPY docker/start_embeddings.py ./docker/
USER recallshift
CMD ["python", "-m", "docker.start_embeddings"]
