# DocuAudit

Enterprise multi-document intelligence and contract auditing platform built with **FastAPI**, **PostgreSQL**, **RustFS** (S3-compatible object storage), **Redis**, **Celery**, **PyMuPDF**, **Qdrant** (hybrid dense + sparse BM25 + ColBERT late-interaction retrieval), and **React**.

DocuAudit uses an asynchronous, event-driven upload and ingestion architecture—adapted from Gerardo Perrucci's [Resilient Multi-File Upload Architecture](https://www.gperrucci.com/blog/engineering/resilient-multi-file-upload-architecture) (January 31, 2026)—so binary document transfers never bottleneck the API control plane, partial batch failures stay isolated, and every file maintains an auditable lifecycle from upload to vector indexing and grounded citation retrieval.

---

## Table of Contents

- [Core Architecture](#core-architecture)
- [Tech Stack](#tech-stack)
- [Application of Resilient Multi-File Upload Architecture to RAG Ingestion](#application-of-resilient-multi-file-upload-architecture-to-rag-ingestion)
  - [Pipeline Steps (A–G)](#pipeline-steps-ag)
  - [RustFS / S3 Presigned Upload Example](#rustfs--s3-presigned-upload-example)
  - [Endpoint & Component Reference](#endpoint--component-reference)
  - [Failure Modes & Recovery Matrix](#failure-modes--recovery-matrix)
- [RAG Retrieval & Grounded Generation](#rag-retrieval--grounded-generation)
- [Local Development Setup (Windows / PowerShell & Docker)](#local-development-setup-windows--powershell--docker)
- [Testing](#testing)
- [Operational Guardrails](#operational-guardrails)
- [References](#references)

---

## Core Architecture

```text
Client (React Batch UI)
  │
  ├── 1. POST /uploads/initiate (metadata, batch_id, tenant_id, user_id)
  ▼
FastAPI API ──► PostgreSQL (documents: PENDING, scoped by user_id & tenant_id)
  │
  ├── 2. Presigned PUT URLs (scoped object keys, short TTL)
  ▼
RustFS / S3 Object Store (docaudit-documents)
  │
  ├── 3. ObjectCreated event ──► POST /webhooks/object-created
  ▼
Redis Broker ──► 4. Celery workers (workers.celery_app:celery_app, queue: q.parse)
                        │
                        ├── 5. PyMuPDF extraction (30-page batches, 900-char chunks, 150 overlap)
                        └── 6. Qdrant upsert (dense + qdrant/bm25 + answerdotai/answerai-colbert-small-v1)
                                │
                                ▼
PostgreSQL (documents: UPLOADED -> PROCESSING -> INDEXED | FAILED + error_message)
  ▲
  └── 7. GET /batches/{batch_id}/status  |  POST /query (scoped doc_ids -> Retrieval -> GenerationService)
```

DocuAudit separates four planes:
- **Control plane:** FastAPI + PostgreSQL state machine (auth, ownership, quotas, durable status).
- **Transfer plane:** Short-lived presigned `PUT` URLs directly to RustFS.
- **Event & queue plane:** Storage notifications → `/webhooks/object-created` → Redis → Celery (`q.parse`).
- **Indexing & query plane:** Isolated workers (`PyMuPDF` + `FastEmbed` → Qdrant) and grounded generation (`GroqProvider` + deterministic citation checks).

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **API** | FastAPI (async), Pydantic, JWT + Argon2 auth |
| **Database** | PostgreSQL (SQLAlchemy 2.0 / SQLModel async, `asyncpg`) |
| **Object Storage** | RustFS (S3-compatible, license-free; bucket `docaudit-documents`) |
| **Queue & Workers** | Redis + Celery (`workers.celery_app:celery_app`, queue `q.parse`) |
| **Parsing & Embeddings** | PyMuPDF (`fitz`), FastEmbed |
| **Vector Database** | Qdrant (dense 384-dim + sparse `qdrant/bm25` + ColBERT `answerdotai/answerai-colbert-small-v1`) |
| **LLM & Grounding** | Groq (`GroqProvider`), XML context serialization, post-hoc citation verification |
| **Frontend** | React |
| **Tooling** | Docker Compose, `uv`, `pytest` / `pytest-asyncio` |

---

## Application of Resilient Multi-File Upload Architecture to RAG Ingestion

Naive `multipart/form-data` batch uploads tie up API threads, spike memory on large PDFs, and leave ingestion unrecoverable if a client disconnects mid-flight. DocuAudit adapts Steps A–G from [Resilient Multi-File Upload Architecture](https://www.gperrucci.com/blog/engineering/resilient-multi-file-upload-architecture) directly to RAG document ingestion.

### Pipeline Steps (A–G)

#### Step A — Upload Handshake & Metadata Registration (`POST /uploads/initiate`)
Clients send file metadata (`filename`, `size_bytes`, `content_type`, `batch_id`, `tenant_id`) instead of raw binary streams.
- Validates batch quotas, MIME/size constraints, and caller `user_id` / `tenant_id` ownership.
- Generates a deterministic object key: `tenants/{tenant_id}/batches/{batch_id}/{document_id}/{filename}`.
- Inserts `PENDING` rows in PostgreSQL (`documents`) before any bytes move.
- Returns short-lived, action-restricted presigned `PUT` URLs.

#### Step B — Direct Object Store Transfer (`PUT` to RustFS)
The client uploads directly to RustFS (`http://object-store:9000` inside Docker Compose; `http://localhost:9000` on host), keeping FastAPI memory and worker concurrency off multi-megabyte transfers.

#### Step C — Event Triggering (`POST /webhooks/object-created`)
Bucket event notifications invoke `/webhooks/object-created` (preferred over client `POST /upload-complete` callbacks, which fail if the user closes the browser right after `PUT`).
- Normalizes URL-encoded object keys and extracts `tenant_id` / `batch_id` / `document_id`.
- Verifies object existence and size via `head_object` on RustFS.
- Transitions `documents.status` from `PENDING` to `UPLOADED` idempotently and enqueues the Celery task.

#### Step D — Job Queue Buffering (Redis + Celery `q.parse`)
Smooths bursty multi-file uploads and isolates ingress from CPU/embedding-heavy parsing.
- Redis broker/backend (`redis://localhost:6380/0` when host-mapped to container `6379`).
- Dedicated parsing queue: `q.parse`.

#### Step E — Isolated Workers & Qdrant Hybrid Indexing
Celery workers download the PDF from RustFS, validate integrity, extract text, and upsert vectors into Qdrant:
- **Batching & Chunking:** `PyMuPDF` in 30-page batches, 900-character chunks, 150-character overlap, skipping empty pages and preserving 1-based `page_num`.
- **Hybrid + Late-Interaction Vectors:** Dense vectors, sparse `qdrant/bm25`, and ColBERT multi-vectors (`answerdotai/answerai-colbert-small-v1`).
- **Idempotency:** Deterministic UUIDv5 point IDs so retries overwrite cleanly without duplicating chunks.
- **Payloads:** `document_name`, `page_num`, `idx`, `tenant_id`, and `document_id`.

#### Step F — Durable State Machine (PostgreSQL `documents`)
Every document persists an explicit lifecycle state:

| Status | Meaning | Transition Trigger |
| :--- | :--- | :--- |
| `PENDING` | Handshake complete; awaiting `PUT` | `POST /uploads/initiate` |
| `UPLOADED` | Object verified in RustFS | `POST /webhooks/object-created` |
| `PROCESSING` | Worker parsing & embedding | Celery `q.parse` start |
| `INDEXED` | Chunks & vectors upserted in Qdrant | Celery `q.parse` commit |
| `FAILED` | Validation, parse, or upsert error | Worker/intake exception + `error_message` |

#### Step G — Closing the Loop (`GET /batches/{batch_id}/status` & `POST /query`)
- **Batch Status:** `GET /batches/{batch_id}/status` returns per-document states and `error_message` values so the UI renders independent spinners, checkmarks, or failure badges.
- **Scoped Querying:** `POST /query` resolves authorized `document_ids` via async SQLAlchemy (`user_id` + `tenant_id`), short-circuits on empty sets, runs `Retrieval.retrieve_citations` (`asyncio.to_thread`) with Qdrant `MatchAny` filtering, and passes XML-serialized context to `GenerationService.generate_answer`.

---

### RustFS / S3 Presigned Upload Example

```python
from __future__ import annotations

import boto3
from botocore.config import Config


def get_rustfs_s3_client(
    *,
    endpoint_url: str = "http://object-store:9000",  # http://localhost:9000 on host
    access_key: str,
    secret_key: str,
    region_name: str = "us-east-1",
):
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=region_name,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )


def create_presigned_put_url(
    s3_client,
    *,
    bucket: str = "docaudit-documents",
    object_key: str,
    content_type: str = "application/pdf",
    expires_in: int = 300,
) -> str:
    return s3_client.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": bucket,
            "Key": object_key,
            "ContentType": content_type,
        },
        ExpiresIn=expires_in,
    )
```

---

### Endpoint & Component Reference

| Pipeline Stage | DocuAudit Endpoint / Component | Responsibility |
| :--- | :--- | :--- |
| Handshake | `POST /uploads/initiate` | Auth/tenant check, `PENDING` DB row, presigned `PUT` URL |
| Object Store | `RustFS` (`docaudit-documents`) | Direct S3-compatible binary storage |
| Event Intake | `POST /webhooks/object-created` | Key parsing, `head_object` check, `UPLOADED` state, enqueue |
| Queue | `Redis` + `Celery` (`q.parse`) | Backpressure, retries, worker isolation |
| Parser & Indexer | `PyMuPDF` + `Qdrant` | Page batching, chunking, dense/BM25/ColBERT upsert |
| Status API | `GET /batches/{batch_id}/status` | Granular per-file progress & failure reasons |
| Grounded Query | `POST /query` | Async DB scope filter → `Retrieval` → `GenerationService` |

---

### Failure Modes & Recovery Matrix

| Failure Type | Example in DocuAudit | Recovery / Guardrail |
| :--- | :--- | :--- |
| **Validation Failure** | Corrupt PDF, wrong MIME, zero-byte object | Set `status = FAILED`, persist `error_message`, skip Qdrant upsert. |
| **Transient Storage / Broker** | Presigned URL expiry, brief Redis blip | Re-initiate upload or retry task with bounded backoff and idempotent keys. |
| **Worker Crash** | OOM or `SIGKILL` during `PyMuPDF` / embedding | Broker ack/visibility timeout re-queues job; deterministic UUIDv5 prevents duplicates. |
| **Partial Batch Failure** | 9 of 10 PDFs index; 1 fails extraction | Isolate failures per `document_id`; keep batch status granular. |
| **Cross-Tenant Access** | Querying another user's `document_ids` | Enforce `user_id` + `tenant_id` in async SQLAlchemy before Qdrant `MatchAny`. |

---

## RAG Retrieval & Grounded Generation

- **Lifecycle Wiring:** `VectorDBase`, `GroqProvider`, and `GenerationService` are initialized in the FastAPI `lifespan` (`app.state`) and injected via `Depends` helpers.
- **Scoped Access:** Query authorized `document_ids` using `await session.scalars(select(Document.id).where(Document.user_id == user_id).distinct())` before invoking retrieval.
- **Context Serialization:** `GenerationService` formats retrieved chunks as structured XML (`format_retrieval_xml`) with `document_name`, `page_num`, and `idx` attributes.
- **Structured Grounding:** Pydantic models (`Citation`, `GroundedAnswer`) enforce abstention when evidence is missing and run deterministic post-hoc checks that drop unverified citations.

---

## Local Development Setup (Windows / PowerShell & Docker)

### 1. Start Infrastructure Services

```powershell
docker compose up -d
```

Ensure `.env` is configured locally and never committed to Git. Typical local endpoints:
- **RustFS (S3 API):** `http://localhost:9000` (from host) / `http://object-store:9000` (inside Compose)
- **Redis:** `redis://localhost:6380/0` (mapped to container port `6379`)
- **Qdrant:** Configured via your `.env` URL/API key
- **PostgreSQL (`asyncpg`):** Set `statement_cache_size: 0` when connecting through Supabase/PgBouncer transaction pooling

### 2. Install Python Dependencies (`uv`)

```powershell
uv sync
```

### 3. Run the Celery Worker

```powershell
uv run celery -A workers.celery_app:celery_app worker -Q q.parse --pool=solo --loglevel=info
```

### 4. Run the FastAPI Server

```powershell
uv run uvicorn app.main:app --reload
```

---

## Testing

Configure `pytest-asyncio` in `pyproject.toml`:

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

Run tests:

```powershell
uv run pytest
```

For unit tests covering async endpoints or DB helpers, mock `AsyncSession` with `AsyncMock` and verify `await session.scalars(stmt)` / `result.scalars().all()` behavior, and override FastAPI dependencies with `app.dependency_overrides` (clearing overrides in fixture teardown).

---

## Operational Guardrails

- **Separate DB sessions from slow I/O:** Resolve `document_ids` with `AsyncSession` first, then run `asyncio.to_thread` retrieval and LLM calls without holding open DB transactions. Never share a single `AsyncSession` across concurrent `asyncio.gather` tasks.
- **Secrets & Runtime Data:** Keep `.env`, object-store credentials, and local storage volumes untracked in Git.
- **Empty Scope Guard:** Short-circuit before calling Qdrant if a user's `document_ids` query returns `[]`.

---

## References

- Gerardo Perrucci, [System Design: Resilient Multi-File Upload Architecture](https://www.gperrucci.com/blog/engineering/resilient-multi-file-upload-architecture) (January 31, 2026) — source architecture covering Steps A–G, infrastructure events vs. client callbacks, queue trade-offs, and validation/processing/system failure handling.
- Reference topics cited by the article: AWS S3 Presigned URLs documentation, Redis-backed distributed queues (BullMQ / Celery patterns), and asynchronous processing guidance.
