"""Container healthcheck: the login page must answer HTTP 200."""
import sys
import urllib.request

try:
    with urllib.request.urlopen("http://127.0.0.1:5000/login", timeout=4) as resp:
        sys.exit(0 if resp.status == 200 else 1)
except Exception:
    sys.exit(1)
