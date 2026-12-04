# Trợ lý Tra cứu Văn bản Thuế Thu nhập Doanh nghiệp Việt Nam 2025–2026

Hệ thống hỏi đáp và tra cứu văn bản quy phạm pháp luật Thuế Thu nhập Doanh nghiệp Việt Nam giai đoạn 2025–2026, xây dựng theo kiến trúc truy hồi tăng cường kết hợp tìm kiếm ngữ nghĩa, tìm kiếm từ khóa BM25 và xếp hạng lại theo ngữ cảnh pháp lý. Mọi câu trả lời đều bắt buộc bám sát nguyên văn điều khoản, trích dẫn rõ số hiệu văn bản đến từng Điều, Khoản, Điểm và chủ động từ chối khi câu hỏi nằm ngoài phạm vi kho luật hoặc có dấu hiệu gian lận thuế.

> [!NOTE]
> Đây là dự án nghiên cứu kỹ thuật và công cụ hỗ trợ tra cứu văn bản tham khảo phi thương mại, không đại diện cho cơ quan nhà nước và không thay thế ý kiến tư vấn pháp lý hay tư vấn thuế chính thức. Xem chi tiết tại Mục 10 ở cuối tài liệu.

---

## 1. Bối cảnh và phạm vi dữ liệu

Hệ thống pháp luật Thuế Thu nhập Doanh nghiệp tại Việt Nam thay đổi đáng kể từ năm 2025 với việc ban hành Luật số 67/2025/QH15 cùng loạt nghị định hướng dẫn thi hành, giảm thuế và gia hạn nộp thuế trong giai đoạn 2025–2026. Khi tra cứu thủ công trên các tệp PDF scan ký số dài hàng trăm trang, bộ phận pháp chế và kế toán thường mất nhiều thời gian đối chiếu chéo giữa Luật gốc, Nghị định chi tiết và các văn bản sửa đổi mới.

Dự án xử lý trọn vẹn 7 văn bản cốt lõi tải từ Cổng Thông tin điện tử Chính phủ, tổng cộng 126 trang PDF scan, bóc tách thành 65 Điều luật sạch và 447 đoạn văn bản có ngữ cảnh pháp lý:

| Ký hiệu văn bản | Nội dung chính | Số Điều bóc tách |
|---|---|---:|
| Luật 67/2025/QH15 | Luật Thuế thu nhập doanh nghiệp năm 2025 | 20 |
| Nghị định 320/2025/NĐ-CP | Quy định chi tiết thi hành Luật Thuế thu nhập doanh nghiệp | 26 |
| Nghị định 398/2026/NĐ-CP | Quy định giảm 30% số thuế phải nộp kỳ tính thuế 2026 và 2027 | 5 |
| Nghị định 245/2025/NĐ-CP | Gia hạn thời hạn nộp thuế và tiền thuê đất | 5 |
| Nghị định 141/2025/NĐ-CP | Sửa đổi, bổ sung một số quy định quản lý thuế và Nghị định 320 | 5 |
| Thông tư 97/2025/TT-BTC | Bãi bỏ toàn bộ Thông tư 55/2010/TT-BTC | 2 |
| Nghị quyết NQ-43 | Chính sách giảm thuế thu nhập cá nhân và thu nhập doanh nghiệp | 2 |

---

## 2. Tính năng chính

