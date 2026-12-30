from modules.generation.schema import Question, GroundedAnswer
from modules.generation.service import GenerationService
from modules.retrieval.service import RetrievalService
from modules.core.LooseDB import Document
from modules.authentication.service import get_current_user
from modules.core.dependencies import (
                                            get_generation_service,
                                            get_retrival_service,
                                            get_db
                                        )
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Select, select

router = APIRouter(
    prefix="/api/v1/generation",
    tags=["Chat"],
)



@router.post("/generation", status_code=status.HTTP_200_OK)
async def generate_answer(query:Question,
                          ## DI app.state.llm
                          generation_service:GenerationService=Depends(get_generation_service),
                          retrival_service:RetrievalService=Depends(get_retrival_service),
                          user_id:str=Depends(get_current_user),
                          session:AsyncSession=Depends(get_db)
                          ) -> str:
    stmt = (
        select(Document.id)
        .where(Document.user_id == user_id)
        .distinct()
    )
    stmt = stmt.where(Document.user_id == user_id)
    result = await session.scalars(stmt)
    document_ids = [str(doc_id) for doc_id in result.all()]
    if not document_ids:
        print("logger for no documents yet")
    retrival_service._build_doc_filter(document_ids)
    print(document_ids)
    return "test"
    
    
    
    
    
    
    
    
    
    

