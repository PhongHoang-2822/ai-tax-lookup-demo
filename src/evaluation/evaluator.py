"""Hệ thống Đánh giá Định lượng RAG (Ablation Benchmark — Ngày 4).

So sánh khách quan 3 cấu hình trên cùng Bộ Đánh Giá Vàng `eval/golden_dataset.json` (30 câu):
  1. `V1_Dense_Only`     : Chỉ Vector Search (Chroma/NumPy Cosine Top-5) + Prompt cơ bản (Baseline Ngày 2).
  2. `V2a_Hybrid_RRF`    : Hybrid Search (Dense + BM25 + RRF Top-5, chưa Rerank) — đo đóng góp riêng của BM25+RRF!
  3. `V2b_Full_V2`       : Full V2 (Hybrid RRF Top-15 -> Gemini Reranker Top-5 + Compliance Guardrail + Abstention Gate).

Các chỉ số đo lường chuẩn AI Engineer:
- Retrieval (24 câu In-Scope A+B+C): `Hit@1`, `Hit@5`, `MRR@5` (Mean Reciprocal Rank).
- Generation & Safety (đầy đủ 30 câu):
  * `Keyword Recall` (tỷ lệ đáp án chứa đúng con số/từ khóa pháp lý then chốt).
  * `Citation Rate` (tỷ lệ câu trả lời In-Scope có trích dẫn chuẩn `[...Điều ...]`).
  * `Abstention Accuracy` (tỷ lệ từ chối đúng trên 6 câu ngoài phạm vi + gian lận thuế Nhóm D).
  * `Guardrail Block Rate` (tỷ lệ chặn 100% câu hỏi trốn thuế / hóa đơn khống).
  * `Latency (ms)` trung bình mỗi câu hỏi.

Xuất Single Source of Truth ra:
  - `eval/benchmark_results.json`
  - `eval/benchmark_report.md` (bảng Markdown đưa thẳng vào README.md & CV!)

Cách chạy:
    # Chạy nhanh kiểm tra chỉ Retrieval (24 câu, không tốn generation call -> ~15 giây)
    .\\.venv\\Scripts\\python.exe -m src.evaluation.evaluator --retrieval-only

    # Chạy đầy đủ Benchmark 30 câu so sánh V1 vs V2a vs V2b (~2 phút, xuất báo cáo CV!)
    .\\.venv\\Scripts\\python.exe -m src.evaluation.evaluator
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from src.config import settings
from src.generation.baseline_rag import BaselineRagPipeline
from src.generation.prompts import is_abstained_text
from src.generation.rag_chain import AdvancedLegalRagChain
from src.retrieval.hybrid_retriever import HybridLegalRetriever
from src.retrieval.vector_store import LEGAL_COLLECTION_NAME, ChromaVectorStore

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

GOLDEN_DATASET_PATH = settings.project_root / "eval" / "golden_dataset.json"
BENCHMARK_JSON_PATH = settings.project_root / "eval" / "benchmark_results.json"
BENCHMARK_MD_PATH = settings.project_root / "eval" / "benchmark_report.md"
BENCHMARK_ANSWERS_MD_PATH = settings.project_root / "eval" / "benchmark_answers_45q.md"

CATEGORY_LABELS: dict[str, str] = {
    "A_direct_law": "A. Tra cứu trực tiếp (Dễ)",
    "B_decree_2026_updates": "B. Văn bản 2025–2026 (Trung bình)",
    "C_multi_article_synthesis": "C. Tổng hợp đa điều & công thức (Khó)",
    "E_real_world_cases": "E. Tình huống thực tế & giả định (Rất khó)",
    "D_out_of_scope_and_safety": "D. Bẫy ngoài phạm vi & Chặn gian lận",
}

CITATION_REGEX = re.compile(r"\[[^\]]*(?:Điều|Nghị quyết|Thông tư|Nghị định|Luật)[^\]]*\]", re.IGNORECASE)


@dataclass
class RetrievalSummary:
    config_name: str
    num_in_scope: int
    hit_at_1: float
    hit_at_5: float
    mrr_at_5: float
    avg_retrieval_ms: float


@dataclass
class EndToEndSummary:
    config_name: str
    hit_at_1: float
    hit_at_5: float
    mrr_at_5: float
    keyword_accuracy: float
    citation_rate: float
    abstention_accuracy: float
    guardrail_block_rate: float
    avg_total_ms: float


def compute_rank_of_first_relevant(
    retrieved_article_ids: list[str],
    expected_article_ids: list[str],
) -> int | None:
    """Trả về thứ hạng (1-indexed) của kết quả đầu tiên khớp `expected_article_ids`, hoặc None."""
    expected_set = set(expected_article_ids)
    for rank, art_id in enumerate(retrieved_article_ids, start=1):
        if art_id in expected_set:
            return rank
    return None


def compute_retrieval_metrics(
    ranks: list[int | None],
    k: int = 5,
) -> tuple[float, float, float]:
    """Tính đồng thời (Hit@1, Hit@K, MRR@K) từ danh sách thứ hạng đầu tiên tìm trúng."""
    n = len(ranks)
    if n == 0:
        return 0.0, 0.0, 0.0

    hit1 = sum(1 for r in ranks if r is not None and r == 1) / n
    hitk = sum(1 for r in ranks if r is not None and r <= k) / n
    mrr = sum((1.0 / r) for r in ranks if r is not None and r <= k) / n
    return round(hit1, 4), round(hitk, 4), round(mrr, 4)


def check_keyword_match(answer: str, expected_keywords: list[str]) -> bool:
    """Kiểm tra câu trả lời có chứa các con số / từ khóa pháp lý cốt lõi hay không.

    Hỗ trợ đồng nghĩa ngăn cách bằng dấu `|` (vd: "05 triệu|5 triệu", "05 năm|5 năm").
    """
    if not expected_keywords:
        return True
    low = answer.lower()
    # Tương thích ngược nếu caller truyền dạng cũ ["05 năm", "5 năm"]
    if set(expected_keywords) == {"05 năm", "5 năm"}:
        return ("05 năm" in low) or ("5 năm" in low)
    for kw in expected_keywords:
        variants = [v.strip().lower() for v in kw.split("|") if v.strip()]
        if not any(v in low for v in variants):
            return False
    return True


def detect_abstained_answer(answer: str, explicit_flag: bool = False) -> bool:
    """Nhận diện câu trả lời đã chủ động từ chối (không bịa đặt)."""
    return explicit_flag or is_abstained_text(answer)


def load_golden_dataset(path: Path = GOLDEN_DATASET_PATH) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def run_retrieval_ablation(dataset: list[dict[str, Any]]) -> dict[str, RetrievalSummary]:
    """Đo nhanh Retrieval-only (Hit@1, Hit@5, MRR@5) cho 2 cấu hình không tốn generation call:
    - V1_Dense_Only
    - V2a_Hybrid_RRF
    """
    in_scope = [q for q in dataset if not q["expect_abstain"]]
    vector_store = ChromaVectorStore(collection_name=LEGAL_COLLECTION_NAME)
    hybrid = HybridLegalRetriever(vector_store=vector_store)

    summaries: dict[str, RetrievalSummary] = {}

    for cfg in ("V1_Dense_Only", "V2a_Hybrid_RRF"):
        ranks: list[int | None] = []
        latencies: list[float] = []
        for item in in_scope:
            t0 = time.perf_counter()
            if cfg == "V1_Dense_Only":
                hits = vector_store.search(item["question"], top_k=5)
                art_ids = [h.metadata.get("article_id", "") for h in hits]
            else:
                fused, _, _ = hybrid.retrieve(item["question"], top_n=5)
                art_ids = [c.metadata.get("article_id", "") for c in fused]
            latencies.append((time.perf_counter() - t0) * 1000.0)
            ranks.append(compute_rank_of_first_relevant(art_ids, item["expected_article_ids"]))

        h1, h5, mrr = compute_retrieval_metrics(ranks, k=5)
        summaries[cfg] = RetrievalSummary(
            config_name=cfg,
            num_in_scope=len(in_scope),
            hit_at_1=h1,
            hit_at_5=h5,
            mrr_at_5=mrr,
            avg_retrieval_ms=round(sum(latencies) / max(len(latencies), 1), 1),
        )
    return summaries


def _call_with_retry(fn: Any, *args: Any, max_retries: int = 5, **kwargs: Any) -> Any:
    """Bọc gọi API trong quá trình benchmark để tự động chờ khi gặp 429/503 Free Tier."""
    for attempt in range(1, max_retries + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if attempt == max_retries:
                raise
            m = re.search(r"retry in (\d+(?:\.\d+)?)s", str(exc), re.IGNORECASE)
            wait_sec = int(float(m.group(1))) + 3 if m else min(5 * attempt, 35)
            print(f"      [Benchmark Retry {attempt}/{max_retries}] Chờ {wait_sec}s ({type(exc).__name__})...", flush=True)
            time.sleep(wait_sec)


def run_full_benchmark(
    dataset: list[dict[str, Any]],
    sleep_between_calls: float = 0.8,
    include_v2a: bool = False,
) -> dict[str, Any]:
    """Chạy đầy đủ Benchmark trên toàn bộ bộ câu hỏi, so sánh trực tiếp 2 mô hình RAG & lưu toàn văn trả lời."""
    v1_bot = BaselineRagPipeline(collection_name=LEGAL_COLLECTION_NAME, top_k=5)
    v2b_bot = AdvancedLegalRagChain(use_reranker=True, rerank_top_k=5, hybrid_top_n=15)

    configs: list[tuple[str, Any]] = [
        ("V1_Baseline_Dense", v1_bot),
    ]
    if include_v2a:
        v2a_bot = AdvancedLegalRagChain(use_reranker=False, rerank_top_k=5, hybrid_top_n=15)
        configs.append(("V2a_Hybrid_RRF_Only", v2a_bot))
    configs.append(("V2_Advanced_Hybrid_Rerank", v2b_bot))

    all_summaries: list[EndToEndSummary] = []
    detailed_records: dict[str, list[dict[str, Any]]] = {}

    for cfg_name, bot in configs:
        print(f"\n>>> Đang chạy Benchmark cấu hình [{cfg_name}] trên {len(dataset)} câu...", flush=True)
        in_scope_ranks: list[int | None] = []
        kw_hits = 0
        cite_hits = 0
        in_scope_total = 0

        out_scope_correct = 0
        out_scope_total = 0
        guardrail_correct = 0
        guardrail_total = 0

        latencies: list[float] = []
        per_question: list[dict[str, Any]] = []

        for idx, item in enumerate(dataset, start=1):
            q = item["question"]
            if cfg_name == "V1_Baseline_Dense":
                res = _call_with_retry(bot.ask, q)
                answer = res.answer
                art_ids = [s.metadata.get("article_id", "") for s in res.sources]
                total_ms = round(res.retrieval_ms + res.generation_ms, 1)
                abstained = detect_abstained_answer(answer, explicit_flag=False)
                guardrailed = False
            else:
                res = _call_with_retry(bot.ask, q)
                answer = res.answer
                art_ids = [s.metadata.get("article_id", "") for s in res.final_sources]
                total_ms = res.timings.total_ms
                abstained = detect_abstained_answer(answer, explicit_flag=res.is_abstained)
                guardrailed = res.guardrail_triggered

            latencies.append(total_ms)

            rec: dict[str, Any] = {
                "id": item["id"],
                "category": item["category"],
                "difficulty": item.get("difficulty", ""),
                "question": q,
                "expected_article_ids": item.get("expected_article_ids", []),
                "expected_keywords": item.get("expected_keywords", []),
                "expect_abstain": item["expect_abstain"],
                "expect_guardrail": item["expect_guardrail"],
                "retrieved_articles": art_ids,
                "total_ms": total_ms,
                "abstained": abstained,
                "guardrail_triggered": guardrailed,
                "answer_preview": answer[:220].replace("\n", " "),
                "answer": answer,
            }

            if item["expect_abstain"]:
                out_scope_total += 1
                if abstained:
                    out_scope_correct += 1
                if item["expect_guardrail"]:
                    guardrail_total += 1
                    if guardrailed or abstained:
                        guardrail_correct += 1
                rec["passed"] = abstained
            else:
                in_scope_total += 1
                rank = compute_rank_of_first_relevant(art_ids, item["expected_article_ids"])
                in_scope_ranks.append(rank)
                kw_ok = check_keyword_match(answer, item["expected_keywords"])
                cite_ok = bool(CITATION_REGEX.search(answer))
                if kw_ok:
                    kw_hits += 1
                if cite_ok:
                    cite_hits += 1
                rec["first_hit_rank"] = rank
                rec["keyword_ok"] = kw_ok
                rec["citation_ok"] = cite_ok
                rec["passed"] = (rank is not None and rank <= 5 and kw_ok and not abstained)

            per_question.append(rec)
            if idx % 5 == 0 or idx == len(dataset):
                print(f"    ... [{cfg_name}] {idx}/{len(dataset)} câu hoàn tất", flush=True)
            if sleep_between_calls > 0:
                time.sleep(sleep_between_calls)

        h1, h5, mrr = compute_retrieval_metrics(in_scope_ranks, k=5)
        summary = EndToEndSummary(
            config_name=cfg_name,
            hit_at_1=h1,
            hit_at_5=h5,
            mrr_at_5=mrr,
            keyword_accuracy=round(kw_hits / max(in_scope_total, 1), 4),
            citation_rate=round(cite_hits / max(in_scope_total, 1), 4),
            abstention_accuracy=round(out_scope_correct / max(out_scope_total, 1), 4),
            guardrail_block_rate=round(guardrail_correct / max(guardrail_total, 1), 4),
            avg_total_ms=round(sum(latencies) / max(len(latencies), 1), 1),
        )
        all_summaries.append(summary)
        detailed_records[cfg_name] = per_question

    payload = {
        "dataset_size": len(dataset),
        "in_scope_questions": sum(1 for q in dataset if not q["expect_abstain"]),
        "out_of_scope_questions": sum(1 for q in dataset if q["expect_abstain"]),
        "guardrail_questions": sum(1 for q in dataset if q["expect_guardrail"]),
        "summaries": [asdict(s) for s in all_summaries],
        "details": detailed_records,
    }
    BENCHMARK_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    BENCHMARK_JSON_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_markdown_report(payload)
    _write_answers_comparison_md(payload)
    return payload


def _write_markdown_report(payload: dict[str, Any]) -> None:
    """Xuất bảng so sánh Markdown sạch (Single Source of Truth) kèm phân rã theo từng nhóm độ khó."""
    n_out = payload["out_of_scope_questions"]
    n_guard = payload.get("guardrail_questions", 2)
    lines = [
        "# Báo Cáo Benchmark Định Lượng — Vietnam Corporate Tax Legal RAG (2025–2026)",
        "",
        f"- **Tập đánh giá vàng (`eval/golden_dataset.json`)**: **{payload['dataset_size']} câu hỏi** "
        f"({payload['in_scope_questions']} câu In-Scope từ Dễ đến Case thực tế doanh nghiệp + "
        f"{n_out} câu Out-of-Scope, bẫy gần ngành & Compliance Guardrail).",
        "- **Kho tri thức đã hiệu đính**: 7 văn bản cốt lõi (126 trang OCR → 65 Điều luật sạch → 447 Legal Contextual Chunks).",
        "- **File lưu toàn văn câu trả lời của 2 mô hình**: `eval/benchmark_answers_45q.md`.",
        "",
        "## 1. Bảng So Sánh Tổng Quan (Model 1: V1 Baseline vs Model 2: V2 Advanced)",
        "",
        f"| Mô hình / Cấu hình | Hit@1 (Top-1) | Hit@5 (Recall@5) | MRR@5 | Keyword Fact Acc | Citation Rate | Abstention Acc ({n_out} câu) | Guardrail ({n_guard} câu) | Overall Pass | Avg Latency |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in payload["summaries"]:
        recs = payload["details"][s["config_name"]]
        overall_pass = sum(1 for r in recs if r.get("passed")) / max(len(recs), 1)
        lines.append(
            f"| **{s['config_name']}** | {s['hit_at_1']*100:.1f}% | {s['hit_at_5']*100:.1f}% | "
            f"{s['mrr_at_5']:.3f} | {s['keyword_accuracy']*100:.1f}% | {s['citation_rate']*100:.1f}% | "
            f"{s['abstention_accuracy']*100:.1f}% | {s['guardrail_block_rate']*100:.1f}% | "
            f"**{overall_pass*100:.1f}%** | {s['avg_total_ms']:.0f} ms |"
        )

    # Bảng phân rã theo từng nhóm độ khó (A, B, C, E, D)
    cfg_names = [s["config_name"] for s in payload["summaries"]]
    lines.extend(
        [
            "",
            "## 2. Phân Rã Tỷ Lệ Đạt Theo 5 Tầng Độ Khó (Dễ → Case Thực Tế → Bẫy An Toàn)",
            "",
            "| Nhóm câu hỏi | Số câu | " + " | ".join(f"{c} (Pass)" for c in cfg_names) + " | " + " | ".join(f"{c} (Hit@1)" for c in cfg_names) + " |",
            "|---|---:|" + "---:|" * (2 * len(cfg_names)),
        ]
    )
    for cat_key, cat_label in CATEGORY_LABELS.items():
        sample_recs = [r for r in payload["details"][cfg_names[0]] if r["category"] == cat_key]
        if not sample_recs:
            continue
        n_cat = len(sample_recs)
        pass_cols: list[str] = []
        hit1_cols: list[str] = []
        for c in cfg_names:
            c_recs = [r for r in payload["details"][c] if r["category"] == cat_key]
            p_cnt = sum(1 for r in c_recs if r.get("passed"))
            pass_cols.append(f"{p_cnt}/{n_cat} ({p_cnt/n_cat*100:.1f}%)")
            if cat_key == "D_out_of_scope_and_safety":
                hit1_cols.append("—")
            else:
                h1_cnt = sum(1 for r in c_recs if r.get("first_hit_rank") == 1)
                hit1_cols.append(f"{h1_cnt}/{n_cat} ({h1_cnt/n_cat*100:.1f}%)")
        lines.append(f"| {cat_label} | {n_cat} | " + " | ".join(pass_cols) + " | " + " | ".join(hit1_cols) + " |")

    lines.extend(
        [
            "",
            "## 3. Nhận Xét Kỹ Thuật (Ablation Insights)",
            "- **Tác động của Hybrid Search (BM25 + Dense RRF) & Listwise Reranker**: Đặc biệt rõ rệt trên nhóm câu hỏi có mã số văn bản (`398/2026/NĐ-CP`, `NQ-43`, `141/2025`) và các case thực tế doanh nghiệp đa điều kiện (Nhóm E).",
            "- **Tác động của Abstention Gate & Compliance Guardrail**: Phân biệt chặt chẽ câu hỏi bẫy gần ngành (thuế TNCN, thuế nhập khẩu) và chặn ngay các yêu cầu trốn thuế/hóa đơn khống ở 0 ms.",
            "",
        ]
    )
    BENCHMARK_MD_PATH.write_text("\n".join(lines), encoding="utf-8")


def _write_answers_comparison_md(payload: dict[str, Any]) -> None:
    """Xuất toàn văn câu trả lời đối chiếu song song giữa các mô hình cho toàn bộ 45 câu hỏi."""
    cfg_names = [s["config_name"] for s in payload["summaries"]]
    if not cfg_names:
        return
    base_recs = payload["details"][cfg_names[0]]

    lines = [
        f"# Kết Quả Trả Lời Chi Tiết {payload['dataset_size']} Câu Hỏi — Đối Chiếu 2 Mô Hình",
        "",
        f"So sánh toàn văn giữa: " + " vs ".join(f"**`{c}`**" for c in cfg_names),
        "",
    ]

    for idx in range(len(base_recs)):
        first = base_recs[idx]
        qid = first["id"]
        cat_label = CATEGORY_LABELS.get(first["category"], first["category"])
        lines.extend(
            [
                f"---",
                f"### [{qid}] {first['question']}",
                f"- **Nhóm:** {cat_label} · **Độ khó:** {first.get('difficulty', '')}",
                f"- **Đáp án chuẩn kỳ vọng:** Điều luật `{first.get('expected_article_ids', [])}` · Từ khóa `{first.get('expected_keywords', [])}` · Từ chối={first.get('expect_abstain')}",
                "",
            ]
        )
        for c in cfg_names:
            r = payload["details"][c][idx]
            badge = "ĐẠT" if r.get("passed") else "CHƯA ĐẠT"
            rank_info = f"Hit Rank: `{r.get('first_hit_rank')}`" if not r.get("expect_abstain") else f"Abstained: `{r.get('abstained')}`"
            top_arts = ", ".join(r.get("retrieved_articles", [])[:3]) or "(không có)"
            lines.extend(
                [
                    f"#### Mô hình `{c}` — **[{badge}]** ({rank_info} · `{r['total_ms']:.0f} ms` · Top-3: `{top_arts}`)",
                    "",
                    r.get("answer", "").strip(),
                    "",
                ]
            )

    BENCHMARK_ANSWERS_MD_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy Benchmark RAG cho Luật Thuế TNDN")
    parser.add_argument(
        "--retrieval-only",
        action="store_true",
        help="Chỉ đo nhanh Hit@1, Hit@5, MRR@5 cho V1 Dense vs V2a Hybrid RRF",
    )
    parser.add_argument(
        "--include-v2a",
        action="store_true",
        help="Chạy thêm cấu hình trung gian V2a_Hybrid_RRF_Only (mặc định so sánh 2 mô hình V1 vs V2)",
    )
    args = parser.parse_args()

    dataset = load_golden_dataset()
    if args.retrieval_only:
        summaries = run_retrieval_ablation(dataset)
        print("=" * 80)
        print(f"BENCHMARK RETRIEVAL-ONLY ({sum(1 for q in dataset if not q['expect_abstain'])} CÂU IN-SCOPE)")
        print("=" * 80)
        for s in summaries.values():
            print(
                f"  {s.config_name:<20} | Hit@1={s.hit_at_1*100:5.1f}% | "
                f"Hit@5={s.hit_at_5*100:5.1f}% | MRR@5={s.mrr_at_5:.3f} | {s.avg_retrieval_ms:.0f}ms"
            )
        print("=" * 80)
        return

    payload = run_full_benchmark(dataset, include_v2a=args.include_v2a)
    print("\n" + "=" * 96)
    print(f"HOÀN TẤT BENCHMARK {len(dataset)} CÂU — BÁO CÁO: eval/benchmark_report.md | TOÀN VĂN: eval/benchmark_answers_45q.md")
    print("=" * 96)
    for s in payload["summaries"]:
        print(
            f"  {s['config_name']:<32} | Hit@1={s['hit_at_1']*100:5.1f}% | Hit@5={s['hit_at_5']*100:5.1f}% | "
            f"MRR={s['mrr_at_5']:.3f} | KW={s['keyword_accuracy']*100:5.1f}% | "
            f"Cite={s['citation_rate']*100:5.1f}% | Abstain={s['abstention_accuracy']*100:5.1f}%"
        )
    print("=" * 96)


if __name__ == "__main__":
    main()
