"""Chỉ mục tìm kiếm từ khóa BM25 (Sparse Retrieval) tối ưu cho văn bản pháp luật tiếng Việt.

Tại sao cần BM25 bên cạnh Vector Search (ChromaDB)?
- Vector Search rất giỏi hiểu đồng nghĩa ("công ty nhỏ" <-> "doanh thu dưới 3 tỷ"),
  nhưng đôi khi bỏ sót hoặc xếp thấp các mã văn bản & từ khóa chính xác như:
  `67/2025/QH15`, `320/2025/NĐ-CP`, `398/2026`, `NQ-43`, `15%`, `Điều 17`.
- `tokenize_vietnamese_legal()` chuẩn hóa Unicode NFC, giữ nguyên mã số hiệu văn bản
  và tỷ lệ %, đồng thời tách cả thành phần con (`67/2025/qh15` -> `67`, `2025`, `qh15`)
  để tìm chính xác dù người dùng gõ đầy đủ hay viết tắt.
"""

from __future__ import annotations

import json
import pickle
import re
import unicodedata
from pathlib import Path
from typing import Any

from src.config import settings
from src.retrieval.vector_store import RetrievedChunk, chunk_to_metadata

# Khớp từ tiếng Việt, số hiệu văn bản chứa dấu '/' hoặc '-', và tỷ lệ phần trăm '%'
LEGAL_TOKEN_PATTERN = re.compile(r"[0-9a-zA-ZÀ-ỹ]+(?:[/\-][0-9a-zA-ZÀ-ỹ]+)*%?", re.UNICODE)

# Một số hư từ quá phổ biến trong tiếng Việt (loại nhẹ để tăng trọng số thuật ngữ pháp lý)
VIETNAMESE_STOPWORDS: frozenset[str] = frozenset(
    {
        "và",
        "của",
        "các",
        "là",
        "có",
        "được",
        "cho",
        "trong",
        "về",
        "với",
        "tại",
        "từ",
        "đến",
        "theo",
        "này",
        "những",
        "một",
        "hoặc",
        "khi",
        "để",
        "thì",
        "như",
        "sau",
        "đó",
    }
)


def tokenize_vietnamese_legal(text: str) -> list[str]:
    """Tách token tiếng Việt chuẩn NFC, bảo toàn mã hiệu văn bản & tỷ lệ thuế suất."""
    nfc = unicodedata.normalize("NFC", text).lower()
    raw_tokens = LEGAL_TOKEN_PATTERN.findall(nfc)

    tokens: list[str] = []
    for tok in raw_tokens:
        if tok in VIETNAMESE_STOPWORDS:
            continue
        tokens.append(tok)
        # Nếu là số hiệu ghép (vd "67/2025/qh15" hoặc "nq-43"), thêm cả phần tử con để khớp linh hoạt
        if "/" in tok or "-" in tok:
            for sub in re.split(r"[/\-]", tok):
                if sub and sub not in VIETNAMESE_STOPWORDS:
                    tokens.append(sub)
    return tokens


class BM25LegalIndex:
    """Kho tìm kiếm từ khóa BM25Okapi lưu gọn dưới dạng pickle tại `data/bm25_index.pkl`."""

    def __init__(
        self,
        chunks: list[dict[str, Any]],
        bm25_model: Any | None = None,
    ) -> None:
        from rank_bm25 import BM25Okapi

        self.chunks = chunks
        if bm25_model is not None:
            self._bm25 = bm25_model
        else:
            corpus_tokens = [tokenize_vietnamese_legal(c["text"]) for c in chunks]
            self._bm25 = BM25Okapi(corpus_tokens)

    @classmethod
    def build_from_chunks_json(
        cls,
        chunks_path: Path = settings.chunks_json_path,
        save_path: Path | None = settings.bm25_index_path,
    ) -> "BM25LegalIndex":
        if not chunks_path.exists():
            raise FileNotFoundError(f"Chưa tìm thấy {chunks_path}. Hãy chạy Ngày 2 trước.")
        chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
        index = cls(chunks=chunks)
        if save_path is not None:
            index.save(save_path)
        return index

    def save(self, path: Path = settings.bm25_index_path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            pickle.dump({"chunks": self.chunks, "bm25": self._bm25}, f)

    @classmethod
    def load(cls, path: Path = settings.bm25_index_path) -> "BM25LegalIndex":
        if not path.exists():
            return cls.build_from_chunks_json(save_path=path)
        with path.open("rb") as f:
            payload = pickle.load(f)
        return cls(chunks=payload["chunks"], bm25_model=payload["bm25"])

    def search(
        self,
        query: str,
        top_k: int = 15,
        doc_id_filter: str | None = None,
    ) -> list[RetrievedChunk]:
        """Trả về Top-K chunks có điểm BM25 cao nhất (lọc bỏ các kết quả điểm = 0)."""
        q_tokens = tokenize_vietnamese_legal(query)
        if not q_tokens:
            return []

        scores = self._bm25.get_scores(q_tokens)
        scored_indices = sorted(
            range(len(scores)),
            key=lambda idx: float(scores[idx]),
            reverse=True,
        )

        results: list[RetrievedChunk] = []
        for idx in scored_indices:
            sc = float(scores[idx])
            if sc <= 0.0:
                break
            c = self.chunks[idx]
            if doc_id_filter and c.get("doc_id") != doc_id_filter:
                continue
            results.append(
                RetrievedChunk(
                    chunk_id=c["chunk_id"],
                    text=c["text"],
                    score=round(sc, 4),
                    metadata=chunk_to_metadata(c),
                    source="sparse",
                )
            )
            if len(results) >= top_k:
                break
        return results
