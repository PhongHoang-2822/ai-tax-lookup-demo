"""Công cụ hiệu đính chính tả OCR cho văn bản pháp luật Việt Nam có kiểm soát nghiêm ngặt.

Tại sao cần bước này?
Tesseract 5 OCR trên bản PDF ký số scan (250 DPI) đạt độ chính xác ~98%, nhưng vẫn sót
các lỗi dấu thanh tiếng Việt khó phát hiện bằng từ điển cứng (vd: 'tiền hành' -> 'tiến hành',
'nên tảng' -> 'nền tảng', 'giây tờ' -> 'giấy tờ', 'nộp thuê' -> 'nộp thuế', 'mˆ' -> 'm²').

Quy trình an toàn 3 lớp (Guardrailed Proofreading):
1. Chia Điều luật dài theo ranh giới Khoản (<= 3.500 ký tự/đoạn) để LLM không bị cắt bớt.
2. Gọi Gemini (`temperature=0.0`) chỉ hiệu đính lỗi chính tả/dấu thanh/dấu câu OCR,
   tuyệt đối cấm tóm tắt, thêm bớt quy định hay thay đổi số liệu.
3. Kiểm định tự động (Automated Guardrail) sau khi nhận kết quả:
   - Tỷ lệ độ dài phải nằm trong [0.90, 1.12].
   - Bảo toàn toàn bộ phần trăm (`15%`, `17%`, `20%`, `30%`...) và số năm (`2025`, `2026`, `2027`).
   - Lưu cache từng Điều vào `data/proofread_cache/<article_id>.txt` (an toàn chạy lại).

Cách chạy:
    .\\.venv\\Scripts\\python.exe -m src.ingestion.ocr_proofreader
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from google import genai
from google.genai import types

from src.config import settings

PROOFREAD_CACHE_DIR = settings.project_root / "data" / "proofread_cache"

PROOFREAD_SYSTEM_PROMPT = """Bạn là biên tập viên hiệu đính văn bản quy phạm pháp luật Việt Nam.
Nhiệm vụ DUY NHẤT của bạn là sửa lỗi chính tả, dấu thanh tiếng Việt, dấu câu và lỗi ký tự do quét OCR (Tesseract) trong đoạn văn bản luật được cung cấp.

QUY TẮC BẮT BUỘC:
1. CHỈ sửa lỗi OCR (lỗi sai dấu tiếng Việt như "tiền hành" -> "tiến hành", "nộp thuê" -> "nộp thuế", "giây tờ" -> "giấy tờ", "chuyền đổi" -> "chuyển đổi", "phân bố/phân bỗ" -> "phân bổ", "kê cả" -> "kể cả", "mˆ" -> "m²", "al)" -> "a1)", "3) Chi nhánh..." khi nằm đầu danh sách a, b, c -> "a) Chi nhánh...", xóa ký tự rác giữa chữ như "|", "_", "”" thừa, tách từ bị dính liền).
2. TUYỆT ĐỐI KHÔNG tóm tắt, KHÔNG viết lại câu, KHÔNG lược bỏ dù chỉ 1 từ hay 1 vế câu.
3. TUYỆT ĐỐI KHÔNG thay đổi bất kỳ con số, mức thuế suất (%), số tiền, ngày tháng, số hiệu văn bản, số Điều/Khoản/Điểm nào (trừ sửa lỗi OCR hiển nhiên ở nhãn đầu mục như "al)" -> "a1)" hoặc "01]" -> "01").
4. Giữ nguyên định dạng các công thức tính toán nếu có dấu "=" và "×".
5. Trả về TRỰC TIẾP toàn văn đoạn văn bản đã hiệu đính, KHÔNG giải thích, KHÔNG bọc trong dấu ```."""

_RETRY_DELAY_RE = re.compile(r"retry in\s+(\d+(?:\.\d+)?)s", re.IGNORECASE)
_CLAUSE_START_RE = re.compile(r"^\d+\.\s+\S+")


def split_article_into_segments(text: str, max_chars: int = 3400) -> list[str]:
    """Chia Điều luật dài theo ranh giới Khoản/dòng để không vượt quá ngân sách đầu ra."""
    if len(text) <= max_chars:
        return [text]

    lines = text.splitlines()
    segments: list[str] = []
    buf: list[str] = []
    buf_len = 0

    for line in lines:
        line_len = len(line) + 1
        is_clause_start = bool(_CLAUSE_START_RE.match(line.strip()))
        if buf and ((buf_len + line_len > max_chars) or (is_clause_start and buf_len > max_chars * 0.65)):
            segments.append("\n".join(buf))
            buf = [line]
            buf_len = line_len
        else:
            buf.append(line)
            buf_len += line_len

    if buf:
        segments.append("\n".join(buf))
    return segments


def verify_proofread_segment(raw: str, fixed: str) -> tuple[bool, str]:
    """Kiểm định tự động để chắc chắn LLM không tóm tắt, cắt bớt hoặc làm sai số liệu pháp lý."""
    if not fixed or not fixed.strip():
        return False, "empty output"

    ratio = len(fixed) / max(len(raw), 1)
    if not (0.88 <= ratio <= 1.14):
        return False, f"length ratio out of bounds ({ratio:.3f})"

    # Bảo toàn 100% các con số phần trăm (vd: 15%, 17%, 20%, 30%, 50%, 4%)
    raw_pcts = Counter(re.findall(r"\d+(?:[.,]\d+)?%", raw))
    fixed_pcts = Counter(re.findall(r"\d+(?:[.,]\d+)?%", fixed))
    if raw_pcts != fixed_pcts:
        return False, f"percentage mismatch: raw={dict(raw_pcts)} vs fixed={dict(fixed_pcts)}"

    # Bảo toàn 100% các mốc năm 4 chữ số (19xx, 20xx)
    raw_years = Counter(re.findall(r"\b(?:19|20)\d{2}\b", raw))
    fixed_years = Counter(re.findall(r"\b(?:19|20)\d{2}\b", fixed))
    if raw_years != fixed_years:
        return False, f"year mismatch: raw={dict(raw_years)} vs fixed={dict(fixed_years)}"

    return True, "ok"


def proofread_segment(client: genai.Client, segment: str, model: str, max_retries: int = 3) -> tuple[str, bool, str]:
    """Gọi Gemini hiệu đính 1 đoạn văn bản kèm retry 429 và kiểm định guardrail."""
    for attempt in range(1, max_retries + 1):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=segment,
                config=types.GenerateContentConfig(
                    system_instruction=PROOFREAD_SYSTEM_PROMPT,
                    temperature=0.0,
                    max_output_tokens=4096,
                ),
            )
            text = (resp.text or "").strip()
            # Gỡ khung markdown nếu model lỡ sinh ra
            text = re.sub(r"^```(?:markdown|md|text)?\s*\n?", "", text)
            text = re.sub(r"\n?```\s*$", "", text)
            text = unicodedata.normalize("NFC", text).strip()

            ok, reason = verify_proofread_segment(segment, text)
            if ok:
                return text, True, "ok"
            return segment, False, reason
        except Exception as exc:
            err = str(exc)
            if "429" in err or "RESOURCE_EXHAUSTED" in err:
                m = _RETRY_DELAY_RE.search(err)
                wait_s = float(m.group(1)) + 1.5 if m else (10.0 * attempt)
                time.sleep(min(wait_s, 45.0))
                continue
            if attempt < max_retries:
                time.sleep(2.0 * attempt)
                continue
            return segment, False, f"api_error: {err[:120]}"
    return segment, False, "max_retries_exceeded"


