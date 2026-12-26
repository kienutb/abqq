# Stage 1: Build React SPA (frontend/dist)
FROM node:22-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Base image Python cho Backend AQBB + phục vụ frontend/dist
FROM python:3.13-slim AS backend

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Cài đặt thư viện hệ thống cần thiết
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency definition
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source code, config, alembic, templates và frontend/dist
COPY app/ ./app/
COPY config/ ./config/
COPY alembic.ini .
COPY alembic/ ./alembic/
COPY templates/ ./templates/
COPY --from=frontend-builder /frontend/dist ./frontend/dist

# Tạo thư mục lưu trữ dữ liệu và upload với phân quyền an toàn
RUN mkdir -p /app/data/uploads /app/data/banks /app/data/exports && chmod -R 755 /app/data

EXPOSE 9000

# Chạy Uvicorn với production settings
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9000"]
