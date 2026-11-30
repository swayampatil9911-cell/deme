# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# DEME - Flask + SQLite app, served by gunicorn.
#
#   builder       -> installs Python deps into an isolated virtualenv
#   runtime-base  -> slim image + non-root user + the venv
#   test          -> runs the unit tests + an import smoke test
#                    (docker build --target test .)
#   runtime       -> final image (default target, used by docker compose)
# ---------------------------------------------------------------------------
ARG PYTHON_VERSION=3.12

# ---- builder ---------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

# Only requirements.txt is copied here so the dependency layer is cached
# until the dependency list actually changes.
COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

# ---- runtime-base ----------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS runtime-base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}" \
    TZ=Asia/Kolkata \
    DEME_DATA_DIR=/data \
    DEME_DB_PATH=/data/deme.db

# Unprivileged user. /data is created and owned by it so that a fresh named
# volume mounted there inherits the right ownership.
RUN groupadd --system --gid 10001 deme \
 && useradd  --system --uid 10001 --gid deme --home-dir /app --shell /usr/sbin/nologin deme \
 && mkdir -p /app /data \
 && chown deme:deme /data

COPY --from=builder /opt/venv /opt/venv

# The daily 08:00 scheduler and all date logic use the local timezone, so fail
# the build early if timezone data is missing from the base image.
RUN python -c "import zoneinfo; zoneinfo.ZoneInfo('Asia/Kolkata')"

WORKDIR /app

# ---- test ------------------------------------------------------------------
FROM runtime-base AS test
COPY app.py database.py ./
COPY engines ./engines
COPY templates ./templates
COPY static ./static
COPY tests ./tests
# Import the real app (catches syntax/import errors) and run the unit tests,
# both against a throw-away database.
RUN DEME_DB_PATH=/tmp/deme-import-check.db python -c "import app" \
 && python -m unittest discover -s tests -v

# ---- runtime (final) -------------------------------------------------------
FROM runtime-base AS runtime

LABEL org.opencontainers.image.title="DEME" \
      org.opencontainers.image.description="Data-Driven Expiry Management Engine (multi-tenant, voice-first)"

# Application code is root-owned and read-only for the app user.
COPY app.py database.py ./
COPY engines ./engines
COPY templates ./templates
COPY static ./static

COPY docker/entrypoint.sh   /usr/local/bin/docker-entrypoint.sh
COPY docker/healthcheck.py  /usr/local/bin/healthcheck.py
COPY docker/gunicorn.conf.py /etc/deme/gunicorn.conf.py

# Strip CRLF (Windows checkouts) so the shebang line always works.
RUN sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh \
 && chmod 0755 /usr/local/bin/docker-entrypoint.sh

USER deme
EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "/usr/local/bin/healthcheck.py"]

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["gunicorn", "--config", "/etc/deme/gunicorn.conf.py", "app:app"]
