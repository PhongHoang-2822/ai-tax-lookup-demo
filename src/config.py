"""Cấu hình tập trung cho hệ thống Vietnam Corporate Income Tax (CIT) 2025-2026 Legal RAG.

Quản lý:
- Đường dẫn thư mục dữ liệu (data/raw, data/ocr_cache, data/processed, data/chroma_db).
- Danh mục văn bản pháp luật Thuế TNDN (nhóm Cốt lõi 7 văn bản ~126 trang vs Mở rộng 12 văn bản).
- Tên model Gemini chuẩn SDK `google-genai` và siêu tham số RAG.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class LegalDocSpec:
    """Metadata chuẩn của một văn bản quy phạm pháp luật trong kho tri thức."""

    doc_id: str          # Mã ngắn gọn dùng làm tên thư mục cache & ID chunk (vd: "luat_67_2025")
    filename: str        # Tên file PDF gốc trong data/raw/
    doc_number: str      # Số hiệu chính thức dùng để trích dẫn (vd: "67/2025/QH15")
    doc_type: str        # Luật / Nghị định / Thông tư / Nghị quyết
    year: int            # Năm ban hành (hỗ trợ lọc theo hiệu lực thời gian)
    title: str           # Tên gọi ngắn gọn
    is_core: bool = True # True = thuộc bộ cốt lõi 7 văn bản (~126 trang)


# Danh mục 12 văn bản pháp luật Thuế TNDN (2025-2026) trong data/raw/
LEGAL_DOCUMENT_CATALOG: tuple[LegalDocSpec, ...] = (
    # === NHÓM CỐT LÕI (7 văn bản — 126 trang, tối ưu cho lộ trình 5-7 ngày) ===
    LegalDocSpec(
        doc_id="luat_67_2025",
        filename="67qh.signed.pdf",
        doc_number="67/2025/QH15",
        doc_type="Luật",
        year=2025,
        title="Luật Thuế thu nhập doanh nghiệp 2025",
        is_core=True,
    ),
    LegalDocSpec(
        doc_id="nd_320_2025",
        filename="320-ndcp.signed.pdf",
        doc_number="320/2025/NĐ-CP",
        doc_type="Nghị định",
        year=2025,
        title="Nghị định quy định chi tiết thi hành Luật Thuế TNDN",
        is_core=True,
    ),
    LegalDocSpec(
        doc_id="nd_398_2026",
        filename="398_2026_nd-cp_29102026-signed.signed.pdf",
        doc_number="398/2026/NĐ-CP",
        doc_type="Nghị định",
        year=2026,
        title="Nghị định cập nhật quy định Thuế TNDN 2026",
        is_core=True,
    ),
    LegalDocSpec(
        doc_id="nd_245_2025",
        filename="245-ndcp.signed.pdf",
        doc_number="245/2025/NĐ-CP",
        doc_type="Nghị định",
        year=2025,
        title="Nghị định liên quan chính sách Thuế TNDN (245/2025)",
        is_core=True,
    ),
    LegalDocSpec(
        doc_id="nd_141_2025",
        filename="141-ndcp.signed.pdf",
        doc_number="141/2025/NĐ-CP",
        doc_type="Nghị định",
        year=2025,
        title="Nghị định liên quan quản lý thuế (141/2025)",
        is_core=True,
    ),
    LegalDocSpec(
        doc_id="tt_97_btc",
        filename="97-btc.signed.pdf",
        doc_number="97/2025/TT-BTC",
        doc_type="Thông tư",
        year=2025,
        title="Thông tư Bộ Tài chính (97-BTC)",
        is_core=True,
    ),
    LegalDocSpec(
        doc_id="nq_43_giamthue",
        filename="nq43vegiamthuetncntndn.signed.pdf",
        doc_number="NQ-43",
        doc_type="Nghị quyết",
        year=2025,
        title="Nghị quyết về giảm thuế TNCN, TNDN",
        is_core=True,
    ),
    # === NHÓM MỞ RỘNG (5 văn bản — 311 trang, bật thêm bằng --all khi cần) ===
    LegalDocSpec(
        doc_id="tt_33_bkhcn",
        filename="33-bkhcn.pdf",
        doc_number="33/TT-BKHCN",
        doc_type="Thông tư",
        year=2025,
        title="Thông tư Bộ Khoa học & Công nghệ (33-BKHCN)",
        is_core=False,
    ),
    LegalDocSpec(
        doc_id="tt_64_btc",
        filename="64-btc.pdf",
        doc_number="64/TT-BTC",
        doc_type="Thông tư",
        year=2025,
        title="Thông tư Bộ Tài chính (64-BTC)",
        is_core=False,
    ),
    LegalDocSpec(
        doc_id="tt_20_btc",
        filename="20-btc.pdf",
        doc_number="20/TT-BTC",
        doc_type="Thông tư",
        year=2025,
        title="Thông tư Bộ Tài chính (20-BTC)",
        is_core=False,
    ),
    LegalDocSpec(
        doc_id="nd_255_2025",
        filename="255-ndcp.signed.pdf",
        doc_number="255/2025/NĐ-CP",
        doc_type="Nghị định",
        year=2025,
        title="Nghị định 255/2025/NĐ-CP",
        is_core=False,
    ),
    LegalDocSpec(
        doc_id="nd_236_2025",
        filename="236-cp.signed.pdf",
        doc_number="236/2025/NĐ-CP",
        doc_type="Nghị định",
        year=2025,
        title="Nghị định 236/2025/NĐ-CP (Thuế tối thiểu toàn cầu)",
        is_core=False,
    ),
)


@dataclass(frozen=True)
class Settings:
    # Đường dẫn thư mục & dữ liệu
    project_root: Path = PROJECT_ROOT
    raw_dir: Path = PROJECT_ROOT / "data" / "raw"
    tessdata_dir: Path = PROJECT_ROOT / "data" / "tessdata"
    ocr_cache_dir: Path = PROJECT_ROOT / "data" / "ocr_cache"
    processed_dir: Path = PROJECT_ROOT / "data" / "processed"
    audit_report_path: Path = PROJECT_ROOT / "data" / "processed" / "pdf_audit_report.json"
    articles_json_path: Path = PROJECT_ROOT / "data" / "processed" / "articles.json"
    chunks_json_path: Path = PROJECT_ROOT / "data" / "processed" / "chunks.json"
    chunks_naive_json_path: Path = PROJECT_ROOT / "data" / "processed" / "chunks_naive.json"
    vector_store_dir: Path = PROJECT_ROOT / "data" / "vector_store"
    chroma_dir: Path = PROJECT_ROOT / "data" / "chroma_db"
    bm25_index_path: Path = PROJECT_ROOT / "data" / "bm25_index.pkl"
    feedback_log_path: Path = PROJECT_ROOT / "data" / "feedback.jsonl"

    # Cấu hình Gemini API (SDK google-genai)
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    chat_model: str = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite")
    ocr_model: str = os.getenv("GEMINI_OCR_MODEL", "gemini-3.5-flash-lite")
    lite_model: str = os.getenv("GEMINI_LITE_MODEL", "gemini-3.5-flash-lite")
    embedding_model: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
    embedding_dim: int = int(os.getenv("EMBEDDING_DIM", "768"))

    # Cấu hình OCR & Legal Chunking / Retrieval
    ocr_pages_per_batch: int = 6
    scanned_chars_per_page_threshold: float = 80.0
    chunk_size: int = 1000
    chunk_overlap: int = 150
    dense_top_k: int = 15
    sparse_top_k: int = 15
    rerank_top_k: int = 5
    rrf_k: int = 60


def get_catalog(include_extended: bool = False) -> list[LegalDocSpec]:
    """Trả về danh sách văn bản cốt lõi (7 văn bản) hoặc toàn bộ (12 văn bản)."""
    if include_extended:
        return list(LEGAL_DOCUMENT_CATALOG)
    return [doc for doc in LEGAL_DOCUMENT_CATALOG if doc.is_core]


settings = Settings()
