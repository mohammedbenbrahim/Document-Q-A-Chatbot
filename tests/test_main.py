from __future__ import annotations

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


def test_upload_rejects_non_pdf(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/documents/upload",
            files={"file": ("notes.txt", b"not a pdf", "text/plain")},
        )
    assert response.status_code == 415


def test_upload_rejects_oversized_pdf(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path)
    monkeypatch.setattr("app.main.settings.max_upload_size_bytes", 5)
    with TestClient(app) as client:
        response = client.post(
            "/documents/upload",
            files={"file": ("large.pdf", b"%PDF-1.7 too large", "application/pdf")},
        )
    assert response.status_code == 413
