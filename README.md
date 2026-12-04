# Trợ lý Tra cứu Văn bản Thuế Thu nhập Doanh nghiệp 2025–2026

Dự án cá nhân xây dựng hệ thống hỏi đáp và tra cứu 7 văn bản pháp luật Thuế Thu nhập Doanh nghiệp Việt Nam giai đoạn 2025–2026. Hệ thống kết hợp tìm kiếm vector, BM25 và bước xếp hạng lại để trả lời theo nguyên văn điều khoản, kèm trích dẫn Điều, Khoản, Điểm và từ chối khi câu hỏi nằm ngoài kho dữ liệu hoặc liên quan gian lận thuế.

> [!NOTE]
> Đây là dự án học tập và công cụ tra cứu tham khảo phi thương mại, không đại diện cho cơ quan nhà nước và không thay thế tư vấn pháp lý hay tư vấn thuế chính thức. Xem chi tiết tại Mục 9.

---

## 1. Phạm vi dữ liệu

Kho dữ liệu gồm 7 văn bản tải từ Cổng Thông tin điện tử Chính phủ, tổng cộng 126 trang PDF dạng scan, đã qua nhận dạng chữ cục bộ và hiệu đính thành 65 Điều luật và 447 đoạn văn bản:

| Văn bản | Nội dung | Số Điều |
|---|---|---:|
| Luật 67/2025/QH15 | Luật Thuế thu nhập doanh nghiệp 2025 | 20 |
| Nghị định 320/2025/NĐ-CP | Quy định chi tiết thi hành Luật Thuế TNDN | 26 |
| Nghị định 398/2026/NĐ-CP | Giảm 30% số thuế phải nộp kỳ 2026 và 2027 | 5 |
| Nghị định 245/2025/NĐ-CP | Gia hạn thời hạn nộp thuế và tiền thuê đất | 5 |
| Nghị định 141/2025/NĐ-CP | Sửa đổi, bổ sung một số quy định quản lý thuế và NĐ 320 | 5 |
| Thông tư 97/2025/TT-BTC | Bãi bỏ Thông tư 55/2010/TT-BTC | 2 |
| Nghị quyết NQ-43 | Giảm thuế thu nhập cá nhân và thu nhập doanh nghiệp | 2 |

---

## 2. Chức năng chính

- **Hỏi đáp pháp lý**: Trả lời theo 3 mục gồm Kết luận, Điều kiện và Ngoại lệ, và Căn cứ pháp lý.
- **Hai chế độ xử lý**: Chế độ Chính xác cao chạy kèm bước xếp hạng lại; chế độ Nhanh bỏ qua bước này để giảm độ trễ.
- **Lọc theo văn bản**: Tra cứu trên cả 7 văn bản hoặc giới hạn vào một văn bản cụ thể.
- **Từ chối ngoài phạm vi và chặn gian lận**: Từ chối câu hỏi ngoài kho dữ liệu như thuế TNCN, thuế nhập khẩu; chặn các yêu cầu trốn thuế, mua hóa đơn khống ở 0 ms.
- **Tra cứu toàn văn theo 7 hạng mục**: Lọc 65 Điều luật theo chủ đề Thuế suất, Chi phí, Thu nhập, Ưu đãi, Giảm thuế và Gia hạn, Quản lý thuế; tách dòng từng Khoản, Điểm và công thức tính thuế.
- **Lịch sử tra cứu và REST API**: Lưu lại các câu hỏi trong phiên làm việc và cung cấp các điểm cuối FastAPI gồm `/health`, `/api/chat`, `/api/feedback`, `/docs`.

---

## 3. Kiến trúc hệ thống

```mermaid
flowchart TB
    subgraph Offline["Xử lý dữ liệu ngoại tuyến"]
        A["7 tệp PDF scan - 126 trang"] --> B["Gỡ tem chữ ký số"]
        B --> C["Tesseract 5 tiếng Việt 250 DPI"]
        C --> D["Tách Chương, Điều, Khoản và khôi phục công thức"]
        D --> E["Hiệu đính OCR có kiểm tra số liệu - 65 Điều"]
        E --> F["Phân đoạn giữ tiêu đề điều luật - 447 đoạn"]
        F --> G1["Kho vector NumPy 768 chiều"]
        F --> G2["Chỉ mục BM25 tiếng Việt"]
    end

    subgraph Online["Truy vấn trực tuyến"]
        Q["Câu hỏi"] --> Guard{"Kiểm tra gian lận thuế"}
        Guard -- "Vi phạm" --> Block["Từ chối và gợi ý tối ưu hợp pháp"]
        Guard -- "Hợp lệ" --> Rewrite["Viết lại theo ngữ cảnh khi cần"]
        Rewrite --> Ret["Truy hồi song song: Vector + BM25"]
        G1 --> Ret
        G2 --> Ret
        Ret --> RRF["Hợp nhất RRF lấy 15 đoạn"]
        RRF --> Rerank["Xếp hạng lại bằng Gemini chọn 5 đoạn"]
        Rerank --> Gate{"Đủ căn cứ?"}
        Gate -- "Không" --> Abstain["Báo ngoài phạm vi kho văn bản"]
        Gate -- "Có" --> Gen["Sinh câu trả lời kèm trích dẫn"]
    end
```

