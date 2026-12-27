"""Environment-based application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _positive_int(name: str, default: int) -> int:
    value = os.getenv(name, str(default))
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if parsed <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return parsed


@dataclass(slots=True)
class Settings:
    """Runtime configuration loaded from environment variables."""

    app_name: str = os.getenv("APP_NAME", "Document Q&A Chatbot")
    environment: str = os.getenv("ENVIRONMENT", "development")
    upload_dir: Path = Path(os.getenv("UPLOAD_DIR", "/tmp/document-qa-uploads"))
    max_upload_size_bytes: int = _positive_int("MAX_UPLOAD_SIZE_BYTES", 10 * 1024 * 1024)
    database_url: str = os.getenv("DATABASE_URL", "")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    chat_model: str = os.getenv("CHAT_MODEL", "gpt-4o-mini")
    chunk_size: int = _positive_int("CHUNK_SIZE", 1200)
    chunk_overlap: int = _positive_int("CHUNK_OVERLAP", 200)
    retrieval_k: int = _positive_int("RETRIEVAL_K", 5)
    similarity_threshold: float = float(os.getenv("SIMILARITY_THRESHOLD", "0.25"))


settings = Settings()
