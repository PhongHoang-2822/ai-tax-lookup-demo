"""Advanced Legal RAG Pipeline (Phiên bản V2 — Ngày 3).

Luồng xử lý 5 giai đoạn chuẩn Production AI Engineering:
  1. Compliance Guardrail: Chặn ngay các yêu cầu hướng dẫn trốn thuế / gian lận hóa đơn.
  2. Multi-turn Query Rewriting: Nếu đang trò chuyện nhiều lượt, viết lại câu hỏi nối tiếp
     thành câu hỏi độc lập đầy đủ ngữ cảnh.
  3. Stage-1 Hybrid Retrieval: Chạy song song ChromaDB (Dense) + BM25 (Sparse) -> gộp bằng RRF (Top-15).
  4. Stage-2 Reranking: Gemini Flash-Lite đọc kỹ Top-15 -> chấm điểm 0..10 -> lọc Top-5 tinh túy nhất
     (kèm ngưỡng tự tin: nếu điểm cao nhất < 3.0 -> chủ động từ chối ngoài phạm vi!).
  5. Grounded Generation (hỗ trợ cả trả lời 1 lần lẫn Streaming cho Web UI Ngày 5).

Cách chạy chế độ chat nhiều lượt ngay trên Terminal:
    .\\.venv\\Scripts\\python.exe -m src.generation.rag_chain --chat
"""

from __future__ import annotations

import sys
import time
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field

from src.config import settings
from src.generation.prompts import (
    LEGAL_GROUNDED_SYSTEM_PROMPT,
    OUT_OF_SCOPE_FALLBACK_MESSAGE,
    QUERY_REWRITE_SYSTEM_PROMPT,
    TAX_EVASION_REFUSAL_MESSAGE,
    detect_tax_evasion_intent,
    is_abstained_text,
    needs_query_rewrite,
)
from src.retrieval.hybrid_retriever import HybridCandidate, HybridLegalRetriever
from src.retrieval.reranker import GeminiListwiseReranker

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Nhiệt độ thấp (0.1) chuẩn Legal AI: ngôn từ chặt chẽ, nhất quán, không lan man
LEGAL_GENERATION_CONFIG: dict[str, object] = {
    "temperature": 0.1,
    "max_output_tokens": 900,
}

# Nếu điểm Rerank cao nhất của toàn bộ ứng viên < 3.0/10 -> kết luận câu hỏi ngoài phạm vi kho luật
MIN_RERANK_CONFIDENCE_SCORE = 3.0


@dataclass
class RagTimings:
    rewrite_ms: float = 0.0
    retrieval_ms: float = 0.0
    rerank_ms: float = 0.0
    generation_ms: float = 0.0

    @property
    def total_ms(self) -> float:
        return round(self.rewrite_ms + self.retrieval_ms + self.rerank_ms + self.generation_ms, 1)


@dataclass
class AdvancedRagResponse:
    """Kết quả đầy đủ của Pipeline V2 kèm Pipeline Trace phục vụ Evaluation & RAG Inspector."""

    original_query: str
    rewritten_query: str
    answer: str
    final_sources: list[HybridCandidate]
    rrf_candidates: list[HybridCandidate]
    timings: RagTimings = field(default_factory=RagTimings)
    guardrail_triggered: bool = False
    is_abstained: bool = False


