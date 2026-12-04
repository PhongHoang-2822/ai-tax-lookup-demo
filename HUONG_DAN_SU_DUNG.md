# Hướng dẫn Cài đặt và Sử dụng Trợ lý Tra cứu Văn bản Thuế TNDN 2025–2026

Tài liệu này hướng dẫn từng bước cách cài đặt môi trường, khởi chạy giao diện web cục bộ, sử dụng các chức năng tra cứu, gọi REST API và xử lý những sự cố thường gặp.

---

## 1. Yêu cầu hệ thống

- Máy tính cài đặt Python phiên bản 3.10 trở lên, khuyến nghị Python 3.12.
- Một khóa Gemini API còn hạn mức để gọi mô hình ngôn ngữ và tạo vector truy vấn. Bạn có thể tạo khóa miễn phí tại `https://aistudio.google.com/apikey`.
- Toàn bộ kho dữ liệu đã qua hiệu đính gồm 65 Điều luật, 447 vector 768 chiều và chỉ mục BM25 đều đã đóng gói sẵn trong thư mục `data/`, vì vậy bạn không cần cài Tesseract OCR hay chạy lại bước lập chỉ mục khi sử dụng.

---

## 2. Cài đặt và khởi chạy trong 3 bước

### Bước 1: Tạo môi trường ảo và cài thư viện

Mở PowerShell tại thư mục gốc của dự án rồi chạy:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Nếu dùng macOS hoặc Linux, thay bằng:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Bước 2: Khai báo khóa API

Sao chép tệp mẫu `.env.example` thành `.env`, sau đó mở tệp `.env` và điền khóa của bạn vào dòng `GEMINI_API_KEY`:

```env
GEMINI_API_KEY=dan_khoa_api_cua_ban_tai_day
GEMINI_CHAT_MODEL=gemini-3.5-flash-lite
GEMINI_LITE_MODEL=gemini-3.5-flash-lite
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
EMBEDDING_DIM=768
```

Lưu ý giữ kín tệp `.env` trên máy cá nhân, tuyệt đối không tải lên GitHub hoặc chia sẻ công khai.

### Bước 3: Khởi động ứng dụng Web

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:fastapi_app --host 127.0.0.1 --port 7860
```

Khi cửa sổ dòng lệnh hiện thông báo `Application startup complete`, mở trình duyệt truy cập:

- **Giao diện Web tra cứu**: `http://127.0.0.1:7860`
- **Tài liệu API tương tác Swagger**: `http://127.0.0.1:7860/docs`
- **Kiểm tra trạng thái kho dữ liệu**: `http://127.0.0.1:7860/health`

Để tắt máy chủ, quay lại cửa sổ dòng lệnh và nhấn `Ctrl + C`.

---

## 3. Hướng dẫn sử dụng 3 mục trên giao diện Web

### Mục 1: Hỏi đáp pháp lý

- **Nhập câu hỏi**: Gõ trực tiếp tình huống hoặc câu hỏi nghiệp vụ vào ô nhập liệu, hoặc bấm vào các câu gợi ý nhanh bên dưới khung hội thoại để thử ngay.
- **Chọn chế độ trả lời ở cột phải**:
  - **Chính xác cao**: Bật đầy đủ bước xếp hạng lại danh sách điều luật ứng viên. Phù hợp với các tình huống khó, đa điều kiện hoặc câu hỏi có bẫy pháp lý.
  - **Nhanh**: Bỏ qua bước xếp hạng lại để trả lời nhanh hơn gần gấp đôi, phù hợp cho tra cứu ngắn gọn.
- **Chọn văn bản áp dụng**: Mặc định tìm trên toàn bộ 7 văn bản. Bạn có thể chọn riêng từng văn bản như Luật 67/2025/QH15 hay Nghị định 320/2025/NĐ-CP để khoanh vùng tra cứu.
- **Đối chiếu căn cứ pháp lý**: Ngay phía dưới bộ lọc ở cột phải sẽ hiển thị từng thẻ trích dẫn điều khoản gốc ứng với câu trả lời để bạn tự đối chiếu.
- **Đánh giá câu trả lời**: Bấm nút **Hữu ích** hoặc **Cần kiểm tra** để lưu ghi nhận vào tệp nhật ký cục bộ `data/feedback.jsonl`.
- **Nút Làm mới**: Xóa phiên hội thoại hiện tại khi bạn muốn chuyển sang một hồ sơ hoặc tình huống hoàn toàn mới.