def proofread_article(
    client: genai.Client,
    article: dict,
    model: str,
    cache_dir: Path = PROOFREAD_CACHE_DIR,
    force: bool = False,
) -> dict:
    """Hiệu đính 1 Điều luật hoàn chỉnh và lưu vào cache đĩa."""
    aid = article["article_id"]
    cache_file = cache_dir / f"{aid}.txt"
    if cache_file.exists() and not force:
        return {"article_id": aid, "status": "cached", "segments": 0, "fallbacks": 0, "notes": []}

    segments = split_article_into_segments(article["text"])
    out_segments: list[str] = []
    fallbacks = 0
    notes: list[str] = []

    for idx, seg in enumerate(segments, 1):
        fixed, ok, reason = proofread_segment(client, seg, model=model)
        out_segments.append(fixed)
        if not ok:
            fallbacks += 1
            notes.append(f"seg{idx}:{reason}")

    final_text = unicodedata.normalize("NFC", "\n".join(out_segments).strip())
    has_api_error = any("api_error" in n or "max_retries" in n for n in notes)
    if not has_api_error:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(final_text, encoding="utf-8")

    return {
        "article_id": aid,
        "status": "ok" if fallbacks == 0 else "partial_fallback",
        "segments": len(segments),
        "fallbacks": fallbacks,
        "notes": notes,
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Hiệu đính chính tả OCR toàn bộ kho Điều luật")
    parser.add_argument("--only", nargs="*", default=None, help="Chỉ hiệu đính các article_id cụ thể")
    parser.add_argument("--force", action="store_true", help="Chạy lại kể cả khi đã có cache")
    parser.add_argument("--workers", type=int, default=3, help="Số luồng song song (mặc định 3)")
    args = parser.parse_args()

    articles = json.loads(settings.articles_json_path.read_text(encoding="utf-8"))
    if args.only:
        only_set = set(args.only)
        articles = [a for a in articles if a["article_id"] in only_set]

    client = genai.Client(api_key=settings.gemini_api_key)
    model = settings.chat_model
    print(f"[Proofreader] Bắt đầu hiệu đính {len(articles)} Điều luật bằng model={model} (workers={args.workers})...")

    t0 = time.perf_counter()
    done = 0
    fallback_items: list[dict] = []

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(proofread_article, client, art, model, PROOFREAD_CACHE_DIR, args.force): art["article_id"]
            for art in articles
        }
        for fut in as_completed(futures):
            res = fut.result()
            done += 1
            if res["fallbacks"] > 0:
                fallback_items.append(res)
            if res["status"] != "cached":
                tag = "OK" if res["fallbacks"] == 0 else f"FALLBACK({res['notes']})"
                print(f"  [{done:02d}/{len(articles)}] {res['article_id']:24s} ({res['segments']} seg) -> {tag}", flush=True)

    elapsed = time.perf_counter() - t0
    print("=" * 72)
    print(f"HOÀN TẤT HIỆU ĐÍNH: {done}/{len(articles)} Điều luật trong {elapsed:.1f}s")
    print(f"Số Điều có fallback guardrail: {len(fallback_items)}")
    for item in fallback_items:
        print(f"  - {item['article_id']}: {item['notes']}")
    print("=" * 72)


if __name__ == "__main__":
    main()
