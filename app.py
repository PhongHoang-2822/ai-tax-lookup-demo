"""Trợ lý Tra cứu Văn bản Thuế TNDN Việt Nam (2025–2026) — Giao diện Pháp chế thuần tiếng Việt.

Chạy cục bộ:
    .\\.venv\\Scripts\\python.exe -m uvicorn app:fastapi_app --host 127.0.0.1 --port 7860
Truy cập:
    http://127.0.0.1:7860
"""

from __future__ import annotations

import html
import os
from datetime import datetime
from typing import Any

import gradio as gr

from src.api.server import append_feedback, fastapi_app as base_api_app, get_rag_chain
from src.config import get_catalog, settings
from src.generation.rag_chain import AdvancedRagResponse
from src.retrieval.legal_catalog import (
    filter_articles,
    format_legal_article_markdown,
    get_category_choices_with_counts,
)

CSS_PATH = settings.project_root / "assets" / "editorial.css"

EDITORIAL_HEAD = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700'
    '&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">'
)

EDITORIAL_THEME = gr.themes.Base(
    primary_hue="emerald",
    neutral_hue="stone",
    radius_size="sm",
)

DOC_FILTER_CHOICES: list[tuple[str, str]] = [("Tất cả 7 văn bản", "")] + [
    (f"{spec.doc_type} {spec.doc_number}", spec.doc_id)
    for spec in get_catalog(include_extended=False)
]

MODE_HIGH_PRECISION = "Chính xác cao"
MODE_FAST = "Nhanh"

EXAMPLE_QUESTIONS: list[str] = [
    "Thù lao trả cho thành viên HĐQT không trực tiếp tham gia điều hành có được trừ chi phí không?",
    "Giao dịch từ 05 triệu đồng trở lên phải đáp ứng điều kiện thanh toán gì để được trừ chi phí?",
    "Tiền phạt vi phạm hợp đồng và phạt vi phạm hành chính khác nhau thế nào khi tính thuế TNDN?",
    "Công ty có quan hệ liên kết có được áp dụng thuế suất 15% hoặc 17% không?",
]


def _render_citations_html(res: AdvancedRagResponse | None) -> str:
    if res is None:
        return (
            "<div style='color:#5C5954;font-size:0.86rem;line-height:1.55;'>"
            "Căn cứ pháp lý trích dẫn sẽ hiển thị tại đây sau mỗi lượt tra cứu."
            "</div>"
        )
    if res.guardrail_triggered:
        return (
            "<div class='citation-card' style='border-left-color:#991B1B;'>"
            "<div class='citation-title'>Từ chối yêu cầu không hợp pháp</div>"
            "<div class='citation-excerpt'>Hệ thống chỉ hỗ trợ tra cứu quy định và phương án tối ưu thuế hợp pháp.</div>"
            "</div>"
        )
    if res.is_abstained or not res.final_sources:
        return (
            "<div class='citation-card' style='border-left-color:#B45309;'>"
            "<div class='citation-title'>Ngoài phạm vi kho văn bản</div>"
            "<div class='citation-excerpt'>Không tìm thấy điều khoản phù hợp trong 7 văn bản Thuế TNDN hiện có.</div>"
            "</div>"
        )

    cards: list[str] = []
    seen: set[str] = set()
    shown = 0
    for src in res.final_sources:
        cite = str(src.metadata.get("citation", src.chunk_id))
        title = str(src.metadata.get("article_title", ""))
        key = f"{cite}|{title}"
        if key in seen:
            continue
        seen.add(key)
        shown += 1
        chapter = html.escape(str(src.metadata.get("chapter", "")))
        excerpt = html.escape(src.text[:320]).replace("\n", "<br>")
        cards.append(
            f"<div class='citation-card'>"
            f"<div class='citation-title'>{shown}. {html.escape(cite)}</div>"
            f"<div class='citation-meta'>{html.escape(title)} · {chapter}</div>"
            f"<div class='citation-excerpt'>{excerpt}...</div>"
            f"</div>"
        )
    return "".join(cards)