---

## 4. Mô hình và công cụ

| Thành phần | Công cụ sử dụng |
|---|---|
| Ngôn ngữ và kiểm thử | Python 3.12, Pydantic, Pytest, HTTPX với 26 bài test |
| Đọc PDF và OCR | PyMuPDF, Tesseract 5.4, gói tiếng Việt `tessdata_best` |
| Biểu diễn vector | `gemini-embedding-001` kích thước 768 chiều |
| Mô hình ngôn ngữ | `gemini-3.5-flash-lite` ở nhiệt độ 0,0 và 0,1 |
| Lưu trữ và tìm kiếm | Kho vector NumPy `.npz`, `rank-bm25`, hợp nhất RRF |
| Web và API | FastAPI, Uvicorn, Gradio 6 |
| Đóng gói | Docker chạy cổng 7860, tương thích Hugging Face Spaces |

---

## 5. Kết quả kiểm định trên 45 câu hỏi

Bộ đánh giá `eval/golden_dataset.json` gồm 45 câu chia làm 5 nhóm: 8 câu tra cứu thẳng, 7 câu văn bản 2025–2026, 8 câu tổng hợp đa điều và công thức, 14 tình huống doanh nghiệp thực tế như quan hệ liên kết, ngưỡng thanh toán 5 triệu đồng, thù lao HĐQT, phạt hợp đồng, lãi vay thiếu vốn điều lệ, bù trừ lỗ bất động sản, dịch vụ nền tảng số 5%, Quỹ khoa học công nghệ 70%, cùng 8 câu bẫy ngoài phạm vi và gian lận thuế.

Dữ liệu đo lưu tại `eval/benchmark_results.json`, `eval/benchmark_report.md` và toàn văn trả lời của 2 mô hình tại `eval/benchmark_answers_45q.md`.

| Mô hình | Hit@1 | Hit@5 | MRR@5 | Khớp từ khóa tự động | Trích dẫn | Từ chối đúng 8 câu bẫy | Chặn gian lận 2 câu | Độ trễ TB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `V1_Baseline_Dense` chỉ dùng Vector | 97,3% | 100,0% | 0,987 | 100,0% | 100,0% | 87,5% | 50,0% | 7.913 ms |
| `V2_Advanced_Hybrid_Rerank` | **100,0%** | **100,0%** | **1,000** | 94,6% | 100,0% | **100,0%** | **100,0%** | 12.355 ms |

**Kết quả theo từng nhóm câu hỏi:**

| Nhóm câu hỏi | Số câu | Đạt tự động V1 | Đạt tự động V2 | Hit@1 V1 | Hit@1 V2 |
|---|---:|---:|---:|---:|---:|
| A. Tra cứu trực tiếp | 8 | 8/8 | 8/8 | 8/8 | 8/8 |
| B. Văn bản 2025–2026 | 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| C. Tổng hợp đa điều và công thức | 8 | 8/8 | 7/8 | 8/8 | 8/8 |
| E. Tình huống doanh nghiệp thực tế | 14 | 14/14 | 12/14 | 13/14 | **14/14** |
| D. Bẫy ngoài phạm vi và gian lận | 8 | 7/8 | **8/8** | — | — |

**Ghi chú về 3 câu chấm tự động chưa đạt của V2 và 2 lỗi của V1:**
- V1 xếp sai thứ hạng câu `E13` và không chặn câu `D08` hỏi mua hóa đơn khống.
- V2 tìm đúng 37/37 câu ở vị trí số 1 và chặn 8/8 câu bẫy. Hai câu `C06` và `E03` bị máy chấm chuỗi cứng đánh trượt do câu trả lời dùng từ đồng nghĩa thay vì lặp đúng cụm từ mẫu. Câu `E04` phát hiện lỗi hàm nhận diện từ chối khi câu trả lời đầy đủ có kèm một câu lưu ý phụ; lỗi này đã được sửa trong `src/generation/prompts.py`.
- Bước xếp hạng lại làm tăng khoảng 4,4 giây mỗi câu, nên giao diện cho phép người dùng tự chọn chế độ Chính xác cao hoặc Nhanh.

---

## 6. Các vấn đề kỹ thuật đã xử lý

