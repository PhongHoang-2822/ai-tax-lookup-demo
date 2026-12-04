"""Script xây dựng chỉ mục Vector Index (Offline Indexing Pipeline - Ngày 2).

Chạy tuần tự:
1. `articles.json` -> Legal-aware Chunks (`chunks.json`) + Naive Chunks (`chunks_naive.json`)
2. Tính vector `gemini-embedding-001` (768 chiều) -> lưu bền vững vào `data/chroma_db/`

Cách chạy:
    # Chỉ nạp V2 Legal-aware Index (nhanh, dùng hàng ngày)
    .\\.venv\\Scripts\\python.exe -m scripts.build_index

    # Nạp cả V1 Naive Index và V2 Legal Index (phục vụ Benchmark Ngày 4)
    .\\.venv\\Scripts\\python.exe -m scripts.build_index --include-naive
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from src.config import settings
from src.ingestion.chunker import run_chunking_pipeline
from src.retrieval.bm25_index import BM25LegalIndex
from src.retrieval.vector_store import (
    LEGAL_COLLECTION_NAME,
    NAIVE_COLLECTION_NAME,
    ChromaVectorStore,
    GeminiEmbeddingClient,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build ChromaDB vector index cho Luật Thuế TNDN")
    parser.add_argument(
        "--include-naive",
        action="store_true",
        help="Nạp thêm collection V1 Naive Fixed-size để chạy so sánh Benchmark",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Xóa collection cũ và tạo lại từ đầu (mặc định sẽ nạp tiếp các chunk còn thiếu)",
    )
    args = parser.parse_args()

    t0 = time.time()
    print("[1/3] Đang cắt Legal-aware Chunks & Naive Chunks từ articles.json...", flush=True)
    legal_chunks, naive_chunks = run_chunking_pipeline()
    print(
        f"  -> Legal V2: {len(legal_chunks)} chunks | Naive V1: {len(naive_chunks)} chunks",
        flush=True,
    )

    embedder = GeminiEmbeddingClient()
    legal_dicts = json.loads(settings.chunks_json_path.read_text(encoding="utf-8"))

    print(
        f"[2/3] Đang tạo vector ({settings.embedding_model}, {settings.embedding_dim}d) "
        f"và nạp vào ChromaDB collection '{LEGAL_COLLECTION_NAME}'...",
        flush=True,
    )
    store_v2 = ChromaVectorStore(collection_name=LEGAL_COLLECTION_NAME, embedder=embedder)
    n_v2 = store_v2.index_chunks(legal_dicts, reset=args.reset)
    print(f"  -> Đã nạp thành công {n_v2} vector vào '{LEGAL_COLLECTION_NAME}'.", flush=True)

    if args.include_naive:
        naive_dicts = json.loads(settings.chunks_naive_json_path.read_text(encoding="utf-8"))
        print(
            f"[3/3] Đang nạp collection đối chứng '{NAIVE_COLLECTION_NAME}' ({len(naive_dicts)} chunks)...",
            flush=True,
        )
        store_v1 = ChromaVectorStore(collection_name=NAIVE_COLLECTION_NAME, embedder=embedder)
        n_v1 = store_v1.index_chunks(naive_dicts, reset=args.reset)
        print(f"  -> Đã nạp thành công {n_v1} vector vào '{NAIVE_COLLECTION_NAME}'.", flush=True)
    else:
        print("[3/3] Bỏ qua collection Naive (dùng --include-naive khi cần chạy Benchmark).", flush=True)

    print("[+] Đang xây dựng & lưu chỉ mục BM25 tiếng Việt...", flush=True)
    BM25LegalIndex.build_from_chunks_json(
        chunks_path=settings.chunks_json_path,
        save_path=settings.bm25_index_path,
    )
    print(f"  -> Đã lưu chỉ mục BM25 tại: {settings.bm25_index_path}", flush=True)

    print("=" * 72, flush=True)
    print(f"HOÀN TẤT BUILD INDEX trong {time.time() - t0:.1f}s -> {settings.chroma_dir}", flush=True)
    print("=" * 72, flush=True)


if __name__ == "__main__":
    main()
