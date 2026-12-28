# syntax=docker/dockerfile:1
FROM python:3.15.3-slim-bookworm AS runtime

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

RUN groupadd -r appuser && useradd -r -g appuser -u 10001 appuser \
    && mkdir -p /data && chown appuser:appuser /data

# Runtime deps only (dev/test tooling lives in backend/requirements.txt)
RUN pip install "fastapi>=0.110,<1" "uvicorn[standard]>=0.29,<1" "pydantic>=2.6,<3" "pydantic-settings>=2.2,<3" "prometheus_client>=0.20,<1"

COPY --chown=appuser:appuser backend ./backend
COPY --chown=appuser:appuser scripts ./scripts

USER appuser
ENV WARPSPEED_DB_PATH=/data/state.db
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/v1/health')"

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
