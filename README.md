# Document Q&A Chatbot

Document Q&A Chatbot is a FastAPI and Streamlit application for asking grounded questions about uploaded PDF documents. It is being built incrementally in ten phases.

## Phase 1: API foundation

The current phase provides:

- `GET /health` liveness endpoint.
- `POST /documents/upload` with PDF extension, MIME type, PDF signature, and size validation.
- Safe UUID-based storage names and environment-based configuration.
- OpenAPI documentation at `/docs` and `/redoc`.

## Local setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://localhost:8000/docs` to try the API. Run tests with:

```bash
pytest -q
ruff check .
```

Copy `.env.example` to `.env` for local configuration. Never commit `.env` or API keys.
