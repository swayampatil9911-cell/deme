"""Gunicorn settings for DEME.

IMPORTANT: keep ``workers = 1``.
app.py starts an APScheduler job (daily 08:00 WhatsApp report) and runs
init_db() at import time. Multiple worker processes would each start their own
scheduler (duplicate reports) and race on database initialisation, and SQLite
only allows one writer at a time anyway. Concurrency comes from threads.
"""
import os

bind = "0.0.0.0:5000"

workers = 1
worker_class = "gthread"
threads = int(os.environ.get("GUNICORN_THREADS", "4"))

timeout = int(os.environ.get("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
keepalive = 5

# /dev/shm is a tmpfs, so this works with a read-only root filesystem.
worker_tmp_dir = "/dev/shm"

accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")