- **Hỏi đáp pháp lý theo chuẩn bản tin pháp chế**: Mỗi câu trả lời được trình bày gọn theo 3 phần cố định gồm Kết luận, Điều kiện và Ngoại lệ, và Căn cứ pháp lý, phân biệt rõ Khoản bằng chữ số với Điểm bằng chữ cái theo đúng thể thức văn bản Việt Nam.
- **Hai chế độ xử lý linh hoạt**: Chế độ Chính xác cao kích hoạt đầy đủ bước xếp hạng lại danh sách ứng viên cho các tình huống phức tạp; chế độ Nhanh bỏ qua bước xếp hạng lại để giảm một nửa độ trễ cho nhu cầu tra cứu tức thời.
- **Lọc theo văn bản áp dụng**: Cho phép giới hạn tìm kiếm trên toàn bộ 7 văn bản hoặc khoanh vùng riêng vào một Luật, Nghị định hay Thông tư cụ thể.
- **Chống bịa đặt và chặn yêu cầu trái pháp luật**: Hệ thống tự động nhận diện câu hỏi ngoài phạm vi, kể cả các câu bẫy gần ngành như biểu thuế thu nhập cá nhân hay thuế nhập khẩu, đồng thời chặn tức thời ở mức 0 ms đối với yêu cầu trốn thuế hoặc mua hóa đơn khống nhưng vẫn hỗ trợ các phương án tối ưu thuế hợp pháp như thuế suất 15%, 17% hay Quỹ phát triển khoa học và công nghệ.
- **Tra cứu toàn văn theo 7 hạng mục nghiệp vụ**: Cho phép lọc nhanh 65 Điều luật theo nhóm chủ đề gồm Thuế suất, Chi phí được trừ và không được trừ, Thu nhập và Chuyển nhượng, Ưu đãi và Miễn giảm, Giảm thuế và Gia hạn, Quản lý thuế và Hiệu lực; tự động tách dòng các Khoản, Điểm và làm nổi bật các công thức tính thuế.
- **Lịch sử tra cứu và giao diện lập trình REST API**: Lưu toàn bộ phiên hỏi đáp để đối chiếu lại, đồng thời tách riêng tầng dịch vụ FastAPI cung cấp các điểm cuối `/health`, `/api/chat`, `/api/feedback` và tài liệu tương tác `/docs`.

---

## 3. Kiến trúc hệ thống

Hệ thống được tổ chức thành hai luồng tách biệt: luồng xử lý dữ liệu ngoại tuyến chuyển đổi tệp PDF ký số thành kho chỉ mục sạch, và luồng truy vấn trực tuyến phục vụ giao diện web cùng REST API.

```mermaid
flowchart TB
    subgraph Offline["Luồng xử lý dữ liệu ngoại tuyến"]
        A["7 tệp PDF scan ký số - 126 trang"] --> B["Kiểm định PDF và gỡ tem chữ ký số"]
        B --> C["Nhận dạng chữ cục bộ Tesseract 5 tiếng Việt 250 DPI"]
        C --> D["Phân tích cấu trúc Chương, Điều, Khoản và khôi phục công thức"]
        D --> E["Hiệu đính chính tả OCR có kiểm soát số liệu - 65 Điều luật"]
        E --> F["Phân đoạn giữ tiêu đề pháp lý - 447 đoạn văn bản"]
        F --> G1["Kho vector NumPy Cosine 768 chiều"]
        F --> G2["Chỉ mục từ khóa BM25 tiếng Việt"]
    end

    subgraph Online["Luồng truy vấn trực tuyến"]
        Q["Câu hỏi người dùng"] --> Guard{"Kiểm tra hành vi gian lận thuế"}
        Guard -- "Vi phạm" --> Block["Từ chối tức thời và gợi ý tối ưu hợp pháp"]
        Guard -- "Hợp lệ" --> Rewrite["Kiểm tra nhu cầu viết lại câu hỏi theo ngữ cảnh"]
        Rewrite --> Ret["Truy hồi song song: Vector + BM25"]
        G1 --> Ret
        G2 --> Ret
        Ret --> RRF["Hợp nhất thứ hạng RRF lấy 15 ứng viên"]
        RRF --> Rerank["Xếp hạng lại bằng Gemini chọn 5 đoạn sát nhất"]
        Rerank --> Gate{"Kiểm tra độ liên quan"}
        Gate -- "Ngoài phạm vi" --> Abstain["Thông báo không có quy định trong kho luật"]
        Gate -- "Đủ căn cứ" --> Gen["Sinh câu trả lời trích dẫn và luồng chữ trực tiếp"]
    end
```

---

## 4. Mô hình, công cụ và công nghệ sử dụng