def _extract_history_pairs(messages: list[dict[str, Any]]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    pending_user: str | None = None
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, list):
            content = " ".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
        text = str(content)
        if msg.get("role") == "user":
            pending_user = text
        elif msg.get("role") == "assistant" and pending_user is not None:
            pairs.append((pending_user, text))
            pending_user = None
    return pairs


def _format_article_detail(article: dict[str, Any] | None) -> str:
    if not article:
        return "*Chọn một điều luật ở danh sách bên trái để đọc toàn văn.*"
    formatted_body = format_legal_article_markdown(article["text"])
    return (
        f"### {article['citation']} — {article['article_title']}\n"
        f"**Hạng mục:** {article['legal_category']} · **Chương:** {article['chapter']}\n\n"
        f"---\n\n"
        f"{formatted_body}"
    )


def _articles_to_table_rows(articles: list[dict[str, Any]]) -> list[list[str]]:
    return [
        [
            a["legal_category"],
            f"{a['doc_type']} {a['doc_number']}",
            f"Điều {a['article_number']}",
            a["article_title"][:48],
        ]
        for a in articles
    ]


def _query_logs_to_rows(logs: list[dict[str, str]]) -> list[list[str]]:
    return [
        [
            item["time"],
            item["question"][:65],
            item["mode"],
            item["status"],
            item["citations"][:50],
            item["duration"],
        ]
        for item in logs
    ]


def _format_log_detail(item: dict[str, str] | None) -> str:
    if not item:
        return "*Chọn một dòng trong bảng lịch sử để xem lại toàn bộ nội dung trả lời và căn cứ.*"
    return (
        f"### {item['question']}\n"
        f"**Thời điểm:** {item['time']} · **Chế độ:** {item['mode']} · "
        f"**Trạng thái:** {item['status']} · **Thời gian xử lý:** {item['duration']}\n\n"
        f"---\n\n"
        f"{item['answer']}\n\n"
        f"**Căn cứ đối chiếu:** {item['citations']}"
    )


