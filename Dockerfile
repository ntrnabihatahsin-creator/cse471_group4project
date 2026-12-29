# Used by Render. It installs Tesseract, so image reading works online too.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ben && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV OMP_THREAD_LIMIT=1
RUN useradd --create-home app && chown -R app /app
USER app
CMD gunicorn app:app --preload --workers 1 --threads 8 --timeout 180 --bind 0.0.0.0:${PORT:-10000}