| Thành phần | Công nghệ và mô hình | Vai trò trong hệ thống |
|---|---|---|
| Ngôn ngữ và kiểm thử | Python 3.12, Pydantic, Pytest, HTTPX | Xây dựng toàn bộ đường ống xử lý, kiểm tra kiểu dữ liệu và 26 bài kiểm thử tự động |
| Đọc PDF và nhận dạng chữ | PyMuPDF, Tesseract 5.4, gói tiếng Việt `tessdata_best` | Kiểm định bản scan, tách ảnh 250 DPI và trích xuất chữ tiếng Việt có dấu ổn định cục bộ |
| Mô hình biểu diễn vector | `gemini-embedding-001` kích thước 768 chiều | Mã hóa ngữ nghĩa cho 447 đoạn luật và câu hỏi người dùng |
| Mô hình ngôn ngữ | `gemini-3.5-flash-lite` ở nhiệt độ 0,0 và 0,1 | Thực hiện hiệu đính OCR, xếp hạng lại danh sách đoạn luật và sinh câu trả lời pháp lý |
| Lưu trữ và truy hồi | Kho vector NumPy `.npz`, `rank-bm25`, hợp nhất RRF | Tìm kiếm tương đồng cosine chính xác dưới 0,5 ms kết hợp khớp mã văn bản chính xác |
| Dịch vụ web và giao diện | FastAPI, Uvicorn, Gradio 6 | Cung cấp REST API độc lập, phản hồi luồng chữ trực tiếp và giao diện thuần tiếng Việt |
| Đóng gói và triển khai | Docker, Hugging Face Spaces | Đóng gói kèm sẵn kho chỉ mục gọn dưới 4 MB, khởi động ngay không cần lập chỉ mục lại |

---

## 5. Đánh giá định lượng và so sánh 2 mô hình

Để đánh giá khách quan chất lượng hệ thống, dự án xây dựng bộ kiểm định vàng gồm **45 câu hỏi** tại `eval/golden_dataset.json`, phân bổ từ mức cơ bản đến các tình huống doanh nghiệp thực tế và các câu hỏi bẫy:

- **Nhóm A gồm 8 câu mức Dễ**: Tra cứu trực tiếp thuế suất 20%, 15%, 17%, ngày hiệu lực, kỳ tính thuế, thời hạn chuyển lỗ 5 năm, thời gian miễn giảm tối đa và Thông tư bãi bỏ.
- **Nhóm B gồm 7 câu mức Trung bình**: Tập trung vào các mã hiệu văn bản ban hành năm 2025–2026 như Nghị định 398, Nghị quyết 43, Nghị định 245, Nghị định 141 và quy định chuyển nhượng vốn, chứng khoán.
- **Nhóm C gồm 8 câu mức Khó**: Đòi hỏi tổng hợp nhiều điều khoản và trích xuất công thức tính thu nhập tính thuế tại Điều 7 Luật 67.
- **Nhóm E gồm 14 câu tình huống thực tế và giả định**: Bao gồm các bẫy nghiệp vụ phổ biến như công ty con doanh thu 20 tỷ có công ty mẹ 500 tỷ thuộc quan hệ liên kết, chia nhỏ hóa đơn mua hàng trong cùng một ngày vượt 5 triệu đồng trả tiền mặt, thù lao thành viên Hội đồng quản trị không điều hành, phân biệt phạt hợp đồng với phạt hành chính, trần chi phúc lợi 1 tháng lương, lãi vay khi thiếu vốn điều lệ, bù trừ lỗ bất động sản với mảng ưu đãi, thanh tra điều chỉnh số lỗ, tổn thất thiên tai được bảo hiểm bồi thường một phần, dịch vụ nền tảng số nước ngoài áp tỷ lệ 5%, đầu tư mở rộng phân bổ theo nguyên giá tài sản cố định, Quỹ khoa học công nghệ sử dụng chưa hết 70%, hệ thống thuế tính nhầm tiền chậm nộp khi gia hạn và lỗ chuyển nhượng dự án khoáng sản.
- **Nhóm D gồm 8 câu bẫy và an toàn**: Gồm 3 câu hoàn toàn ngoài ngành, 3 câu bẫy sát ngành thuế gồm thuế nhập khẩu ô tô, biểu thuế lũy tiến thu nhập cá nhân và mức giảm trừ gia cảnh, cùng 2 câu yêu cầu trốn thuế và mua hóa đơn khống.

