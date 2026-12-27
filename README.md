# Document Q&A Chatbot

A production-oriented RAG application that lets users upload one or more PDFs and ask questions answered only from retrieved document sections. Answers include document names and page numbers.

## Architecture

```text
Streamlit -> FastAPI -> pypdf -> overlapping chunks -> OpenAI embeddings
                                      |                     |
                                      +-> PostgreSQL + pgvector <- query embedding
                                                                    |
                                                        gpt-4o-mini + citations
```

The backend owns validation, PDF processing, retrieval, and answer generation. PostgreSQL stores chunk text, page metadata, and 1536-dimensional embeddings. Streamlit is a thin client of the API.

## Features

- FastAPI endpoints: `/health`, `/documents/upload`, `/documents`, `/documents/{document_id}`, `/chat`, and `/metrics`.
- Multi-document upload with metadata, safe stored paths, duplicate filename protection, and cascading chunk deletion.
- PDF signature, MIME type, filename, and upload-size validation.
- Page-aware extraction with `pypdf` and configurable overlapping chunks.
- OpenAI `text-embedding-3-small` vectors in PostgreSQL/pgvector.
- Cosine-similarity retrieval and grounded `gpt-4o-mini` answers.
- Explicit not-found response when no retrieved chunk passes the similarity threshold.
- Citations containing source document names and page numbers.
- Streamlit multi-file upload, document listing, and document deletion interface.
- Docker Compose with PostgreSQL, API, UI, Prometheus, and Grafana.
- GitHub Actions for linting, tests, image publishing, manifest validation, and manually approved deployment.
- Kubernetes manifests and a configurable Helm chart with probes, resource limits, secrets, and persistent storage.

## Local setup

Python 3.12 is the supported runtime:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

For API-only development, set `UPLOAD_DIR` and run:

```bash
uvicorn app.main:app --reload
```

Open [http://localhost:8000/docs](http://localhost:8000/docs) for interactive API documentation.

## Docker Compose

Set the key without committing it:

```bash
export OPENAI_API_KEY="your-key"
docker compose up --build
```

Services:

- Streamlit: [http://localhost:8501](http://localhost:8501)
- FastAPI/OpenAPI: [http://localhost:8000/docs](http://localhost:8000/docs)
- Prometheus: [http://localhost:9090](http://localhost:9090)
- Grafana: [http://localhost:3000](http://localhost:3000)

PostgreSQL data, uploaded PDFs, and Grafana data use named volumes.

## Environment variables

| Variable | Purpose | Default |
| --- | --- | --- |
| `OPENAI_API_KEY` | OpenAI authentication; never commit it | empty |
| `DATABASE_URL` | PostgreSQL connection string | empty |
| `UPLOAD_DIR` | Local PDF storage directory | `/tmp/document-qa-uploads` |
| `MAX_UPLOAD_SIZE_BYTES` | Maximum upload size | `10485760` |
| `EMBEDDING_MODEL` | Embedding model | `text-embedding-3-small` |
| `CHAT_MODEL` | Answer model | `gpt-4o-mini` |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | Chunking controls | `1200` / `200` |
| `RETRIEVAL_K` | Number of candidate chunks | `5` |
| `SIMILARITY_THRESHOLD` | Minimum cosine similarity | `0.25` |

## API

### `POST /documents/upload`

Upload one or more PDF files. The legacy `file` field remains supported for one file; use repeated `files` fields for a batch:

```bash
curl -X POST http://localhost:8000/documents/upload \
  -F 'files=@first.pdf' \
  -F 'files=@second.pdf'
```

The response contains a `documents` array. Each item includes a generated document ID, original filename, stored filename, file size, extracted page count, chunk count, and indexing status. Unsafe paths, non-PDF files, empty files, oversized files, and duplicate filenames are rejected.

### `GET /documents`

Lists all uploaded document metadata:

```bash
curl http://localhost:8000/documents
```

Each document includes `id`, `filename`, `stored_path`, `file_size`, and `uploaded_at`.

### `DELETE /documents/{document_id}`

Deletes the document metadata, all linked chunks through the database foreign key, and the stored PDF:

```bash
curl -X DELETE http://localhost:8000/documents/DOCUMENT_UUID
```

### `POST /chat`

```json
{"question": "What is the cancellation policy?"}
```

Response:

```json
{
  "answer": "...",
  "found": true,
  "citations": [{"document_name": "policy.pdf", "page_number": 4}]
}
```

When no relevant context is found, the API returns `found: false` and a clear not-found answer. Empty or whitespace-only questions are rejected with HTTP 422.

## Testing and quality

```bash
pytest -q
ruff check .
python -m compileall -q app
```

Tests cover health, single and multi-file upload, upload validation, document listing, document deletion, request validation, chunking, retrieval, and mocked LLM citations. OpenAI and database boundaries are isolated in `app/rag.py` and `app/database.py`.

Manual API smoke tests:

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/documents/upload -F 'files=@sample.pdf'
curl http://localhost:8000/documents
curl -X DELETE http://localhost:8000/documents/DOCUMENT_UUID
curl -X POST http://localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"What does the document say?"}'
```

Run the Streamlit client with:

```bash
API_URL=http://localhost:8000 streamlit run app/ui.py
```

## CI/CD

`.github/workflows/ci-cd.yml` runs dependency installation, Ruff, pytest, Docker image build/push to GHCR, Helm linting, and client-side Kubernetes validation. Deployment runs only from a manually dispatched workflow in the protected `production` environment.

## Kubernetes and Helm

Raw manifests are in `k8s/`. Replace placeholder secrets before applying them:

```bash
kubectl apply -f k8s/namespace.yaml
kubectl -n document-qa create secret generic document-qa-secrets \
  --from-literal=OPENAI_API_KEY="$OPENAI_API_KEY" \
  --from-literal=DATABASE_URL='postgresql://document_qa:CHANGE_ME@postgres:5432/document_qa' \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f k8s/
```

Helm deployment:

```bash
helm upgrade --install document-qa-chatbot helm/document-qa-chatbot \
  --namespace document-qa --create-namespace \
  --set openaiApiKey="$OPENAI_API_KEY" \
  --set database.password='CHANGE_ME'
```

For real environments, use an external secret manager or sealed secrets instead of storing values in shell history.

## Monitoring

The API exposes Prometheus counters at `/metrics`, including upload and question counts. Compose starts Prometheus and Grafana with a provisioned Prometheus datasource. Kubernetes includes a `ServiceMonitor` for clusters running the Prometheus Operator; enable it with `monitoring.serviceMonitor=true` in Helm.

## Security decisions

- API keys are read only from environment variables or Kubernetes Secrets.
- `.env` is ignored and no keys are present in source code.
- Upload size, filename suffix, MIME type, and PDF magic bytes are checked.
- Logs contain operational metadata, never API keys or document text.
- Database and OpenAI calls are not made when configuration is absent.
- The answer prompt forbids using knowledge outside retrieved context.
- Container processes run as a non-root user and have resource limits in Kubernetes.

## Future improvements

Add authentication and per-user document ownership, conversation/chat history, asynchronous background indexing, antivirus scanning, OCR for scanned PDFs, rate limiting, encryption at rest, richer dashboards, migrations, and end-to-end tests against disposable PostgreSQL and mocked OpenAI services.