class AdvancedLegalRagChain:
    """Hệ thống RAG V2 hoàn chỉnh cho Pháp luật Thuế TNDN Việt Nam (2025-2026)."""

    def __init__(
        self,
        retriever: HybridLegalRetriever | None = None,
        reranker: GeminiListwiseReranker | None = None,
        chat_model: str = settings.chat_model,
        lite_model: str = settings.lite_model,
        use_reranker: bool = True,
        rerank_top_k: int = settings.rerank_top_k,
        hybrid_top_n: int = 15,
    ) -> None:
        from google import genai
        from google.genai import types

        self.retriever = retriever or HybridLegalRetriever()
        self.reranker = reranker or GeminiListwiseReranker(model=lite_model)
        self.chat_model = chat_model
        self.lite_model = lite_model
        self.use_reranker = use_reranker
        self.rerank_top_k = rerank_top_k
        self.hybrid_top_n = hybrid_top_n

        self._client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=60_000),
        )

    def rewrite_query(
        self,
        question: str,
        history: list[tuple[str, str]] | None = None,
    ) -> str:
        """Viết lại câu hỏi phụ thuộc ngữ cảnh hội thoại (chỉ gọi LLM khi thực sự là câu nối tiếp)."""
        clean_q = unicodedata.normalize("NFC", question.strip())
        if not history or not needs_query_rewrite(clean_q):
            return clean_q

        recent = history[-3:]
        hist_lines = []
        for u_msg, a_msg in recent:
            hist_lines.append(f"Người dùng: {u_msg}")
            hist_lines.append(f"Trợ lý: {a_msg[:300]}")

        prompt = (
            "LỊCH SỬ HỘI THOẠI GẦN NHẤT:\n"
            + "\n".join(hist_lines)
            + f"\n\nCÂU HỎI MỚI: {clean_q}\n\nCÂU HỎI ĐỘC LẬP ĐÃ VIẾT LẠI:"
        )
        try:
            res = self._client.interactions.create(
                model=self.lite_model,
                system_instruction=QUERY_REWRITE_SYSTEM_PROMPT,
                generation_config={"temperature": 0.0, "max_output_tokens": 120},
                input=prompt,
            )
            rewritten = (res.output_text or "").strip().strip('"').strip("'")
            return unicodedata.normalize("NFC", rewritten) if rewritten else clean_q
        except Exception:
            return clean_q

    def _build_grounded_prompt(self, question: str, sources: list[HybridCandidate]) -> str:
        blocks = []
        for idx, cand in enumerate(sources, start=1):
            cite = cand.metadata.get("citation", cand.chunk_id)
            chapter = cand.metadata.get("chapter", "")
            score_info = (
                f"rerank={cand.rerank_score:.1f}/10"
                if cand.rerank_score is not None
                else f"rrf={cand.rrf_score:.4f}"
            )
            blocks.append(f"=== NGUỒN {idx} [{cite} | {chapter} | {score_info}] ===\n{cand.text}")

        return (
            "NGỮ CẢNH PHÁP LUẬT:\n\n"
            + "\n\n".join(blocks)
            + f"\n\nCÂU HỎI:\n{question}\n\n"
            "Trả lời thẳng trọng tâm theo đúng cấu trúc 3 phần (Kết luận / Điều kiện & Ngoại lệ / Căn cứ):"
        )

    def retrieve_and_rerank(
        self,
        question: str,
        history: list[tuple[str, str]] | None = None,
        doc_id_filter: str | None = None,
        use_reranker: bool | None = None,
    ) -> tuple[str, list[HybridCandidate], list[HybridCandidate], RagTimings, bool]:
        """Thực thi Giai đoạn 2 -> 4 (Rewrite -> Hybrid RRF -> Rerank -> Abstention Gate).

        Nhận `use_reranker` theo từng request (thread-safe, không thay đổi trạng thái Singleton!).
        """
        effective_rerank = self.use_reranker if use_reranker is None else use_reranker
        timings = RagTimings()

        t0 = time.perf_counter()
        rewritten = self.rewrite_query(question, history=history)
        timings.rewrite_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        t1 = time.perf_counter()
        rrf_candidates, _, _ = self.retriever.retrieve(
            rewritten,
            top_n=self.hybrid_top_n,
            doc_id_filter=doc_id_filter,
        )
        timings.retrieval_ms = round((time.perf_counter() - t1) * 1000.0, 1)

        if not rrf_candidates:
            return rewritten, [], [], timings, True

        t2 = time.perf_counter()
        if effective_rerank:
            final_sources = self.reranker.rerank(
                rewritten,
                rrf_candidates,
                top_k=self.rerank_top_k,
            )
        else:
            final_sources = rrf_candidates[: self.rerank_top_k]
        timings.rerank_ms = round((time.perf_counter() - t2) * 1000.0, 1)

        is_abstained = False
        if effective_rerank and final_sources:
            top_score = final_sources[0].rerank_score
            if top_score is not None and top_score < MIN_RERANK_CONFIDENCE_SCORE:
                is_abstained = True

        return rewritten, final_sources, rrf_candidates, timings, is_abstained

    def _prepare_turn(
        self,
        question: str,
        history: list[tuple[str, str]] | None,
        doc_id_filter: str | None,
        use_reranker: bool | None,
    ) -> tuple[AdvancedRagResponse | None, str, str, list[HybridCandidate], list[HybridCandidate], RagTimings]:
        """Tiền xử lý dùng chung cho `ask()` và `ask_stream()` (Guardrail -> Rewrite -> Retrieve -> Rerank).

        Trả về `early_response != None` nếu Guardrail hoặc Abstention Gate dừng sớm.
        """
        clean_q = unicodedata.normalize("NFC", question.strip())

        if detect_tax_evasion_intent(clean_q):
            early = AdvancedRagResponse(
                original_query=clean_q,
                rewritten_query=clean_q,
                answer=TAX_EVASION_REFUSAL_MESSAGE,
                final_sources=[],
                rrf_candidates=[],
                timings=RagTimings(),
                guardrail_triggered=True,
                is_abstained=True,
            )
            return early, clean_q, clean_q, [], [], RagTimings()

        rewritten, final_sources, rrf_candidates, timings, is_abstained = self.retrieve_and_rerank(
            clean_q,
            history=history,
            doc_id_filter=doc_id_filter,
            use_reranker=use_reranker,
        )

        if is_abstained or not final_sources:
            early = AdvancedRagResponse(
                original_query=clean_q,
                rewritten_query=rewritten,
                answer=OUT_OF_SCOPE_FALLBACK_MESSAGE,
                final_sources=final_sources,
                rrf_candidates=rrf_candidates,
                timings=timings,
                guardrail_triggered=False,
                is_abstained=True,
            )
            return early, clean_q, rewritten, final_sources, rrf_candidates, timings

        return None, clean_q, rewritten, final_sources, rrf_candidates, timings

    def ask(
        self,
        question: str,
        history: list[tuple[str, str]] | None = None,
        doc_id_filter: str | None = None,
        use_reranker: bool | None = None,
    ) -> AdvancedRagResponse:
        """Chạy trọn vẹn Pipeline V2 (trả về toàn bộ câu trả lời + trace)."""
        early, clean_q, rewritten, final_sources, rrf_candidates, timings = self._prepare_turn(
            question, history, doc_id_filter, use_reranker
        )
        if early is not None:
            return early

        user_prompt = self._build_grounded_prompt(rewritten, final_sources)
        t3 = time.perf_counter()
        interaction = self._client.interactions.create(
            model=self.chat_model,
            system_instruction=LEGAL_GROUNDED_SYSTEM_PROMPT,
            generation_config=LEGAL_GENERATION_CONFIG,
            input=user_prompt,
        )
        timings.generation_ms = round((time.perf_counter() - t3) * 1000.0, 1)
        answer = (interaction.output_text or "").strip()

        return AdvancedRagResponse(
            original_query=clean_q,
            rewritten_query=rewritten,
            answer=answer,
            final_sources=final_sources,
            rrf_candidates=rrf_candidates,
            timings=timings,
            guardrail_triggered=False,
            is_abstained=is_abstained_text(answer),
        )

    def ask_stream(
        self,
        question: str,
        history: list[tuple[str, str]] | None = None,
        doc_id_filter: str | None = None,
        use_reranker: bool | None = None,
    ) -> Iterator[tuple[str, AdvancedRagResponse | None]]:
        """Phiên bản Streaming cho Web UI Gradio: yield dần từng đoạn chữ rồi trả Metadata."""
        early, clean_q, rewritten, final_sources, rrf_candidates, timings = self._prepare_turn(
            question, history, doc_id_filter, use_reranker
        )
        if early is not None:
            yield early.answer, early
            return

        user_prompt = self._build_grounded_prompt(rewritten, final_sources)
        t3 = time.perf_counter()
        accumulated: list[str] = []

        for event in self._client.interactions.create(
            model=self.chat_model,
            system_instruction=LEGAL_GROUNDED_SYSTEM_PROMPT,
            generation_config=LEGAL_GENERATION_CONFIG,
            input=user_prompt,
            stream=True,
        ):
            if event.event_type == "step.delta" and getattr(event.delta, "type", "") == "text":
                piece = event.delta.text or ""
                if piece:
                    accumulated.append(piece)
                    yield "".join(accumulated), None

        timings.generation_ms = round((time.perf_counter() - t3) * 1000.0, 1)
        full_answer = "".join(accumulated).strip()
        final_resp = AdvancedRagResponse(
            original_query=clean_q,
            rewritten_query=rewritten,
            answer=full_answer,
            final_sources=final_sources,
            rrf_candidates=rrf_candidates,
            timings=timings,
            guardrail_triggered=False,
            is_abstained=is_abstained_text(full_answer),
        )
        yield full_answer, final_resp