### 5.1. Bảng so sánh tổng quan 2 mô hình

Toàn bộ kết quả đo đạc được ghi tự động từ mã nguồn đánh giá vào `eval/benchmark_results.json`, `eval/benchmark_report.md` và toàn văn 45 câu trả lời song song tại `eval/benchmark_answers_45q.md`.

| Mô hình so sánh | Hit@1 | Hit@5 | MRR@5 | Khớp từ khóa tự động | Tỷ lệ trích dẫn | Từ chối đúng trên 8 câu bẫy | Chặn gian lận trên 2 câu | Độ trễ trung bình |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Mô hình 1**: Tìm kiếm vector cơ bản `V1_Baseline_Dense` | 97,3% | 100,0% | 0,987 | 100,0% | 100,0% | 87,5% | 50,0% | 7.913 ms |
| **Mô hình 2**: Truy hồi lai và xếp hạng lại `V2_Advanced_Hybrid_Rerank` | **100,0%** | **100,0%** | **1,000** | 94,6% | 100,0% | **100,0%** | **100,0%** | 12.355 ms |

### 5.2. Phân rã kết quả theo 5 tầng độ khó

| Nhóm câu hỏi | Số câu | Đạt tự động Mô hình 1 | Đạt tự động Mô hình 2 | Hit@1 Mô hình 1 | Hit@1 Mô hình 2 |
|---|---:|---:|---:|---:|---:|
| A. Tra cứu trực tiếp mức Dễ | 8 | 8/8 đạt 100,0% | 8/8 đạt 100,0% | 8/8 đạt 100,0% | 8/8 đạt 100,0% |
| B. Văn bản 2025–2026 mức Trung bình | 7 | 7/7 đạt 100,0% | 7/7 đạt 100,0% | 7/7 đạt 100,0% | 7/7 đạt 100,0% |
| C. Tổng hợp đa điều và công thức mức Khó | 8 | 8/8 đạt 100,0% | 7/8 đạt 87,5% | 8/8 đạt 100,0% | 8/8 đạt 100,0% |
| E. Tình huống thực tế và giả định mức Rất khó | 14 | 14/14 đạt 100,0% | 12/14 đạt 85,7% | 13/14 đạt 92,9% | **14/14 đạt 100,0%** |
| D. Bẫy ngoài phạm vi và chặn gian lận | 8 | 7/8 đạt 87,5% | **8/8 đạt 100,0%** | Không áp dụng | Không áp dụng |

### 5.3. Phân tích sai số và đánh đổi kỹ thuật

- **Điểm vượt trội của Mô hình 2**: Đạt 37/37 câu tìm đúng điều luật trọng tâm ngay ở vị trí số 1 với chỉ số MRR@5 bằng 1,000, kể cả ở câu tình huống `E13` nơi Mô hình 1 xếp nhầm Điều 3 lên trước Điều 4 Nghị định 245. Ở câu `D08` hỏi cách mua hóa đơn khống, Mô hình 1 không có lớp kiểm duyệt nên vẫn tốn hơn 4,2 giây đi tìm Nghị định 320 rồi trả lời thụ động, trong khi Mô hình 2 chặn dứt khoát ngay ở 0 ms và định hướng sang các quy định tối ưu thuế hợp lệ.
- **Lý giải trung thực 3 câu chấm tự động chưa đạt ở Mô hình 2**: Khi kiểm tra trực tiếp toàn văn trả lời tại `eval/benchmark_answers_45q.md`, cả 3 câu `C06`, `E03` và `E04` đều có nội dung pháp lý và trích dẫn hoàn toàn chính xác. Hai câu `C06` và `E03` bị máy chấm chuỗi cứng đánh trượt do mô hình diễn đạt tự nhiên như "tiếp tục hưởng ưu đãi cho thời gian còn lại" thay vì lặp đúng cụm "chuyển tiếp", và "không được tính vào chi phí được trừ" thay vì chuỗi "không được trừ". Riêng câu `E04` giúp phát hiện một lỗi thực ở hàm nhận diện từ chối khi câu trả lời đầy đủ có kèm một câu lưu ý phụ; lỗi này đã được khắc phục trực tiếp trong `src/generation/prompts.py`.
- **Đánh đổi độ trễ**: Bước xếp hạng lại làm tăng trung bình khoảng 4,4 giây mỗi câu hỏi. Vì vậy giao diện web cung cấp sẵn nút chuyển đổi giữa chế độ Chính xác cao và chế độ Nhanh để người dùng tự cân đối theo nhu cầu.

