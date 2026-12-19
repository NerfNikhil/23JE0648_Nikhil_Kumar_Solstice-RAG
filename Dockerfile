FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 OMP_NUM_THREADS=2
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
COPY requirements*.txt ./
ARG INSTALL_MODELS=false
RUN pip install -r requirements.txt && \
    if [ "$INSTALL_MODELS" = "true" ]; then \
      pip install --index-url https://download.pytorch.org/whl/cpu torch==2.8.0+cpu && \
      pip install -r requirements-models.txt; \
    fi
COPY *.py ./
COPY data/ data/
COPY --from=web /web/dist ./frontend/dist
RUN useradd -m solstice
USER solstice
CMD ["sh","-c","exec python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
