"""Stage-2 Reranker: Sắp xếp lại Top-15 ứng viên Hybrid RRF xuống Top-5 chính xác nhất.

Tại sao cần 2 giai đoạn (Two-Stage Retrieval)?
- Giai đoạn 1 (Hybrid RRF): Tìm nhanh trên toàn kho (vài chục ms), lấy rộng Top-15 để
  không bỏ sót điều luật liên quan (tối ưu Recall).
- Giai đoạn 2 (Reranker): Đọc kỹ từng cặp (Câu hỏi, Đoạn luật) để chấm điểm độ liên quan
  thực sự từ 0 đến 10 và chỉ chọn Top-5 tinh túy nhất (tối ưu Precision & giảm nhiễu cho LLM).

Ví dụ thực tế với Luật Thuế TNDN:
- Khi hỏi "Thuế suất cho công ty doanh thu 2 tỷ", cả Điều 10 (Thuế suất 15%/17%/20%) và
  Điều 13 (Thuế suất ưu đãi ngành nghề 10%/15%/17%) đều lọt Top-15 -> Reranker đẩy Điều 10
  lên hạng #1 với điểm 10/10!
"""

from __future__ import annotations

import json
import re

from src.config import settings
from src.retrieval.hybrid_retriever import HybridCandidate

RERANKER_SYSTEM_PROMPT = """Bạn là chuyên gia chấm điểm độ liên quan của đoạn văn bản pháp luật Thuế TNDN Việt Nam.
Với 1 CÂU HỎI và danh sách CÁC ĐOẠN LUẬT ứng viên (đánh số 1..N):
- Hãy chấm điểm độ liên quan trực tiếp để trả lời câu hỏi theo thang điểm số thực 0.0 đến 10.0:
  * 9.0 - 10.0: Trả lời trực tiếp câu hỏi (đúng điều khoản, đúng con số/điều kiện).
  * 6.0 - 8.9: Liên quan chặt chẽ, bổ sung chi tiết/hướng dẫn thi hành hoặc ngoại lệ.
  * 3.0 - 5.9: Liên quan gián tiếp cùng chủ đề.
  * 0.0 - 2.9: Không liên quan hoặc sai đối tượng.
- CHỈ trả về JSON hợp lệ theo đúng cấu trúc mảng sau (KHÔNG giải thích thêm ngoài JSON):
[
  {"idx": 1, "score": 9.5, "reason": "Quy định trực tiếp thuế suất 15% cho doanh thu <= 3 tỷ"},
  ...
]
"""


def _parse_rerank_json(raw_text: str) -> list[dict]:
    """Trích xuất an toàn mảng JSON điểm số từ đầu ra LLM (chịu lỗi có code fence)."""
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    # Tìm khối mảng JSON đầu tiên [...]
    match = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


class GeminiListwiseReranker:
    """Reranker 1-shot dùng `gemini-3.5-flash-lite` chấm điểm toàn bộ Top-15 trong 1 request."""

    def __init__(
        self,
        api_key: str = settings.gemini_api_key,
        model: str = settings.lite_model,
    ) -> None:
        from google import genai
        from google.genai import types

        self.model = model
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=45_000),
        )

    def rerank(
        self,
        query: str,
        candidates: list[HybridCandidate],
        top_k: int = settings.rerank_top_k,
    ) -> list[HybridCandidate]:
        """Chấm điểm và xếp hạng lại danh sách `candidates`, trả về Top-K tốt nhất."""
        if not candidates:
            return []
        if len(candidates) <= 1:
            candidates[0].rerank_score = 10.0
            return candidates

        # Cắt gọn mỗi ứng viên ~480 ký tự đủ để đánh giá độ liên quan nhanh & tiết kiệm token
        passages_text = []
        for idx, cand in enumerate(candidates, start=1):
            snippet = cand.text[:480].replace("\n", " ")
            passages_text.append(f"[{idx}] ({cand.metadata.get('citation', cand.chunk_id)}) {snippet}")

        user_prompt = (
            f"CÂU HỎI: {query}\n\n"
            f"CÁC ĐOẠN LUẬT ỨNG VIÊN:\n" + "\n".join(passages_text) + "\n\n"
            f"Hãy trả về mảng JSON chấm điểm cho TẤT CẢ {len(candidates)} đoạn trên:"
        )

        try:
            interaction = self._client.interactions.create(
                model=self.model,
                system_instruction=RERANKER_SYSTEM_PROMPT,
                generation_config={"temperature": 0.0},
                input=user_prompt,
            )
            scored_items = _parse_rerank_json(interaction.output_text or "")
        except Exception:
            # Fallback an toàn: nếu lỗi mạng/API, giữ nguyên thứ tự RRF đã rất tốt
            return candidates[:top_k]

        if not scored_items:
            return candidates[:top_k]

        score_map: dict[int, tuple[float, str]] = {}
        for item in scored_items:
            try:
                idx = int(item["idx"])
                sc = max(0.0, min(10.0, float(item["score"])))
                reason = str(item.get("reason", "")).strip()
                score_map[idx] = (sc, reason)
            except (KeyError, TypeError, ValueError):
                continue

        for idx, cand in enumerate(candidates, start=1):
            if idx in score_map:
                cand.rerank_score, cand.rerank_reason = score_map[idx]
            else:
                cand.rerank_score = 0.0
                cand.rerank_reason = "Không nằm trong nhóm liên quan trực tiếp"

        # Sắp xếp ưu tiên rerank_score giảm dần, nếu bằng điểm thì giữ thứ tự rrf_score
        reranked = sorted(
            candidates,
            key=lambda c: (c.rerank_score if c.rerank_score is not None else -1.0, c.rrf_score),
            reverse=True,
        )
        return reranked[:top_k]
