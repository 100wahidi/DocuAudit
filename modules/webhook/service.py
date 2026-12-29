from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any
from urllib.parse import unquote

from fastapi import Request

_BATCH_KEY_RE = re.compile(
    r"^tenants/(?P<tenant_id>[^/]+)/batches/(?P<batch_id>[^/]+)/v(?P<version>\d+)/(?P<filename>.+)$"
)


@dataclass(frozen=True)
class ObjectCreatedEvent:
    event_name: str
    bucket: str
    object_key: str
    filename: str
    batch_id: str | None
    version: int | None
    etag: str | None
    size: int | None
    sequencer: str | None
    dedup_key: str


@dataclass(frozen=True)
class WebhookParseResult:
    valid_json: bool
    events: list[ObjectCreatedEvent]
    ignored_count: int
    raw_error: str | None = None


class WebhookExtractorService:
    """Extracts and normalizes RustFS / S3 object-created events from webhook payloads."""

    def __init__(self, default_bucket: str = "docaudit-documents") -> None:
        self.default_bucket = default_bucket

    async def extract_from_request(self, request: Request) -> WebhookParseResult:
        raw_bytes = await request.body()
        return self.extract_from_bytes(raw_bytes)

    def extract_from_bytes(self, raw_bytes: bytes) -> WebhookParseResult:
        raw_text = raw_bytes.decode("utf-8", errors="replace").strip()
        if not raw_text:
            return WebhookParseResult(valid_json=True, events=[], ignored_count=0)

        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            return WebhookParseResult(
                valid_json=False,
                events=[],
                ignored_count=0,
                raw_error=f"invalid_json: {exc.msg}",
            )

        if not isinstance(payload, dict):
            return WebhookParseResult(
                valid_json=False,
                events=[],
                ignored_count=0,
                raw_error="payload_not_object",
            )

        raw_items = self._iter_raw_items(payload)
        events: list[ObjectCreatedEvent] = []
        ignored = 0

        for event_name, bucket, raw_key, etag, size, sequencer in raw_items:
            if event_name and not event_name.startswith("s3:ObjectCreated:"):
                ignored += 1
                continue

            object_key = self._normalize_key(raw_key, bucket)
            if not object_key:
                ignored += 1
                continue

            tenant_id, batch_id, version, filename = self._parse_path_parts(object_key)
            clean_etag = etag.strip('"') if isinstance(etag, str) else None
            dedup_key = self._build_dedup_key(bucket, object_key, clean_etag, sequencer)

            events.append(
                ObjectCreatedEvent(
                    event_name=event_name or "s3:ObjectCreated:Put",
                    bucket=bucket,
                    object_key=object_key,
                    filename=filename,
                    batch_id=batch_id,
                    version=version,
                    etag=clean_etag,
                    size=size if isinstance(size, int) else None,
                    sequencer=sequencer if isinstance(sequencer, str) else None,
                    dedup_key=dedup_key,
                )
            )

        return WebhookParseResult(valid_json=True, events=events, ignored_count=ignored)

    def _iter_raw_items(
        self, payload: dict[str, Any]
    ) -> list[tuple[str, str, str, str | None, int | None, str | None]]:
        records = payload.get("Records")
        if isinstance(records, list) and records:
            items: list[tuple[str, str, str, str | None, int | None, str | None]] = []
            for rec in records:
                if not isinstance(rec, dict):
                    continue
                s3 = rec.get("s3") or {}
                bucket = (s3.get("bucket") or {}).get("name") or self.default_bucket
                obj = s3.get("object") or {}
                raw_key = obj.get("key")
                if not isinstance(raw_key, str) or not raw_key:
                    continue
                event_name = str(rec.get("eventName") or payload.get("EventName") or "")
                items.append(
                    (
                        event_name,
                        str(bucket),
                        raw_key,
                        obj.get("eTag"),
                        obj.get("size"),
                        obj.get("sequencer"),
                    )
                )
            return items

        top_key = payload.get("Key")
        if isinstance(top_key, str) and top_key:
            event_name = str(payload.get("EventName") or "")
            return [(event_name, self.default_bucket, top_key, None, None, None)]

        return []

    @staticmethod
    def _normalize_key(raw_key: str, bucket: str) -> str:
        decoded = unquote(raw_key).lstrip("/")
        bucket_prefix = f"{bucket}/"
        if decoded.startswith(bucket_prefix):
            return decoded[len(bucket_prefix) :]
        return decoded

    @staticmethod
    def _parse_path_parts(
        object_key: str,
    ) -> tuple[str | None, str | None, int | None, str]:
        match = _BATCH_KEY_RE.match(object_key)
        if not match:
            return None, None, None, object_key.rsplit("/", 1)[-1]
        groups = match.groupdict()
        return (
            groups["tenant_id"],
            groups["batch_id"],
            int(groups["version"]),
            groups["filename"],
        )

    @staticmethod
    def _build_dedup_key(
        bucket: str,
        object_key: str,
        etag: str | None,
        sequencer: str | None,
    ) -> str:
        material = f"{bucket}:{object_key}:{etag or ''}:{sequencer or ''}"
        digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
        return f"rustfs:evt:{digest}"