"""Hybrid Retriever: Kết hợp Dense Vector Search (ChromaDB) + Sparse BM25 bằng Reciprocal Rank Fusion (RRF).

Công thức RRF chuẩn trong Information Retrieval:
    RRF(d) = w_dense / (k + rank_dense(d)) + w_sparse / (k + rank_sparse(d))

Ưu điểm vượt trội so với cộng trực tiếp điểm số thô:
- Điểm Dense (Cosine: 0.0..1.0) và điểm Sparse (BM25: 0..30+) có thang đo hoàn toàn khác nhau.
- RRF chỉ dùng **thứ hạng (rank = 1, 2, 3...)** nên không cần chuẩn hóa thang đo phức tạp,
  rất ổn định và thưởng điểm mạnh cho những điều luật lọt Top ở CẢ hai bộ tìm kiếm!
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.config import settings
from src.retrieval.bm25_index import BM25LegalIndex
from src.retrieval.vector_store import (
    LEGAL_COLLECTION_NAME,
    ChromaVectorStore,
    RetrievedChunk,
)


@dataclass
class HybridCandidate:
    """Ứng viên truy xuất kèm đầy đủ điểm số từng kênh để hiển thị trên RAG Inspector."""

    chunk_id: str
    text: str
    metadata: dict[str, Any]
    dense_rank: int | None
    dense_score: float | None
    sparse_rank: int | None
    sparse_score: float | None
    rrf_score: float
    rerank_score: float | None = None
    rerank_reason: str = ""

    def to_retrieved_chunk(self) -> RetrievedChunk:
        final_score = self.rerank_score if self.rerank_score is not None else self.rrf_score
        src = "reranked" if self.rerank_score is not None else "hybrid_rrf"
        return RetrievedChunk(
            chunk_id=self.chunk_id,
            text=self.text,
            score=round(final_score, 4),
            metadata=self.metadata,
            source=src,
        )


def fuse_with_rrf(
    dense_results: list[RetrievedChunk],
    sparse_results: list[RetrievedChunk],
    k: int = settings.rrf_k,
    dense_weight: float = 0.55,
    sparse_weight: float = 0.45,
    top_n: int = 15,
) -> list[HybridCandidate]:
    """Hợp nhất kết quả Dense và Sparse theo công thức Reciprocal Rank Fusion (RRF)."""
    merged: dict[str, HybridCandidate] = {}

    for rank, item in enumerate(dense_results, start=1):
        rrf_part = dense_weight / (k + rank)
        merged[item.chunk_id] = HybridCandidate(
            chunk_id=item.chunk_id,
            text=item.text,
            metadata=item.metadata,
            dense_rank=rank,
            dense_score=item.score,
            sparse_rank=None,
            sparse_score=None,
            rrf_score=rrf_part,
        )

    for rank, item in enumerate(sparse_results, start=1):
        rrf_part = sparse_weight / (k + rank)
        if item.chunk_id in merged:
            cand = merged[item.chunk_id]
            cand.sparse_rank = rank
            cand.sparse_score = item.score
            cand.rrf_score += rrf_part
        else:
            merged[item.chunk_id] = HybridCandidate(
                chunk_id=item.chunk_id,
                text=item.text,
                metadata=item.metadata,
                dense_rank=None,
                dense_score=None,
                sparse_rank=rank,
                sparse_score=item.score,
                rrf_score=rrf_part,
            )

    ranked = sorted(merged.values(), key=lambda c: c.rrf_score, reverse=True)
    for cand in ranked:
        cand.rrf_score = round(cand.rrf_score, 6)
    return ranked[:top_n]


class HybridLegalRetriever:
    """Bộ truy xuất kết hợp Dense (ChromaDB) + Sparse (BM25) + RRF."""

    def __init__(
        self,
        vector_store: ChromaVectorStore | None = None,
        bm25_index: BM25LegalIndex | None = None,
        dense_top_k: int = settings.dense_top_k,
        sparse_top_k: int = settings.sparse_top_k,
        rrf_k: int = settings.rrf_k,
    ) -> None:
        self.vector_store = vector_store or ChromaVectorStore(collection_name=LEGAL_COLLECTION_NAME)
        self.bm25_index = bm25_index or BM25LegalIndex.load(settings.bm25_index_path)
        self.dense_top_k = dense_top_k
        self.sparse_top_k = sparse_top_k
        self.rrf_k = rrf_k

    def retrieve(
        self,
        query: str,
        top_n: int = 15,
        doc_id_filter: str | None = None,
    ) -> tuple[list[HybridCandidate], list[RetrievedChunk], list[RetrievedChunk]]:
        """Chạy cả Dense + Sparse và hợp nhất bằng RRF.

        Returns:
            Tuple (hybrid_candidates, dense_results, sparse_results) để tiện debug & so sánh.
        """
        where = {"doc_id": doc_id_filter} if doc_id_filter else None
        dense_hits = self.vector_store.search(query, top_k=self.dense_top_k, where=where)
        sparse_hits = self.bm25_index.search(
            query,
            top_k=self.sparse_top_k,
            doc_id_filter=doc_id_filter,
        )
        fused = fuse_with_rrf(
            dense_results=dense_hits,
            sparse_results=sparse_hits,
            k=self.rrf_k,
            top_n=top_n,
        )
        return fused, dense_hits, sparse_hits
