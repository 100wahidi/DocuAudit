import hmac
import json
from typing import Any
from urllib.parse import unquote
from uuid import uuid4
from modules.core.Secrets import Settings
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from modules.authentication.service import get_current_user
from modules.core.dependencies import get_db
from workers.celery_app import celery_app

router = APIRouter(
    prefix="/api/v1/webhooks/storage",
    tags=["Storage Webhooks"],
)

DEFAULT_BUCKET = "docaudit-documents"


def _normalize_key(raw_key: str, bucket: str) -> str:
    decoded = unquote(raw_key).lstrip("/")
    bucket_prefix = f"{bucket}/"
    if decoded.startswith(bucket_prefix):
        return decoded[len(bucket_prefix) :]
    return decoded


def _extract_bucket_and_key(payload: dict[str, Any]) -> tuple[str, str]:
    if isinstance(payload.get("Records"), list) and payload["Records"]:
        s3 = payload["Records"][0].get("s3", {})
        bucket = s3.get("bucket", {}).get("name") or DEFAULT_BUCKET
        key = s3.get("object", {}).get("key")
    else:
        bucket = payload.get("Bucket") or payload.get("bucket") or DEFAULT_BUCKET
        key = payload.get("Key") or payload.get("object_key")

    if not isinstance(key, str) or not key.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Missing object key in webhook payload",
        )
    return bucket, _normalize_key(key, bucket)


# def _verify_webhook_token(provided: str | None, expected: str | None) -> None:
#     if not expected:
#         return
#     if not provided or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
#         raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook token")


@router.head("/object-created", status_code=status.HTTP_200_OK)
async def probe_webhook() -> Response:
    return Response(status_code=status.HTTP_200_OK)


@router.post("/object-created", status_code=status.HTTP_202_ACCEPTED)
async def receive_webhook(
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: Any = Depends(get_current_user),
) -> dict[str, Any]:
    # _verify_webhook_token(x_webhook_token, getattr(settings, "WEBHOOK_SHARED_SECRET", None))
    raw_bytes = await request.body()
    try:
        payload = json.loads(raw_bytes.decode("utf-8", errors="replace")) if raw_bytes.strip() else {}
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON") from exc

    bucket, object_key = _extract_bucket_and_key(payload)

    row = (
        await session.execute(
            text(
                """
                SELECT id, user_id, status, version
                FROM documents
                WHERE bucket = :bucket AND object_key = :object_key
                """
            ),
            {"bucket": bucket, "object_key": object_key},
        )
    ).mappings().first()

    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown document object")

    doc_id = str(row["id"])
    version = int(row["version"])
    task_id = f"docuaudit.parse:{doc_id}:v{version}"

    if row["status"] in {"queued", "processing", "ingested"}:
        return {
            "ok": True,
            "document_id": doc_id,
            "status": row["status"],
            "task_id": task_id,
            "deduplicated": True,
        }

    task_kwargs = {
        "document_id": doc_id,
        "version": version,
        "bucket": bucket,
        "object_key": object_key,
        "event_key": str(uuid4()),
        "pages_per_batch": 30,
    }

    await run_in_threadpool(
        celery_app.send_task,
        "workers.tasks.parse.parse_and_ingest_document",
        kwargs=task_kwargs,
        queue="q.parse",
        task_id=task_id,
    )

    updated = (
        await session.execute(
            text(
                """
                UPDATE documents
                SET status = 'queued'
                WHERE id = :doc_id AND status IN ('pending', 'failed')
                RETURNING status
                """
            ),
            {"doc_id": row["id"]},
        )
    ).mappings().first()
    await session.commit()

    return {
        "ok": True,
        "document_id": doc_id,
        "status": updated["status"] if updated else row["status"],
        "task_id": task_id,
        "deduplicated": updated is None,
    }