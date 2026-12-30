# Resilient Multi-File Upload & Ingestion Architecture

DocuAudit uses an **asynchronous, event-driven upload pipeline** adapted from Gerardo Perrucci's [Resilient Multi-File Upload Architecture](https://www.gperrucci.com/blog/engineering/resilient-multi-file-upload-architecture) (published January 31, 2026). Rather than streaming `multipart/form-data` batches through application threads or coupling ingestion to a single HTTP request, the architecture moves binary transfers out of the API control plane, isolates per-file failures, and tracks durable upload/indexing state across the stack.

## Core Design Pattern (Steps A–G Adapted to DocuAudit)

1. **Upload Handshake & State Initialization (Steps A & F — `POST /uploads/initiate`)**
   - Following the presigned-URL handshake pattern, clients send metadata (names, sizes, batch/tenant scope) rather than raw binaries.
   - FastAPI validates quotas and `user_id` / `tenant_id` ownership, writes a durable `PENDING` record in PostgreSQL (`file_id`, `batch_id`, `user_id`, `tenant_id`, `status`, `error_message`), and returns short-lived, scope-bound presigned `PUT` URLs.
2. **Direct Object Store Transfer (Step B — RustFS / S3-Compatible)**
   - Clients `PUT` files directly to the object store, keeping API RAM and worker threads free of multi-megabyte streams.
3. **Infrastructure-Driven Event Triggering (Step C — `/object-created`)**
   - Consistent with Perrucci's preference for object-store notifications over client `POST /upload-complete` callbacks (which fail if a user closes the browser right after upload), bucket events trigger webhook intake so completed objects are not silently stranded.
4. **Queue Buffering & Retry Control (Step D — Redis / Celery)**
   - Intake enqueues idempotent parsing jobs onto Redis/Celery (`q.parse`) to smooth traffic spikes and decouple ingress from CPU-heavy work.
5. **Isolated Workers & Vector Indexing (Step E — `PyMuPDF` + Qdrant)**
   - Separate worker processes download objects, run validation/parsing, and upsert dense, sparse (`qdrant/bm25`), and late-interaction (`answerdotai/answerai-colbert-small-v1`) vectors into Qdrant with `document_name`, `page_num`, `idx`, and `tenant_id` payloads.
6. **Closing the Loop (Step G — Status Polling / Read Models)**
   - The frontend reads persisted per-file states (`PENDING`, `PROCESSING`, `COMPLETED` / `INDEXED`, `FAILED`, plus `error_message`) from the backend rather than in-memory state.

## Architecture Flow

<img width="942" height="364" alt="image" src="https://github.com/user-attachments/assets/e041d018-7729-4eea-b5a8-304f6a890952" />


