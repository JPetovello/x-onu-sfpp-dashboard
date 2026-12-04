FROM python:3.13-alpine@sha256:1a63a53928ce53d2b0baf08092a703f4840ac5dfbd61fd48802dbf48e08c801e

RUN apk add --no-cache \
    'busybox=1.37.0-r32' \
    'libcrypto3=3.5.10-r0' \
    'libssl3=3.5.10-r0' \
    'musl=1.2.6-r3' \
    'musl-utils=1.2.6-r3' \
    'ssl_client=1.37.0-r32' \
    'zlib=1.4-r0'

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DATA_DIR=/data
ENV HOME=/tmp

ARG DASHBOARD_VERSION=development
ENV DASHBOARD_VERSION=${DASHBOARD_VERSION}

WORKDIR /app

COPY requirements.lock .

RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.lock \
    && python -m pip uninstall -y pip \
    && mkdir -p /data /tmp/.gunicorn \
    && chown -R 99:100 /app /data /tmp/.gunicorn

COPY app.py .
COPY advanced.py .
COPY alerts.py .
COPY tx_health.py .
COPY notifications.py .
COPY retention.py .
COPY telemetry_history.py .
COPY browser_auth.py .
COPY browser_sessions.py .
COPY web_templates ./web_templates
COPY static ./static

RUN chown -R 99:100 /app

USER 99:100

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=3).read()"]

CMD ["gunicorn", "--workers", "1", "--threads", "4", "--bind", "0.0.0.0:8080", "--access-logfile", "-", "app:app"]
