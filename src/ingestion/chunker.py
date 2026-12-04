"""Bộ chia đoạn nhận biết cấu trúc pháp lý (Legal-aware Contextual Chunker).

So sánh 2 chiến lược để phục vụ thí nghiệm Benchmark V1 vs V2 (Ngày 4):
1. `build_legal_chunks` (V2 — Production):
   - Tôn trọng ranh giới `Điều luật` (không gộp 2 Điều khác nhau vào cùng 1 chunk).
   - Nếu Điều luật <= `chunk_size` (mặc định 1000 ký tự): giữ nguyên TRỌN VẸN 1 chunk.
   - Nếu Điều luật dài hơn `chunk_size`: ưu tiên tách theo ranh giới `Khoản (1., 2., 3.)`
     và `Điểm (a), b))` kèm phần gối đầu (`overlap = 150` ký tự).
   - **Contextual Header Injection**: gắn dòng ngữ cảnh `[Luật 67/2025/QH15 — Điều 9: ...]`
     lên đầu mỗi chunk con để vector embedding & BM25 luôn hiểu đoạn văn thuộc Điều nào.
2. `build_naive_chunks` (V1 — Baseline đối chứng):
   - Nối phẳng văn bản và cắt cố định từng đoạn `fixed_size` ký tự (không nhận biết Điều/Khoản,
     không có Contextual Header) — dùng để chứng minh định lượng V2 vượt trội V1 trên CV!

Cách chạy trực tiếp:
    .\\.venv\\Scripts\\python.exe -m src.ingestion.chunker
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from src.config import settings

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Tách ưu tiên tại đầu dòng bắt đầu một Khoản (1., 2., ...) hoặc Điểm (a), b), ...)
CLAUSE_SPLIT_PATTERN = re.compile(r"(?=\n(?:\d+\.\s+|[a-zđ]\)\s+))")


@dataclass
class TextChunk:
    """Một đoạn văn bản sẵn sàng đưa vào Embedding (Dense) và BM25 (Sparse)."""

    chunk_id: str
    article_id: str
    doc_id: str
    doc_number: str
    doc_type: str
    year: int
    chapter: str
    article_number: str
    article_title: str
    citation: str
    chunk_index: int
    strategy: str  # "legal_contextual" hoặc "naive_fixed"
    text: str
    char_count: int


def _split_long_block_with_overlap(text: str, max_chars: int, overlap: int) -> list[str]:
    """Cắt một khối văn bản quá dài tại ranh giới dòng/câu gần nhất với phần gối đầu overlap."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []

    pieces: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + max_chars, n)
        if end < n:
            # Ưu tiên cắt tại dấu xuống dòng hoặc dấu chấm câu trong nửa sau của cửa sổ
            window = text[start:end]
            cut = max(window.rfind("\n"), window.rfind(". "), window.rfind("; "))
            if cut > max_chars // 2:
                end = start + cut + 1

        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= n:
            break
        start = max(end - overlap, start + 1)

    return pieces


def chunk_single_article(
    article: dict,
    chunk_size: int = settings.chunk_size,
    chunk_overlap: int = settings.chunk_overlap,
) -> list[TextChunk]:
    """Chia một Điều luật thành 1 hoặc nhiều chunk giữ nguyên ngữ cảnh pháp lý."""
    raw_text = article["text"].strip()
    if not raw_text:
        return []

    header = (
        f"[{article['citation']}: {article['article_title']} | {article['chapter']}]"
    )
    # Ngân sách ký tự cho phần thân (trừ đi độ dài Contextual Header)
    body_budget = max(chunk_size - len(header) - 2, 300)

    # Trường hợp 1: Điều luật đủ gọn -> giữ trọn vẹn thành 1 chunk; ngược lại tách theo Khoản/Điểm
    if len(raw_text) <= body_budget:
        grouped_bodies = [raw_text]
    else:
        raw_segments = [seg.strip() for seg in CLAUSE_SPLIT_PATTERN.split(raw_text) if seg.strip()]
        atomic_segments: list[str] = []
        for seg in raw_segments:
            if len(seg) <= body_budget:
                atomic_segments.append(seg)
            else:
                atomic_segments.extend(_split_long_block_with_overlap(seg, body_budget, chunk_overlap))

        grouped_bodies = []
        current_buf = ""
        for seg in atomic_segments:
            candidate = f"{current_buf}\n{seg}".strip() if current_buf else seg
            if len(candidate) <= body_budget:
                current_buf = candidate
            else:
                if current_buf:
                    grouped_bodies.append(current_buf)
                tail_overlap = current_buf[-chunk_overlap:].strip() if (current_buf and chunk_overlap > 0) else ""
                if tail_overlap and len(tail_overlap) + len(seg) + 4 <= body_budget:
                    current_buf = f"...{tail_overlap}\n{seg}"
                else:
                    current_buf = seg
        if current_buf:
            grouped_bodies.append(current_buf)

    chunks: list[TextChunk] = []
    for idx, body in enumerate(grouped_bodies, start=1):
        full_text = f"{header}\n{body}"
        chunks.append(
            TextChunk(
                chunk_id=f"{article['article_id']}_c{idx:02d}",
                article_id=article["article_id"],
                doc_id=article["doc_id"],
                doc_number=article["doc_number"],
                doc_type=article["doc_type"],
                year=int(article["year"]),
                chapter=article["chapter"],
                article_number=str(article["article_number"]),
                article_title=article["article_title"],
                citation=article["citation"],
                chunk_index=idx,
                strategy="legal_contextual",
                text=full_text,
                char_count=len(full_text),
            )
        )
    return chunks


