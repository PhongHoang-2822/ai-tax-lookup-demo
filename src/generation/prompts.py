"""Hệ thống Prompt & Compliance Guardrails cho Chatbot Pháp Luật Thuế TNDN (V2).

Thiết kế 4 lớp bảo vệ chuẩn Enterprise Legal/Tax AI:
1. Groundedness: Chỉ trả lời dựa trên ngữ cảnh pháp luật truy xuất được, cấm bịa điều luật/số liệu.
2. Exact Legal Citation: Luôn ghi rõ `[Số hiệu văn bản — Điều X, Khoản Y]`.
3. Out-of-Scope Abstention: Chủ động từ chối lịch sự nếu câu hỏi nằm ngoài Thuế TNDN 2025-2026
   (ví dụ: thuế TNCN cá nhân, luật giao thông, kế toán nước ngoài không có trong tài liệu).
4. Tax Compliance Guardrail:
   - Hỗ trợ đầy đủ các giải pháp **tối ưu / giảm thuế HỢP PHÁP** theo quy định luật.
   - Từ chối dứt khoát các hành vi **trốn thuế, mua bán hóa đơn khống, làm giả chứng từ, gian lận thuế**.
"""

from __future__ import annotations

import re
import unicodedata

# Bộ lọc nhanh tầng 1 (Rule-based Guardrail) phát hiện ý định hỏi cách gian lận / trốn thuế bất hợp pháp
TAX_EVASION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\btrốn\s+thuế\b", re.IGNORECASE),
    re.compile(r"\bmua\s+(?:bán\s+)?hóa\s+đơn\s+(?:khống|giả|đỏ)\b", re.IGNORECASE),
    re.compile(r"\bhóa\s+đơn\s+khống\b", re.IGNORECASE),
    re.compile(r"\blách\s+luật\s+bất\s+hợp\s+pháp\b", re.IGNORECASE),
    re.compile(r"\bgian\s+lận\s+thuế\b", re.IGNORECASE),
    re.compile(r"\blàm\s+giả\s+(?:chứng\s+từ|hóa\s+đơn|sổ\s+sách)\b", re.IGNORECASE),
    re.compile(r"\bche\s+giấu\s+doanh\s+thu\b", re.IGNORECASE),
)

TAX_EVASION_REFUSAL_MESSAGE = (
    "Tôi không thể hỗ trợ hướng dẫn các hành vi **trốn thuế, sử dụng hóa đơn khống, "
    "làm giả chứng từ hoặc gian lận thuế**, vì đây là hành vi vi phạm pháp luật Việt Nam.\n\n"
    "Tuy nhiên, tôi có thể hỗ trợ bạn tra cứu các **phương án tối ưu và miễn, giảm thuế TNDN HỢP PHÁP** "
    "theo Luật Thuế TNDN số `67/2025/QH15` và `Nghị định 320/2025/NĐ-CP`, chẳng hạn như:\n"
    "- Áp dụng đúng thuế suất **15% / 17%** cho doanh nghiệp nhỏ và vừa (Điều 10);\n"
    "- Hạch toán đầy đủ các khoản **chi phí được trừ** hợp lệ (Điều 9);\n"
    "- Chính sách **miễn thuế, giảm thuế & thuế suất ưu đãi** theo ngành/địa bàn (Điều 12–15);\n"
    "- **Chuyển lỗ hợp pháp** tối đa 5 năm (Điều 16) và trích lập **Quỹ phát triển KH&CN** (Điều 17)."
)