def build_gradio_app() -> gr.Blocks:
    empty_citations = _render_citations_html(None)
    initial_articles = filter_articles()
    category_choices = get_category_choices_with_counts()

    with gr.Blocks(title="Trợ lý Tra cứu Văn bản Thuế TNDN (2025–2026)", analytics_enabled=False) as demo:
        last_response_state = gr.State(value=None)
        filtered_articles_state = gr.State(value=initial_articles)
        query_history_state = gr.State(value=[])

        gr.HTML(
            "<div class='app-masthead'>"
            "<h1>Trợ lý Tra cứu Văn bản Thuế Thu nhập Doanh nghiệp (2025–2026)</h1>"
            "<p>"
            "<span class='code-badge'>Luật 67/2025/QH15</span> "
            "<span class='code-badge'>NĐ 320/2025/NĐ-CP</span> "
            "<span class='code-badge'>NĐ 398/2026/NĐ-CP</span> "
            "<span class='code-badge'>NĐ 245/2025</span> "
            "<span class='code-badge'>NĐ 141/2025</span> "
            "<span class='code-badge'>TT 97/2025</span> "
            "<span class='code-badge'>NQ-43</span>"
            "</p></div>"
        )

        with gr.Tabs():
            # -------------------- TAB 1: HỎI ĐÁP PHÁP LÝ --------------------
            with gr.Tab("Hỏi đáp pháp lý"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=7):
                        chatbot = gr.Chatbot(
                            label="Hội thoại tra cứu",
                            show_label=False,
                            height=470,
                            placeholder=(
                                "<strong>Nhập câu hỏi nghiệp vụ Thuế TNDN (2025–2026)</strong><br>"
                                "Hỗ trợ tra cứu thuế suất, chi phí được trừ, ưu đãi miễn giảm, chuyển lỗ và đối chiếu điều khoản."
                            ),
                        )
                        with gr.Row():
                            msg_input = gr.Textbox(
                                placeholder="Nhập câu hỏi pháp luật thuế TNDN...",
                                show_label=False,
                                scale=8,
                                lines=1,
                                autofocus=True,
                            )
                            send_btn = gr.Button("Tra cứu", variant="primary", scale=2)
                            clear_btn = gr.Button("Làm mới", variant="secondary", scale=2)

                        gr.Examples(
                            examples=[[q] for q in EXAMPLE_QUESTIONS],
                            inputs=[msg_input],
                            label="Gợi ý nhanh cho Pháp chế",
                        )

                    with gr.Column(scale=3):
                        with gr.Group(elem_classes=["surface-panel"]):
                            mode_radio = gr.Radio(
                                choices=[MODE_HIGH_PRECISION, MODE_FAST],
                                value=MODE_HIGH_PRECISION,
                                label="Chế độ trả lời",
                            )
                            doc_dropdown = gr.Dropdown(
                                choices=DOC_FILTER_CHOICES,
                                value="",
                                label="Văn bản áp dụng",
                            )

                        gr.Markdown("### Căn cứ pháp lý")
                        citations_html = gr.HTML(value=empty_citations)

                        with gr.Row():
                            btn_helpful = gr.Button("Hữu ích", variant="secondary", size="sm")
                            btn_inaccurate = gr.Button("Cần kiểm tra", variant="secondary", size="sm")
                        feedback_status = gr.Markdown("")

            # -------------------- TAB 2: TRA CỨU THEO HẠNG MỤC --------------------
            with gr.Tab("Tra cứu theo Hạng mục"):
                # Bộ lọc trực quan dạng thanh chọn nhanh tất cả Hạng mục kèm số lượng điều luật
                cat_radio = gr.Radio(
                    choices=category_choices,
                    value="Tất cả",
                    label="Chọn nhanh theo Hạng mục pháp chế",
                )
                with gr.Row():
                    browse_doc_dropdown = gr.Dropdown(
                        choices=DOC_FILTER_CHOICES,
                        value="",
                        label="Lọc theo văn bản",
                        scale=4,
                    )
                    keyword_input = gr.Textbox(
                        placeholder="Nhập từ khóa tìm nhanh (vd: 15%, 05 triệu, 30%, chuyển lỗ, lao động nữ)...",
                        label="Tìm từ khóa trong điều luật",
                        scale=7,
                    )
                    browse_reset_btn = gr.Button("Đặt lại bộ lọc", variant="secondary", scale=2)

                browse_count_md = gr.Markdown(f"Hiển thị **{len(initial_articles)}** điều luật.")

                with gr.Row(equal_height=False):
                    with gr.Column(scale=6):
                        articles_table = gr.Dataframe(
                            value=_articles_to_table_rows(initial_articles),
                            headers=["Hạng mục", "Văn bản", "Điều", "Tiêu đề"],
                            datatype=["str", "str", "str", "str"],
                            interactive=False,
                            wrap=True,
                            max_height=500,
                        )
                    with gr.Column(scale=5):
                        with gr.Group(elem_classes=["surface-panel"]):
                            article_detail_md = gr.Markdown(
                                value=_format_article_detail(initial_articles[0] if initial_articles else None)
                            )

            # -------------------- TAB 3: LỊCH SỬ TRA CỨU --------------------
            with gr.Tab("Lịch sử tra cứu"):
                with gr.Row():
                    gr.Markdown("### Danh sách câu hỏi đã tra cứu trong phiên làm việc")
                    clear_log_btn = gr.Button("Xóa lịch sử", variant="secondary", scale=1)

                history_table = gr.Dataframe(
                    value=[],
                    headers=["Thời điểm", "Câu hỏi", "Chế độ", "Trạng thái", "Căn cứ chính", "Thời gian"],
                    datatype=["str", "str", "str", "str", "str", "str"],
                    interactive=False,
                    wrap=True,
                    max_height=280,
                )
                with gr.Group(elem_classes=["surface-panel"]):
                    history_detail_md = gr.Markdown(value=_format_log_detail(None))

        gr.HTML(
            "<div class='legal-footer'>"
            "<span>Thông tin mang tính tham khảo nội bộ; vui lòng đối chiếu văn bản gốc tại vbpl.vn và chinhphu.vn.</span>"
            "<span>Cơ sở dữ liệu Thuế TNDN 2025–2026 · 7 văn bản · 67 Điều luật</span>"
            "</div>"
        )

        # -------------------- SỰ KIỆN TAB 1: HỎI ĐÁP PHÁP LÝ --------------------
        def handle_chat_stream(
            user_message: str,
            chat_history: list[dict[str, Any]],
            mode_label: str,
            doc_filter: str,
            query_logs: list[dict[str, str]],
        ):
            text = (user_message or "").strip()
            if not text:
                yield chat_history, "", empty_citations, None, "", query_logs, _query_logs_to_rows(query_logs)
                return

            history_pairs = _extract_history_pairs(chat_history)
            updated = list(chat_history) + [
                {"role": "user", "content": text},
                {"role": "assistant", "content": "Đang tra cứu căn cứ pháp lý..."},
            ]
            yield updated, "", empty_citations, None, "", query_logs, _query_logs_to_rows(query_logs)

            chain = get_rag_chain()
            use_reranker = mode_label == MODE_HIGH_PRECISION
            try:
                for partial_text, maybe_final in chain.ask_stream(
                    question=text,
                    history=history_pairs,
                    doc_id_filter=doc_filter or None,
                    use_reranker=use_reranker,
                ):
                    updated[-1] = {"role": "assistant", "content": partial_text}
                    if maybe_final is not None:
                        cites_html = _render_citations_html(maybe_final)

                        if maybe_final.guardrail_triggered:
                            status_label = "Đã từ chối"
                        elif maybe_final.is_abstained:
                            status_label = "Ngoài phạm vi"
                        else:
                            status_label = "Có căn cứ"

                        unique_cites = list(
                            dict.fromkeys(
                                str(s.metadata.get("citation", ""))
                                for s in maybe_final.final_sources
                                if s.metadata.get("citation")
                            )
                        )
                        cites_summary = "; ".join(unique_cites[:3]) if unique_cites else "Không áp dụng"
                        duration_str = f"{maybe_final.timings.total_ms / 1000.0:.1f} giây"

                        new_entry = {
                            "time": datetime.now().strftime("%H:%M:%S"),
                            "question": maybe_final.original_query,
                            "mode": mode_label,
                            "status": status_label,
                            "citations": cites_summary,
                            "duration": duration_str,
                            "answer": maybe_final.answer,
                        }
                        new_logs = [new_entry] + list(query_logs)
                        yield updated, "", cites_html, maybe_final, "", new_logs, _query_logs_to_rows(new_logs)
                    else:
                        yield updated, "", empty_citations, None, "", query_logs, _query_logs_to_rows(query_logs)
            except Exception as exc:
                updated[-1] = {"role": "assistant", "content": f"Lỗi kết nối hệ thống: `{exc}`. Vui lòng thử lại."}
                yield updated, "", empty_citations, None, "", query_logs, _query_logs_to_rows(query_logs)

        def handle_clear_chat():
            return [], "", empty_citations, None, ""

        def handle_feedback(rating: str, res: AdvancedRagResponse | None, mode_label: str) -> str:
            if res is None:
                return "*Hãy đặt câu hỏi trước khi đánh giá.*"
            append_feedback(
                {
                    "question": res.original_query,
                    "answer": res.answer[:1000],
                    "rating": rating,
                    "mode": "high_precision_rerank" if mode_label == MODE_HIGH_PRECISION else "fast_hybrid_rrf",
                }
            )
            return "*Đã ghi nhận đánh giá.*"

        chat_inputs = [msg_input, chatbot, mode_radio, doc_dropdown, query_history_state]
        chat_outputs = [
            chatbot,
            msg_input,
            citations_html,
            last_response_state,
            feedback_status,
            query_history_state,
            history_table,
        ]

        send_btn.click(handle_chat_stream, inputs=chat_inputs, outputs=chat_outputs)
        msg_input.submit(handle_chat_stream, inputs=chat_inputs, outputs=chat_outputs)
        clear_btn.click(handle_clear_chat, inputs=[], outputs=[chatbot, msg_input, citations_html, last_response_state, feedback_status])
        btn_helpful.click(lambda r, m: handle_feedback("helpful", r, m), inputs=[last_response_state, mode_radio], outputs=[feedback_status])
        btn_inaccurate.click(lambda r, m: handle_feedback("inaccurate", r, m), inputs=[last_response_state, mode_radio], outputs=[feedback_status])

        # -------------------- SỰ KIỆN TAB 2: TRA CỨU THEO HẠNG MỤC --------------------
        def handle_browse_filter(category: str, doc_id: str, keyword: str):
            matched = filter_articles(category=category, doc_id=doc_id, keyword=keyword)
            rows = _articles_to_table_rows(matched)
            count_text = f"Hiển thị **{len(matched)}** điều luật."
            first_detail = _format_article_detail(matched[0] if matched else None)
            return matched, rows, count_text, first_detail

        def handle_reset_browse():
            matched = filter_articles()
            return (
                "Tất cả",
                "",
                "",
                matched,
                _articles_to_table_rows(matched),
                f"Hiển thị **{len(matched)}** điều luật.",
                _format_article_detail(matched[0] if matched else None),
            )

        def handle_select_article(evt: gr.SelectData, current_articles: list[dict[str, Any]]) -> str:
            if not current_articles or evt.index is None:
                return _format_article_detail(None)
            row_idx = evt.index[0] if isinstance(evt.index, (list, tuple)) else int(evt.index)
            if 0 <= row_idx < len(current_articles):
                return _format_article_detail(current_articles[row_idx])
            return _format_article_detail(None)

        browse_inputs = [cat_radio, browse_doc_dropdown, keyword_input]
        browse_outputs = [filtered_articles_state, articles_table, browse_count_md, article_detail_md]

        cat_radio.change(handle_browse_filter, inputs=browse_inputs, outputs=browse_outputs)
        browse_doc_dropdown.change(handle_browse_filter, inputs=browse_inputs, outputs=browse_outputs)
        keyword_input.change(handle_browse_filter, inputs=browse_inputs, outputs=browse_outputs)
        browse_reset_btn.click(
            handle_reset_browse,
            inputs=[],
            outputs=[cat_radio, browse_doc_dropdown, keyword_input, filtered_articles_state, articles_table, browse_count_md, article_detail_md],
        )
        articles_table.select(handle_select_article, inputs=[filtered_articles_state], outputs=[article_detail_md])

        # -------------------- SỰ KIỆN TAB 3: LỊCH SỬ TRA CỨU --------------------
        def handle_select_history(evt: gr.SelectData, logs: list[dict[str, str]]) -> str:
            if not logs or evt.index is None:
                return _format_log_detail(None)
            row_idx = evt.index[0] if isinstance(evt.index, (list, tuple)) else int(evt.index)
            if 0 <= row_idx < len(logs):
                return _format_log_detail(logs[row_idx])
            return _format_log_detail(None)

        def handle_clear_logs():
            return [], [], _format_log_detail(None)

        history_table.select(handle_select_history, inputs=[query_history_state], outputs=[history_detail_md])
        clear_log_btn.click(handle_clear_logs, inputs=[], outputs=[query_history_state, history_table, history_detail_md])

        gr.HTML(
            "<div style='margin-top:20px;padding-top:12px;border-top:1px solid #E2DDD5;"
            "color:#6B6760;font-size:0.8rem;line-height:1.5;text-align:center;'>"
            "Công cụ hỗ trợ tra cứu và đối chiếu văn bản quy phạm pháp luật phục vụ mục đích tham khảo, nghiên cứu; "
            "không thay thế ý kiến tư vấn pháp lý hoặc văn bản hướng dẫn chính thức của cơ quan nhà nước có thẩm quyền."
            "</div>"
        )

    return demo


gradio_demo = build_gradio_app()
fastapi_app = gr.mount_gradio_app(
    base_api_app,
    gradio_demo,
    path="/",
    theme=EDITORIAL_THEME,
    css_paths=[str(CSS_PATH)],
    head=EDITORIAL_HEAD,
)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "7860"))
    uvicorn.run("app:fastapi_app", host="127.0.0.1", port=port, reload=False)
