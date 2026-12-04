"""Chatbot Baseline RAG (Phiên bản V1 — Ngày 2: Dense Vector Search + Gemini Generation).

Phiên bản V1 cố tình giữ thiết kế đơn giản để bạn thấy rõ từng bước hoạt động:
    Câu hỏi -> Embed Query -> Tìm Top-5 từ ChromaDB -> Ghép Prompt -> Gemini trả lời

Ở Ngày 3, chúng ta sẽ nâng cấp V1 thành V2 (Hybrid BM25+Dense RRF + Reranker + Query Rewriting
+ Grounded Citation chặt chẽ + Từ chối câu hỏi ngoài phạm vi).

Cách chạy thử 1 câu hỏi ngay trên Terminal:
    .\\.venv\\Scripts\\python.exe -m src.generation.baseline_rag "Doanh thu 2 tỷ đồng thì thuế suất TNDN bao nhiêu?"
"""

from __future__ import annotations

import sys
import time
import unicodedata
from dataclasses import dataclass

from src.config import settings
from src.retrieval.vector_store import (
    LEGAL_COLLECTION_NAME,
    ChromaVectorStore,
    RetrievedChunk,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASELINE_SYSTEM_PROMPT = """Bạn là trợ lý tra cứu pháp luật Thuế Thu nhập doanh nghiệp Việt Nam (2025-2026).
Hãy trả lời câu hỏi ngắn gọn, chính xác, CHỈ dựa trên các trích đoạn văn bản pháp luật được cung cấp bên dưới.
Luôn ghi rõ nguồn trích dẫn (số hiệu văn bản và Điều luật, ví dụ: [Luật 67/2025/QH15 — Điều 10]).
Nếu ngữ cảnh được cung cấp không có thông tin để trả lời, hãy nói rõ là không tìm thấy trong tài liệu."""


@dataclass
class BaselineRagResponse:
    question: str
    answer: str
    sources: list[RetrievedChunk]
    retrieval_ms: float
    generation_ms: float


class BaselineRagPipeline:
    """Pipeline RAG V1 đơn giản: chỉ dùng Dense Vector Search (ChromaDB) + Gemini."""

    def __init__(
        self,
        collection_name: str = LEGAL_COLLECTION_NAME,
        model: str = settings.chat_model,
        top_k: int = 5,
    ) -> None:
        from google import genai
        from google.genai import types

        self.store = ChromaVectorStore(collection_name=collection_name)
        self.model = model
        self.top_k = top_k
        self._client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=60_000),
        )

    def ask(self, question: str) -> BaselineRagResponse:
        clean_q = unicodedata.normalize("NFC", question.strip())

        # Bước 1: Retrieval (Vector Search)
        t0 = time.perf_counter()
        chunks = self.store.search(clean_q, top_k=self.top_k)
        retrieval_ms = (time.perf_counter() - t0) * 1000.0

        # Bước 2: Context Formatting
        context_blocks = [
            f"--- NGUỒN {i} ({c.metadata.get('citation', c.chunk_id)} | score={c.score:.3f}) ---\n{c.text}"
            for i, c in enumerate(chunks, start=1)
        ]
        user_prompt = (
            "NGỮ CẢNH PHÁP LUẬT TRUY XUẤT ĐƯỢC:\n\n"
            + "\n\n".join(context_blocks)
            + f"\n\nCÂU HỎI CỦA NGƯỜI DÙNG:\n{clean_q}\n\nTRẢ LỜI:"
        )

        # Bước 3: Generation (Gemini Interactions API)
        t1 = time.perf_counter()
        interaction = self._client.interactions.create(
            model=self.model,
            system_instruction=BASELINE_SYSTEM_PROMPT,
            input=user_prompt,
        )
        generation_ms = (time.perf_counter() - t1) * 1000.0

        return BaselineRagResponse(
            question=clean_q,
            answer=(interaction.output_text or "").strip(),
            sources=chunks,
            retrieval_ms=round(retrieval_ms, 1),
            generation_ms=round(generation_ms, 1),
        )


def _print_response(res: BaselineRagResponse) -> None:
    print("=" * 76)
    print("CÂU TRẢ LỜI (BASELINE RAG V1):")
    print("=" * 76)
    print(res.answer)
    print("\n" + "-" * 76)
    print(f"NGUỒN TRUY XUẤT (Retrieval: {res.retrieval_ms:.0f} ms | Generation: {res.generation_ms:.0f} ms):")
    for idx, src in enumerate(res.sources, start=1):
        print(f"  {idx}. [{src.score:.3f}] {src.metadata.get('citation')} — {src.metadata.get('article_title')}")
    print("=" * 76)


def main() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")

    rag = BaselineRagPipeline()

    # Chế độ chat tương tác liên tục trong Terminal
    if "--chat" in sys.argv:
        print("=" * 76)
        print("CHATBOT LUẬT THUẾ TNDN 2025-2026 (V1 BASELINE) — Gõ 'exit' để thoát")
        print("=" * 76)
        while True:
            try:
                question = input("\nBạn hỏi > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nTạm biệt!")
                break
            if not question:
                continue
            if question.lower() in {"exit", "quit", "q", "thoat"}:
                print("Tạm biệt!")
                break
            print("Đang tra cứu luật...", flush=True)
            _print_response(rag.ask(question))
        return

    if len(sys.argv) < 2:
        question = "Doanh nghiệp có tổng doanh thu năm 2 tỷ đồng chịu thuế suất thuế TNDN bao nhiêu phần trăm?"
    else:
        question = " ".join(sys.argv[1:])

    print(f"Câu hỏi: {question}\nĐang truy xuất & sinh câu trả lời...\n", flush=True)
    _print_response(rag.ask(question))


if __name__ == "__main__":
    main()
