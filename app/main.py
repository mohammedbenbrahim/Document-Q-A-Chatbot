"""FastAPI application entry point."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, File, HTTPException, UploadFile
from prometheus_client import Counter, make_asgi_app

from app import database
from app.config import settings
from app.models import (
    ChatRequest,
    ChatResponse,
    DocumentListResponse,
    DocumentResponse,
    UploadBatchResponse,
    UploadResponse,
)
from app.rag import answer_question, index_pdf

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
UPLOADS = Counter("documents_uploaded_total", "Accepted document uploads")
QUESTIONS = Counter("questions_total", "Questions received")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    if settings.database_url:
        await asyncio.to_thread(database.initialize_database)
        logger.info("Database schema ready")
    logger.info("Application started in %s mode", settings.environment)
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", description="Grounded PDF question answering API.", lifespan=lifespan)
app.mount("/metrics", make_asgi_app())


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


def _safe_pdf_name(filename: str | None) -> str:
    if not filename or "\x00" in filename or Path(filename).name != filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Filename must be a simple PDF filename.")
    if len(filename) > 255 or Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(status_code=415, detail="Only PDF files are supported.")
    return f"{uuid4().hex}.pdf"


async def _store_upload(upload: UploadFile) -> tuple[bytes, str, str, int]:
    if upload.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail="Only PDF files are supported.")
    stored_name = _safe_pdf_name(upload.filename)
    destination = settings.upload_dir / stored_name
    total_bytes = 0
    first_bytes = b""
    try:
        with destination.open("wb") as output:
            while chunk := await upload.read(1024 * 1024):
                if not first_bytes:
                    first_bytes = chunk[:5]
                total_bytes += len(chunk)
                if total_bytes > settings.max_upload_size_bytes:
                    raise HTTPException(status_code=413, detail="The uploaded file exceeds the maximum allowed size.")
                output.write(chunk)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except OSError:
        destination.unlink(missing_ok=True)
        logger.exception("Could not store uploaded PDF")
        raise HTTPException(status_code=500, detail="Could not store the uploaded file.") from None
    finally:
        await upload.close()
    if total_bytes == 0 or first_bytes != b"%PDF-":
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=415, detail="The uploaded file is not a valid PDF.")
    return destination.read_bytes(), upload.filename or "document.pdf", stored_name, total_bytes


async def _index_one(upload: UploadFile) -> UploadResponse:
    pdf_bytes, filename, stored_name, size_bytes = await _store_upload(upload)
    document_id = uuid4()
    destination = settings.upload_dir / stored_name
    pages = chunks = 0
    indexed = False
    try:
        if settings.database_url:
            try:
                await asyncio.to_thread(
                    database.create_document,
                    document_id=document_id,
                    filename=filename,
                    stored_path=str(destination),
                    file_size=size_bytes,
                )
            except psycopg.errors.UniqueViolation:
                raise HTTPException(status_code=409, detail=f"A document named '{filename}' already exists.") from None
            if settings.openai_api_key:
                pages, chunks = await asyncio.to_thread(index_pdf, pdf_bytes, document_id, filename, stored_name)
                indexed = True
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except ValueError as exc:
        if settings.database_url:
            await asyncio.to_thread(database.delete_document, document_id)
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        if settings.database_url:
            await asyncio.to_thread(database.delete_document, document_id)
        destination.unlink(missing_ok=True)
        logger.exception("Document processing failed")
        raise HTTPException(status_code=503, detail="Document processing is temporarily unavailable.") from None
    UPLOADS.inc()
    logger.info("Accepted PDF upload: %s bytes, indexed=%s", size_bytes, indexed)
    return UploadResponse(document_id=document_id, filename=filename, stored_name=stored_name, size_bytes=size_bytes, pages=pages, chunks=chunks, indexed=indexed)


@app.post("/documents/upload", response_model=UploadBatchResponse, status_code=201, tags=["documents"])
async def upload_document(
    file: UploadFile | None = File(default=None),
    files: list[UploadFile] | None = File(default=None),
) -> UploadBatchResponse:
    """Upload one or more PDFs. Both legacy `file` and batch `files` fields are accepted."""

    uploads = ([file] if file else []) + (files or [])
    if not uploads:
        raise HTTPException(status_code=422, detail="Provide at least one PDF file.")
    seen_filenames: set[str] = set()
    for upload in uploads:
        if not upload.filename:
            raise HTTPException(status_code=400, detail="Every upload must have a filename.")
        normalized_filename = upload.filename.casefold()
        if normalized_filename in seen_filenames:
            raise HTTPException(status_code=409, detail=f"Duplicate filename in upload batch: '{upload.filename}'.")
        seen_filenames.add(normalized_filename)
    results: list[UploadResponse] = []
    try:
        for upload in uploads:
            results.append(await _index_one(upload))
    except HTTPException:
        for result in results:
            await _remove_document_after_partial_upload(result.document_id, result.stored_name)
        raise
    legacy = results[0] if len(results) == 1 else None
    return UploadBatchResponse(
        documents=results,
        filename=legacy.filename if legacy else None,
        stored_name=legacy.stored_name if legacy else None,
        size_bytes=legacy.size_bytes if legacy else None,
        pages=legacy.pages if legacy else None,
        chunks=legacy.chunks if legacy else None,
        indexed=legacy.indexed if legacy else None,
    )


async def _remove_document_after_partial_upload(document_id: UUID | None, stored_name: str) -> None:
    if settings.database_url and document_id:
        await asyncio.to_thread(database.delete_document, document_id)
    (settings.upload_dir / stored_name).unlink(missing_ok=True)


@app.get("/documents", response_model=DocumentListResponse, tags=["documents"])
async def list_documents() -> DocumentListResponse:
    if not settings.database_url:
        raise HTTPException(status_code=503, detail="Document storage is not configured. Set DATABASE_URL.")
    documents = await asyncio.to_thread(database.list_documents)
    return DocumentListResponse(documents=[DocumentResponse.model_validate(document) for document in documents])


@app.delete("/documents/{document_id}", tags=["documents"])
async def delete_document(document_id: UUID) -> dict[str, str]:
    if not settings.database_url:
        raise HTTPException(status_code=503, detail="Document storage is not configured. Set DATABASE_URL.")
    stored_path = await asyncio.to_thread(database.delete_document, document_id)
    if stored_path is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = Path(stored_path)
    try:
        path.relative_to(settings.upload_dir.resolve())
    except ValueError:
        logger.error("Refusing to delete document outside upload directory")
        raise HTTPException(status_code=500, detail="Stored document path is invalid.") from None
    path.unlink(missing_ok=True)
    logger.info("Deleted document %s", document_id)
    return {"status": "deleted", "document_id": str(document_id)}


@app.post("/chat", response_model=ChatResponse, tags=["chat"])
async def chat(request: ChatRequest) -> ChatResponse:
    if not settings.database_url or not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="Chat is not configured. Set DATABASE_URL and OPENAI_API_KEY.")
    QUESTIONS.inc()
    try:
        result = await asyncio.to_thread(answer_question, request.question.strip())
    except Exception:
        logger.exception("Question processing failed")
        raise HTTPException(status_code=503, detail="Question processing is temporarily unavailable.") from None
    return ChatResponse.model_validate(result)
