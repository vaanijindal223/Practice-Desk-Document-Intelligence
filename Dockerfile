# Railway deployment image (build context = repository root).
# Local Docker Compose uses backend/Dockerfile with the backend/ context instead.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PRACTICE_DATA_DIR=/data \
    PRACTICE_DB_PATH=/data/practice_desk.db \
    PRACTICE_UPLOAD_DIR=/data/uploads

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    libgl1 \
    libglib2.0-0 \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend ./backend

RUN mkdir -p /data/uploads && chmod +x ./backend/entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["./backend/entrypoint.sh"]