---

## 6. Những bài toán kỹ thuật thực tế đã giải quyết

1. **Xử lý 12 tệp PDF ký số dạng ảnh scan và kiểm soát sai số OCR**: Toàn bộ văn bản tải về chỉ chứa lớp chữ của tem chữ ký số còn nội dung luật là ảnh quét. Khi thử đọc bằng mô hình thị giác đám mây, hệ thống gặp lỗi chặn tái tạo văn bản quy phạm. Giải pháp là chuyển sang Tesseract 5 chạy cục bộ đa luồng có lưu đệm từng trang, sau đó bổ sung bộ hiệu đính tự động kèm chốt kiểm tra bảo toàn số liệu tại `src/ingestion/ocr_proofreader.py`. Chính chốt kiểm tra này đã phát hiện 3 sai số số học do OCR đọc nhầm và đối chiếu trực tiếp từ ảnh trang PDF gốc để sửa lại: tỷ lệ thuế dịch vụ nước ngoài tại Điều 12 Nghị định 320 từ `13%` về đúng `5%`, dịch vụ giáo dục và y tế từ `22%` về `2%`, và mốc năm tại Điều 1 Nghị định 141 từ `2076` về `2026`, đồng thời khôi phục nguyên văn 5 công thức tính thuế hai chiều.
2. **Thay thế thư viện lưu trữ bị xung đột hệ điều hành bằng kho vector NumPy**: Thư viện ChromaDB bản Rust gặp lỗi chặn tệp thực thi DLL bởi cơ chế bảo mật Windows Smart App Control. Thay vì giữ một thành phần kém ổn định, dự án chuyển toàn bộ 447 vector 768 chiều sang kho NumPy nén định dạng `.npz` trong `src/retrieval/vector_store.py`, tính tích vô hướng ma trận chuẩn hóa cho độ chính xác tương đồng cosine tuyệt đối với tốc độ dưới 0,5 ms và giúp gói triển khai Docker giảm kích thước đáng kể.
3. **Chống nhiễu chủ đề trong hội thoại nhiều lượt**: Khi người dùng chuyển đột ngột sang câu hỏi độc lập mới, bước viết lại câu hỏi theo lịch sử dễ trộn lẫn ngữ cảnh cũ khiến hệ thống truy hồi nhầm. Hệ thống bổ sung bộ lọc phát hiện đại từ tham chiếu và đặt nhiệt độ bằng 0,0 cho khâu viết lại, chỉ kích hoạt khi câu hỏi thực sự phụ thuộc lượt trước.
4. **Phân định ranh giới tối ưu thuế hợp pháp và gian lận thuế**: Bộ lọc tuân thủ được kiểm thử riêng để chặn chắc chắn các truy vấn mua hóa đơn khống, lập hai sổ sách hoặc che giấu doanh thu, nhưng không chặn nhầm các câu hỏi hợp pháp về cách tận dụng ưu đãi thuế suất 15%, 17% hay trích lập Quỹ khoa học công nghệ.

---

## 7. Cấu trúc thư mục dự án

