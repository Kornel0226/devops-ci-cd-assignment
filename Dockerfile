# --- 1. szakasz: függőségek telepítése külön rétegbe ---
FROM python:3.12-slim AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# --- 2. szakasz: futtatókörnyezet (kicsi, nem-root) ---
FROM python:3.12-slim
ARG APP_VERSION=dev
ARG GIT_SHA=local
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_VERSION=${APP_VERSION} \
    GIT_SHA=${GIT_SHA} \
    DATABASE_PATH=/data/raktar.db

LABEL org.opencontainers.image.title="raktarkezelo" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}"

RUN useradd --create-home --uid 10001 appuser && mkdir /data && chown appuser /data
COPY --from=builder /install /usr/local
WORKDIR /srv
COPY app ./app

USER appuser
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health').status==200 else 1)"

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "app:create_app()"]
