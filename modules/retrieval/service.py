from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal
from qdrant_client import models
from modules.core.DenseDB import QdrantProvider
from modules.core.Secrets import Settings

SearchMode = Literal[
    "semantic",
    "hybrid_rrf",
    "hybrid_multi",
    "hybrid_rrf_reranked",
]


@dataclass(frozen=True)
class RetrievedCitation:
    document_name: str
    page_num: int
    idx: int
    score: float
    text: str
    point_id: str | int
    document_id: str | None = None
    quote: str = ""


class RetrievalService:
    def __init__(
        self,
        settings: Settings,
        qdrant_provider: QdrantProvider,
        *,
        collection_name: str | None = None,
        doc_id_payload_key: str = "document_id",
    ) -> None:
        self.settings = settings
        self.provider = qdrant_provider
        self.client = qdrant_provider.client
        self.collection_name = (
            collection_name or qdrant_provider.collection_name
        ).strip()
        self.doc_id_payload_key = doc_id_payload_key

        self.dense_embedding_model: str = getattr(
            qdrant_provider,
            "dense_embedding_model",
            getattr(settings, "DENSE_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
        )
        self.sparse_embedding_model: str = getattr(
            qdrant_provider,
            "sparse_embedding_model",
            getattr(settings, "SPARSE_EMBEDDING_MODEL", "qdrant/bm25"),
        )
        self.late_interaction_embedding_model: str = getattr(
            qdrant_provider,
            "late_interaction_embedding_model",
            getattr(
                settings,
                "LATE_INTERACTION_EMBEDDING_MODEL",
                "answerdotai/answerai-colbert-small-v1",
            ),
        )

    def _build_doc_filter(
        self,
        doc_ids: Sequence[str],
        ) -> models.Filter | None:
        must: list[models.Condition] = []
        cleaned = [doc_id for doc_id in doc_ids if doc_id]
        if cleaned:
            must.append(
                models.FieldCondition(
                    key=self.doc_id_payload_key,
                    match=models.MatchAny(any=cleaned),
                )
            )

        return models.Filter(must=must) if must else None

    def retrieve_citations(
        self,
        doc_ids: Sequence[str],
        query: str,
        *,
        mode: SearchMode = "hybrid_rrf_reranked",
        limit: int = 10,
        candidate_limit: int = 50,
    ) -> list[RetrievedCitation]:
        if not doc_ids or not query.strip():
            return []

        doc_filter = self._build_doc_filter(doc_ids)
        points = self._query_points(
            query=query,
            doc_filter=doc_filter,
            mode=mode,
            limit=limit,
            candidate_limit=candidate_limit,
        )

        citations: list[RetrievedCitation] = []
        for point in points:
            payload: dict[str, Any] = point.payload or {}
            text = str(payload.get("text") or payload.get("content") or "")
            citations.append(
                RetrievedCitation(
                    document_name=str(
                        payload.get("document_name")
                        or payload.get(self.doc_id_payload_key)
                        or ""
                    ),
                    page_num=int(payload.get("page_num", -1)),
                    idx=int(payload.get("idx", -1)),
                    score=float(point.score or 0.0),
                    text=text,
                    point_id=point.id,
                    document_id=payload.get(self.doc_id_payload_key),
                    quote=text[:240],
                )
            )
        return citations

    def _query_points(
        self,
        query: str,
        doc_filter: models.Filter | None,
        mode: SearchMode,
        limit: int=10,
        candidate_limit: int=50,
    ) -> list[models.ScoredPoint]:
        dense_query = models.Document(text=query, model=self.dense_embedding_model)
        sparse_query = models.Document(text=query, model=self.sparse_embedding_model)
        multi_query = models.Document(
            text=query, model=self.late_interaction_embedding_model
        )

        if mode == "semantic":
            res = self.client.query_points(
                collection_name=self.collection_name,
                query=dense_query,
                using="dense",
                query_filter=doc_filter,
                limit=limit,
                with_payload=True,
            )
            return res.points

        prefetch = [
            models.Prefetch(
                query=dense_query,
                using="dense",
                filter=doc_filter,
                limit=candidate_limit,
            ),
            models.Prefetch(
                query=sparse_query,
                using="sparse",
                filter=doc_filter,
                limit=candidate_limit,
            ),
        ]

        if mode == "hybrid_rrf":
            res = self.client.query_points(
                collection_name=self.collection_name,
                prefetch=prefetch,
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                query_filter=doc_filter,
                limit=limit,
                with_payload=True,
            )
            return res.points

        if mode == "hybrid_multi":
            res = self.client.query_points(
                collection_name=self.collection_name,
                prefetch=prefetch,
                query=multi_query,
                using="multi",
                query_filter=doc_filter,
                limit=limit,
                with_payload=True,
            )
            return res.points

        res = self.client.query_points(
            collection_name=self.collection_name,
            prefetch=models.Prefetch(
                prefetch=prefetch,
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=candidate_limit,
            ),
            query=multi_query,
            using="multi",
            query_filter=doc_filter,
            limit=limit,
            with_payload=True,
        )
        return res.points