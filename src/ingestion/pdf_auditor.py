"""Bộ kiểm toán chất lượng PDF (PDF Auditor) — Phát hiện Scanned PDF & Tem chữ ký số.

Tại sao cần bước Audit trước khi nạp dữ liệu vào RAG?
Các văn bản pháp luật `.signed.pdf` của Chính phủ thường là bản SCAN ảnh, nhưng vẫn chứa
khoảng 100-200 ký tự của "tem chữ ký số điện tử" (vd: "Người ký: CỔNG THÔNG TIN ĐIỆN TỬ
CHÍNH PHỦ..."). Nếu chỉ kiểm tra `len(text) > 0` sẽ hiểu nhầm là PDF có text!

Module này lọc bỏ dòng tem chữ ký số, đo mật độ nội dung thực (`content_chars_per_page`),
phân loại `TEXT_PDF` vs `SCANNED_PDF`, và ước tính số batch OCR cần chạy.

Cách chạy:
    .\\.venv\\Scripts\\python.exe -m src.ingestion.pdf_auditor
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import pymupdf

from src.config import LEGAL_DOCUMENT_CATALOG, LegalDocSpec, settings

# Các dòng chữ đặc trưng thuộc tem chữ ký số điện tử Chính phủ / Bộ ngành (không phải nội dung luật)
SIGNATURE_STAMP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*Người ký\s*:", re.IGNORECASE),
    re.compile(r"^\s*Ký bởi\s*:", re.IGNORECASE),
    re.compile(r"^\s*Cơ quan\s*:", re.IGNORECASE),
    re.compile(r"^\s*Cơ quan phát hành\s*:", re.IGNORECASE),
    re.compile(r"^\s*Email\s*:", re.IGNORECASE),
    re.compile(r"^\s*Thời gian ký\s*:", re.IGNORECASE),
    re.compile(r"^\s*Ngày ký\s*:", re.IGNORECASE),
)


@dataclass
class PdfAuditResult:
    """Kết quả kiểm toán cho một tệp PDF pháp luật."""

    doc_id: str
    filename: str
    doc_number: str
    doc_type: str
    year: int
    is_core: bool
    exists: bool
    num_pages: int
    raw_chars: int
    content_chars: int
    content_chars_per_page: float
    is_scanned: bool
    estimated_ocr_batches: int


def strip_signature_stamp_lines(text: str) -> str:
    """Loại bỏ các dòng thuộc khung tem chữ ký số điện tử để đo đúng nội dung luật thực."""
    kept_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if any(pat.match(line) for pat in SIGNATURE_STAMP_PATTERNS):
            continue
        kept_lines.append(line)
    return "\n".join(kept_lines)


def audit_single_pdf(
    spec: LegalDocSpec,
    raw_dir: Path = settings.raw_dir,
    pages_per_batch: int = settings.ocr_pages_per_batch,
    scanned_threshold: float = settings.scanned_chars_per_page_threshold,
) -> PdfAuditResult:
    """Kiểm toán một tệp PDF theo đặc tả `LegalDocSpec`."""
    pdf_path = raw_dir / spec.filename
    if not pdf_path.exists():
        return PdfAuditResult(
            doc_id=spec.doc_id,
            filename=spec.filename,
            doc_number=spec.doc_number,
            doc_type=spec.doc_type,
            year=spec.year,
            is_core=spec.is_core,
            exists=False,
            num_pages=0,
            raw_chars=0,
            content_chars=0,
            content_chars_per_page=0.0,
            is_scanned=True,
            estimated_ocr_batches=0,
        )

    doc = pymupdf.open(str(pdf_path))
    try:
        num_pages = len(doc)
        raw_chars = 0
        content_chars = 0
        for page in doc:
            raw_text = page.get_text("text") or ""
            raw_chars += len(raw_text.strip())
            content_chars += len(strip_signature_stamp_lines(raw_text))
    finally:
        doc.close()

    chars_per_page = round(content_chars / max(num_pages, 1), 2)
    is_scanned = chars_per_page < scanned_threshold
    batches = math.ceil(num_pages / pages_per_batch) if is_scanned else 0

    return PdfAuditResult(
        doc_id=spec.doc_id,
        filename=spec.filename,
        doc_number=spec.doc_number,
        doc_type=spec.doc_type,
        year=spec.year,
        is_core=spec.is_core,
        exists=True,
        num_pages=num_pages,
        raw_chars=raw_chars,
        content_chars=content_chars,
        content_chars_per_page=chars_per_page,
        is_scanned=is_scanned,
        estimated_ocr_batches=batches,
    )


def audit_all_pdfs(
    raw_dir: Path = settings.raw_dir,
    output_path: Path | None = settings.audit_report_path,
) -> list[PdfAuditResult]:
    """Kiểm toán toàn bộ 12 văn bản pháp luật trong danh mục và xuất báo cáo JSON."""
    results = [audit_single_pdf(spec, raw_dir=raw_dir) for spec in LEGAL_DOCUMENT_CATALOG]

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps([asdict(r) for r in results], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return results


def main() -> None:
    results = audit_all_pdfs()
    core = [r for r in results if r.is_core and r.exists]
    ext = [r for r in results if not r.is_core and r.exists]

    print("=" * 96)
    print("BÁO CÁO KIỂM TOÁN PDF — KHO VĂN BẢN LUẬT THUẾ TNDN (2025-2026)")
    print("=" * 96)
    print(f"{'NHÓM':<5} | {'SỐ HIỆU':<16} | {'TỆP PDF':<36} | {'TRANG':>5} | {'ND THỰC':>7} | {'LOẠI':<11} | {'BATCH'}")
    print("-" * 96)
    for r in results:
        if not r.exists:
            continue
        grp = "CORE" if r.is_core else "EXT"
        kind = "SCANNED_PDF" if r.is_scanned else "TEXT_PDF"
        print(
            f"{grp:<5} | {r.doc_number:<16} | {r.filename[:36]:<36} | "
            f"{r.num_pages:>5} | {r.content_chars:>7} | {kind:<11} | {r.estimated_ocr_batches:>3}"
        )
    print("-" * 96)
    print(
        f"- Nhóm CỐT LÕI (CORE) : {len(core)} văn bản | "
        f"{sum(r.num_pages for r in core)} trang | "
        f"~{sum(r.estimated_ocr_batches for r in core)} lần gọi Gemini VLM OCR (6 trang/lô)"
    )
    print(
        f"- Nhóm MỞ RỘNG (EXT)  : {len(ext)} văn bản | "
        f"{sum(r.num_pages for r in ext)} trang | "
        f"~{sum(r.estimated_ocr_batches for r in ext)} lần gọi Gemini VLM OCR"
    )
    print(f"- Đã lưu báo cáo tại  : {settings.audit_report_path}")
    print("=" * 96)


if __name__ == "__main__":
    main()
