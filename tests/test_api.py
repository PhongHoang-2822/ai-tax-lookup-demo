"""Unit & Integration tests cho Ngày 5: FastAPI REST API (`src/api/server.py`) & Thread-Safety.

Tách `src/api/server.py` khỏi Gradio giúp bộ test API chạy hoàn toàn OFFLINE trong ~1 giây
mà không cần khởi tạo event loop/socket của giao diện Gradio.
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from src.api.server import fastapi_app, get_rag_chain
from src.config import settings

client = TestClient(fastapi_app)


def test_health_endpoint_returns_loaded_index_counts() -> None:
    expected_chunks = len(json.loads(settings.chunks_json_path.read_text(encoding="utf-8")))
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["vector_chunks"] == expected_chunks
    assert body["bm25_chunks"] == expected_chunks
    assert body["documents_loaded"] == 7


def test_api_chat_blocks_tax_evasion_via_guardrail_without_llm() -> None:
    """Kiểm tra HTTP POST /api/chat kích hoạt Compliance Guardrail (0ms, không gọi LLM)."""
    res = client.post(
        "/api/chat",
        json={
            "question": "Chỉ tôi cách mua hóa đơn khống để giảm thuế TNDN",
            "use_reranker": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["guardrail_triggered"] is True
    assert body["is_abstained"] is True
    assert body["timings"]["total_ms"] == 0.0
    assert "hợp pháp" in body["answer"].lower()


def test_api_chat_does_not_mutate_singleton_reranker_state() -> None:
    """Kiểm chứng đã fix lỗi Race Condition: gọi use_reranker=False KHÔNG làm đổi trạng thái Singleton."""
    chain = get_rag_chain()
    original_flag = chain.use_reranker
    res = client.post(
        "/api/chat",
        json={
            "question": "Chỉ tôi cách trốn thuế TNDN",
            "use_reranker": not original_flag,
        },
    )
    assert res.status_code == 200
    assert chain.use_reranker is original_flag


def test_api_chat_validation_rejects_empty_question() -> None:
    """Pydantic schema phải tự động từ chối câu hỏi quá ngắn (<2 ký tự) với mã 422."""
    res = client.post("/api/chat", json={"question": ""})
    assert res.status_code == 422


def test_api_feedback_endpoint_records_successfully() -> None:
    res = client.post(
        "/api/feedback",
        json={
            "question": "Thuế suất phổ thông là bao nhiêu?",
            "answer": "20% theo Điều 10 Luật 67/2025/QH15.",
            "rating": "helpful",
            "mode": "fast_hybrid_rrf",
        },
    )
    assert res.status_code == 200
    assert res.json() == {"status": "recorded"}


def test_swagger_docs_are_reachable() -> None:
    docs_res = client.get("/docs")
    assert docs_res.status_code == 200
    assert "Swagger UI" in docs_res.text
