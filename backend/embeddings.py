import math
import os
from contextlib import asynccontextmanager
from threading import Lock
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, StringConstraints

MODEL = "Qwen/Qwen3-Embedding-0.6B"
REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
DIMENSIONS = 1024
BATCH_SIZE = 8
VERSION = f"{MODEL}@{REVISION}:1024:query-v1:title-passage-v1"
QUERY_PROMPT = "Instruct: Retrieve relevant passages from a personal library of technical study material.\nQuery:"


class Batch(BaseModel):
    texts: list[Annotated[str, StringConstraints(min_length=1, max_length=2000)]] = Field(
        min_length=1, max_length=BATCH_SIZE)
    query: bool = False


@asynccontextmanager
async def load(app):
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer

    snapshot = snapshot_download(MODEL, revision=REVISION, local_files_only=True)
    app.state.model = SentenceTransformer(snapshot, local_files_only=True, trust_remote_code=False,
                                          device=os.getenv("QWEN_DEVICE", "cpu"))
    yield


app = FastAPI(title="RecallShift embeddings", lifespan=load, docs_url=None, redoc_url=None, openapi_url=None)
model_lock = Lock()


@app.post("/embed")
def encode(batch: Batch):
    if not model_lock.acquire(blocking=False):
        raise HTTPException(503, "Embedding service busy.")
    try:
        vectors = app.state.model.encode(batch.texts, prompt=QUERY_PROMPT if batch.query else "",
                                         batch_size=BATCH_SIZE, normalize_embeddings=True,
                                         show_progress_bar=False)
        return {"version": VERSION, "vectors": vectors.tolist()}
    finally:
        model_lock.release()


class EmbeddingUnavailable(Exception):
    pass


def embed(texts, *, query=False, timeout=12):
    url = os.getenv("QWEN_EMBEDDINGS_URL")
    if not url:
        return None
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            response = client.post(url.rstrip("/") + "/embed", json={"texts": texts, "query": query})
            response.raise_for_status()
        data = response.json()
        vectors = data["vectors"]
        if (data["version"] != VERSION or not isinstance(vectors, list) or len(vectors) != len(texts)
                or any(not isinstance(vector, list) or len(vector) != DIMENSIONS
                       or not all(type(x) in (int, float) and math.isfinite(x) for x in vector)
                       or not math.isclose(math.hypot(*vector), 1.0, abs_tol=0.001) for vector in vectors)):
            raise ValueError
        return [str(vector) for vector in vectors]
    except (httpx.HTTPError, KeyError, ValueError, OverflowError, TypeError):
        raise EmbeddingUnavailable from None
