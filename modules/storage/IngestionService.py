from dataclasses import dataclass
import uuid
import pymupdf
from qdrant_client import models
from qdrant_client.models import Document
from modules.core.DenseDB import QdrantProvider
from modules.core.Secrets import Settings

# Deterministic namespace for idempotent point IDs (DDIA Ch. 1: Derived Data)
RAG_POINT_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


@dataclass(frozen=True, slots=True)
class PageBatch:
    batch_id: int
    start_page: int  # Inclusive 0-based index
    end_page: int    # Exclusive 0-based index: [start_page, end_page)



class Ingestion:

    dense_embedding_model = "sentence-transformers/all-MiniLM-L6-v2"
    sparse_embedding_model = "qdrant/bm25"
    late_interaction_embedding_model = "answerdotai/answerai-colbert-small-v1"
    
    def __init__(self, vectorDB:QdrantProvider):
        self.QdrantDB = vectorDB
    
    @staticmethod
    def build_batch_id(document_id: str, start_page:str, end_page:str) -> str:
        """Deterministic UUIDv5: retries overwrite existing points cleanly instead of duplicating."""
        raw_key = f"{document_id}:c{start_page}:p{end_page}"
        return str(uuid.uuid5(RAG_POINT_NAMESPACE, raw_key))

    @staticmethod
    def build_point_id(document_id: str, batch_id: int, page_num: int, chunk_idx: int) -> str:
        """
           Deterministic UUIDv5: retries overwrite existing points cleanly instead of duplicating.
            amazon indetity greedy hhh
        """
        raw_key = f"{document_id}:p{batch_id}:p{page_num}:c{chunk_idx}"
        return str(uuid.uuid5(RAG_POINT_NAMESPACE, raw_key))

    @staticmethod
    def chunk_text(text: str, max_chars: int = 900, overlap: int = 150) -> list[str]:
        "MVP parameters: no test or benchemarking "
        if len(text) <= max_chars:
            return [text]
        chunks: list[str] = []
        step = max(1, max_chars - overlap)
        for start in range(0, len(text), step):
            piece = text[start : start + max_chars].strip()
            if piece:
                chunks.append(piece)
            if start + max_chars >= len(text):
                break
        return chunks

    @staticmethod
    def split_document(total_pages: int, pages_per_batch: int = 30) -> list[PageBatch]:
        "MVP parameters: no test or benchemarking "

        return [
            PageBatch(
                batch_id=batch_id,
                start_page=start,
                end_page=min(start + pages_per_batch, total_pages),
            )
            for batch_id, start in enumerate(range(0, total_pages, pages_per_batch))
        ]
               

    def chunking_and_storage(
        self,
        pdf_document: pymupdf.Document,
        start_page:int,
        end_page:int,
        batch_id:str,
        document_id: str,
        document_name:str
    ):   
        """CPU-bound text extraction + PointStruct construction for a single page range."""
        Client = self.QdrantDB.client
        points: list[models.PointStruct] = []
        for page_idx in range(start_page, end_page):
            page_text = pdf_document[page_idx].get_text("text").strip()
            chunks = self.chunk_text(page_text)
            page_num = page_idx + 1
            for idx, chunk in enumerate(chunks): 
                sparse_vector= Document(
                        text=chunk,
                        model=self.sparse_embedding_model,
                        #Average length of documents in the corpus 
                            # (a part of the BM25 formula on which miniCOIL is built)
                    )
                
                dense_vector=Document(
                                        text=chunk,
                                        model=self.dense_embedding_model
                                    )
                
                milti_vector = Document(
                        text=chunk,
                        model = self.late_interaction_embedding_model,
                        
                )
                chunk_indx = self.build_point_id(document_id, batch_id, page_num, idx)
                points.append(models.PointStruct(id=chunk_indx,
                                                vector={
                                                        "dense":dense_vector,
                                                        "sparse":sparse_vector,
                                                        "multi":milti_vector,
                                                },
                                                payload={
                                                    "document_id": document_id,
                                                    "document_name":document_name,
                                                    "batch_id": str(batch_id),
                                                    "page_num": page_num,
                                                    "chunk_idx": chunk_indx,
                                                    "chunk":chunk
                                                    
                                                },
                                            )
                                        )

        Client.upsert(
                collection_name=self.QdrantDB.collection_name,
                points=points,
                wait=False,
            )

        