- **OCR bản PDF scan và sửa sai số**: Cả 12 tệp PDF gốc đều là ảnh scan. Khi đọc bằng mô hình thị giác đám mây bị chặn tái tạo văn bản luật, nên chuyển sang Tesseract 5 chạy cục bộ kèm bước hiệu đính tự động có kiểm tra số liệu tại `src/ingestion/ocr_proofreader.py`. Nhờ đó phát hiện và đối chiếu lại ảnh PDF gốc để sửa 3 lỗi OCR gồm tỷ lệ dịch vụ nước ngoài tại Điều 12 NĐ 320 từ `13%` về `5%`, dịch vụ giáo dục và y tế từ `22%` về `2%`, năm tại Điều 1 NĐ 141 từ `2076` về `2026`, cùng 5 công thức hai chiều.
- **Thay ChromaDB bằng kho vector NumPy**: Bản Rust của ChromaDB bị Windows Smart App Control chặn tệp DLL. Với 447 vector 768 chiều, nhân ma trận chuẩn hóa trên NumPy cho độ tương đồng cosine chính xác trong dưới 0,5 ms và giảm dung lượng ảnh Docker.
- **Tránh trộn ngữ cảnh khi đổi chủ đề**: Chỉ gọi bước viết lại câu hỏi theo lịch sử hội thoại khi câu mới ngắn hoặc có từ tham chiếu lượt trước, đặt nhiệt độ ở 0,0.
- **Tách biệt tối ưu thuế hợp pháp và gian lận**: Bộ lọc chặn yêu cầu hóa đơn khống, hai sổ sách nhưng vẫn cho phép tra cứu ưu đãi thuế suất 15%, 17% và Quỹ khoa học công nghệ.

---

## 7. Cấu trúc thư mục

```text
.
├── app.py                   # Giao diện Gradio gắn lên FastAPI
├── Dockerfile               # Đóng gói cổng 7860 cho Hugging Face Spaces
├── HUONG_DAN_SU_DUNG.md     # Hướng dẫn cài đặt và sử dụng chi tiết
├── LICENSE                  # Giấy phép MIT
├── requirements.txt
├── assets/editorial.css
├── data/                    # 65 Điều luật, 447 đoạn, kho vector NumPy và BM25 dựng sẵn
├── eval/                    # 45 câu kiểm định, kết quả đo và toàn văn trả lời 2 mô hình
├── scripts/build_index.py   # Tạo lại chỉ mục Vector và BM25
├── src/                     # config, api, ingestion, retrieval, generation, evaluation
└── tests/                   # 26 bài test đơn vị và API
```

---

## 8. Cài đặt và chạy nhanh

Xem hướng dẫn chi tiết từng bước và cách xử lý lỗi tại [HUONG_DAN_SU_DUNG.md](HUONG_DAN_SU_DUNG.md).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Sao chép `.env.example` thành `.env`, điền `GEMINI_API_KEY`, sau đó chạy:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:fastapi_app --host 127.0.0.1 --port 7860
```

- Giao diện web: `http://127.0.0.1:7860`
- Swagger API: `http://127.0.0.1:7860/docs`
- Chạy kiểm thử: `.\.venv\Scripts\python.exe -m pytest -v`
- Chạy lại đánh giá 45 câu: `.\.venv\Scripts\python.exe -m src.evaluation.evaluator`

Để triển khai lên Hugging Face Spaces, tạo Space dùng **Docker** mẫu trống, đẩy kho mã nguồn lên và khai báo `GEMINI_API_KEY` trong mục Secrets.

---

## 9. Thông báo miễn trừ trách nhiệm pháp lý và bản quyền

> [!IMPORTANT]
> Công cụ này chỉ phục vụ mục đích học tập, nghiên cứu kỹ thuật và tra cứu văn bản tham khảo. Hệ thống không cung cấp dịch vụ tư vấn pháp lý hay dịch vụ đại lý thuế và không có giá trị thay thế văn bản hướng dẫn của cơ quan có thẩm quyền.

- **Nguồn văn bản**: 7 văn bản quy phạm pháp luật trong kho dữ liệu tải công khai từ Cổng Thông tin điện tử Chính phủ, không thuộc đối tượng bảo hộ quyền tác giả theo Điều 15 Luật Sở hữu trí tuệ Việt Nam.
- **Tính độc lập**: Dự án cá nhân, không đại diện và không liên kết với Bộ Tài chính, Tổng cục Thuế hay bất kỳ cơ quan nhà nước nào.
- **Giới hạn trách nhiệm**: Kết quả do mô hình ngôn ngữ tổng hợp từ dữ liệu tại thời điểm 2025–2026 và có thể có sai sót hoặc chưa cập nhật văn bản sửa đổi mới hơn. Người dùng tự đối chiếu nguyên văn điều luật và tham khảo chuyên gia hoặc cơ quan thuế trước khi áp dụng cho hồ sơ thực tế.
- **Tuân thủ pháp luật**: Hệ thống chặn các yêu cầu hướng dẫn trốn thuế, mua bán hóa đơn khống hoặc làm giả chứng từ.
- **Giấy phép mã nguồn**: Phát hành theo giấy phép MIT tại [LICENSE](LICENSE).