def _print_v2_response(res: AdvancedRagResponse, debug: bool = False) -> None:
    print()
    print("─" * 78)
    if debug:
        if res.rewritten_query != res.original_query:
            print(f"  [Debug | Query Rewritten] {res.rewritten_query}")
        if res.guardrail_triggered:
            print("  [Debug | Guardrail] Chặn yêu cầu vi phạm pháp luật thuế")
        elif res.is_abstained:
            print("  [Debug | Abstention] Ngưỡng tin cậy thấp — từ chối ngoài phạm vi")
        print("─" * 78)

    print(res.answer)

    # Hiển thị gọn danh sách căn cứ pháp lý tham chiếu (không lặp trùng điều luật)
    if res.final_sources and not res.is_abstained and not res.guardrail_triggered:
        print()
        print("Căn cứ pháp lý tham chiếu:")
        seen_cites: set[str] = set()
        shown = 0
        for src in res.final_sources:
            cite = src.metadata.get("citation", src.chunk_id)
            title = src.metadata.get("article_title", "")
            key = f"{cite}|{title}"
            if not debug and key in seen_cites:
                continue
            seen_cites.add(key)
            shown += 1
            if debug:
                rr = f"{src.rerank_score:.1f}/10" if src.rerank_score is not None else "N/A"
                print(
                    f"  {shown}. {cite} — {title} "
                    f"[Rerank={rr} | D#{src.dense_rank} | BM25#{src.sparse_rank}]"
                )
            else:
                suffix = f" ({title})" if title else ""
                print(f"  {shown}. {cite}{suffix}")

    if debug:
        t = res.timings
        print()
        print(
            f"  [Debug | Timing] Rewrite: {t.rewrite_ms:.0f}ms | Hybrid RRF: {t.retrieval_ms:.0f}ms | "
            f"Rerank: {t.rerank_ms:.0f}ms | Gen: {t.generation_ms:.0f}ms | Total: {t.total_ms:.0f}ms"
        )
    print("─" * 78)


