"""Pipeline Local Offline OCR tiếng Việt bằng PyMuPDF + Tesseract 5 (`tessdata_best/vie`).

Tại sao dùng Local Tesseract 5 OCR thay vì LLM API để chép nguyên văn văn bản luật?
1. 100% Miễn phí & Offline — không tốn quota API, không bao giờ gặp lỗi `400 recitation`
   khi số hóa văn bản quy phạm pháp luật công khai.
2. Render 250 DPI Grayscale bằng PyMuPDF -> giữ sắc nét dấu thanh tiếng Việt (ă, â, đ, ê, ô, ơ, ư).
3. Disk Caching theo từng trang (`data/ocr_cache/<doc_id>/page_001.md`): có tính Idempotent &
   Resumable — dừng giữa chừng chạy lại chỉ quét tiếp các trang chưa có cache.
4. Đa luồng CPU (`ThreadPoolExecutor`, mặc định 4 workers): tận dụng đa nhân khi chạy Tesseract C++.

Cách chạy:
    # Xem kế hoạch quét (không tốn thời gian OCR)
    .\\.venv\\Scripts\\python.exe -m src.ingestion.ocr_pipeline --dry-run

    # Quét thử 1 văn bản (Luật 67/2025/QH15 - 21 trang, ~15 giây)
    .\\.venv\\Scripts\\python.exe -m src.ingestion.ocr_pipeline --doc-id luat_67_2025

    # Quét toàn bộ 7 văn bản cốt lõi (126 trang, ~1-2 phút)
    .\\.venv\\Scripts\\python.exe -m src.ingestion.ocr_pipeline
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pymupdf
from PIL import Image

from src.config import LegalDocSpec, get_catalog, settings

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

COMMON_TESSERACT_PATHS: tuple[Path, ...] = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
)


def find_tesseract_executable() -> str:
    """Tự động tìm đường dẫn `tesseract.exe` trên PATH hoặc các thư mục cài đặt phổ biến."""
    from_path = shutil.which("tesseract")
    if from_path:
        return from_path
    for candidate in COMMON_TESSERACT_PATHS:
        if candidate.exists():
            return str(candidate)
    raise FileNotFoundError(
        "Chưa tìm thấy Tesseract OCR trên máy.\n"
        "Cài nhanh bằng PowerShell: winget install --id UB-Mannheim.TesseractOCR -e"
    )


def slice_pdf_to_bytes(pdf_path: Path, start_page_0: int, end_page_0_inclusive: int) -> bytes:
    """Cắt một khoảng trang (0-indexed) từ PDF gốc ra bytes PDF nhẹ trong bộ nhớ."""
    src_doc = pymupdf.open(str(pdf_path))
    sub_doc = pymupdf.open()
    try:
        sub_doc.insert_pdf(src_doc, from_page=start_page_0, to_page=end_page_0_inclusive)
        return sub_doc.tobytes(garbage=3, deflate=True)
    finally:
        sub_doc.close()
        src_doc.close()


def plan_batches_for_doc(
    spec: LegalDocSpec,
    raw_dir: Path = settings.raw_dir,
    cache_dir: Path = settings.ocr_cache_dir,
    pages_per_batch: int = settings.ocr_pages_per_batch,
) -> list[tuple[int, int, Path, bool]]:
    """Lập kế hoạch lô trang (1-indexed) kèm trạng thái cache phục vụ ước lượng & kiểm thử."""
    pdf_path = raw_dir / spec.filename
    if not pdf_path.exists():
        return []

    doc = pymupdf.open(str(pdf_path))
    try:
        total_pages = len(doc)
    finally:
        doc.close()

    doc_cache_dir = cache_dir / spec.doc_id
    batches: list[tuple[int, int, Path, bool]] = []
    for start in range(1, total_pages + 1, pages_per_batch):
        end = min(start + pages_per_batch - 1, total_pages)
        # Lô được xem là đã cache nếu mọi trang trong lô đã có file page_XXX.md
        is_cached = all(
            (doc_cache_dir / f"page_{p:03d}.md").exists()
            and (doc_cache_dir / f"page_{p:03d}.md").stat().st_size > 10
            for p in range(start, end + 1)
        )
        cache_ref = doc_cache_dir / f"page_{start:03d}.md"
        batches.append((start, end, cache_ref, is_cached))
    return batches


def _ocr_single_page(
    pdf_path: Path,
    page_num_1: int,
    cache_file: Path,
    tesseract_cmd: str,
    tessdata_dir: Path,
    dpi: int = 250,
) -> tuple[int, str, bool]:
    """Render 1 trang PDF sang ảnh xám 250 DPI và chạy Tesseract tiếng Việt (`vie`)."""
    if cache_file.exists() and cache_file.stat().st_size > 10:
        return page_num_1, cache_file.read_text(encoding="utf-8"), True

    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    doc = pymupdf.open(str(pdf_path))
    try:
        page = doc[page_num_1 - 1]
        zoom = dpi / 72.0
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
        img = Image.frombytes("L", [pix.width, pix.height], pix.samples)
    finally:
        doc.close()

    os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)
    tess_config = "--oem 1 --psm 3"
    raw_text = pytesseract.image_to_string(img, lang="vie", config=tess_config)
    clean_text = unicodedata.normalize("NFC", raw_text).strip()

    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(clean_text, encoding="utf-8")
    return page_num_1, clean_text, False


def ocr_document(
    spec: LegalDocSpec,
    dry_run: bool = False,
    workers: int = 4,
    dpi: int = 250,
) -> Path | None:
    """Chạy Local Tesseract OCR đa luồng (có Disk Cache từng trang) và ghép thành `full_document.md`."""
    pdf_path = settings.raw_dir / spec.filename
    if not pdf_path.exists():
        print(f"[SKIP] Không tìm thấy tệp: {pdf_path}", flush=True)
        return None

    doc = pymupdf.open(str(pdf_path))
    try:
        total_pages = len(doc)
    finally:
        doc.close()

    doc_cache_dir = settings.ocr_cache_dir / spec.doc_id
    page_plan = [
        (
            p,
            doc_cache_dir / f"page_{p:03d}.md",
            (doc_cache_dir / f"page_{p:03d}.md").exists()
            and (doc_cache_dir / f"page_{p:03d}.md").stat().st_size > 10,
        )
        for p in range(1, total_pages + 1)
    ]
    cached_count = sum(1 for _, _, ok in page_plan if ok)
    pending_count = total_pages - cached_count

    print(
        f"[{spec.doc_id}] {spec.doc_number} ({total_pages} trang) -> "
        f"đã cache: {cached_count}, cần OCR: {pending_count}",
        flush=True,
    )
    if dry_run:
        return None

    tesseract_cmd = find_tesseract_executable()
    vie_model = settings.tessdata_dir / "vie.traineddata"
    if not vie_model.exists():
        raise FileNotFoundError(
            f"Thiếu mô hình tiếng Việt tại {vie_model}.\n"
            "Tải từ: https://github.com/tesseract-ocr/tessdata_best/raw/main/vie.traineddata"
        )

    doc_cache_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    results_by_page: dict[int, str] = {}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(
                _ocr_single_page,
                pdf_path,
                p_num,
                c_file,
                tesseract_cmd,
                settings.tessdata_dir,
                dpi,
            ): p_num
            for p_num, c_file, _ in page_plan
        }
        done_count = 0
        for fut in as_completed(futures):
            p_num, text, from_cache = fut.result()
            results_by_page[p_num] = text
            done_count += 1
            if not from_cache and (done_count % 5 == 0 or done_count == total_pages):
                print(
                    f"  ... tiến độ [{spec.doc_id}]: {done_count}/{total_pages} trang "
                    f"({time.time() - t0:.1f}s)",
                    flush=True,
                )

    full_parts = [
        f"<!-- PDF_PAGES: {p} -->\n{results_by_page[p]}"
        for p in range(1, total_pages + 1)
        if results_by_page.get(p)
    ]
    merged_path = doc_cache_dir / "full_document.md"
    merged_text = "\n\n".join(full_parts)
    merged_path.write_text(merged_text, encoding="utf-8")

    elapsed = time.time() - t0
    print(
        f"  => Hoàn tất [{spec.doc_id}]: {len(merged_text):,} ký tự trong {elapsed:.1f}s "
        f"-> {merged_path}\n",
        flush=True,
    )
    return merged_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy Local Tesseract 5 OCR tiếng Việt cho Luật Thuế TNDN")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ xem kế hoạch trang cần OCR")
    parser.add_argument("--all", action="store_true", help="Quét cả 12 văn bản (mặc định 7 văn bản cốt lõi)")
    parser.add_argument("--doc-id", type=str, default="", help="Chỉ quét đúng 1 văn bản (vd: luat_67_2025)")
    parser.add_argument("--workers", type=int, default=4, help="Số luồng CPU chạy Tesseract song song")
    parser.add_argument("--dpi", type=int, default=250, help="Độ phân giải render PDF (mặc định 250 DPI)")
    args = parser.parse_args()

    catalog = get_catalog(include_extended=args.all or bool(args.doc_id))
    if args.doc_id:
        catalog = [d for d in catalog if d.doc_id == args.doc_id]
        if not catalog:
            print(f"Không tìm thấy doc_id='{args.doc_id}'.", flush=True)
            return

    total_start = time.time()
    for spec in catalog:
        ocr_document(spec, dry_run=args.dry_run, workers=args.workers, dpi=args.dpi)

    if not args.dry_run:
        print("=" * 72, flush=True)
        print(f"HOÀN TẤT LOCAL OCR ({len(catalog)} văn bản) trong {time.time() - total_start:.1f}s!", flush=True)
        print("Bước tiếp theo: .\\.venv\\Scripts\\python.exe -m src.ingestion.legal_parser", flush=True)
        print("=" * 72, flush=True)


if __name__ == "__main__":
    main()
