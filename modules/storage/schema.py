from pydantic import BaseModel
from pydantic import BaseModel, Field

MAX_FILE_BYTES = 200 * 1024 * 1024  # 200 MB per file for multi-hundred-page PDFs


class FileUploadSpec(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    size_bytes: int = Field(..., gt=0, le=MAX_FILE_BYTES)
    content_type: str = "application/pdf"


class PresignRequest(BaseModel):
    files: list[FileUploadSpec] = Field(..., min_length=1, max_length=50)


class PresignedTarget(BaseModel):
    bucket: str
    object_key: str
    upload_url: str
    expires_in: int


class PresignResponse(BaseModel):
    batch_id: str
    files: list[PresignedTarget]
