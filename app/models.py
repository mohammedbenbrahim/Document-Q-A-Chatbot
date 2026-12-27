"""API schemas and domain models."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class Citation(BaseModel):
    document_id: UUID | None = None
    document_name: str
    page_number: int = Field(ge=1)
    snippet: str = ""


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def question_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be empty")
        return value


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    found: bool


class UploadResponse(BaseModel):
    document_id: UUID | None = None
    filename: str
    stored_name: str
    size_bytes: int
    pages: int = 0
    chunks: int = 0
    indexed: bool = False


class UploadBatchResponse(BaseModel):
    documents: list[UploadResponse]
    # Kept for clients of the original single-file endpoint.
    filename: str | None = None
    stored_name: str | None = None
    size_bytes: int | None = None
    pages: int | None = None
    chunks: int | None = None
    indexed: bool | None = None


class DocumentResponse(BaseModel):
    id: UUID
    filename: str
    stored_path: str
    file_size: int
    uploaded_at: datetime


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]
