# Document Q&A Chatbot

A production-oriented RAG application for uploading multiple PDF documents and asking questions grounded in their contents. The system extracts PDF text, creates overlapping chunks, stores embeddings in PostgreSQL with pgvector, retrieves relevant sections, and generates answers with document and page citations.

## Current status

Implemented:

- FastAPI backend
- Multi-PDF upload
- PDF validation and size limits
- Document metadata storage
- Page-aware text extraction and chunking
- OpenAI embeddings and pgvector search
- Cross-document retrieval
- Document listing and deletion
- Streamlit frontend
- Docker Compose
- GitHub Actions CI/CD
- Kubernetes manifests and Helm chart
- Prometheus metrics and Grafana provisioning
- Unit and integration tests with mocked LLM/database boundaries

Not implemented yet:

- Conversation IDs and persistent chat history
- User authentication and document ownership
- Public cloud deployment credentials

The source code is hosted at [GitHub](https://github.com/mohammedbenbrahim/Document-Q-A-Chatbot). CI verifies tests, builds the container image, pushes it to GHCR, and validates Kubernetes manifests. The application is not automatically deployed to a public cloud until a Kubernetes cluster and credentials are configured.

## Architecture

```text
Streamlit UI
     |
     v
FastAPI API
     |
     +-- pypdf extraction -> overlapping chunks
     |                         |
     |                         v
     +------------------ PostgreSQL + pgvector
                               |
Question -> embedding -> cosine similarity search
                               |
                               v
                       gpt-4o-mini answer
```

The API stores document metadata in `documents` and links every chunk to its document with `document_id`. Deleting a document cascades to its chunks and removes the stored PDF.

## Features

- Upload one or multiple PDFs in a single request.
- Reject unsafe paths, non-PDF files, malformed files, empty files, oversized files, and duplicate filenames.
- Preserve source page numbers for extracted chunks.
- Search across all uploaded documents.
- Return document names and page numbers as citations.
- List and delete uploaded documents.
- Use environment variables for all secrets and runtime configuration.
- Expose `/metrics` for Prometheus.

## Requirements

- Python 3.12 for the supported runtime
- Docker Desktop for the easiest local/container run
- PostgreSQL with the pgvector extension
- OpenAI API key for embeddings and answer generation
- Helm and `kubectl` for Kubernetes deployment

## Environment variables

Copy `.env.example` to `.env` and set values locally. Never commit `.env`.

| Variable | Purpose | Default |
| --- | --- | --- |
| `OPENAI_API_KEY` | OpenAI authentication | empty |
| `DATABASE_URL` | PostgreSQL connection URL | empty |
| `UPLOAD_DIR` | Stored PDF directory | `/tmp/document-qa-uploads` |
| `MAX_UPLOAD_SIZE_BYTES` | Maximum PDF size | `10485760` |
| `EMBEDDING_MODEL` | Embedding model | `text-embedding-3-small` |
| `CHAT_MODEL` | Chat model | `gpt-4o-mini` |
| `CHUNK_SIZE` | Chunk length | `1200` |
| `CHUNK_OVERLAP` | Overlap length | `200` |
| `RETRIEVAL_K` | Retrieved chunk count | `5` |
| `SIMILARITY_THRESHOLD` | Minimum similarity | `0.25` |

## Run with Docker Compose

This starts the API, Streamlit frontend, PostgreSQL/pgvector, Prometheus, and Grafana:

```bash
export OPENAI_API_KEY="your-openai-key"
docker compose up --build
```

Open:

- Streamlit: http://localhost:8501
- FastAPI documentation: http://localhost:8000/docs
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000

Named Docker volumes persist PostgreSQL data, uploaded PDFs, and Grafana data.

## Run without Docker

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

In another terminal:

```bash
API_URL=http://localhost:8000 streamlit run app/ui.py
```

Without `DATABASE_URL` and `OPENAI_API_KEY`, the health endpoint and upload validation work, but document indexing and chat are unavailable.

## API endpoints

### `GET /health`

```bash
curl http://localhost:8000/health
```

### `POST /documents/upload`

The legacy `file` field supports one PDF. Use repeated `files` fields for multiple PDFs:

```bash
curl -X POST http://localhost:8000/documents/upload \
  -F 'files=@first.pdf' \
  -F 'files=@second.pdf'
```

The response contains a `documents` array with each document ID, filename, stored filename, size, page count, chunk count, and indexing status.

### `GET /documents`

```bash
curl http://localhost:8000/documents
```

Returns document metadata: `id`, `filename`, `stored_path`, `file_size`, and `uploaded_at`.

### `DELETE /documents/{document_id}`

```bash
curl -X DELETE http://localhost:8000/documents/DOCUMENT_UUID
```

Deletes the metadata, linked chunks, and stored PDF.

### `POST /chat`

```bash
curl -X POST http://localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"What does the document say about cancellation?"}'
```

Example response:

```json
{
  "answer": "...",
  "found": true,
  "citations": [
    {"document_name": "policy.pdf", "page_number": 4}
  ]
}
```

If no relevant document context is found, the API returns `found: false` and a clear not-found answer.

## Testing

```bash
pytest -q
ruff check .
python -m compileall -q app
```

The tests cover health checks, single and multi-file upload, validation, duplicate filenames, document listing, document deletion, chunking, retrieval, and mocked LLM citations.

## CI/CD

`.github/workflows/ci-cd.yml` runs on pushes to `main`, pull requests, and manual dispatches. It:

1. Installs Python dependencies.
2. Runs Ruff and pytest.
3. Builds the Docker image.
4. Pushes the image to GitHub Container Registry.
5. Lints and renders the Helm chart.
6. Validates Kubernetes manifests with kubeconform.
7. Provides a manual deployment job.

The public repository can use standard GitHub-hosted Actions runners without charge, subject to GitHub usage policies and limits. OpenAI API usage and cloud hosting are separate costs.

## Deploy to a public Kubernetes cluster

You need a managed or self-hosted Kubernetes cluster. Configure `kubectl` so this works first:

```bash
kubectl get nodes
```

Then deploy the Helm chart:

```bash
helm upgrade --install document-qa-chatbot \
  helm/document-qa-chatbot \
  --namespace document-qa \
  --create-namespace \
  --set openaiApiKey="$OPENAI_API_KEY" \
  --set database.password='CHANGE_ME'
```

Check deployment status:

```bash
kubectl get pods -n document-qa
kubectl get services -n document-qa
```

The current GitHub Actions deploy job is intentionally not connected to a cloud provider. Before using it, add provider-specific authentication, such as a kubeconfig or cloud login action, through GitHub Secrets. Do not commit kubeconfig files or API keys.

If the GHCR package is private, configure an image pull secret in the cluster or make the package public.

## Monitoring

- FastAPI exposes Prometheus metrics at `/metrics`.
- Docker Compose includes Prometheus and Grafana.
- Kubernetes includes a `ServiceMonitor` for Prometheus Operator installations.
- Configure Grafana to use Prometheus at `http://prometheus:9090` inside Compose.

## Security

- Secrets are loaded from environment variables or Kubernetes Secrets.
- `.env` and credentials are ignored by Git.
- Uploaded filenames are validated and stored using generated UUID filenames.
- PDF size and content signatures are checked.
- Stored paths are restricted to the configured upload directory during deletion.
- Logs do not include API keys or document contents.
- Containers run as a non-root user.

## Project structure

```text
app/
  main.py       FastAPI endpoints and request handling
  config.py     Environment configuration
  database.py   PostgreSQL and pgvector persistence
  models.py     Pydantic API schemas
  rag.py        PDF extraction, chunking, embeddings, retrieval
  ui.py         Streamlit frontend
tests/          Unit and API integration tests
k8s/            Kubernetes manifests
helm/           Helm chart
monitoring/     Prometheus and Grafana configuration
```

## Roadmap

- Conversation IDs and persistent chat history
- Authentication and per-user document ownership
- Background indexing jobs
- OCR for scanned PDFs
- Rate limiting and antivirus scanning
- Encryption at rest
- Provider-specific automated cloud deployment
