# Burhan API: OCR (Tesseract + fine-tuned Urdu model), NLP (clause segmentation + NER), RAG clause checks.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/data/hf-cache

# Tesseract with English; the Urdu model (urd_legal) ships in the repo under backend/modules/document_intelligence/models/tessdata
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng libgl1 libglib2.0-0 curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# CPU-only PyTorch (about 200 MB instead of several GB with CUDA)
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu

# requirements-api.txt includes these two files with -r, so they must be in the image before pip runs
COPY requirements-api.txt ./
COPY backend/modules/nlp/requirements.txt backend/modules/nlp/requirements.txt
COPY backend/modules/document_intelligence/requirements-core.txt backend/modules/document_intelligence/requirements-core.txt
RUN pip install -r requirements-api.txt

COPY . .

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD curl -fsS http://localhost:8000/health || exit 1

# Apply pending migrations, then serve. The bge-m3 model downloads once into HF_HOME (keep the volume).
CMD ["sh", "-c", "python scripts/migrate.py && uvicorn backend.main:app --host 0.0.0.0 --port 8000"]
