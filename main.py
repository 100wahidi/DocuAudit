import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from fastapi import FastAPI, Response
from qdrant_client import AsyncQdrantClient
from modules.core.Secrets import Settings
from modules.core.logger_setup import logging
from modules.core.LlmProvider import GroqProvider
from modules.retrieval.RetrievalService import RagService
from modules.storage.service import StorageService
from modules.storage.router import router
from modules.webhook.router import router as storage_webhook_router
from modules.authentication.router import router as authentication_router
from modules.authentication.service import (
    get_password_hash,
)
from modules.core.dependencies import make_engine, make_sessionmaker



settings = Settings()

DEMO_USERNAME = "alice"
DEMO_PASSWORD_HASH = get_password_hash("password")

@asynccontextmanager
async def lifespan(app: FastAPI):

    print("Starting application...")

    # Google Drive
    # drive_service = DriveService()
    # LLM
    llm_provider = GroqProvider(api_key=settings.GROQ_API_KEY,)
    # Qdrant
    qdrant_client = AsyncQdrantClient(url=settings.QDRANT_URL,api_key=settings.QDRANT_API_KEY)
    # RAG
    rag_service = RagService(client=qdrant_client)
    # DB PG
    engine = make_engine(settings.PG_DB_URL)
    # Storage S3 
    Storage = StorageService(settings=Settings())

    
    


    # app.state.drive_service = (drive_service)
    app.state.llm_provider = (llm_provider)
    app.state.qdrant_client = (qdrant_client)
    app.state.rag_service = (rag_service)
    app.state.async_session = make_sessionmaker(engine)
    app.state.db_engine = engine
    app.state.storage_service = Storage
    

    print("Application started")

    yield

    print("Shutting down application...")
    await qdrant_client.close()
    print("Application stopped")

app = FastAPI(
    title="Enterprise Documents API",
    version="1.0.0",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.head("/")
async def health_check():
    return Response(status_code=200)


app.include_router(authentication_router)
app.include_router(router)
app.include_router(storage_webhook_router)
if __name__ == "__main__":
    
    uvicorn.run("main:app",host="127.0.0.1",port=8000,reload=True)