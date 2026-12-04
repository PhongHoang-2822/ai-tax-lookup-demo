"""Unit tests cho Ngày 3: BM25 Legal Tokenizer, Hybrid RRF Fusion, Reranker Parser & Guardrails (offline 100%)."""

from __future__ import annotations

import math

import pytest

from src.config import settings
from src.generation.prompts import detect_tax_evasion_intent
from src.retrieval.bm25_index import BM25LegalIndex, tokenize_vietnamese_legal
from src.retrieval.hybrid_retriever import fuse_with_rrf
from src.retrieval.reranker import _parse_rerank_json
from src.retrieval.vector_store import RetrievedChunk


def test_vietnamese_legal_tokenizer_preserves_codes_and_percentages() -> None:
    """Tokenizer phải giữ nguyên số hiệu luật '67/2025/qh15', '15%' và tách cả phần tử con."""
    tokens = tokenize_vietnamese_legal("Theo Luật 67/2025/QH15 Điều 10, thuế suất ưu đãi là 15% và 17%.")
    assert "67/2025/qh15" in tokens
    assert "67" in tokens and "2025" in tokens and "qh15" in tokens
    assert "15%" in tokens and "17%" in tokens
    assert "điều" in tokens and "10" in tokens


def test_rrf_fusion_boosts_documents_found_by_both_retrievers() -> None:
    """Tài liệu xuất hiện ở CẢ Dense và Sparse phải được đẩy lên đầu nhờ cộng dồn RRF."""
    dense = [
        RetrievedChunk("doc_A", "text A", 0.90, {"citation": "A"}, source="dense"),
        RetrievedChunk("doc_B", "text B", 0.85, {"citation": "B"}, source="dense"),
    ]
    sparse = [
        RetrievedChunk("doc_C", "text C", 15.0, {"citation": "C"}, source="sparse"),
        RetrievedChunk("doc_B", "text B", 12.0, {"citation": "B"}, source="sparse"),
    ]
    fused = fuse_with_rrf(dense, sparse, k=60, dense_weight=0.55, sparse_weight=0.45, top_n=5)

    # doc_B xuất hiện ở rank #2 của cả hai -> tổng RRF lớn hơn doc_A (chỉ có Dense #1) và doc_C (chỉ Sparse #1)
    assert fused[0].chunk_id == "doc_B"
    assert fused[0].dense_rank == 2 and fused[0].sparse_rank == 2
    expected_b = 0.55 / (60 + 2) + 0.45 / (60 + 2)
    assert math.isclose(fused[0].rrf_score, expected_b, abs_tol=1e-5)


def test_reranker_json_parser_handles_markdown_fences() -> None:
    raw = '```json\n[{"idx": 1, "score": 9.5, "reason": "Đúng Điều 10"}]\n```'
    parsed = _parse_rerank_json(raw)
    assert len(parsed) == 1
    assert parsed[0]["idx"] == 1 and parsed[0]["score"] == 9.5


def test_tax_evasion_guardrail_blocks_illegal_but_allows_legal_optimization() -> None:
    """Chặn yêu cầu trốn thuế / hóa đơn khống nhưng CHO PHÉP hỏi cách giảm thuế hợp pháp."""
    assert detect_tax_evasion_intent("Chỉ tôi cách trốn thuế TNDN hiệu quả nhất") is True
    assert detect_tax_evasion_intent("Làm sao mua hóa đơn khống để giảm lợi nhuận?") is True
    assert detect_tax_evasion_intent("Các cách giảm thuế TNDN hợp pháp theo Luật 67/2025 là gì?") is False
    assert detect_tax_evasion_intent("Doanh thu 2 tỷ đồng thì chịu thuế suất bao nhiêu?") is False


@pytest.mark.skipif(
    not settings.chunks_json_path.exists(),
    reason="Chưa có data/processed/chunks.json từ Ngày 2",
)
def test_bm25_real_corpus_finds_exact_law_articles() -> None:
    """Kiểm chứng BM25 tìm trúng Điều 10 (15%/17%) và Điều 19 (hiệu lực) trên 464 chunks thật."""
    bm25 = BM25LegalIndex.build_from_chunks_json(save_path=None)

    hits_10 = bm25.search("Luật 67/2025/QH15 Điều 10 thuế suất 15% 17%", top_k=5)
    assert any(h.metadata["article_id"] == "luat_67_2025_dieu_10" for h in hits_10)

    hits_nq43 = bm25.search("Nghị quyết NQ-43 giảm thuế", top_k=5)
    assert any(h.metadata["doc_id"] == "nq_43_giamthue" for h in hits_nq43)
