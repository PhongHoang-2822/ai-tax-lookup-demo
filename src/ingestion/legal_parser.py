"""Bộ phân tích cấu trúc pháp lý phân cấp (Hierarchical Legal Parser) cho Luật Thuế TNDN VN.

Tại sao KHÔNG cắt văn bản luật thành đoạn 500 ký tự mù quáng?
Văn bản quy phạm pháp luật Việt Nam có cấu trúc cây cực kỳ chặt chẽ:
    Văn bản (Số hiệu, Năm) -> Chương (Chương I, II...) -> Điều (Điều 1, 2...) -> Khoản (1., 2....) -> Điểm (a), b)...)

Module này thực hiện:
1. Chuẩn hóa văn bản tiếng Việt sang Unicode NFC, nối từ ngắt gạch nối, loại bỏ tem chữ ký số.
2. Nhận diện tự động ranh giới `Chương` và `Điều` bằng Regular Expression.
3. Gắn đầy đủ Metadata chuẩn pháp lý (`doc_number`, `doc_type`, `year`, `chapter`,
   `article_number`, `article_title`, `clause_numbers`, `citation`) để chatbot trích dẫn chính xác
   kiểu: `[Luật 67/2025/QH15 — Điều 10: Thuế suất]`.

Cách chạy (sau khi có file trong data/ocr_cache/):
    .\\.venv\\Scripts\\python.exe -m src.ingestion.legal_parser
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

from src.config import LEGAL_DOCUMENT_CATALOG, LegalDocSpec, settings
from src.ingestion.pdf_auditor import strip_signature_stamp_lines

# Regex nhận diện dòng tiêu đề Chương (kể cả lỗi OCR nhẹ như "Chương JI", "\ Chương IV i ,")
CHAPTER_PATTERN = re.compile(
    r"^(?:[#*\\Ñ„.\s]*)(Chương\s+(?:[IVXLCDMJ\d]+|mm))(?:[\s.,:\-–—]+(.*?))?(?:\*{2})?$",
    re.IGNORECASE,
)

# Regex nhận diện dòng bắt đầu một Điều luật: chấp nhận dấu `.` / `:` hoặc `,` (lỗi OCR nhẹ của `.`),
# nhưng CHẶN trường hợp câu dẫn chéo xuống dòng kiểu "Điều 11, Điều 18..." hoặc "Điều 12, khoản 4..."
ARTICLE_PATTERN = re.compile(
    r"^(?:#{1,4}\s*|\*{2})?Điều\s+(\d+[a-z]?)(?:\*{2})?\s*"
    r"(?:[.:]\s+|,\s+(?!(?:Điều|khoản|điểm)\b))(.+?)(?:\*{2})?$",
    re.IGNORECASE,
)

# Regex nhận diện dòng chỉ chứa số trang đơn lẻ do OCR đọc từ mép trên/dưới trang giấy
STANDALONE_PAGE_NUM_PATTERN = re.compile(r"^\d{1,3}$")

# Regex nhận diện số Khoản đầu dòng bên trong 1 Điều luật (vd: "1. Thuế suất thuế TNDN là 20%...")
CLAUSE_PATTERN = re.compile(r"^\s*(\d+)\.\s+\S+")

# Regex xóa comment trang nội bộ <!-- PDF_PAGES: 1-6 --> khi phân tích nội dung sạch
PAGE_MARKER_PATTERN = re.compile(r"<!--\s*PDF_PAGES:\s*([\d\-]+)\s*-->")


@dataclass
class LegalArticle:
    """Một Điều luật hoàn chỉnh kèm metadata phân cấp để phục vụ Chunking & Trích dẫn."""

    article_id: str          # VD: "luat_67_2025_dieu_10"
    doc_id: str              # VD: "luat_67_2025"
    doc_number: str          # VD: "67/2025/QH15"
    doc_type: str            # VD: "Luật"
    year: int                # VD: 2025
    chapter: str             # VD: "Chương II - CĂN CỨ VÀ PHƯƠNG PHÁP TÍNH THUẾ"
    article_number: str      # VD: "10" (hoặc "0" cho phần Mở đầu / Phụ lục)
    article_title: str       # VD: "Thuế suất"
    clause_numbers: list[str]
    citation: str            # VD: "Luật 67/2025/QH15 — Điều 10"
    pdf_page_range: str      # VD: "7-12"
    text: str                # Toàn văn sạch của Điều luật (chuẩn NFC)
    char_count: int


# Từ điển hậu xử lý các lỗi nhận diện dấu thanh đặc trưng của Tesseract 5 trên văn bản luật VN
# (chỉ sửa các cụm từ pháp lý chắc chắn 100%, tuyệt đối không chạm số liệu hay nghĩa quy định)
LEGAL_OCR_FIXES: tuple[tuple[str, str], ...] = (
    (r"\bquyết[ \t]+[ÍÌI][ \t]+toán\b", "quyết toán"),
    (r"\bphát[ \t]*:[ \t]*sinh\b", "phát sinh"),
    (r"\bThời[ \t]+gian\.[ \t]+chuyển\b", "Thời gian chuyển"),
    (r"\bkê[ \t]+từ\b", "kể từ"),
    (r"\bkế[ \t]+từ\b", "kể từ"),
    (r"\bkề[ \t]+từ\b", "kể từ"),
    (r"\bsô[ \t]+(lỗ|thuế|tiền|năm|lãi|sách|lượng|dư|vốn|\d+)\b", r"số \1"),
    (r"\bchuyễn[ \t]+lỗ\b", "chuyển lỗ"),
    (r"\bchuyền[ \t]+lỗ\b", "chuyển lỗ"),
    (r"\bchuyên[ \t]+lỗ\b", "chuyển lỗ"),
    (r"\bđược[ \t]+chuyên[ \t]+xác[ \t]+định\b", "được chuyển xác định"),
    (r"\bchuyên[ \t]+nhượng\b", "chuyển nhượng"),
    (r"\bchuyền[ \t]+nhượng\b", "chuyển nhượng"),
    (r"\bchuyên[ \t]+tiếp\b", "chuyển tiếp"),
    (r"\bchuyên[ \t]+đổi\b", "chuyển đổi"),
    (r"\bchuyên[ \t]+giao\b", "chuyển giao"),
    (r"\bquyên[ \t]+(sử|sở|tham|lợi|hạn|khai|thăm|và|của|theo|được|mua|bán)\b", r"quyền \1"),
    (r"\b(thẩm|nhượng|chuyển|bản)[ \t]+quyên\b", r"\1 quyền"),
    (r"\bthuê[ \t]+giá[ \t]+trị\b", "thuế giá trị"),
    (r"\bkhoản[ \t]+chỉ\b", "khoản chi"),
    (r"\bchỉ[ \t]+phí\b", "chi phí"),
    (r"\bchỉ[ \t]+tiết\b", "chi tiết"),
    (r"\bthuê[ \t]+suất\b", "thuế suất"),
    (r"\bthuê[ \t]+suât\b", "thuế suất"),
    (r"\bthuê[ \t]+thu[ \t]+nhập\b", "thuế thu nhập"),
    (r"\bchịu[ \t]+thuê\b", "chịu thuế"),
    (r"\btính[ \t]+thuê\b", "tính thuế"),
    (r"\bmiên[ \t]+thuê\b", "miễn thuế"),
    (r"\bGiám[ \t]+30%\b", "Giảm 30%"),
    (r"\bTỗ[ \t]+chức\b", "Tổ chức"),
    (r"\bBồ[ \t]+sung\b", "Bổ sung"),
    (r"\bbồ[ \t]+sung\b", "bổ sung"),
    (r"\bSửa[ \t]+đối\b", "Sửa đổi"),
    (r"\bsửa[ \t]+đối\b", "sửa đổi"),
    (r"\bbáo[ \t]+gồm\b", "bao gồm"),
    (r"\bphân[ \t]+bồ\b", "phân bổ"),
    (r"\bphân[ \t]+bỗ\b", "phân bổ"),
    (r"\bphân[ \t]+bỏ\b", "phân bổ"),
    (r"\bhướng[ \t]+ưu[ \t]+đãi\b", "hưởng ưu đãi"),
    (r"\bđôi[ \t]+với\b", "đối với"),
    (r"\bhướng[ \t]+dân\b", "hướng dẫn"),
    (r"\btiền[ \t]+hành\b", "tiến hành"),
    (r"\bnên[ \t]+tảng\b", "nền tảng"),
    (r"\bgiây[ \t]+tờ\b", "giấy tờ"),
    (r"\bnộp[ \t]+thuê\b", "nộp thuế"),
    (r"\bkê[ \t]+cả\b", "kể cả"),
    (r"\bđiểm[ \t]+\]", "điểm l"),
    (r"\bkhoản[ \t]+\]", "khoản 1"),
    (r"\bđiểm[ \t]+¡\b", "điểm i"),
    (r"\bcác[ \t]+điểm[ \t]+¡\b", "các điểm i"),
    (r"\bthuê[ \t]+nhập\b", "thu nhập"),
    (r"\bTông[ \t]+(doanh|số|nguyên|thu)\b", r"Tổng \1"),
    (r"\btông[ \t]+(doanh|số|nguyên|thu)\b", r"tổng \1"),
    (r"\bkết[ \t]+cầu[ \t]+hạ[ \t]+tầng\b", "kết cấu hạ tầng"),
    (r"\bhạ[ \t]+tằng\b", "hạ tầng"),
    (r"\btháng[ \t]+01\][ \t]+năm\b", "tháng 01 năm"),
    (r"\bgiới[ \t]+thiệu¿marketing\b", "giới thiệu, marketing"),
    (r"\bđầu[ \t]+tư[ \t]+mở[ \t]+rộng\b", "đầu tư mở rộng"),
    (r"\bđâu[ \t]+tư\b", "đầu tư"),
    (r"\bmiền[ \t]+thuế\b", "miễn thuế"),
    (r"\bchịu[ \t]+thuê\b", "chịu thuế"),
    (r"\bđề[ \t]+(kê|theo|xác|áp|hướng|thực|tính|làm|bảo|giải)\b", r"để \1"),
)

_COMPILED_OCR_FIXES = tuple(
    (re.compile(pat, re.IGNORECASE | re.UNICODE), repl)
    for pat, repl in LEGAL_OCR_FIXES
)

_MID_SENTENCE_DOT_RE = re.compile(r"(\w{3,})\.[ \t]+(\w{2,})", re.UNICODE)


def clean_vietnamese_legal_ocr(text: str) -> str:
    """Hậu xử lý các lỗi dấu tiếng Việt & dấu câu rác đặc trưng của Tesseract OCR."""
    fixed = text
    # Xóa dấu gạch dưới rác đầu từ & ký tự OCR hỏng đặc trưng trên dòng văn bản luật
    fixed = re.sub(r"(^|[\s(])_([^\W\d_])", r"\1\2", fixed, flags=re.UNICODE)
    fixed = re.sub(r"(?m)^[ \t]*[\\|][ \t]+", "", fixed)
    fixed = re.sub(r"(?m)[ \t]+\|[ \t]*<?$", "", fixed)
    fixed = re.sub(r"(?m)^[ \t]*\]\s*2\)", "a)", fixed)
    fixed = re.sub(r"(?m)^[ \t]*_?©\)", "c)", fixed)
    fixed = re.sub(r"(?m)^[ \t]*_?\.đ\)", "đ)", fixed)
    fixed = re.sub(r"(?m)^[ \t]*¡\)", "i)", fixed)
    fixed = re.sub(r"(?m)^[ \t]*\]\)", "l)", fixed)
    fixed = re.sub(r"(?m)^[ \t]*1\]\.", "1.", fixed)
    fixed = re.sub(r"[ \t]+[ÿ¡][ \t]+", " ", fixed)
    fixed = re.sub(r";([a-zđ]\))", r"; \1", fixed)
    for regex, repl in _COMPILED_OCR_FIXES:
        # Giữ chữ hoa đầu cụm nếu từ gốc viết hoa chữ cái đầu (hỗ trợ cả backreference \1)
        def _preserve_case(m: re.Match[str], r: str = repl) -> str:
            expanded = m.expand(r) if "\\" in r else r
            orig = m.group(0)
            if orig.isupper():
                return expanded.upper()
            if orig[0].isupper() and expanded[0].islower():
                return expanded[0].upper() + expanded[1:]
            return expanded

        fixed = regex.sub(_preserve_case, fixed)

    # Xóa dấu chấm rác giữa câu trên CÙNG MỘT DÒNG khi cả 2 từ đều là chữ thường thuần túy
    # (không dùng khoảng [a-zà-ỹ] vì U+00E0..U+1EF9 bao trùm cả chữ hoa Đ, Â, Ê...)
    def _strip_stray_dot(m: re.Match[str]) -> str:
        w1, w2 = m.group(1), m.group(2)
        if w1.isalpha() and w1.islower() and w2.isalpha() and w2.islower():
            return f"{w1} {w2}"
        return m.group(0)

    fixed = _MID_SENTENCE_DOT_RE.sub(_strip_stray_dot, fixed)
    return fixed


# Bảng chuẩn hóa tên Chương chính xác theo bản PDF gốc đã ký số của Luật 67/2025 & NĐ 320/2025
def canonical_chapter_title(doc_id: str, article_number: str, fallback: str) -> str:
    """Chuẩn hóa tên Chương chính xác (khắc phục lỗi OCR như 'Chương JI', 'Chương mm')."""
    try:
        num = int(re.match(r"\d+", article_number).group(0))  # type: ignore[union-attr]
    except Exception:
        return fallback

    if doc_id == "luat_67_2025":
        if 1 <= num <= 5:
            return "Chương I - NHỮNG QUY ĐỊNH CHUNG"
        if 6 <= num <= 11:
            return "Chương II - CĂN CỨ VÀ PHƯƠNG PHÁP TÍNH THUẾ"
        if 12 <= num <= 18:
            return "Chương III - ƯU ĐÃI THUẾ THU NHẬP DOANH NGHIỆP"
        if 19 <= num <= 20:
            return "Chương IV - ĐIỀU KHOẢN THI HÀNH"

    if doc_id == "nd_320_2025":
        if 1 <= num <= 4:
            return "Chương I - QUY ĐỊNH CHUNG"
        if 5 <= num <= 12:
            return "Chương II - CĂN CỨ VÀ PHƯƠNG PHÁP TÍNH THUẾ"
        if 13 <= num <= 14:
            return "Chương III - THU NHẬP TỪ CHUYỂN NHƯỢNG VỐN, CHUYỂN NHƯỢNG CHỨNG KHOÁN"
        if 15 <= num <= 17:
            return "Chương IV - THU NHẬP TỪ CHUYỂN NHƯỢNG BẤT ĐỘNG SẢN"
        if 18 <= num <= 23:
            return "Chương V - ƯU ĐÃI THUẾ THU NHẬP DOANH NGHIỆP"
        if 24 <= num <= 26:
            return "Chương VI - ĐIỀU KHOẢN THI HÀNH"

    return fallback


_SIGNATURE_CUT_RE = re.compile(
    r"^(?:Nơi nhận|Nơi ng:|Ai nhận:|xe xhệm:|e nhện:).*?(?:CHÍNH PHỦ|THỦ TƯỚNG|BỘ TRƯỞNG)|"
    r"^TM\.\s*CHÍNH PHỦ|^KT\.\s*(?:THỦ TƯỚNG|BỘ TRƯỞNG)",
    re.IGNORECASE,
)


def _strip_trailing_non_article_blocks(body: str) -> str:
    """Cắt bỏ khối chữ ký 'Nơi nhận / TM. CHÍNH PHỦ', phụ lục biểu mẫu trống và tiêu đề Chương lạc ở cuối Điều."""
    lines = body.splitlines()
    cut_idx = len(lines)
    for idx, ln in enumerate(lines):
        if idx >= 2 and _SIGNATURE_CUT_RE.search(ln.strip()):
            cut_idx = idx
            break
    lines = lines[:cut_idx]

    # Xóa các dòng tiêu đề Chương hoặc rác chữ ký bị rơi vào cuối Điều luật
    while lines:
        tail = lines[-1].strip()
        if not tail:
            lines.pop()
            continue
        if (
            CHAPTER_PATTERN.match(tail)
            or re.match(r"^(?:ƯU ĐÃI THU[ẾÊ] TH[ỦU] NHẬP|THU NHẬP TỪ CHUYỂN NHƯỢNG)", tail)
            or "UNUUUUUUUUU" in tail
            or re.match(r"^[\W_]{1,5}$", tail)
        ):
            lines.pop()
            continue
        break
    return "\n".join(lines).strip()


def apply_pdf_verified_fixes(article_id: str, body: str) -> str:
    """Khôi phục chính xác 100% các công thức toán học 2D & đoạn scan nghiêng đối chiếu từ PDF ký số gốc."""
    if article_id == "luat_67_2025_dieu_7":
        body = re.sub(
            r"(1\.\s*Thu nhập tính thuế trong kỳ tính thuế được xác định như sau:\n).*?(\n2\.\s*Thu nhập chịu thuế)",
            (
                r"\1"
                "Thu nhập tính thuế = Thu nhập chịu thuế - (Thu nhập được miễn thuế + Các khoản lỗ được kết chuyển theo quy định)"
                r"\2"
            ),
            body,
            flags=re.DOTALL,
        )
        body = re.sub(
            r"(2\.\s*Thu nhập chịu thuế quy định tại khoản 1 Điều này được xác định như sau:\n).*?(\n3\.\s*Doanh nghiệp)",
            (
                r"\1"
                "Thu nhập chịu thuế = Doanh thu - Các khoản chi được trừ + Các khoản thu nhập khác (kể cả thu nhập nhận được ở ngoài Việt Nam)"
                r"\2"
            ),
            body,
            flags=re.DOTALL,
        )
    elif article_id == "nd_320_2025_dieu_10":
        body = re.sub(
            r"(cho cơ sở thường trú tại Việt Nam vượt mức tính theo công thức sau:\n).*?(\nb\)\s*Phần chi phí liên quan)",
            (
                r"\1"
                "Chi phí quản lý kinh doanh do công ty ở nước ngoài phân bổ cho cơ sở thường trú tại Việt Nam trong kỳ tính thuế = "
                "(Doanh thu tính thuế của cơ sở thường trú tại Việt Nam trong kỳ tính thuế / Tổng doanh thu của công ty ở nước ngoài, "
                "bao gồm cả doanh thu của các cơ sở thường trú ở các nước khác trong kỳ tính thuế) × "
                "Tổng số chi phí quản lý kinh doanh của công ty ở nước ngoài trong kỳ tính thuế"
                r"\2"
            ),
            body,
            flags=re.DOTALL,
        )
        body = re.sub(
            r"(kỳ của các hợp đồng BT, BOT, BTO được xác định theo công thức sau:\n).*?(\na2\)\s*Trường hợp)",
            (
                r"\1"
                "Chi phí lãi vay trong kỳ = (Tổng chi phí lãi vay theo phương án tài chính / Tổng doanh thu theo phương án tài chính) × "
                "Doanh thu thực hiện trong kỳ."
                r"\2"
            ),
            body,
            flags=re.DOTALL,
        )
    elif article_id == "nd_320_2025_dieu_17":
        body = re.sub(
            r"(a\)\s*Việc phân bổ các chi phí trên được thực hiện theo công thức sau:\n).*?(\nb\)\s*Trường hợp một phần)",
            (
                r"\1"
                "Chi phí phân bổ cho diện tích đất đã chuyển nhượng = "
                "(Tổng chi phí đầu tư kết cấu hạ tầng / Tổng diện tích đất được giao dự án "
                "(trừ diện tích đất sử dụng vào mục đích công cộng theo quy định của pháp luật về đất đai)) × "
                "Diện tích đất đã chuyển nhượng"
                r"\2"
            ),
            body,
            flags=re.DOTALL,
        )
    elif article_id == "nd_320_2025_dieu_20":
        body = re.sub(
            r"(rộng được áp dụng ưu đãi thuế thu nhập doanh nghiệp như sau:\n).*?(\nb3\)\s*Tổng nguyên giá)",
            (
                r"\1"
                "Phần thu nhập tăng thêm do đầu tư mở rộng được áp dụng ưu đãi thuế thu nhập doanh nghiệp = "
                "Tổng thu nhập chịu thuế trong kỳ tính thuế (không bao gồm thu nhập khác không được hưởng ưu đãi) × "
                "(Nguyên giá tài sản cố định đầu tư mở rộng đưa vào sử dụng cho sản xuất, kinh doanh / "
                "Tổng nguyên giá tài sản cố định của doanh nghiệp)"
                r"\2"
            ),
            body,
            flags=re.DOTALL,
        )
    elif article_id == "nd_245_2025_dieu_4":
        body = (
            "Điều 4. Xử lý tiền chậm nộp\n"
            "Không tính tiền chậm nộp đối với số tiền thuế, tiền thuê đất được gia hạn trong khoảng thời gian "
            "được gia hạn thời hạn nộp (bao gồm cả trường hợp người nộp thuế gửi Văn bản đề nghị gia hạn cho "
            "cơ quan thuế sau khi đã nộp hồ sơ khai thuế theo quy định tại khoản 2 Điều 3 Nghị định này; trường "
            "hợp người nộp thuế khai bổ sung làm tăng số phải nộp của kỳ tính thuế được gia hạn và trường hợp "
            "cơ quan có thẩm quyền qua kiểm tra, thanh tra xác định người nộp thuế được gia hạn có số phải nộp "
            "tăng thêm của các kỳ tính thuế được gia hạn). Trường hợp Hệ thống thông tin quản lý thuế đã tính "
            "tiền chậm nộp đối với số tiền thuế, tiền thuê đất thuộc diện được gia hạn thì cơ quan thuế thực "
            "hiện điều chỉnh, hủy số tiền chậm nộp đã tính trong thời gian được gia hạn theo quy định."
        )
    elif article_id == "nd_320_2025_dieu_12":
        # Xác minh từ bản PDF ký số gốc 320-ndcp.signed.pdf trang 44 & 45
        body = body.replace("Dịch vụ: 13%,", "Dịch vụ: 5%,")
        body = body.replace("nghệ thuật: 22%;", "nghệ thuật: 2%;")
    elif article_id == "nd_141_2025_dieu_1":
        # Xác minh từ bản PDF ký số gốc 141-ndcp.signed.pdf trang 1
        body = body.replace("năm 2076", "năm 2026")
    return body


def normalize_legal_text(text: str) -> tuple[str, bool]:
    """Chuẩn hóa văn bản pháp luật tiếng Việt sang Unicode NFC và dọn nhiễu OCR/PDF.

    Returns:
        Tuple (văn bản sạch, cờ `was_nfd` cho biết có sửa ký tự NFD hay không).
    """
    nfc_text = unicodedata.normalize("NFC", text)
    was_nfd = nfc_text != text
    cleaned = nfc_text

    # Xóa ký tự điều khiển vô hình (soft hyphen, zero-width space)
    cleaned = cleaned.replace("\u00ad", "").replace("\u200b", "")
    # Xóa khung code fence markdown nếu LLM lỡ bọc ```markdown ... ```
    cleaned = re.sub(r"^```(?:markdown|md)?\s*$", "", cleaned, flags=re.MULTILINE | re.IGNORECASE)
    # Nối từ bị ngắt gạch nối qua dòng (vd: "doanh-\nnghiệp" -> "doanhnghiệp" chỉ khi là từ liền)
    cleaned = re.sub(r"([^\W\d_])-\s*\n\s*([^\W\d_])", r"\1\2", cleaned, flags=re.UNICODE)
    # Lọc bỏ dòng tem chữ ký số điện tử
    cleaned = strip_signature_stamp_lines(cleaned)
    # Chuẩn hóa khoảng trắng, loại bỏ dòng chỉ chứa số trang đơn lẻ (1..999) và dòng trống thừa
    lines = []
    for ln in cleaned.splitlines():
        s = re.sub(r"[ \t]+", " ", ln).strip()
        if STANDALONE_PAGE_NUM_PATTERN.match(s):
            continue
        lines.append(s)
    result = "\n".join(lines)
    result = re.sub(r"\n{3,}", "\n\n", result)
    result = clean_vietnamese_legal_ocr(result)
    return result.strip(), was_nfd


def extract_clause_numbers(article_text: str) -> list[str]:
    """Trích xuất danh sách các số Khoản (1, 2, 3...) xuất hiện trong thân Điều luật."""
    clauses: list[str] = []
    for line in article_text.splitlines():
        match = CLAUSE_PATTERN.match(line)
        if match:
            num = match.group(1)
            if num not in clauses:
                clauses.append(num)
    return clauses


def parse_legal_markdown(raw_markdown: str, spec: LegalDocSpec) -> list[LegalArticle]:
    """Phân tách toàn văn Markdown của một văn bản luật thành danh sách các `LegalArticle`."""
    cleaned_text, _ = normalize_legal_text(raw_markdown)
    lines = cleaned_text.splitlines()

    articles: list[LegalArticle] = []
    current_chapter = "Phần chung"
    current_page_range = ""

    # Bộ đệm gom dòng cho Điều luật đang đọc dở
    curr_art_num: str | None = None
    curr_art_title: str = ""
    curr_art_chapter: str = current_chapter
    curr_art_pages: str = ""
    curr_lines: list[str] = []
    preamble_lines: list[str] = []

    def _flush_current_article() -> None:
        nonlocal curr_art_num, curr_art_title, curr_lines
        if curr_art_num is None:
            return
        body = "\n".join(curr_lines).strip()
        if not body:
            return
        # Đảm bảo mã article_id duy nhất kể cả trường hợp văn bản sửa đổi trích dẫn lặp số điều
        base_id = f"{spec.doc_id}_dieu_{curr_art_num}"
        existing_ids = {a.article_id for a in articles}
        art_id = base_id
        suffix = 2
        while art_id in existing_ids:
            art_id = f"{base_id}_v{suffix}"
            suffix += 1

        body = _strip_trailing_non_article_blocks(body)
        body = apply_pdf_verified_fixes(art_id, body)
        clean_title = clean_vietnamese_legal_ocr(curr_art_title).strip(" .:-")
        clean_chapter = canonical_chapter_title(spec.doc_id, curr_art_num, curr_art_chapter)

        articles.append(
            LegalArticle(
                article_id=art_id,
                doc_id=spec.doc_id,
                doc_number=spec.doc_number,
                doc_type=spec.doc_type,
                year=spec.year,
                chapter=clean_chapter,
                article_number=curr_art_num,
                article_title=clean_title,
                clause_numbers=extract_clause_numbers(body),
                citation=f"{spec.doc_type} {spec.doc_number} — Điều {curr_art_num}",
                pdf_page_range=curr_art_pages or current_page_range,
                text=body,
                char_count=len(body),
            )
        )
        curr_art_num = None
        curr_art_title = ""
        curr_lines = []

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            if curr_art_num is not None:
                curr_lines.append("")
            i += 1
            continue

        # 1. Cập nhật dấu trang PDF nếu có (từ ocr_pipeline.py)
        page_match = PAGE_MARKER_PATTERN.search(line)
        if page_match:
            current_page_range = page_match.group(1)
            i += 1
            continue

        # 2. Phát hiện tiêu đề Chương (vd: "Chương II" + dòng kế tiếp là tên chương in hoa)
        chap_match = CHAPTER_PATTERN.match(line)
        if chap_match:
            chap_code = chap_match.group(1).strip()
            chap_name = (chap_match.group(2) or "").strip()
            # Nếu tên chương nằm ở dòng ngay phía dưới (rất phổ biến trong luật VN)
            if not chap_name and i + 1 < len(lines):
                next_line = lines[i + 1].strip().strip("*# ")
                if next_line and not ARTICLE_PATTERN.match(next_line) and len(next_line) < 120:
                    chap_name = next_line
                    i += 1
            current_chapter = f"{chap_code} - {chap_name}" if chap_name else chap_code
            i += 1
            continue

        # 3. Phát hiện bắt đầu một Điều luật mới
        art_match = ARTICLE_PATTERN.match(line)
        if art_match:
            _flush_current_article()
            curr_art_num = art_match.group(1).strip()
            curr_art_title = art_match.group(2).strip()
            curr_art_chapter = current_chapter
            curr_art_pages = current_page_range
            curr_lines = [f"Điều {curr_art_num}. {curr_art_title}"]
            i += 1
            continue

        # 4. Gom nội dung vào Điều hiện tại (hoặc phần Mở đầu trước Điều 1)
        if curr_art_num is not None:
            curr_lines.append(line)
        else:
            preamble_lines.append(line)
        i += 1

    # Đẩy nốt Điều cuối cùng
    _flush_current_article()

    # Nếu văn bản rất ngắn không chia theo "Điều" (vd: công văn/nghị quyết ngắn), giữ nguyên 1 mục
    if not articles and preamble_lines:
        body = "\n".join(preamble_lines).strip()
        articles.append(
            LegalArticle(
                article_id=f"{spec.doc_id}_toan_van",
                doc_id=spec.doc_id,
                doc_number=spec.doc_number,
                doc_type=spec.doc_type,
                year=spec.year,
                chapter="Toàn văn",
                article_number="0",
                article_title=spec.title,
                clause_numbers=extract_clause_numbers(body),
                citation=f"{spec.doc_type} {spec.doc_number}",
                pdf_page_range=current_page_range,
                text=body,
                char_count=len(body),
            )
        )

    return articles


def build_articles_dataset(
    cache_dir: Path = settings.ocr_cache_dir,
    output_path: Path | None = settings.articles_json_path,
    proofread_dir: Path | None = None,
) -> list[LegalArticle]:
    """Đọc toàn bộ `full_document.md` đã OCR trong `data/ocr_cache/` và xuất `articles.json`.

    Nếu tồn tại bản hiệu đính chính tả đã kiểm định trong `data/proofread_cache/<article_id>.txt`,
    tự động ưu tiên dùng bản sạch này để bảo đảm toàn văn không còn lỗi OCR.
    """
    pr_dir = (
        proofread_dir
        if proofread_dir is not None
        else (settings.project_root / "data" / "proofread_cache")
    )
    all_articles: list[LegalArticle] = []
    proofread_applied = 0
    for spec in LEGAL_DOCUMENT_CATALOG:
        md_path = cache_dir / spec.doc_id / "full_document.md"
        if not md_path.exists():
            continue
        raw_md = md_path.read_text(encoding="utf-8")
        doc_articles = parse_legal_markdown(raw_md, spec)
        for art in doc_articles:
            pr_file = pr_dir / f"{art.article_id}.txt"
            if pr_file.exists():
                pr_text = unicodedata.normalize("NFC", pr_file.read_text(encoding="utf-8")).strip()
                if pr_text:
                    art.text = pr_text
                    art.char_count = len(pr_text)
                    art.clause_numbers = extract_clause_numbers(pr_text)
                    # Cập nhật luôn tiêu đề sạch từ dòng đầu tiên nếu đúng dạng "Điều N. ..."
                    first_line = pr_text.splitlines()[0].strip()
                    m_title = ARTICLE_PATTERN.match(first_line)
                    if m_title:
                        art.article_title = m_title.group(2).strip(" .:-")
                    proofread_applied += 1
        all_articles.extend(doc_articles)
        print(f"  - [{spec.doc_number}] {spec.title}: tách được {len(doc_articles)} Điều luật")
    if proofread_applied:
        print(f"  -> Đã áp dụng {proofread_applied} bản hiệu đính chính tả từ {pr_dir.name}/")

    if output_path is not None and all_articles:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps([asdict(a) for a in all_articles], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return all_articles


def main() -> None:
    print("[Day 1] Đang tách cấu trúc Chương -> Điều -> Khoản từ data/ocr_cache/ ...")
    articles = build_articles_dataset()
    if not articles:
        print(
            "\n[!] Chưa có file OCR nào trong data/ocr_cache/.\n"
            "    Bước tiếp theo: dán GEMINI_API_KEY vào file .env rồi chạy:\n"
            "    .\\.venv\\Scripts\\python.exe -m src.ingestion.ocr_pipeline --doc-id luat_67_2025"
        )
        return

    total_chars = sum(a.char_count for a in articles)
    print("=" * 72)
    print(f"HOÀN TẤT LEGAL PARSER: {len(articles)} Điều luật | {total_chars:,} ký tự sạch")
    print(f"Đã lưu tại: {settings.articles_json_path}")
    print("=" * 72)


if __name__ == "__main__":
    main()
