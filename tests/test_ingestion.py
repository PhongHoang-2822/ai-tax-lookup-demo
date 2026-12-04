"""Unit tests cho Ngày 1: PDF Auditor, OCR Batch Planner và Hierarchical Legal Parser."""

from __future__ import annotations

import json
import unicodedata

import pytest

from src.config import LEGAL_DOCUMENT_CATALOG, get_catalog, settings
from src.ingestion.legal_parser import (
    extract_clause_numbers,
    normalize_legal_text,
    parse_legal_markdown,
)
from src.ingestion.ocr_pipeline import plan_batches_for_doc, slice_pdf_to_bytes
from src.ingestion.pdf_auditor import audit_all_pdfs, strip_signature_stamp_lines


def test_strip_signature_stamp_lines() -> None:
    """Lọc bỏ hoàn toàn khung tem chữ ký số Chính phủ / Bộ Tài chính."""
    raw = (
        "Người ký: CỔNG THÔNG TIN ĐIỆN TỬ CHÍNH PHỦ\n"
        "Email: thongtinchinhphu@chinhphu.vn\n"
        "Thời gian ký: 13/03/2025 10:20:00\n"
        "Điều 10. Thuế suất thuế thu nhập doanh nghiệp là 20%."
    )
    cleaned = strip_signature_stamp_lines(raw)
    assert "Người ký" not in cleaned
    assert "Email:" not in cleaned
    assert "Điều 10. Thuế suất" in cleaned


def test_normalize_legal_text_nfd_and_code_fence() -> None:
    """Đảm bảo chuẩn hóa Unicode NFD -> NFC và bóc bỏ code fence ```markdown nếu LLM sinh ra."""
    nfd_text = unicodedata.normalize("NFD", "```markdown\nĐiều 10. Thuế suất thu nhập doanh nghiệp\n```")
    cleaned, was_nfd = normalize_legal_text(nfd_text)
    assert was_nfd is True
    assert unicodedata.is_normalized("NFC", cleaned)
    assert "```" not in cleaned
    assert cleaned == "Điều 10. Thuế suất thu nhập doanh nghiệp"


def test_parse_legal_markdown_hierarchy() -> None:
    """Kiểm tra tách đúng Chương -> Điều -> Khoản và sinh Citation chuẩn trên mẫu Luật 67/2025."""
    sample_md = """
<!-- PDF_PAGES: 7-12 -->
Chương II
CĂN CỨ VÀ PHƯƠNG PHÁP TÍNH THUẾ

Điều 9. Các khoản chi được trừ và không được trừ khi xác định thu nhập chịu thuế
1. Doanh nghiệp được trừ mọi khoản chi khi xác định thu nhập chịu thuế nếu đáp ứng đủ các điều kiện sau đây:
a) Khoản chi thực tế phát sinh liên quan đến hoạt động sản xuất, kinh doanh;
b) Khoản chi có đủ hóa đơn, chứng từ theo quy định của pháp luật.
2. Các khoản chi không được trừ bao gồm khoản chi không đáp ứng điều kiện tại khoản 1 Điều này.

Điều 10. Thuế suất
1. Thuế suất thuế thu nhập doanh nghiệp là 20%, trừ trường hợp quy định tại khoản 2, khoản 3 và khoản 4 Điều này.
2. Thuế suất 15% áp dụng đối với doanh nghiệp có tổng doanh thu năm không quá 03 tỷ đồng.
3. Thuế suất 17% áp dụng đối với doanh nghiệp có tổng doanh thu năm từ trên 03 tỷ đồng đến không quá 50 tỷ đồng.
"""
    spec = next(d for d in LEGAL_DOCUMENT_CATALOG if d.doc_id == "luat_67_2025")
    articles = parse_legal_markdown(sample_md, spec)

    assert len(articles) == 2

    art9, art10 = articles
    assert art9.article_number == "9"
    assert "Chương II" in art9.chapter
    assert "CĂN CỨ VÀ PHƯƠNG PHÁP TÍNH THUẾ" in art9.chapter
    assert art9.clause_numbers == ["1", "2"]
    assert art9.citation == "Luật 67/2025/QH15 — Điều 9"

    assert art10.article_number == "10"
    assert art10.article_title == "Thuế suất"
    assert art10.clause_numbers == ["1", "2", "3"]
    assert art10.citation == "Luật 67/2025/QH15 — Điều 10"
    assert art10.pdf_page_range == "7-12"
    assert "15%" in art10.text and "17%" in art10.text


