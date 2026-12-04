import os
from pathlib import Path

from huggingface_hub import snapshot_download

from backend.embeddings import MODEL, REVISION


def start():
    ready = Path(os.environ["HF_HOME"], f"{REVISION}.ready")
    if not ready.is_file():
        snapshot_download(MODEL, revision=REVISION, allow_patterns=["*.json", "*.txt", "model.safetensors"])
        ready.touch()

    os.environ["HF_HUB_OFFLINE"] = "1"
    os.execlp("uvicorn", "uvicorn", "backend.embeddings:app",
              "--host", "0.0.0.0", "--port", "8148", "--no-access-log")


if __name__ == "__main__":
    start()
