from celery import Celery
from kombu import Queue
from modules.core.Secrets import Settings

settings=Settings()

celery_app = Celery("docuaudit", broker=settings.CELERY_BROKER_URL, backend=settings.CELERY_RESULT_BACKEND)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="q.parse",
    task_queues=(
        Queue("q.parse"),
        Queue("q.index"),
        Queue("q.reconcile"),
    ),
    task_routes={
        "workers.tasks.parse.*": {"queue": "q.parse"},
        "workers.tasks.index.*": {"queue": "q.index"},
        "workers.tasks.reconcile.*": {"queue": "q.reconcile"},
    },
    include=["workers.tasks.parse"]
)

celery_app.autodiscover_tasks(["workers.tasks"])
