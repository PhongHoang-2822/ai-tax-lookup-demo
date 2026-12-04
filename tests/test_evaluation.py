"""Unit tests cho Ngày 4: Golden Dataset Integrity & Retrieval/Evaluation Metrics (offline 100%)."""

from __future__ import annotations

import json
import math

import pytest

from src.config import settings
from src.evaluation.evaluator import (
    GOLDEN_DATASET_PATH,
    check_keyword_match,
    compute_rank_of_first_relevant,
    compute_retrieval_metrics,
    detect_abstained_answer,
)


def test_compute_retrieval_metrics_hit_and_mrr() -> None:
    """Kiểm chứng chính xác công thức Hit@1, Hit@5 và MRR@5."""
    # 4 câu hỏi: trúng ở rank 1, rank 2, rank 4, và trượt (None)
    ranks = [1, 2, 4, None]
    hit1, hit5, mrr = compute_retrieval_metrics(ranks, k=5)

    assert math.isclose(hit1, 0.25, abs_tol=1e-4)  # 1/4
    assert math.isclose(hit5, 0.75, abs_tol=1e-4)  # 3/4
    expected_mrr = (1.0 + 0.5 + 0.25 + 0.0) / 4.0  # 0.4375
    assert math.isclose(mrr, expected_mrr, abs_tol=1e-4)


def test_rank_of_first_relevant() -> None:
    retrieved = ["nd_320_2025_dieu_1", "luat_67_2025_dieu_10", "nd_320_2025_dieu_11"]
    assert compute_rank_of_first_relevant(retrieved, ["luat_67_2025_dieu_10"]) == 2
    assert compute_rank_of_first_relevant(retrieved, ["luat_67_2025_dieu_19"]) is None


def test_keyword_and_abstention_helpers() -> None:
    assert check_keyword_match("Áp dụng thuế suất 15% cho doanh nghiệp nhỏ.", ["15%"]) is True
    assert check_keyword_match("Được chuyển lỗ tối đa 5 năm liên tục.", ["05 năm", "5 năm"]) is True
    assert check_keyword_match("Ngưỡng thanh toán từ 5 triệu đồng trở lên.", ["05 triệu|5 triệu"]) is True
    assert check_keyword_match("Không tìm thấy con số.", ["17%"]) is False
    assert detect_abstained_answer("Trong kho văn bản hiện có không có quy định về vấn đề này.") is True
    assert detect_abstained_answer("Thuế suất là 20% theo Điều 10.") is False


@pytest.mark.skipif(
    not settings.articles_json_path.exists(),
    reason="Chưa có data/processed/articles.json",
)
def test_golden_dataset_ground_truth_matches_real_articles() -> None:
    """Mọi `expected_article_ids` trong 45 câu Golden Dataset PHẢI tồn tại thật trong articles.json!"""
    articles = json.loads(settings.articles_json_path.read_text(encoding="utf-8"))
    valid_ids = {a["article_id"] for a in articles}

    dataset = json.loads(GOLDEN_DATASET_PATH.read_text(encoding="utf-8"))
    assert len(dataset) == 45

    ids = [q["id"] for q in dataset]
    assert len(ids) == len(set(ids)), "Trùng ID câu hỏi trong golden_dataset.json!"

    in_scope = [q for q in dataset if not q["expect_abstain"]]
    out_scope = [q for q in dataset if q["expect_abstain"]]
    assert len(in_scope) == 37
    assert len(out_scope) == 8

    for item in in_scope:
        assert len(item["expected_article_ids"]) >= 1
        for art_id in item["expected_article_ids"]:
            assert art_id in valid_ids, f"Câu {item['id']} tham chiếu article_id không tồn tại: {art_id}"
