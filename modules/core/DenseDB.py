from qdrant_client import QdrantClient, models
from modules.core.Secrets import Settings


class VectorDBase:
    
    dense_embedding_model = "sentence-transformers/all-MiniLM-L6-v2"
    sparse_embedding_model = "qdrant/bm25"
    late_interaction_embedding_model = "answerdotai/answerai-colbert-small-v1"

    def __init__(
        self,
        settings: Settings,
        collection_name: str = "files",
        *,
        prefer_grpc: bool = False,
        cloud_inference: bool = True,
        timeout: float = 120.0,
    ) -> None:
        if not collection_name or not collection_name.strip():
            raise ValueError("collection_name must be a non-empty string")

        self._settings = settings
        self.collection_name = collection_name
        self.client = QdrantClient(
            url=str(settings.QDRANT_URL),
            api_key=settings.QDRANT_API_KEY,
            timeout=timeout,
            prefer_grpc=prefer_grpc,
            cloud_inference=cloud_inference,
        )

    def create_collections(
        self,
        collection_name: str | None = None,
        *,
        dense_size: int = 384,
        multi_size: int = 96,
    ) -> str:
        """Create the collection and filter payload indexes if they do not exist."""
        target = (collection_name or self.collection_name).strip()
        if not target:
            raise ValueError("collection_name must be a non-empty string")

        if not self.client.collection_exists(collection_name=target):
            self.client.create_collection(
                collection_name=target,
                vectors_config={
                    "dense": models.VectorParams(
                        size=dense_size,
                        distance=models.Distance.COSINE,
                    ),
                    "multi": models.VectorParams(
                        size=multi_size,
                        distance=models.Distance.COSINE,
                        multivector_config=models.MultiVectorConfig(
                            comparator=models.MultiVectorComparator.MAX_SIM,
                        ),
                        hnsw_config=models.HnswConfigDiff(m=0),
                    ),
                },
                sparse_vectors_config={
                    "sparse": models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
            )

        for field_name in ("tenant_id", "document_id", "batch_id"):
            self.client.create_payload_index(
                collection_name=target,
                field_name=field_name,
                field_schema=models.PayloadSchemaType.KEYWORD,
                # uuid or keyword
            )

        return target

    def close(self) -> None:
        """Close the underlying Qdrant client connection."""
        self.client.close()