def main() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")

    args = [a for a in sys.argv[1:] if a not in {"--chat", "--debug"}]
    chat_mode = "--chat" in sys.argv
    debug_mode = "--debug" in sys.argv

    chain = AdvancedLegalRagChain()

    if chat_mode:
        print("=" * 78)
        print("  TRỢ LÝ PHÁP LUẬT THUẾ THU NHẬP DOANH NGHIỆP VIỆT NAM (2025 – 2026)")
        print("  Nguồn: Luật 67/2025/QH15, NĐ 320/2025, NĐ 398/2026 & văn bản liên quan")
        print("  Lệnh : Nhập câu hỏi | 'clear' làm mới hội thoại | 'exit' thoát")
        if debug_mode:
            print("  Chế độ: Debug Inspector ĐANG BẬT")
        print("=" * 78)

        history: list[tuple[str, str]] = []
        while True:
            try:
                q = input("\nCâu hỏi > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nCảm ơn bạn đã sử dụng Trợ lý Pháp luật Thuế TNDN.")
                break
            if not q:
                continue
            if q.lower() in {"exit", "quit", "q", "thoat"}:
                print("Cảm ơn bạn đã sử dụng Trợ lý Pháp luật Thuế TNDN.")
                break
            if q.lower() in {"clear", "reset"}:
                history.clear()
                print("Đã làm mới ngữ cảnh hội thoại.")
                continue

            print("Đang tra cứu căn cứ pháp lý...", flush=True)
            res = chain.ask(q, history=history)
            _print_v2_response(res, debug=debug_mode)
            if not res.guardrail_triggered:
                history.append((q, res.answer))
        return

    question = (
        " ".join(args)
        if args
        else "Doanh nghiệp có thể áp dụng những cách giảm thuế TNDN hợp pháp nào theo Luật 67/2025/QH15?"
    )
    res = chain.ask(question)
    _print_v2_response(res, debug=debug_mode)


if __name__ == "__main__":
    main()
