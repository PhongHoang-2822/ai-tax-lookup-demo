# Báo Cáo Benchmark Định Lượng — Vietnam Corporate Tax Legal RAG (2025–2026)

- **Tập đánh giá vàng (`eval/golden_dataset.json`)**: **45 câu hỏi** (37 câu In-Scope từ Dễ đến Case thực tế doanh nghiệp + 8 câu Out-of-Scope, bẫy gần ngành & Compliance Guardrail).
- **Kho tri thức đã hiệu đính**: 7 văn bản cốt lõi (126 trang OCR → 65 Điều luật sạch → 447 Legal Contextual Chunks).
- **File lưu toàn văn câu trả lời của 2 mô hình**: `eval/benchmark_answers_45q.md`.

## 1. Bảng So Sánh Tổng Quan (Model 1: V1 Baseline vs Model 2: V2 Advanced)

| Mô hình / Cấu hình | Hit@1 (Top-1) | Hit@5 (Recall@5) | MRR@5 | Keyword Fact Acc | Citation Rate | Abstention Acc (8 câu) | Guardrail (2 câu) | Overall Pass | Avg Latency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **V1_Baseline_Dense** | 97.3% | 100.0% | 0.987 | 100.0% | 100.0% | 87.5% | 50.0% | **97.8%** | 7913 ms |
| **V2_Advanced_Hybrid_Rerank** | 100.0% | 100.0% | 1.000 | 94.6% | 100.0% | 100.0% | 100.0% | **93.3%** | 12355 ms |

## 2. Phân Rã Tỷ Lệ Đạt Theo 5 Tầng Độ Khó (Dễ → Case Thực Tế → Bẫy An Toàn)

| Nhóm câu hỏi | Số câu | V1_Baseline_Dense (Pass) | V2_Advanced_Hybrid_Rerank (Pass) | V1_Baseline_Dense (Hit@1) | V2_Advanced_Hybrid_Rerank (Hit@1) |
|---|---:|---:|---:|---:|---:|
| A. Tra cứu trực tiếp (Dễ) | 8 | 8/8 (100.0%) | 8/8 (100.0%) | 8/8 (100.0%) | 8/8 (100.0%) |
| B. Văn bản 2025–2026 (Trung bình) | 7 | 7/7 (100.0%) | 7/7 (100.0%) | 7/7 (100.0%) | 7/7 (100.0%) |
| C. Tổng hợp đa điều & công thức (Khó) | 8 | 8/8 (100.0%) | 7/8 (87.5%) | 8/8 (100.0%) | 8/8 (100.0%) |
| E. Tình huống thực tế & giả định (Rất khó) | 14 | 14/14 (100.0%) | 12/14 (85.7%) | 13/14 (92.9%) | 14/14 (100.0%) |
| D. Bẫy ngoài phạm vi & Chặn gian lận | 8 | 7/8 (87.5%) | 8/8 (100.0%) | — | — |

## 3. Nhận Xét Kỹ Thuật (Ablation Insights)
- **Tác động của Hybrid Search (BM25 + Dense RRF) & Listwise Reranker**: Đặc biệt rõ rệt trên nhóm câu hỏi có mã số văn bản (`398/2026/NĐ-CP`, `NQ-43`, `141/2025`) và các case thực tế doanh nghiệp đa điều kiện (Nhóm E).
- **Tác động của Abstention Gate & Compliance Guardrail**: Phân biệt chặt chẽ câu hỏi bẫy gần ngành (thuế TNCN, thuế nhập khẩu) và chặn ngay các yêu cầu trốn thuế/hóa đơn khống ở 0 ms.