def test_extract_clause_numbers() -> None:
    text = "Điều 4. Thu nhập được miễn thuế\n1. Thu nhập từ trồng trọt.\n2. Thu nhập từ nghiên cứu.\n10. Thu nhập khác."
    assert extract_clause_numbers(text) == ["1", "2", "10"]


@pytest.mark.skipif(
    not (settings.raw_dir / "67qh.signed.pdf").exists(),
    reason="Chưa có tệp PDF gốc trong data/raw/",
)
def test_audit_real_pdfs_detects_scanned_documents() -> None:
    """Kiểm chứng bộ Audit phát hiện chính xác 12 văn bản gốc trong data/raw/ đều là Scanned PDF."""
    results = audit_all_pdfs(output_path=None)
    existing = [r for r in results if r.exists]
    assert len(existing) == 12
    # Cả 12 văn bản ký số Chính phủ đều có nội dung chữ thực = 0 sau khi bỏ tem chữ ký số
    assert all(r.is_scanned for r in existing)
    core_pages = sum(r.num_pages for r in existing if r.is_core)
    assert core_pages == 126


@pytest.mark.skipif(
    not (settings.raw_dir / "67qh.signed.pdf").exists(),
    reason="Chưa có tệp PDF gốc trong data/raw/",
)
def test_ocr_batch_planning_and_pdf_slicing() -> None:
    """Kiểm chứng cắt lô 6 trang/lần cho Luật 67/2025 (21 trang -> 4 lô) tạo ra PDF bytes hợp lệ."""
    luat_67 = next(d for d in get_catalog() if d.doc_id == "luat_67_2025")
    batches = plan_batches_for_doc(luat_67, pages_per_batch=6)
    assert len(batches) == 4
    assert batches[0][0] == 1 and batches[0][1] == 6
    assert batches[-1][0] == 19 and batches[-1][1] == 21

    # Cắt thử lô đầu tiên (trang 1-6) thành bytes PDF nhẹ
    pdf_bytes = slice_pdf_to_bytes(settings.raw_dir / luat_67.filename, 0, 5)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 5_000


@pytest.mark.skipif(
    not settings.articles_json_path.exists(),
    reason="Chưa chạy OCR + legal_parser để sinh data/processed/articles.json",
)
def test_parsed_articles_json_integrity() -> None:
    """Kiểm chứng toàn vẹn tệp data/processed/articles.json sau Local Tesseract OCR + Legal Parser."""
    articles = json.loads(settings.articles_json_path.read_text(encoding="utf-8"))
    assert len(articles) >= 60

    doc_ids = {a["doc_id"] for a in articles}
    assert {"luat_67_2025", "nd_320_2025", "nd_398_2026", "nq_43_giamthue"}.issubset(doc_ids)

    # Luật 67/2025/QH15 phải tách đủ đúng 20 Điều (1..20)
    luat_67_nums = [a["article_number"] for a in articles if a["doc_id"] == "luat_67_2025"]
    assert luat_67_nums == [str(i) for i in range(1, 21)]

    # Kiểm tra Điều 10 (Thuế suất) nhận diện đúng cả 3 mức 20%, 15%, 17%
    art10 = next(a for a in articles if a["article_id"] == "luat_67_2025_dieu_10")
    assert "20%" in art10["text"]
    assert "15%" in art10["text"]
    assert "17%" in art10["text"]

    # Toàn bộ Điều luật phải ở chuẩn Unicode NFC 100%
    assert all(unicodedata.is_normalized("NFC", a["text"]) for a in articles)