def build_legal_chunks(
    articles: list[dict],
    chunk_size: int = settings.chunk_size,
    chunk_overlap: int = settings.chunk_overlap,
) -> list[TextChunk]:
    """Tạo toàn bộ danh sách Legal-aware Contextual Chunks từ `articles.json`."""
    all_chunks: list[TextChunk] = []
    for art in articles:
        all_chunks.extend(chunk_single_article(art, chunk_size=chunk_size, chunk_overlap=chunk_overlap))
    return all_chunks


def build_naive_chunks(
    articles: list[dict],
    fixed_size: int = 700,
    overlap: int = 100,
) -> list[TextChunk]:
    """Tạo tập Naive Fixed-size Chunks (V1 Baseline) trên văn bản nối phẳng từng văn bản."""
    docs_text: dict[str, list[dict]] = {}
    for art in articles:
        docs_text.setdefault(art["doc_id"], []).append(art)

    naive_chunks: list[TextChunk] = []
    for doc_id, doc_articles in docs_text.items():
        first = doc_articles[0]
        flat_text = "\n\n".join(a["text"] for a in doc_articles)
        pieces = _split_long_block_with_overlap(flat_text, max_chars=fixed_size, overlap=overlap)
        for idx, piece in enumerate(pieces, start=1):
            naive_chunks.append(
                TextChunk(
                    chunk_id=f"{doc_id}_naive_{idx:03d}",
                    article_id=f"{doc_id}_flat",
                    doc_id=doc_id,
                    doc_number=first["doc_number"],
                    doc_type=first["doc_type"],
                    year=int(first["year"]),
                    chapter="Unknown (Naive)",
                    article_number="0",
                    article_title="Naive Fixed-size Window",
                    citation=f"{first['doc_type']} {first['doc_number']}",
                    chunk_index=idx,
                    strategy="naive_fixed",
                    text=piece,
                    char_count=len(piece),
                )
            )
    return naive_chunks


def run_chunking_pipeline(
    articles_path: Path = settings.articles_json_path,
    legal_out_path: Path = settings.chunks_json_path,
    naive_out_path: Path = settings.chunks_naive_json_path,
) -> tuple[list[TextChunk], list[TextChunk]]:
    """Đọc `articles.json`, sinh đồng thời `chunks.json` (V2) và `chunks_naive.json` (V1)."""
    if not articles_path.exists():
        raise FileNotFoundError(
            f"Chưa có {articles_path}. Hãy chạy Ngày 1 (`python -m src.ingestion.legal_parser`) trước."
        )

    articles = json.loads(articles_path.read_text(encoding="utf-8"))
    legal_chunks = build_legal_chunks(articles)
    naive_chunks = build_naive_chunks(articles)

    legal_out_path.parent.mkdir(parents=True, exist_ok=True)
    legal_out_path.write_text(
        json.dumps([asdict(c) for c in legal_chunks], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    naive_out_path.write_text(
        json.dumps([asdict(c) for c in naive_chunks], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return legal_chunks, naive_chunks


def main() -> None:
    legal_chunks, naive_chunks = run_chunking_pipeline()
    avg_legal = sum(c.char_count for c in legal_chunks) / max(len(legal_chunks), 1)
    avg_naive = sum(c.char_count for c in naive_chunks) / max(len(naive_chunks), 1)

    print("=" * 76)
    print("BÁO CÁO CHUNKING NGÀY 2 — LUẬT THUẾ TNDN 2025-2026")
    print("=" * 76)
    print(f"- V2 Legal-aware Contextual Chunks : {len(legal_chunks):>4} chunks (TB {avg_legal:.0f} ký tự/chunk)")
    print(f"  -> Lưu tại: {settings.chunks_json_path}")
    print(f"- V1 Naive Fixed-size Chunks       : {len(naive_chunks):>4} chunks (TB {avg_naive:.0f} ký tự/chunk)")
    print(f"  -> Lưu tại: {settings.chunks_naive_json_path}")
    print("=" * 76)


if __name__ == "__main__":
    main()
