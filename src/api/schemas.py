"""Pydantic v2 Schemas cho FastAPI REST API (`/api/chat`, `/api/feedback`, `/health`).

Định nghĩa rõ ràng kiểu dữ liệu đầu vào / đầu ra giúp:
1. FastAPI tự động kiểm tra hợp lệ (validation) mọi request gửi lên server.
2. Tự động sinh tài liệu tương tác Swagger UI tại `http://localhost:7860/docs`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatTurn(BaseModel):
    user: str
    assistant: str


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000, description="Câu hỏi về Luật Thuế TNDN")
    history: list[ChatTurn] = Field(default_factory=list, description="Lịch sử hội thoại gần nhất")
    use_reranker: bool = Field(
        default=True,
        description="True = Chế độ Chính xác cao (+ Reranker ~7s); False = Chế độ Nhanh (Hybrid RRF ~3s)",
    )
    doc_id_filter: str | None = Field(
        default=None,
        description="Tùy chọn lọc theo mã văn bản (vd: 'luat_67_2025', 'nd_320_2025', 'nd_398_2026')",
    )


class SourceItem(BaseModel):
    chunk_id: str
    citation: str
    article_title: str
    chapter: str
    doc_number: str
    dense_rank: int | None = None
    dense_score: float | None = None
    sparse_rank: int | None = None
    sparse_score: float | None = None
    rrf_score: float
    rerank_score: float | None = None
    rerank_reason: str = ""
    excerpt: str


class TimingBreakdown(BaseModel):
    rewrite_ms: float
    retrieval_ms: float
    rerank_ms: float
    generation_ms: float
    total_ms: float


class ChatResponse(BaseModel):
    original_query: str
    rewritten_query: str
    answer: str
    mode: Literal["high_precision_rerank", "fast_hybrid_rrf"]
    guardrail_triggered: bool
    is_abstained: bool
    timings: TimingBreakdown
    sources: list[SourceItem]


class FeedbackRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    answer: str = Field(..., min_length=1, max_length=10000)
    rating: Literal["helpful", "inaccurate"]
    mode: str = "high_precision_rerank"
    note: str = ""


class HealthResponse(BaseModel):
    status: Literal["ok"]
    vector_chunks: int
    bm25_chunks: int
    chat_model: str
    embedding_model: str
    documents_loaded: int
