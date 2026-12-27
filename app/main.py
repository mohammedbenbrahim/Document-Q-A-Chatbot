"""FastAPI application entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile, status

from app.config import settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Application started in %s mode", settings.environment)
    yield
    logger.info("Application shutting down")


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Upload documents and ask grounded questions about their contents.",
    lifespan=lifespan,
)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    """Return a lightweight liveness response."""

    return {"status": "ok"}


def _safe_pdf_name(filename: str | None) -> str:
    if not filename or Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF files are supported.",
        )
    return f"{uuid4().hex}.pdf"


@app.post("/documents/upload", status_code=status.HTTP_201_CREATED, tags=["documents"])
async def upload_document(file: UploadFile = File(...)) -> dict[str, str | int]:
    """Validate and persist one PDF upload without logging its contents."""

    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF files are supported.",
        )

    stored_name = _safe_pdf_name(file.filename)
    destination = settings.upload_dir / stored_name
    total_bytes = 0
    first_bytes = b""

    try:
        with destination.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                if not first_bytes:
                    first_bytes = chunk[:5]
                total_bytes += len(chunk)
                if total_bytes > settings.max_upload_size_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="The uploaded file exceeds the maximum allowed size.",
                    )
                output.write(chunk)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except OSError:
        destination.unlink(missing_ok=True)
        logger.exception("Could not store uploaded PDF")
        raise HTTPException(status_code=500, detail="Could not store the uploaded file.") from None
    finally:
        await file.close()

    if total_bytes == 0 or first_bytes != b"%PDF-":
        destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="The uploaded file is not a valid PDF.",
        )

    logger.info("Accepted PDF upload: %s bytes", total_bytes)
    return {"filename": file.filename or "document.pdf", "stored_name": stored_name, "size_bytes": total_bytes}
