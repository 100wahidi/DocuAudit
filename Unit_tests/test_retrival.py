import pytest
from qdrant_client import models
from modules.retrieval.service import RetrievalService
from modules.generation.service import GenerationService
from modules.generation.schema import Citation, GroundedAnswer
from modules.core.DenseDB import QdrantProvider
from modules.core.Secrets import Settings
from modules.core.LlmProvider import GroqProvider





def test_retrieval_filter():
    # Arrange
    settings=Settings()
    db= QdrantProvider(settings)
    service = RetrievalService(settings, db)
    doc_ids = ["c791261b-8cb6-4a99-847d-1d4456ed234b"]

    # Act
    result = service._build_doc_filter(doc_ids)
    # Assert
    assert isinstance(result, models.Filter)
    assert result.must is not None
    assert len(result.must) == 1

    condition = result.must[0]

    assert condition.key == "document_id"
    assert condition.match.any == doc_ids
    
    
def test_retrieval_querying():
    # Arrange
    settings=Settings()
    db= QdrantProvider(settings)
    service = RetrievalService(settings, db)
    Llm = GroqProvider(settings)
    gen_service = GenerationService(Llm)
    doc_ids = ["c791261b-8cb6-4a99-847d-1d4456ed234b"]

    # Act
    result = service._build_doc_filter(doc_ids)
    res = service._query_points("pragmatic programmer", result, mode="semantic")
    chunks = [
        Citation(
            score=c.score,
            document_name=c.payload.get("document_name"),
            page_num=c.payload.get("page_num"),
            idx=str(c.payload.get("chunk_idx")),
        )
        for c in res
    ]
    answer = gen_service.generate_answer("pragmatic programmer", chunks)
    print(answer)

    # Assert
    assert isinstance(result, models.Filter)
    assert all(isinstance(point, models.ScoredPoint) for point in res)
    assert isinstance(answer, GroundedAnswer)
    assert result.must is not None
    assert len(result.must) == 1

    condition = result.must[0]

    assert condition.key == "document_id"
    assert condition.match.any == doc_ids
    
    
    
    
    