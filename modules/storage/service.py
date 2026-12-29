from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import tempfile
from typing import Iterator
import uuid
import boto3
import pymupdf
from modules.core.Secrets import Settings
from contextlib import contextmanager




class StorageService:
    def __init__(self, settings:Settings,bucket: str = "docaudit-documents") -> None:
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url="http://localhost:9000",
            aws_access_key_id=settings.RUSTFS_ROOT_USER,
            aws_secret_access_key=settings.RUSTFS_SECRET_KEY,
            region_name="us-east-1"
        )


    def open_document_stream(self, bucket: str, object_key: str, filetype: str | None = None) -> Iterator[pymupdf.Document]:
        suffix = Path(object_key).suffix or ".pdf"
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp_path = Path(tmp.name)
                resp = self.client.get_object(Bucket=bucket, Key=object_key)
                body = resp["Body"]
                try:
                    for chunk in body.iter_chunks(chunk_size=1024 * 1024):
                        if chunk:
                            tmp.write(chunk)
                finally:
                    body.close()

            doc = pymupdf.open(str(tmp_path), filetype=filetype)
            try:
                yield doc
            finally:
                doc.close()
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
                
                
    def load_document(
        self,
        bucket: str,
        object_key: str,
        filetype: str | None = None
    ) -> pymupdf.Document:

        resp = self.client.get_object(
            Bucket=bucket,
            Key=object_key
        )

        body = resp["Body"]

        try:
            data = body.read()
        finally:
            body.close()

        ext = filetype or (
            Path(object_key).suffix.lstrip(".").lower() or "pdf"
        )

        return pymupdf.open(
            stream=data,
            filetype=ext
        )

    def verify(self, object_key: str, bucket: str | None = None) -> dict:
        target_bucket = bucket or self.bucket
        head = self.client.head_object(Bucket=target_bucket, Key=object_key)
        return {
            "exists": True,
            "size": head["ContentLength"],
            "etag": (head.get("ETag") or "").strip('"'),
        }

    def get_download_url(self, object_key: str, expires: int = 3600, bucket: str | None = None) -> str:
        return self.client.generate_presigned_url(
            ClientMethod="get_object",
            Params={"Bucket": bucket or self.bucket, "Key": object_key},
            ExpiresIn=expires,
        )

    def get_upload_url(self, object_key: str, expires: int = 3600, bucket: str | None = None) -> str:
        return self.client.generate_presigned_url(
            ClientMethod="put_object",
            Params={"Bucket": bucket or self.bucket, "Key": object_key},
            ExpiresIn=expires,
        )
        
