import re
from typing import Annotated
from uuid import uuid4
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from modules.authentication.service import get_current_user
from modules.core.dependencies import get_db
from modules.storage.models import Document
from modules.storage.schema import PresignRequest, PresignResponse, PresignedTarget
from modules.storage.service import StorageService

router = APIRouter(prefix="/api/v1/batches", tags=["uploads"])
MAX_PRESIGN_EXPIRY_SECONDS = 3600


def sanitize_filename(name: str) -> str:
    base = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned or "document.bin"


def get_storage_service(request: Request) -> StorageService:
    # Prefer a singleton initialized in FastAPI's lifespan context manager.
    return request.app.state.storage_service


@router.post("/presign", status_code=status.HTTP_201_CREATED)
async def create_presigned_targets(
    payload: PresignRequest,
    storage: Annotated[StorageService, Depends(get_storage_service)],
    user_id: Annotated[str, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    expires_in: Annotated[int, Query(ge=60, le=MAX_PRESIGN_EXPIRY_SECONDS)] = 900,
) -> PresignResponse:
    batch_id = str(uuid4())
    targets: list[PresignedTarget] = []
    rows: list[dict] = []

    for item in payload.files:
        doc_id = str(uuid4())
        safe_name = sanitize_filename(item.filename)
        object_key = f"tenants/{user_id}/batches/{batch_id}/{doc_id}_{safe_name}"

        rows.append(
            {
                "id": doc_id,
                "user_id": user_id,
                "filename": safe_name,
                "bucket": storage.bucket,
                "object_key": object_key,
                "status": "pending",
            }
        )

        upload_url = await run_in_threadpool(
            storage.client.generate_presigned_url,
            ClientMethod="put_object",
            Params={"Bucket": storage.bucket, "Key": object_key},
            ExpiresIn=expires_in,
            HttpMethod="PUT",
        )
        targets.append(
            PresignedTarget(
                document_id=doc_id,
                bucket=storage.bucket,
                object_key=object_key,
                upload_url=upload_url,
                expires_in=expires_in,
            )
        )

    stmt = insert(Document).values(rows).on_conflict_do_nothing(index_elements=["bucket","object_key"])
    await session.execute(stmt)
    await session.commit()

    return PresignResponse(batch_id=batch_id, files=targets)