"""Unit tests cho Ngày 2: Legal-aware Contextual Chunking & Cosine Similarity (chạy offline 100%)."""

from __future__ import annotations

import json
import math

import pytest

from src.config import settings
from src.ingestion.chunker import build_legal_chunks, build_naive_chunks, chunk_single_article
from src.retrieval.vector_store import cosine_similarity


def test_short_article_kept_as_single_chunk_with_header() -> None:
    """Điều luật ngắn phải được giữ nguyên 1 chunk duy nhất kèm Contextual Header."""
    art = {
        "article_id": "luat_67_2025_dieu_1",
        "doc_id": "luat_67_2025",
        "doc_number": "67/2025/QH15",
        "doc_type": "Luật",
        "year": 2025,
        "chapter": "Chương I - NHỮNG QUY ĐỊNH CHUNG",
        "article_number": "1",
        "article_title": "Phạm vi điều chỉnh",
        "citation": "Luật 67/2025/QH15 — Điều 1",
        "text": "Điều 1. Phạm vi điều chỉnh\nLuật này quy định về người nộp thuế, thu nhập chịu thuế, thuế suất.",
    }
    chunks = chunk_single_article(art, chunk_size=1000, chunk_overlap=150)
    assert len(chunks) == 1
    assert chunks[0].chunk_id == "luat_67_2025_dieu_1_c01"
    assert chunks[0].text.startswith("[Luật 67/2025/QH15 — Điều 1: Phạm vi điều chỉnh")


def test_long_article_splits_by_clause_and_repeats_header() -> None:
    """Điều luật dài phải tách theo ranh giới Khoản và MỌI chunk con đều mang Contextual Header."""
    clauses = "\n".join(
        f"{i}. Khoản quy định chi tiết số {i} về các khoản chi được trừ khi tính thuế thu nhập doanh nghiệp "
        f"áp dụng cho doanh nghiệp sản xuất kinh doanh hàng hóa dịch vụ trong kỳ tính thuế năm 2025."
        for i in range(1, 12)
    )
    art = {
        "article_id": "luat_67_2025_dieu_9",
        "doc_id": "luat_67_2025",
        "doc_number": "67/2025/QH15",
        "doc_type": "Luật",
        "year": 2025,
        "chapter": "Chương II",
        "article_number": "9",
        "article_title": "Các khoản chi được trừ",
        "citation": "Luật 67/2025/QH15 — Điều 9",
        "text": f"Điều 9. Các khoản chi được trừ\n{clauses}",
    }
    chunks = chunk_single_article(art, chunk_size=600, chunk_overlap=80)
    assert len(chunks) >= 3
    for idx, ch in enumerate(chunks, start=1):
        assert ch.chunk_index == idx
        assert ch.text.startswith("[Luật 67/2025/QH15 — Điều 9: Các khoản chi được trừ")


def test_cosine_similarity_math() -> None:
    """Kiểm tra công thức Cosine Similarity: cùng hướng = 1, vuông góc = 0, ngược hướng = -1."""
    assert math.isclose(cosine_similarity([1.0, 0.0], [3.0, 0.0]), 1.0, abs_tol=1e-6)
    assert math.isclose(cosine_similarity([1.0, 0.0], [0.0, 5.0]), 0.0, abs_tol=1e-6)
    assert math.isclose(cosine_similarity([1.0, 2.0], [-1.0, -2.0]), -1.0, abs_tol=1e-6)
    assert cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0


@pytest.mark.skipif(
    not settings.articles_json_path.exists(),
    reason="Chưa có data/processed/articles.json từ Ngày 1",
)
def test_real_corpus_chunking_both_strategies() -> None:
    """Chạy kiểm chứng cả Legal-aware và Naive chunking trên 67 Điều luật thật."""
    articles = json.loads(settings.articles_json_path.read_text(encoding="utf-8"))
    legal = build_legal_chunks(articles)
    naive = build_naive_chunks(articles)

    assert len(legal) >= len(articles)
    assert len(naive) >= 200
    assert all(c.strategy == "legal_contextual" for c in legal)
    assert all(c.strategy == "naive_fixed" for c in naive)
    # Kiểm tra chunk Điều 10 Luật 67 giữ đúng thông tin 15% & 17% & 20%
    art10_chunks = [c for c in legal if c.article_id == "luat_67_2025_dieu_10"]
    combined_10 = "\n".join(c.text for c in art10_chunks)
    assert "20%" in combined_10 and "15%" in combined_10 and "17%" in combined_10