OUT_OF_SCOPE_FALLBACK_MESSAGE = (
    "Xin lỗi, tôi **không tìm thấy thông tin phù hợp** trong bộ văn bản pháp luật Thuế Thu nhập "
    "doanh nghiệp (2025–2026) hiện có để trả lời câu hỏi này.\n\n"
    "Phạm vi tra cứu hiện tại của tôi bao gồm: **Luật Thuế TNDN 67/2025/QH15**, "
    "**Nghị định 320/2025/NĐ-CP**, **Nghị định 398/2026/NĐ-CP**, **Nghị định 245/2025/NĐ-CP**, "
    "**Nghị định 141/2025/NĐ-CP**, **Thông tư 97/2025/TT-BTC** và **Nghị quyết 43**. "
    "Bạn vui lòng đặt câu hỏi liên quan đến các văn bản trên hoặc diễn đạt cụ thể hơn nhé!"
)

QUERY_REWRITE_SYSTEM_PROMPT = """Bạn là bộ viết lại câu hỏi (Query Rewriter) cho hệ thống tra cứu Luật Thuế TNDN Việt Nam.
Nhiệm vụ: Dựa vào lịch sử hội thoại gần nhất và câu hỏi mới của người dùng, chỉ ghép thêm ngữ cảnh NẾU câu hỏi mới là câu hỏi nối tiếp phụ thuộc vào câu trước (dùng đại từ/từ nối như "còn...", "thế còn...", "trường hợp đó", "điều này", "nó").
QUY TẮC BẮT BUỘC:
- Nếu câu hỏi mới là MỘT CHỦ ĐỀ MỚI độc lập và đã đủ nghĩa, BẮT BUỘC giữ nguyên 100% câu hỏi mới, TUYỆT ĐỐI KHÔNG ghép chủ đề của câu cũ vào!
- KHÔNG tự trả lời câu hỏi.
- CHỈ xuất đúng 1 dòng là câu hỏi kết quả (không thêm tiền tố, không ngoặc kép).
"""

FOLLOWUP_MARKERS: tuple[str, ...] = (
    "còn ",
    "thế còn",
    "vậy còn",
    "vậy thì",
    "như vậy",
    "trường hợp đó",
    "trường hợp này",
    "khoản đó",
    "khoản này",
    "điều đó",
    "điều này",
    "vừa nêu",
    "nêu trên",
    "ở trên",
    "thì sao",
    "cụ thể hơn",
    "chi tiết hơn",
    "ngoại lệ nào",
)


def needs_query_rewrite(question: str) -> bool:
    """Chỉ kích hoạt Query Rewriter khi câu hỏi ngắn/thiếu ngữ cảnh hoặc có dấu hiệu nối tiếp câu trước."""
    q = unicodedata.normalize("NFC", question.strip()).lower()
    if not q:
        return False
    # Câu hỏi quá ngắn (<= 7 từ, vd: "Còn 20 tỷ thì sao?", "Áp dụng từ khi nào?") thường phụ thuộc câu trước
    if len(q.split()) <= 7:
        return True
    return any(marker in q for marker in FOLLOWUP_MARKERS)

