"""FastAPI REST API độc lập (tách khỏi Gradio UI để test & deploy sạch sẽ).

Endpoints:
- `GET  /health`       : Trạng thái kho vector (464 chunks), BM25 và cấu hình model.
- `POST /api/chat`     : Truy vấn Legal RAG trả về JSON có kiểm tra Pydantic (thread-safe).
- `POST /api/feedback` : Ghi nhận phản hồi chất lượng của người dùng vào `data/feedback.jsonl`.
- `GET  /docs`         : Tài liệu tương tác Swagger UI tự động.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from fastapi import FastAPI

from src.api.schemas import (
    ChatRequest,
    ChatResponse,
    FeedbackRequest,
    HealthResponse,
    SourceItem,
    TimingBreakdown,
)
from src.config import get_catalog, settings
from src.generation.rag_chain import AdvancedLegalRagChain, AdvancedRagResponse
from src.retrieval.bm25_index import BM25LegalIndex
from src.retrieval.hybrid_retriever import HybridLegalRetriever
from src.retrieval.vector_store import LEGAL_COLLECTION_NAME, NumpyVectorStore


@lru_cache(maxsize=1)
def get_rag_chain() -> AdvancedLegalRagChain:
    """Singleton RAG Engine — nạp Vector Store & BM25 đúng 1 lần khi server khởi động."""
    vector_store = NumpyVectorStore(collection_name=LEGAL_COLLECTION_NAME)
    bm25_index = BM25LegalIndex.load(settings.bm25_index_path)
    retriever = HybridLegalRetriever(vector_store=vector_store, bm25_index=bm25_index)
    return AdvancedLegalRagChain(retriever=retriever, use_reranker=True)


def append_feedback(payload: dict[str, Any]) -> None:
    """Ghi 1 bản ghi phản hồi xuống tệp JSONL (append-only observability log)."""
    settings.feedback_log_path.parent.mkdir(parents=True, exist_ok=True)
    record = {"timestamp": datetime.now(timezone.utc).isoformat(), **payload}
    with settings.feedback_log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _to_source_items(res: AdvancedRagResponse) -> list[SourceItem]:
    return [
        SourceItem(
            chunk_id=c.chunk_id,
            citation=str(c.metadata.get("citation", c.chunk_id)),
            article_title=str(c.metadata.get("article_title", "")),
            chapter=str(c.metadata.get("chapter", "")),
            doc_number=str(c.metadata.get("doc_number", "")),
            dense_rank=c.dense_rank,
            dense_score=c.dense_score,
            sparse_rank=c.sparse_rank,
            sparse_score=c.sparse_score,
            rrf_score=c.rrf_score,
            rerank_score=c.rerank_score,
            rerank_reason=c.rerank_reason,
            excerpt=c.text[:450].strip(),
        )
        for c in res.final_sources
    ]


fastapi_app = FastAPI(
    title="Vietnam Corporate Tax Legal RAG API",
    description=(
        "REST API tra cứu Pháp luật Thuế Thu nhập Doanh nghiệp Việt Nam (2025–2026) "
        "sử dụng Hybrid Search (Dense + BM25 RRF), Stage-2 Reranking và Compliance Guardrails."
    ),
    version="2.0.0",
)


@fastapi_app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check() -> HealthResponse:
    chain = get_rag_chain()
    return HealthResponse(
        status="ok",
        vector_chunks=chain.retriever.vector_store.count(),
        bm25_chunks=len(chain.retriever.bm25_index.chunks),
        chat_model=settings.chat_model,
        embedding_model=settings.embedding_model,
        documents_loaded=len(get_catalog(include_extended=False)),
    )


@fastapi_app.post("/api/chat", response_model=ChatResponse, tags=["Legal RAG"])
def api_chat(req: ChatRequest) -> ChatResponse:
    chain = get_rag_chain()
    history_pairs = [(t.user, t.assistant) for t in req.history]
    # Truyền `use_reranker` theo từng request (thread-safe, không sửa thuộc tính Singleton!)
    res = chain.ask(
        question=req.question,
        history=history_pairs,
        doc_id_filter=req.doc_id_filter or None,
        use_reranker=req.use_reranker,
    )
    return ChatResponse(
        original_query=res.original_query,
        rewritten_query=res.rewritten_query,
        answer=res.answer,
        mode="high_precision_rerank" if req.use_reranker else "fast_hybrid_rrf",
        guardrail_triggered=res.guardrail_triggered,
        is_abstained=res.is_abstained,
        timings=TimingBreakdown(
            rewrite_ms=res.timings.rewrite_ms,
            retrieval_ms=res.timings.retrieval_ms,
            rerank_ms=res.timings.rerank_ms,
            generation_ms=res.timings.generation_ms,
            total_ms=res.timings.total_ms,
        ),
        sources=_to_source_items(res),
    )


@fastapi_app.post("/api/feedback", tags=["Observability"])
def api_feedback(req: FeedbackRequest) -> dict[str, str]:
    append_feedback(req.model_dump())
    return {"status": "recorded"}