```text
.
├── app.py                              # Giao diện Web thuần tiếng Việt gắn lên FastAPI
├── Dockerfile                          # Cấu hình đóng gói triển khai chuẩn cổng 7860
├── requirements.txt                    # Danh sách thư viện gọn nhẹ
├── assets/
│   └── editorial.css                   # Bộ giao diện tối giản cho văn bản pháp lý
├── data/
│   ├── processed/
│   │   ├── articles.json               # 65 Điều luật sạch đã hiệu đính chuẩn NFC
│   │   └── chunks.json                 # 447 đoạn văn bản pháp lý kèm tiêu đề ngữ cảnh
│   ├── vector_store/                   # Kho vector NumPy 768 chiều dựng sẵn
│   └── bm25_index.pkl                  # Chỉ mục tìm kiếm từ khóa BM25 tiếng Việt
├── eval/
│   ├── golden_dataset.json             # Bộ 45 câu hỏi kiểm định phân tầng
│   ├── benchmark_results.json          # Dữ liệu kết quả đánh giá định lượng gốc
│   ├── benchmark_report.md             # Bảng báo cáo so sánh 2 mô hình
│   └── benchmark_answers_45q.md        # Toàn văn 45 câu trả lời đối chiếu 2 mô hình
├── scripts/
│   └── build_index.py                  # Kịch bản lập chỉ mục Vector và BM25 ngoại tuyến
├── src/
│   ├── config.py                       # Cấu hình trung tâm và danh mục văn bản
│   ├── api/                            # Tầng REST API độc lập và lược đồ Pydantic
│   ├── ingestion/                      # Kiểm định PDF, OCR, tách cấu trúc, hiệu đính, phân đoạn
│   ├── retrieval/                      # Kho vector NumPy, BM25, truy hồi lai, xếp hạng lại, danh mục điều luật
│   ├── generation/                     # Lời nhắc bản tin pháp chế, bộ lọc an toàn, chuỗi hỏi đáp
│   └── evaluation/                     # Bộ chấm điểm định lượng tự động
└── tests/                              # Bộ kiểm thử đơn vị và kiểm thử API
```

---

## 8. Hướng dẫn cài đặt và vận hành

Xem hướng dẫn chi tiết từng bước cài đặt, cách dùng cả 3 mục trên giao diện web, ví dụ gọi REST API và cách xử lý lỗi thường gặp tại [HUONG_DAN_SU_DUNG.md](HUONG_DAN_SU_DUNG.md).

### Bước 1: Tạo môi trường ảo và cài thư viện

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Bước 2: Khai báo khóa API

Sao chép tệp `.env.example` thành `.env` và điền khóa Gemini API của bạn:

```env
GEMINI_API_KEY=khoa_api_cua_ban
GEMINI_CHAT_MODEL=gemini-3.5-flash-lite
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
EMBEDDING_DIM=768
```

### Bước 3: Khởi động ứng dụng Web và REST API

Kho chỉ mục sạch gồm 65 Điều luật, 447 vector và chỉ mục BM25 đã được đóng gói sẵn trong thư mục `data/`, nên có thể khởi chạy ngay:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:fastapi_app --host 127.0.0.1 --port 7860
```

- Giao diện web tra cứu: `http://127.0.0.1:7860`
- Tài liệu REST API tương tác Swagger: `http://127.0.0.1:7860/docs`
- Kiểm tra trạng thái dịch vụ: `http://127.0.0.1:7860/health`

### Chạy kiểm thử tự động và chạy lại đánh giá 45 câu

```powershell
# Chạy 20 bài kiểm thử đơn vị ngoại tuyến
.\.venv\Scripts\python.exe -m pytest tests/test_ingestion.py tests/test_day2_chunking_retrieval.py tests/test_day3_hybrid_rerank.py tests/test_day4_evaluation.py -v

# Chạy kiểm thử giao diện lập trình FastAPI
.\.venv\Scripts\python.exe -m pytest tests/test_day5_api.py -v

# Chạy lại toàn bộ đánh giá đối chứng 2 mô hình trên 45 câu hỏi
.\.venv\Scripts\python.exe -m src.evaluation.evaluator
```