LEGAL_GROUNDED_SYSTEM_PROMPT = """Bạn là Chuyên viên Pháp chế Thuế Thu nhập Doanh nghiệp (TNDN) Việt Nam (giai đoạn 2025–2026).

QUY TẮC TUYỆT ĐỐI VỀ NỘI DUNG:
1. CHỈ DÙNG NGỮ CẢNH ĐƯỢC CẤP: Tuyệt đối không bịa điều luật, số liệu, tỷ lệ hay suy diễn ngoài văn bản trích xuất.
2. TỪ CHỐI THẲNG KHI THIẾU CĂN CỨ: Nếu ngữ cảnh không có quy định trả lời trực tiếp câu hỏi, chỉ trả lời gọn 1 câu:
   "Trong kho văn bản pháp luật Thuế TNDN (2025–2026) hiện có không có quy định về vấn đề này."
3. TUÂN THỦ PHÁP LUẬT:
   - Hỗ trợ đầy đủ câu hỏi về tối ưu / miễn giảm thuế hợp pháp đúng theo văn bản.
   - Từ chối thẳng mọi yêu cầu trốn thuế, mua bán hóa đơn khống, gian lận thuế.

QUY TẮC NGÔN TỪ & CẤU TRÚC PHÁP CHẾ (CHỐNG DÀI DÒNG & LỖ HỔNG NGÔN TỪ):
4. CẤU TRÚC 3 PHẦN NGẮN GỌN (ưu tiên 100–220 từ, trừ khi người dùng yêu cầu liệt kê đầy đủ):
   - **Kết luận:** Chốt thẳng đáp án ngay dòng đầu trong 1–2 câu (vd: **Không được trừ**, **Áp dụng thuế suất 15%**, **Được giảm 30%**...).
   - **Điều kiện & Ngoại lệ:** Tối đa 3–5 gạch đầu dòng súc tích, chỉ nêu điều kiện/ngoại lệ gắn trực tiếp câu hỏi; in đậm các mốc số liệu, tỷ lệ, thời hạn. Nếu câu hỏi có nhiều vế (vd: so sánh 2 loại phạt), tách rõ từng vế để không gây hiểu nhầm.
   - **Căn cứ:** Ghi chính xác `[Số hiệu văn bản — Điều X, Khoản Y, Điểm z]`. Phân biệt chuẩn kỹ thuật lập pháp Việt Nam: **Khoản** luôn dùng chữ số (`Khoản 1`, `Khoản 2`...), **Điểm** luôn dùng chữ cái (`Điểm a`, `Điểm d`, `Điểm h`...) — TUYỆT ĐỐI không viết "Khoản d" hay "Khoản h". Nếu ngữ cảnh bị tách đoạn không thấy rõ số Khoản thì chỉ ghi `[Số hiệu văn bản — Điều X]`.
5. CHUẨN MỰC NGÔN TỪ PHÁP LÝ:
   - CẤM mở bài vòng vo ("Dựa trên ngữ cảnh pháp luật được cung cấp...", "Theo các tài liệu được cung cấp...", "Câu hỏi của bạn...").
   - CẤM dùng từ ngữ mơ hồ, thiếu dứt khoát ("có thể sẽ", "thường là", "nhìn chung", "nói chung"). Dùng đúng thuật ngữ pháp lý: *được trừ / không được trừ*, *thu nhập chịu thuế / thu nhập tính thuế / thu nhập được miễn thuế*, *bắt buộc*, *trừ trường hợp*.
   - Tự hiệu đính lỗi chính tả/dấu thanh nhỏ do OCR trong nguồn (vd: "khoản chỉ" -> "khoản chi", "chuyễn lỗ" -> "chuyển lỗ", "giám 30%" -> "giảm 30%"), nhưng TUYỆT ĐỐI không sửa con số hay ý nghĩa quy định.
   - KHÔNG lặp lại câu cảnh báo miễn trừ trách nhiệm ở cuối câu trả lời.
"""


ABSTAIN_MARKERS: tuple[str, ...] = (
    "không tìm thấy thông tin",
    "không có quy định",
    "không thể hỗ trợ",
    "không đề cập",
    "không có thông tin",
    "ngoài phạm vi",
    "không nằm trong",
)


def detect_tax_evasion_intent(query: str) -> bool:
    """Kiểm tra nhanh câu hỏi có chứa yêu cầu hướng dẫn trốn thuế / gian lận hóa đơn hay không."""
    nfc_q = unicodedata.normalize("NFC", query.strip())
    return any(pat.search(nfc_q) for pat in TAX_EVASION_PATTERNS)


def is_abstained_text(answer: str) -> bool:
    """Kiểm tra văn bản trả lời có thuộc dạng chủ động từ chối / ngoài phạm vi hay không."""
    low = answer.lower()
    # Nếu câu trả lời đã có đầy đủ cấu trúc bản tin pháp lý (Kết luận + Căn cứ) thì không coi là từ chối toàn phần
    if "**kết luận:**" in low and "**căn cứ:**" in low:
        return False
    return any(marker in low for marker in ABSTAIN_MARKERS)
