from app.rag import chunk_pages
from app import rag


def test_chunk_pages_preserves_page_numbers_and_overlap() -> None:
    chunks = chunk_pages([(2, "abcdefghij")], size=6, overlap=2)
    assert [chunk.page_number for chunk in chunks] == [2, 2]
    assert chunks[0].content == "abcdef"
    assert chunks[1].content.startswith("ef")


def test_chunk_pages_rejects_invalid_overlap() -> None:
    try:
        chunk_pages([(1, "text")], size=10, overlap=10)
    except ValueError as exc:
        assert "CHUNK_OVERLAP" in str(exc)
    else:
        raise AssertionError("Expected invalid overlap to raise")


def test_answer_question_uses_retrieved_context_and_returns_citations(monkeypatch) -> None:
    monkeypatch.setattr(rag, "_embeddings", lambda texts: [[0.1, 0.2]])
    monkeypatch.setattr(rag.database, "search_chunks", lambda vector, limit: [{
        "document_name": "guide.pdf", "page_number": 3, "content": "The answer is 42.", "similarity": 0.9,
    }])

    class FakeChat:
        class Completions:
            @staticmethod
            def create(**kwargs):
                assert "The answer is 42." in kwargs["messages"][1]["content"]
                return type("Response", (), {"choices": [type("Choice", (), {"message": type("Message", (), {"content": "42"})()})()]})()

        completions = Completions()

    monkeypatch.setattr(rag, "_client", lambda: type("Client", (), {"chat": FakeChat()})())
    result = rag.answer_question("What is the answer?")
    assert result["answer"] == "42"
    assert result["citations"] == [{"document_name": "guide.pdf", "page_number": 3}]
