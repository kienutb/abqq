# Base image Python cho Backend AQBB
FROM python:3.11-slim AS backend

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Cài đặt thư viện hệ thống cần thiết (nếu có)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency definition
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source code và templates
COPY app/ ./app/
COPY templates/ ./templates/
COPY data/ ./data/

# Tạo thư mục lưu trữ dữ liệu và upload với phân quyền an toàn
RUN mkdir -p /app/data/uploads /app/data/exports && chmod -R 755 /app/data

EXPOSE 8000

# Chạy Uvicorn với production settings
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

