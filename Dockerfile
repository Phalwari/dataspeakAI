# syntax=docker/dockerfile:1

FROM node:20-slim AS widget-builder

WORKDIR /frontend
COPY package.json package-lock.json tsconfig.json postcss.config.mjs vite.widget.config.ts ./
RUN npm ci --ignore-scripts
COPY src/ ./src/
RUN npx vite build --config vite.widget.config.ts


FROM python:3.11-slim AS builder

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
COPY backend/requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
    && /opt/venv/bin/pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/requirements.txt


FROM python:3.11-slim AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /bin/bash appuser

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appuser backend/ /app/backend/
COPY --from=widget-builder --chown=appuser:appuser /frontend/dist/widget.js /app/backend/static/widget.js

RUN mkdir -p /home/appuser/.cache/huggingface /app/storage_cache /app/data/sqlite_dbs \
    && chown -R appuser:appuser /home/appuser/.cache /app

USER appuser

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app/backend \
    PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=127.0.0.1"]