### Mục 2: Tra cứu theo Hạng mục

- Dùng khi bạn muốn tự đọc toàn văn điều luật mà không cần gọi mô hình AI.
- Bấm chọn một trong 7 hạng mục nghiệp vụ phía trên gồm Tất cả điều luật, Thuế suất, Chi phí được trừ và không được trừ, Thu nhập và Chuyển nhượng, Ưu đãi và Miễn giảm, Giảm thuế và Gia hạn, Quản lý thuế và Hiệu lực.
- Có thể kết hợp lọc thêm theo tên văn bản và gõ từ khóa tìm nhanh trong tiêu đề hoặc nội dung điều luật.
- Nhấn vào một dòng bất kỳ trong bảng danh sách để đọc toàn văn Điều luật được tách rõ từng Khoản, Điểm và khung công thức tính toán ở khung bên dưới.

### Mục 3: Lịch sử tra cứu

- Ghi lại toàn bộ câu hỏi đã hỏi trong phiên làm việc hiện tại kèm thời điểm, chế độ xử lý, trạng thái và thời gian phản hồi.
- Nhấn vào từng dòng để xem lại đầy đủ nội dung trả lời cùng danh sách căn cứ pháp lý đã trích dẫn.

---

## 4. Sử dụng qua REST API

Ngoài giao diện web, các phần mềm nội bộ có thể gọi trực tiếp vào tầng dịch vụ FastAPI:

- `GET /health`: Trả về số lượng văn bản, số đoạn vector và số đoạn BM25 đã nạp.
- `POST /api/chat`: Gửi câu hỏi dạng JSON và nhận về câu trả lời kèm danh sách trích dẫn và thời gian xử lý từng bước.

Ví dụ gọi thử bằng PowerShell:

```powershell
$body = @{
    question = "Doanh nghiệp có tổng doanh thu năm 20 tỷ đồng áp dụng thuế suất bao nhiêu?"
    use_reranker = $true
} | ConvertTo-Json

Invoke-RestMethod -Uri "http://127.0.0.1:7860/api/chat" -Method Post -ContentType "application/json; charset=utf-8" -Body $body
```

---

## 5. Chạy kiểm thử và đánh giá định lượng

Chạy toàn bộ 26 bài kiểm thử tự động gồm kiểm thử dữ liệu, truy hồi, bộ lọc an toàn và REST API:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Chạy lại bộ đánh giá đối chứng 2 mô hình trên 45 câu hỏi chuẩn tại `eval/golden_dataset.json`:

```powershell
.\.venv\Scripts\python.exe -m src.evaluation.evaluator
```

Kết quả sau khi chạy sẽ cập nhật trực tiếp vào `eval/benchmark_results.json`, `eval/benchmark_report.md` và toàn văn 45 câu trả lời tại `eval/benchmark_answers_45q.md`.

---

## 6. Xử lý một số lỗi thường gặp

| Hiện tượng | Nguyên nhân phổ biến | Cách khắc phục |
|---|---|---|
| Báo lỗi thiếu khóa API hoặc xác thực thất bại | Chưa tạo tệp `.env` hoặc chưa điền đúng `GEMINI_API_KEY` | Kiểm tra lại tệp `.env` ở thư mục gốc và khởi động lại `uvicorn` |
| Báo lỗi vượt hạn mức 429 | Gọi liên tiếp quá nhanh trên gói miễn phí của Gemini API | Chờ khoảng 30–60 giây rồi thử lại, hoặc chuyển sang chế độ Nhanh để giảm một nửa số lượt gọi |
| Trình duyệt không mở được `127.0.0.1:7860` | Cổng 7860 đang bị tiến trình khác chiếm dụng | Đổi sang cổng khác bằng tham số `--port 7861` khi chạy lệnh `uvicorn` |
| Sửa mã nguồn nhưng giao diện web chưa đổi | Máy chủ vẫn đang giữ bản nạp cũ trong bộ nhớ | Nhấn `Ctrl + C` ở cửa sổ dòng lệnh rồi chạy lại lệnh `uvicorn` |
