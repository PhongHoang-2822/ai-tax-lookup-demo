# Ảnh nền Python 3.12 gọn nhẹ, tương thích chuẩn Hugging Face Spaces Docker SDK
FROM python:3.12-slim

# Cấu hình biến môi trường chạy mượt và không lưu bộ đệm log
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    GRADIO_SERVER_NAME=0.0.0.0 \
    GRADIO_SERVER_PORT=7860

# Tạo người dùng không có quyền quản trị theo chuẩn bảo mật Hugging Face Spaces (UID 1000)
RUN useradd -m -u 1000 user
WORKDIR /home/user/app

# Cài đặt thư viện trước để tận dụng bộ nhớ đệm Docker
COPY --chown=user requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Sao chép mã nguồn, giao diện và kho chỉ mục dựng sẵn (articles, chunks, vector_store, bm25)
COPY --chown=user app.py ./
COPY --chown=user assets/ ./assets/
COPY --chown=user src/ ./src/
COPY --chown=user eval/ ./eval/
COPY --chown=user data/processed/ ./data/processed/
COPY --chown=user data/vector_store/ ./data/vector_store/
COPY --chown=user data/bm25_index.pkl ./data/bm25_index.pkl

USER user

EXPOSE 7860

CMD ["uvicorn", "app:fastapi_app", "--host", "0.0.0.0", "--port", "7860"]
