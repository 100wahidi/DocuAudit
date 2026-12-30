import logging
import time
import math
from typing import Any
from celery import shared_task
from modules.storage.service import StorageService
from modules.storage.IngestionService import Ingestion
from modules.core.Secrets import Settings
from modules.core.DenseDB import QdrantProvider



logger = logging.getLogger(__name__)


TRANSIENT_ERRORS = (
    ConnectionError,
    TimeoutError,
    OSError,
)

def _build_services() -> tuple[StorageService, Ingestion]:


    settings = Settings()


    storage = StorageService(settings=settings)


    vector_db = QdrantProvider(settings)


    ingestion = Ingestion(vector_db)


    return storage, ingestion


@shared_task(
    name="workers.tasks.parse.parse_and_ingest_document",
    bind=True,
    autoretry_for=TRANSIENT_ERRORS,
    retry_backoff=True,
    retry_backoff_max=120,
    retry_jitter=True,
    max_retries=3,
    track_started=True,
)
def parse_and_ingest_document(
    self,
    *,
    document_id: str,
    version: int,
    bucket: str,
    object_key: str,
    event_key: str,
    pages_per_batch: int = 30,
) -> dict[str, Any]:

    started = time.perf_counter()
    task_id = self.request.id
    attempt = self.request.retries + 1
    document_name=object_key.split("/")[-1]

    total_pages = 0
    batch_count = 0

    try:

        # --------------------------------------------------
        storage, ingestion = _build_services()


        download_started = time.perf_counter()

        doc = storage.load_document(
            bucket=bucket,
            object_key=object_key,
        )

        logger.info(
            "[STEP 3] Document loaded successfully | "
            "duration_ms=%.2f",
            (time.perf_counter() - download_started) * 1000,
        )

        # --------------------------------------------------
        # STEP 4: Inspect document
        # --------------------------------------------------

        try:

            total_pages = len(doc)

            logger.info(
                "[STEP 4] Document opened | "
                "document_id=%s total_pages=%s",
                document_id,
                total_pages,
            )

            if total_pages == 0:
                raise ValueError(
                    "Document contains zero pages"
                )

            total_batches = math.ceil(
                total_pages / pages_per_batch
            )

            logger.info(
                "[STEP 4] Batch plan created | "
                "pages_per_batch=%s total_batches=%s",
                pages_per_batch,
                total_batches,
            )

            # ----------------------------------------------
            # STEP 5: Process batches
            # ----------------------------------------------

            for start_page in range(
                0,
                total_pages,
                pages_per_batch,
            ):

                end_page = min(
                    start_page + pages_per_batch,
                    total_pages,
                )
               
                current_batch = batch_count + 1

                logger.info(
                    "[STEP 5] Starting ingestion batch | "
                    "task_id=%s batch=%s/%s "
                    "start_page=%s end_page=%s",
                    task_id,
                    current_batch,
                    total_batches,
                    start_page,
                    end_page,
                )

                batch_started = time.perf_counter()
                batch_id = ingestion.build_batch_id(document_id, start_page, end_page)
      
                ingestion.chunking_and_storage(
                    doc,
                    start_page=start_page,
                    end_page=end_page,
                    document_id=document_id,
                    document_name=document_name,
                    batch_id=batch_id,
                )

                batch_count += 1

                logger.info(
                    "[STEP 5] Batch completed | "
                    "task_id=%s batch=%s/%s "
                    "duration_ms=%.2f",
                    task_id,
                    batch_count,
                    total_batches,
                    (time.perf_counter() - batch_started) * 1000,
                )

                self.update_state(
                    state="PROGRESS",
                    meta={
                        "document_id": document_id,
                        "current_batch": batch_count,
                        "total_batches": total_batches,
                        "pages_processed": end_page,
                        "total_pages": total_pages,
                    },
                )

            logger.info(
                "[STEP 5] All batches processed | "
                "task_id=%s batches=%s",
                task_id,
                batch_count,
            )

        finally:

            # ----------------------------------------------
            # STEP 6: Close document
            # ----------------------------------------------

            logger.info(
                "[STEP 6] Closing document | task_id=%s",
                task_id,
            )

            doc.close()

            logger.info(
                "[STEP 6] Document closed | task_id=%s",
                task_id,
            )

        # --------------------------------------------------
        # STEP 7: Return success
        # --------------------------------------------------

        elapsed_ms = round(
            (time.perf_counter() - started) * 1000,
            2,
        )

        logger.info(
            "[TASK SUCCESS] task_id=%s document_id=%s "
            "total_pages=%s batches=%s duration_ms=%s",
            task_id,
            document_id,
            total_pages,
            batch_count,
            elapsed_ms,
        )

        return {
            "status": "done",
            "task_id": task_id,
            "event_key": event_key,
            "batch_id": batch_id,
            "document_id": document_id,
            "version": version,
            "total_pages": total_pages,
            "batches_processed": batch_count,
            "duration_ms": elapsed_ms,
        }

    except Exception:

        elapsed_ms = round(
            (time.perf_counter() - started) * 1000,
            2,
        )

        logger.exception(
            "[TASK ERROR] task_id=%s document_id=%s "
            "attempt=%s batches_completed=%s "
            "duration_ms=%s",
            task_id,
            document_id,
            attempt,
            batch_count,
            elapsed_ms,
        )

        raise