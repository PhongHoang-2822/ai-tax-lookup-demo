"""Lớp Vector Embedding (`gemini-embedding-001`) & Persistent Exact Cosine Vector Store.

Các khái niệm AI Engineering quan trọng trong file này:
1. `task_type`:
   - Khi nạp kho văn bản luật: `RETRIEVAL_DOCUMENT`
   - Khi người dùng gõ câu hỏi: `RETRIEVAL_QUERY`
2. `output_dimensionality=768` (Matryoshka Embeddings):
   - Giảm 4x dung lượng so với 3072 chiều mà vẫn giữ >98% chất lượng tìm kiếm tiếng Việt.
3. Exact Cosine Vector Store bằng NumPy (`data/vector_store/<collection>.npz` + `.json`):
   - Tính Cosine Similarity chính xác 100% bằng nhân ma trận chuẩn hóa (`norm_matrix @ norm_query`)
     chỉ tốn < 0.5ms cho ~500 chunks.
   - Không phụ thuộc thư viện Rust DLL ngoài (tránh lỗi bị Windows Smart App Control chặn
     `chromadb_rust_bindings` và deploy siêu gọn trên Hugging Face Spaces!).
   - Tự động di cư dữ liệu vector đã tính từ `data/chroma_db/chroma.sqlite3` nếu tồn tại.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from src.config import settings

LEGAL_COLLECTION_NAME = "cit_legal_v2"
NAIVE_COLLECTION_NAME = "cit_naive_v1"


@dataclass
class RetrievedChunk:
    """Một kết quả truy xuất kèm điểm tương đồng và metadata trích dẫn pháp lý."""

    chunk_id: str
    text: str
    score: float
    metadata: dict[str, Any]
    source: str = "dense"  # "dense", "sparse", "hybrid_rrf", hoặc "reranked"


def chunk_to_metadata(chunk: dict[str, Any]) -> dict[str, Any]:
    """Chuẩn hóa metadata của 1 chunk (dùng chung cho cả Dense Vector Store và BM25 Index)."""
    return {
        "article_id": str(chunk["article_id"]),
        "doc_id": str(chunk["doc_id"]),
        "doc_number": str(chunk["doc_number"]),
        "doc_type": str(chunk["doc_type"]),
        "year": int(chunk["year"]),
        "chapter": str(chunk["chapter"]),
        "article_number": str(chunk["article_number"]),
        "article_title": str(chunk["article_title"]),
        "citation": str(chunk["citation"]),
        "strategy": str(chunk.get("strategy", "legal_contextual")),
    }


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Tính độ tương đồng Cosin thuần Python giữa 2 vector cùng chiều."""
    if len(vec_a) != len(vec_b) or not vec_a:
        raise ValueError("Hai vector phải cùng chiều và không rỗng.")
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class GeminiEmbeddingClient:
    """Wrapper gọi `gemini-embedding-001` theo lô có tự động xử lý `429 Rate Limit`."""

    def __init__(
        self,
        api_key: str = settings.gemini_api_key,
        model: str = settings.embedding_model,
        dimensions: int = settings.embedding_dim,
    ) -> None:
        if not api_key or api_key == "your_gemini_api_key_here":
            raise EnvironmentError("Chưa cấu hình GEMINI_API_KEY trong file .env.")

        from google import genai
        from google.genai import types

        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=60_000),
        )
        self.model = model
        self.dimensions = dimensions

    def embed_texts(
        self,
        texts: list[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
        batch_size: int = 50,
        max_retries: int = 6,
    ) -> list[list[float]]:
        """Tạo vector embedding theo từng lô có tự động đọc thời gian chờ khi gặp 429."""
        all_vectors: list[list[float]] = []

        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            last_error: Exception | None = None
            for attempt in range(1, max_retries + 1):
                try:
                    res = self._client.models.embed_content(
                        model=self.model,
                        contents=batch,
                        config={
                            "output_dimensionality": self.dimensions,
                            "task_type": task_type,
                        },
                    )
                    all_vectors.extend([list(emb.values) for emb in res.embeddings])
                    last_error = None
                    break
                except Exception as exc:
                    last_error = exc
                    if attempt == max_retries:
                        break
                    m = re.search(r"retry in (\d+(?:\.\d+)?)s", str(exc), re.IGNORECASE)
                    if m:
                        wait_sec = math.ceil(float(m.group(1))) + 2
                    else:
                        wait_sec = min(5 * (2 ** (attempt - 1)), 65)
                    print(
                        f"    [Embed Rate-Limit Retry {attempt}/{max_retries}] Chờ {wait_sec}s theo hạn mức Free Tier...",
                        flush=True,
                    )
                    time.sleep(wait_sec)

            if last_error is not None:
                raise RuntimeError(f"Lỗi tạo embedding ở lô {start}: {last_error}") from last_error

        return all_vectors

    def embed_query(self, query: str) -> list[float]:
        """Tạo vector embedding cho 1 câu hỏi người dùng (task_type=RETRIEVAL_QUERY)."""
        return self.embed_texts([query], task_type="RETRIEVAL_QUERY", batch_size=1)[0]


class NumpyVectorStore:
    """Persistent Exact Cosine Vector Store lưu gọn dạng NumPy `.npz` + `.json`.

    Tính Cosine Similarity chính xác 100% bằng nhân ma trận chuẩn hóa (`norm_matrix @ norm_query`)
    trong < 0.5ms, không phụ thuộc DLL Rust bên ngoài (tránh bị Windows App Control chặn).
    """

    def __init__(
        self,
        persist_dir: Path = settings.vector_store_dir,
        collection_name: str = LEGAL_COLLECTION_NAME,
        embedder: GeminiEmbeddingClient | None = None,
    ) -> None:
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self._embedder = embedder

        self._vec_path = self.persist_dir / f"{collection_name}.npz"
        self._meta_path = self.persist_dir / f"{collection_name}.json"

        self._ids: list[str] = []
        self._documents: list[str] = []
        self._metadatas: list[dict[str, Any]] = []
        self._matrix: np.ndarray = np.empty((0, settings.embedding_dim), dtype=np.float32)

        self._load_or_migrate()

    @property
    def embedder(self) -> GeminiEmbeddingClient:
        if self._embedder is None:
            self._embedder = GeminiEmbeddingClient()
        return self._embedder

    def _save(self) -> None:
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(self._vec_path, embeddings=self._matrix.astype(np.float32))
        payload = {
            "ids": self._ids,
            "documents": self._documents,
            "metadatas": self._metadatas,
        }
        self._meta_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def _load_or_migrate(self) -> None:
        if self._vec_path.exists() and self._meta_path.exists():
            data = json.loads(self._meta_path.read_text(encoding="utf-8"))
            self._ids = data["ids"]
            self._documents = data["documents"]
            self._metadatas = data["metadatas"]
            with np.load(self._vec_path) as npz:
                self._matrix = npz["embeddings"].astype(np.float32)
            return

        # Tự động di cư vector đã tính trước đó từ chroma.sqlite3 (nếu có) -> không tốn lại API!
        sqlite_path = settings.chroma_dir / "chroma.sqlite3"
        chunks_path = (
            settings.chunks_json_path
            if self.collection_name == LEGAL_COLLECTION_NAME
            else settings.chunks_naive_json_path
        )
        if sqlite_path.exists() and chunks_path.exists() and self.collection_name == LEGAL_COLLECTION_NAME:
            self._migrate_from_chroma_sqlite(sqlite_path, chunks_path)

    def _migrate_from_chroma_sqlite(self, sqlite_path: Path, chunks_path: Path) -> None:
        """Trích xuất trực tiếp float32 embeddings từ bảng `embeddings_queue` của Chroma SQLite."""
        chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
        chunk_by_id = {c["chunk_id"]: c for c in chunks}

        con = sqlite3.connect(str(sqlite_path))
        try:
            rows = con.execute(
                "SELECT id, vector FROM embeddings_queue WHERE vector IS NOT NULL ORDER BY seq_id ASC"
            ).fetchall()
        finally:
            con.close()

        # Giữ bản ghi mới nhất cho mỗi chunk_id
        vec_map: dict[str, np.ndarray] = {}
        for cid, blob in rows:
            if cid in chunk_by_id:
                vec_map[cid] = np.frombuffer(blob, dtype=np.float32).copy()

        if not vec_map:
            return

        ids, docs, metas, vecs = [], [], [], []
        for c in chunks:
            cid = c["chunk_id"]
            if cid not in vec_map:
                continue
            ids.append(cid)
            docs.append(c["text"])
            metas.append(chunk_to_metadata(c))
            vecs.append(vec_map[cid])

        if ids:
            self._ids = ids
            self._documents = docs
            self._metadatas = metas
            self._matrix = np.vstack(vecs).astype(np.float32)
            self._save()
            print(
                f"  [VectorStore] Đã di cư thành công {len(ids)} vector từ Chroma SQLite -> {self._vec_path.name} (0 API calls!)",
                flush=True,
            )

    def count(self) -> int:
        return len(self._ids)

    def index_chunks(
        self,
        chunks: list[dict[str, Any]],
        reset: bool = False,
        batch_size: int = 50,
        pace_seconds: float = 31.0,
    ) -> int:
        """Tạo vector và nạp cuốn chiếu từng lô (có thể chạy tiếp nếu dừng giữa chừng)."""
        if reset:
            self._ids = []
            self._documents = []
            self._metadatas = []
            self._matrix = np.empty((0, settings.embedding_dim), dtype=np.float32)
            self._save()

        if not chunks:
            return 0

        existing_ids = set(self._ids)
        pending = [c for c in chunks if c["chunk_id"] not in existing_ids]
        if not pending:
            print(f"  -> Tất cả {len(chunks)} chunks đã có sẵn trong '{self.collection_name}'.", flush=True)
            return self.count()

        print(
            f"  -> Đã có sẵn: {len(existing_ids)} | Cần tạo embedding mới: {len(pending)} chunks "
            f"(lô {batch_size} chunks/lần)...",
            flush=True,
        )

        total_batches = math.ceil(len(pending) / batch_size)
        for b_idx, start in enumerate(range(0, len(pending), batch_size), start=1):
            batch = pending[start : start + batch_size]
            texts = [c["text"] for c in batch]
            vectors = self.embedder.embed_texts(
                texts,
                task_type="RETRIEVAL_DOCUMENT",
                batch_size=batch_size,
            )
            batch_mat = np.asarray(vectors, dtype=np.float32)

            for c in batch:
                self._ids.append(c["chunk_id"])
                self._documents.append(c["text"])
                self._metadatas.append(chunk_to_metadata(c))

            if self._matrix.size == 0:
                self._matrix = batch_mat
            else:
                self._matrix = np.vstack([self._matrix, batch_mat])

            self._save()
            print(
                f"    [Lô {b_idx}/{total_batches}] Đã lưu {self.count()}/{len(chunks)} chunks xuống {self._vec_path.name}.",
                flush=True,
            )
            if b_idx < total_batches and pace_seconds > 0:
                time.sleep(pace_seconds)

        return self.count()

    def search(
        self,
        query: str,
        top_k: int = 5,
        where: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        """Tìm Top-K chunks gần nghĩa nhất bằng Exact Cosine Similarity (NumPy vectorized)."""
        if self.count() == 0:
            return []

        q_vec = np.asarray(self.embedder.embed_query(query), dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        if q_norm == 0.0:
            return []

        # Lọc theo metadata `where` (nếu có) trước khi tính Cosine
        if where:
            valid_indices = [
                i
                for i, meta in enumerate(self._metadatas)
                if all(meta.get(k) == v for k, v in where.items())
            ]
            if not valid_indices:
                return []
            sub_mat = self._matrix[valid_indices]
        else:
            valid_indices = list(range(len(self._ids)))
            sub_mat = self._matrix

        norms = np.linalg.norm(sub_mat, axis=1)
        safe_norms = np.where(norms == 0.0, 1.0, norms)
        sims = (sub_mat @ q_vec) / (safe_norms * q_norm)

        k = min(top_k, len(valid_indices))
        top_local = np.argsort(-sims)[:k]

        results: list[RetrievedChunk] = []
        for local_idx in top_local:
            global_idx = valid_indices[int(local_idx)]
            sim_val = max(0.0, float(sims[int(local_idx)]))
            results.append(
                RetrievedChunk(
                    chunk_id=self._ids[global_idx],
                    text=self._documents[global_idx],
                    score=round(sim_val, 4),
                    metadata=self._metadatas[global_idx],
                    source="dense",
                )
            )
        return results


# Alias giữ tương thích ngược cho các module/test đã import `ChromaVectorStore`
ChromaVectorStore = NumpyVectorStore
