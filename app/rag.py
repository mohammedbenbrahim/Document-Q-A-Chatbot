"""PDF extraction, chunking, embeddings, retrieval, and grounded answers."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from uuid import UUID

from openai import OpenAI
from pypdf import PdfReader

from app import database
from app.config import settings


@dataclass(slots=True)
class TextChunk:
    page_number: int
    chunk_index: int
    content: str


def extract_pages(pdf_bytes: bytes) -> list[tuple[int, str]]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return [(number, text) for number, page in enumerate(reader.pages, start=1) if (text := (page.extract_text() or "").strip())]


def chunk_pages(pages: list[tuple[int, str]], size: int | None = None, overlap: int | None = None) -> list[TextChunk]:
    chunk_size = size or settings.chunk_size
    chunk_overlap = overlap if overlap is not None else settings.chunk_overlap
    if chunk_overlap >= chunk_size:
        raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
    chunks: list[TextChunk] = []
    step = chunk_size - chunk_overlap
    chunk_index = 0
    for page_number, text in pages:
        normalized = re.sub(r"\s+", " ", text).strip()
        for start in range(0, len(normalized), step):
            content = normalized[start : start + chunk_size].strip()
            if content:
                chunks.append(TextChunk(page_number, chunk_index, content))
                chunk_index += 1
            if start + chunk_size >= len(normalized):
                break
    return chunks


def _client() -> OpenAI:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured")
    return OpenAI(api_key=settings.openai_api_key)


def _embeddings(texts: list[str]) -> list[list[float]]:
    response = _client().embeddings.create(model=settings.embedding_model, input=texts)
    return [item.embedding for item in response.data]


def index_pdf(pdf_bytes: bytes, document_id: UUID, document_name: str, stored_name: str) -> tuple[int, int]:
    chunks = chunk_pages(extract_pages(pdf_bytes))
    if not chunks:
        raise ValueError("The PDF contains no extractable text")
    vectors = _embeddings([chunk.content for chunk in chunks])
    database.replace_document_chunks(
        document_id=document_id,
        document_name=document_name,
        stored_name=stored_name,
        chunks=[{"page_number": chunk.page_number, "chunk_index": chunk.chunk_index, "content": chunk.content, "embedding": vector} for chunk, vector in zip(chunks, vectors, strict=True)],
    )
    return len({chunk.page_number for chunk in chunks}), len(chunks)


def answer_question(question: str) -> dict[str, object]:
    query_vector = _embeddings([question])[0]
    matches = [match for match in database.search_chunks(query_vector, settings.retrieval_k) if match["similarity"] >= settings.similarity_threshold]
    if not matches:
        return {"answer": "I could not find that information in the uploaded documents.", "citations": [], "found": False}
    context = "\n\n".join(f"[Source: {match['document_name']}, page {match['page_number']}]\n{match['content']}" for match in matches)
    response = _client().chat.completions.create(
        model=settings.chat_model,
        temperature=0,
        messages=[
            {"role": "system", "content": "Answer only from the provided context. If the context does not answer the question, say you could not find it. Do not invent facts or citations."},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
        ],
    )
    answer = (response.choices[0].message.content or "").strip()
    citations = list({(match["document_name"], match["page_number"]): {"document_name": match["document_name"], "page_number": match["page_number"]} for match in matches}.values())
    return {"answer": answer, "citations": citations, "found": bool(answer)}
