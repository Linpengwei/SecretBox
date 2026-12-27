FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SECRETBOX_HOME=/var/lib/secretbox
WORKDIR /app

COPY requirements.lock .
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.lock \
    && python -m pip check \
    && groupadd --gid 10001 secretbox \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin secretbox \
    && install -d -o 10001 -g 10001 -m 0700 "$SECRETBOX_HOME/data" "$SECRETBOX_HOME/keys"

COPY app ./app
USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/ready', timeout=3).close()"]

CMD ["python", "-m", "app.manage", "serve", "--container"]
