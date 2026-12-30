from fastapi import Request
from typing import AsyncGenerator
from fastapi import Request
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from fastapi import HTTPException, Request, status
from modules.generation.service import GenerationService
from modules.retrieval.service import RetrievalService




def get_retrival_service(request: Request) -> RetrievalService:
    retrival_service = getattr(request.app.state, "retrieval_service", None)
    print(retrival_service)
    if retrival_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="retrieval is not initialized.",
        )
    return retrival_service


def get_generation_service(
    request: Request
    ) -> GenerationService:
    generation_service = getattr(request.app.state, "generation_service", None)
    if generation_service is not None:
        return generation_service
    return generation_service


def make_engine(db_url: str):
    return create_async_engine(
        db_url,
        echo=False,
        pool_size=20,
        max_overflow=10,
        pool_timeout=30,
        connect_args={"statement_cache_size": 0},
    )

def make_sessionmaker(engine):
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

async def get_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    async_session = request.app.state.async_session
    async with async_session() as session:
        yield session

