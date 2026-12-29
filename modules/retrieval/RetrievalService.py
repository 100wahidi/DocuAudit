import uuid
from pydantic import BaseModel
import pymupdf
from fastembed import TextEmbedding
from qdrant_client import QdrantClient, models
from modules.core.Secrets import Settings



# Deterministic namespace for idempotent point IDs (DDIA Ch. 1: Derived Data)
RAG_POINT_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


class SearchHit(BaseModel):
    point_id: str
    document_id: str
    tenant_id: str
    page: int
    chunk_index: int
    score: float
    text: str


class RagService:


    def __init__(self, settings= Settings, client: QdrantClient | None = None, embedding_model:str="sentence-transformers/all-MiniLM-L6-v2") -> None:
        self._settings = settings
        self.client = client or QdrantClient(
            url=str(settings.QDRANT_URL),
            api_key=settings.QDRANT_API_KEY,
            timeout=30.0,
        )
        self.EMBEDDER=TextEmbedding(
                model_name=embedding_model
            )
        self.collection_name="files"

     
    def hybrid_search(
        self,
        query: str,
        limit: int = 10,
    ) -> list[SearchHit]:
        
        
        if not query or not query.strip():
            raise ValueError("Search query must not be empty")


        query_filter = models.Filter(
                must=[
                    models.FieldCondition(
                        key="document_id",
                        match=models.MatchValue(
                            value="85e5aad5-0e15-464f-ac60-4d78cc50b8d1")
                        )  
                    ]
                )

        response = self.client.query_points(
            collection_name=self.collection_name,
            prefetch=[
                models.Prefetch(
                    query=models.Document(text=query, model=self.DENSE_MODEL),
                    using="dense",
                    filter=query_filter,
                    limit=max(20, limit * 2),
                ),
                models.Prefetch(
                    query=models.Document(text=query, model=self.SPARSE_MODEL),
                    using="multi",
                    filter=query_filter,
                    limit=max(20, limit * 2),
                ),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            with_payload=True,
            limit=limit,
        )

        return [
            SearchHit(
                point_id=str(pt.id),
                document_id=pt.payload["document_id"],
                tenant_id=pt.payload["tenant_id"],
                page=pt.payload["page"],
                chunk_index=pt.payload["chunk_index"],
                score=pt.score,
                text=pt.payload["text"],
            )
            for pt in response.points
            if pt.payload is not None
        ]


        
