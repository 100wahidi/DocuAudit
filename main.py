import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from fastapi import FastAPI, Response
from qdrant_client import AsyncQdrantClient
from modules.core.Secrets import Settings
from modules.core.DenseDB import QdrantProvider
from modules.core.LlmProvider import GroqProvider
from modules.storage.service import StorageService
from modules.generation.service import GenerationService
from modules.retrieval.service import RetrievalService
from modules.storage.router import router as persisted_url_router
from modules.webhook.router import router as storage_webhook_router
from modules.authentication.router import router as authentication_router
from modules.generation.router import router as generation_router
from modules.core.dependencies import make_engine, make_sessionmaker



@asynccontextmanager
async def lifespan(app: FastAPI):

    print("Starting application...")

    # Google Drive
    # drive_service = DriveService()
    # LLM
    settings = Settings()
    Groq_provider = GroqProvider(settings)
    # Qdrant
    qdrant_client = AsyncQdrantClient(url=settings.QDRANT_URL,api_key=settings.QDRANT_API_KEY)
    qdrant_provider = QdrantProvider(settings=settings)
    # RAG
    generation_service = GenerationService(Groq_provider)
    retrieval_service = RetrievalService(settings=settings, qdrant_provider=qdrant_provider)
    print(retrieval_service)
    # DB PG
    engine = make_engine(settings.PG_DB_URL)
    # Storage S3 
    Storage = StorageService(settings)

    
    


    # app.state.drive_service = (drive_service)
    app.state.llm_provider = Groq_provider
    app.state.qdrant_client = qdrant_client
    app.state.qdrant_provider = qdrant_provider
    app.state.async_session = make_sessionmaker(engine)
    app.state.db_engine = engine
    app.state.storage_service = Storage
    app.state.retrieval_service = retrieval_service
    app.state.generation_service = generation_service
    
    
    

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
app.include_router(persisted_url_router)
app.include_router(storage_webhook_router)
app.include_router(generation_router)

if __name__ == "__main__":
    
    uvicorn.run("main:app",host="127.0.0.1",port=8000,reload=True)