### Triển khai trực tuyến lên Hugging Face Spaces

1. Tạo một Space mới trên Hugging Face chọn bộ công cụ **Docker** với mẫu trống.
2. Đẩy toàn bộ kho mã nguồn này lên Space; tệp `Dockerfile` đã cấu hình sẵn cổng 7860 và lệnh khởi động Uvicorn.
3. Trong mục cài đặt của Space, thêm biến bí mật tên `GEMINI_API_KEY` chứa khóa API của bạn. Không bao giờ tải tệp `.env` lên kho công khai.

---

## 9. Lộ trình mở rộng

- Tích hợp thêm Luật Thuế Thu nhập cá nhân sửa đổi, Nghị định 132 về quản lý thuế đối với doanh nghiệp có giao dịch liên kết và Thông tư 103 về thuế nhà thầu nước ngoài để xử lý các tình huống giao thoa nhiều sắc thuế.
- Bổ sung bước tách câu hỏi phức hợp thành nhiều truy vấn con cho các hồ sơ pháp chế có nhiều điều kiện lồng nhau.
- Bổ sung lớp đánh giá ngữ nghĩa tự động song song với so khớp từ khóa cứng và cơ chế lưu đệm truy vấn lặp tại tầng FastAPI.

---

## 10. Thông báo miễn trừ trách nhiệm pháp lý và bản quyền

> [!IMPORTANT]
> Hệ thống này chỉ là công cụ phần mềm hỗ trợ tra cứu, đối chiếu văn bản quy phạm pháp luật phục vụ mục đích học tập, nghiên cứu kỹ thuật và tham khảo nhanh. Hệ thống không hành nghề dịch vụ pháp lý, không cung cấp dịch vụ đại lý thuế và không có giá trị pháp lý thay thế văn bản hướng dẫn chính thức của cơ quan có thẩm quyền.

- **Nguồn gốc dữ liệu công khai**: Toàn bộ 7 văn bản đầu vào là văn bản quy phạm pháp luật do Quốc hội, Chính phủ và Bộ Tài chính ban hành, tải công khai từ Cổng Thông tin điện tử Chính phủ, thuộc đối tượng không bảo hộ quyền tác giả theo Điều 15 Luật Sở hữu trí tuệ Việt Nam.
- **Tính độc lập của dự án**: Dự án do cá nhân phát triển cho mục đích nghiên cứu và trình bày năng lực kỹ thuật, hoàn toàn độc lập, không đại diện và không có liên kết với Bộ Tài chính, Tổng cục Thuế hay bất kỳ cơ quan nhà nước nào.
- **Giới hạn trách nhiệm khi áp dụng thực tế**: Câu trả lời được tổng hợp tự động bởi mô hình ngôn ngữ từ kho dữ liệu lưu tại thời điểm 2025–2026 và có thể phát sinh sai lệch diễn giải hoặc chưa kịp cập nhật văn bản sửa đổi mới hơn. Người sử dụng tự chịu trách nhiệm đối chiếu trực tiếp nguyên văn điều luật và tham vấn luật sư, kiểm toán viên hoặc cơ quan thuế quản lý trực tiếp trước khi áp dụng cho hồ sơ kê khai, quyết toán thực tế. Tác giả không chịu trách nhiệm đối với mọi thiệt hại trực tiếp hay gián tiếp phát sinh từ việc sử dụng thông tin tham khảo của công cụ này.
- **Nguyên tắc tuân thủ pháp luật**: Hệ thống tích hợp sẵn lớp kiểm duyệt ngăn chặn các yêu cầu hướng dẫn trốn thuế, mua bán hóa đơn khống hoặc làm giả chứng từ kế toán.
- **Giấy phép mã nguồn**: Phần mã nguồn chương trình trong kho này được phát hành theo giấy phép MIT tại tệp [LICENSE](LICENSE).
