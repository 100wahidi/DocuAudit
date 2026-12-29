# import boto3
# from modules.core.Secrets import Settings
# from workers.tasks.parse import parse_and_ingest_document

# settings = Settings()

# s3 = boto3.client(
#     "s3",
#     endpoint_url="http://localhost:9000",
#     aws_access_key_id=settings.RUSTFS_ROOT_USER,
#     aws_secret_access_key=settings.RUSTFS_SECRET_KEY,
#     region_name="us-east-1",
# )


# BUCKET = "docaudit-documents"
# object_key="tenants/tenant_demo/batches/d1af276b-4aad-4de7-b70e-2367c0c5322e/v1/CV_WAHIDI_MOUAD_AI_ENGINEER__10_.pdf"
# import random
# import uuid
# from workers.celery_app import celery_app


# from uuid import uuid4

# payload = {
#     "document_id": str(uuid4()),
#     "version": 1,
#     "bucket": "docaudit-documents",
#     "object_key": object_key,
#     "event_key": str(uuid4()),
#     "pages_per_batch": 30,
# }

# result = celery_app.send_task(
#     "workers.tasks.parse.parse_and_ingest_document",
#     kwargs=payload,
#     queue="q.parse",
# )

# output = result.get(timeout=1800)

# print(output)
