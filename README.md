# Application of Resilient Multi-File Upload Architecture to RAG Document Ingestion

DocuAudit applies an asynchronous, event-driven upload and ingestion pipeline—adapted from Gerardo Perrucci's [Resilient Multi-File Upload Architecture](https://www.gperrucci.com/blog/engineering/resilient-multi-file-upload-architecture)—to ingest PDFs and enterprise documents into **Qdrant** without routing binary streams through FastAPI or losing per-file status during batch runs. Clients negotiate short-lived presigned URLs, upload directly to **RustFS** (`docaudit-documents`), trigger ingestion via `/object-created`, buffer work on **Redis / Celery** (`q.parse`), and track document lifecycle states in **PostgreSQL** before hybrid indexing.

## Pipeline Steps (Mapped to DocuAudit)

### Step A — Upload Handshake (`POST /uploads/initiate`)
The client sends file metadata (`filename`, `size_bytes`, `batch_id`, `tenant_id`) instead of raw bytes. FastAPI checks quotas and `user_id` / `tenant_id` scope, inserts `PENDING` rows in `documents`, and returns presigned `PUT` URLs scoped to deterministic object keys (`tenants/{tenant_id}/batches/{batch_id}/{document_id}/{filename}`).

### Step B — Direct Object Store Transfer (`PUT` to RustFS)
The client uploads directly to the RustFS S3-compatible endpoint (`http://object-store:9000` inside Docker Compose, or `http://localhost:9000` for host-side calls), keeping FastAPI memory and worker threads off multi-megabyte transfers.

```python
import boto3
from botocore.config import Config

s3_client = boto3.client(
    "s3",
    endpoint_url="http://object-store:9000",  # use http://localhost:9000 on host
    aws_access_key_id="RUSTFS_ACCESS_KEY",
    aws_secret_access_key="RUSTFS_SECRET_KEY",
    config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    region_name="us-east-1",
)

presigned_put_url = s3_client.generate_presigned_url(
    ClientMethod="put_object",
    Params={
        "Bucket": "docaudit-documents",
        "Key": "tenants/t_01/batches/b_01/doc_01/contract.pdf",
        "ContentType": "application/pdf",
    },
    ExpiresIn=300,
)

