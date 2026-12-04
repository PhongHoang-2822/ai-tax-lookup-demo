"""Danh mục tra cứu thủ công 67 Điều luật theo 6 Hạng mục Pháp chế (chạy tức thì, không cần mạng)."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from typing import Any

from src.config import settings

_ARTICLE_HEAD_RE = re.compile(r"^Điều\s+\d+[a-z]?\s*[.,:]", re.IGNORECASE)
_CLAUSE_START_RE = re.compile(r"^(\d+\.)\s+(.+)$")
_POINT_START_RE = re.compile(r"^([a-zđ]\d*\))\s+(.+)$")
_DASH_START_RE = re.compile(r"^[-–+]\s+(.+)$")
# Tách cả các điểm a), b), b1), b2)... nằm GIỮA DÒNG sau dấu ':', ';', '.'
_INLINE_POINT_RE = re.compile(r"(?<=[:;.])\s+([a-zđ]\d*\))\s+")

LEGAL_CATEGORIES: tuple[str, ...] = (
    "Tất cả",
    "Thuế suất & Tính thuế",
    "Chi phí được trừ",
    "Ưu đãi & Miễn giảm",
    "Chuyển lỗ & Quỹ KH&CN",
    "Thu nhập & Chuyển nhượng",
    "Gia hạn & Quy định chung",
)


def classify_article_category(article: dict[str, Any]) -> str:
    """Phân loại 1 Điều luật vào đúng Hạng mục Pháp chế ngắn gọn, dễ quét bằng mắt."""
    doc_id = article.get("doc_id", "")
    title = unicodedata.normalize("NFC", article.get("article_title", "")).lower()

    if doc_id in {"nd_398_2026", "nq_43_giamthue"} and any(k in title for k in ("giảm", "giám", "miễn")):
        return "Ưu đãi & Miễn giảm"
    if any(k in title for k in ("thuế suất", "phương pháp tính thuế")) and "ưu đãi" not in title:
        return "Thuế suất & Tính thuế"
    if any(k in title for k in ("khoản chi", "khoản chỉ", "chi phí")):
        return "Chi phí được trừ"
    if any(k in title for k in ("ưu đãi", "miễn thuế, giảm thuế", "giảm thuế khác")):
        return "Ưu đãi & Miễn giảm"
    if any(k in title for k in ("chuyển lỗ", "chuyễn lỗ", "xác định lỗ", "quỹ phát triển")):
        return "Chuyển lỗ & Quỹ KH&CN"
    if any(k in title for k in ("thu nhập", "doanh thu", "chuyển nhượng", "chuyên nhượng", "chứng khoán", "bất động sản")):
        return "Thu nhập & Chuyển nhượng"
    return "Gia hạn & Quy định chung"


@lru_cache(maxsize=1)
def load_catalog_articles() -> list[dict[str, Any]]:
    """Nạp toàn bộ 67 Điều luật từ `articles.json` kèm nhãn Hạng mục Pháp chế."""
    if not settings.articles_json_path.exists():
        return []
    raw = json.loads(settings.articles_json_path.read_text(encoding="utf-8"))
    enriched: list[dict[str, Any]] = []
    for art in raw:
        item = dict(art)
        item["legal_category"] = classify_article_category(art)
        enriched.append(item)
    return enriched


def get_category_choices_with_counts() -> list[tuple[str, str]]:
    """Trả về danh sách (Nhãn hiển thị kèm số lượng, Giá trị lọc) cho bộ lọc Hạng mục."""
    articles = load_catalog_articles()
    counts = Counter(a["legal_category"] for a in articles)
    choices: list[tuple[str, str]] = [(f"Tất cả ({len(articles)})", "Tất cả")]
    for cat in LEGAL_CATEGORIES[1:]:
        choices.append((f"{cat} ({counts.get(cat, 0)})", cat))
    return choices


def filter_articles(
    category: str = "Tất cả",
    doc_id: str = "",
    keyword: str = "",
) -> list[dict[str, Any]]:
    """Lọc danh sách Điều luật theo Hạng mục, Văn bản và Từ khóa tìm nhanh."""
    articles = load_catalog_articles()
    kw = unicodedata.normalize("NFC", (keyword or "").strip()).lower()

    matched: list[dict[str, Any]] = []
    for art in articles:
        if category and category != "Tất cả" and art["legal_category"] != category:
            continue
        if doc_id and art.get("doc_id") != doc_id:
            continue
        if kw:
            haystack = f"{art.get('citation', '')} {art.get('article_title', '')} {art.get('text', '')}".lower()
            if kw not in haystack:
                continue
        matched.append(art)
    return matched


def format_legal_article_markdown(raw_text: str) -> str:
    """Định dạng toàn văn Điều luật sang Markdown dễ đọc: tách rõ cả Khoản (1., 2.) và Điểm (a), b), b1), b2))."""
    from src.ingestion.legal_parser import clean_vietnamese_legal_ocr

    # Tiền xử lý: làm sạch OCR + bẻ xuống dòng trước các điểm a), b), b1), b2) nằm giữa dòng
    prepared = clean_vietnamese_legal_ocr(raw_text)
    prepared = _INLINE_POINT_RE.sub(r"\n\1 ", prepared)

    lines = [ln.strip() for ln in prepared.splitlines()]
    # Bỏ dòng tiêu đề "Điều X. ..." ở đầu vì khung chi tiết đã hiển thị ở tiêu đề lớn
    if lines and _ARTICLE_HEAD_RE.match(lines[0]):
        lines = lines[1:]

    paragraphs: list[str] = []
    current = ""

    def _flush() -> None:
        nonlocal current
        if current.strip():
            paragraphs.append(current.strip())
        current = ""

    for line in lines:
        if not line:
            _flush()
            continue

        m_clause = _CLAUSE_START_RE.match(line)
        if m_clause:
            _flush()
            current = f"**{m_clause.group(1)}** {m_clause.group(2)}"
            continue

        m_point = _POINT_START_RE.match(line)
        if m_point:
            _flush()
            marker = m_point.group(1)
            # Điểm con dạng b1), b2) thụt lề sâu hơn điểm a), b) cho dễ quét bằng mắt
            indent = "  - " if any(ch.isdigit() for ch in marker) else "- "
            current = f"{indent}**{marker}** {m_point.group(2)}"
            continue

        m_dash = _DASH_START_RE.match(line)
        if m_dash:
            _flush()
            current = f"  - {m_dash.group(1)}"
            continue

        # Dòng công thức toán học (chứa " = ") -> tách riêng thành khung nổi bật dễ đọc
        if " = " in line:
            _flush()
            paragraphs.append(f"> **{line}**")
            continue

        # Dòng tiếp nối của đoạn hiện tại -> ghép bằng 1 dấu cách cho mượt
        current = f"{current} {line}".strip() if current else line

    _flush()
    return "\n\n".join(paragraphs)
