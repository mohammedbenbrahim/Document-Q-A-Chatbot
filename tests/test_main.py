from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def test_health() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_upload_accepts_pdf(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/documents/upload",
            files={"file": ("handbook.pdf", b"%PDF-1.7\nminimal", "application/pdf")},
        )
    assert response.status_code == 201
    body = response.json()
    assert body["filename"] == "handbook.pdf"
    assert body["size_bytes"] == len(b"%PDF-1.7\nminimal")
    assert (tmp_path / body["stored_name"]).read_bytes() == b"%PDF-1.7\nminimal"


def test_chat_requires_configuration() -> None:
    with TestClient(app) as client:
        response = client.post("/chat", json={"question": "What is this?"})
    assert response.status_code == 503


def test_chat_rejects_empty_question() -> None:
    with TestClient(app) as client:
        response = client.post("/chat", json={"question": "   "})
    assert response.status_code == 422


def test_upload_rejects_non_pdf(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/documents/upload",
            files={"file": ("notes.txt", b"not a pdf", "text/plain")},
        )
    assert response.status_code == 415


def test_upload_rejects_unsafe_and_duplicate_filenames(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path)
    with TestClient(app) as client:
        unsafe = client.post(
            "/documents/upload",
            files={"file": ("../unsafe.pdf", b"%PDF-1.7\ncontent", "application/pdf")},
        )
        duplicate = client.post(
            "/documents/upload",
            files=[
                ("files", ("same.pdf", b"%PDF-1.7\nfirst", "application/pdf")),
                ("files", ("SAME.PDF", b"%PDF-1.7\nsecond", "application/pdf")),
            ],
        )
    assert unsafe.status_code == 400
    assert duplicate.status_code == 409


def test_upload_rejects_oversized_pdf(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path)
    monkeypatch.setattr("app.main.settings.max_upload_size_bytes", 5)
    with TestClient(app) as client:
        response = client.post(
            "/documents/upload",
            files={"file": ("large.pdf", b"%PDF-1.7 too large", "application/pdf")},
        )
    assert response.status_code == 413


def test_uploads_multiple_pdfs_and_creates_metadata(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path)
    monkeypatch.setattr("app.main.settings.database_url", "postgresql://test")
    monkeypatch.setattr("app.main.database.initialize_database", lambda: None)
    created: list[dict[str, object]] = []

    def create_document(**document: object) -> None:
        created.append(document)

    monkeypatch.setattr("app.main.database.create_document", create_document)
    with TestClient(app) as client:
        response = client.post(
            "/documents/upload",
            files=[
                ("files", ("first.pdf", b"%PDF-1.7\nfirst", "application/pdf")),
                ("files", ("second.pdf", b"%PDF-1.7\nsecond", "application/pdf")),
            ],
        )
    assert response.status_code == 201
    body = response.json()
    assert [item["filename"] for item in body["documents"]] == ["first.pdf", "second.pdf"]
    assert len(created) == 2
    assert all(item["file_size"] > 0 for item in created)


def test_lists_documents(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.database_url", "postgresql://test")
    monkeypatch.setattr("app.main.database.initialize_database", lambda: None)
    document_id = uuid4()
    monkeypatch.setattr(
        "app.main.database.list_documents",
        lambda: [{
            "id": document_id,
            "filename": "guide.pdf",
            "stored_path": str(tmp_path / "stored.pdf"),
            "file_size": 123,
            "uploaded_at": datetime.now(timezone.utc),
        }],
    )
    with TestClient(app) as client:
        response = client.get("/documents")
    assert response.status_code == 200
    assert response.json()["documents"][0]["filename"] == "guide.pdf"


def test_deletes_document_and_stored_pdf(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.database_url", "postgresql://test")
    monkeypatch.setattr("app.main.database.initialize_database", lambda: None)
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path)
    document_id = uuid4()
    stored_path = tmp_path / "stored.pdf"
    stored_path.write_bytes(b"%PDF-1.7\ncontent")
    monkeypatch.setattr("app.main.database.delete_document", lambda requested_id: str(stored_path) if requested_id == document_id else None)
    with TestClient(app) as client:
        response = client.delete(f"/documents/{document_id}")
    assert response.status_code == 200
    assert response.json()["document_id"] == str(document_id)
    assert not stored_path.exists()
