#!/bin/sh
# Container entrypoint: make sure a session secret exists, then exec the command.
set -eu

DATA_DIR="${DEME_DATA_DIR:-/data}"

if [ ! -d "$DATA_DIR" ] || [ ! -w "$DATA_DIR" ]; then
  echo "[entrypoint] ERROR: data directory '$DATA_DIR' is missing or not writable by uid $(id -u)." >&2
  echo "[entrypoint] If you bind-mounted a host folder, make it writable by uid 10001 or use the default named volume." >&2
  exit 1
fi

# Flask needs a non-empty secret key to sign session cookies. If none is
# provided, generate a strong one once and persist it in the data volume so
# logins survive container restarts.
if [ -z "${DEME_SECRET_KEY:-}" ]; then
  KEY_FILE="$DATA_DIR/.secret_key"
  if [ ! -s "$KEY_FILE" ]; then
    ( umask 077; python -c 'import secrets; print(secrets.token_hex(32))' > "$KEY_FILE" )
    echo "[entrypoint] No DEME_SECRET_KEY set - generated one and stored it in $KEY_FILE"
  fi
  DEME_SECRET_KEY="$(cat "$KEY_FILE")"
fi
export DEME_SECRET_KEY

exec "$@"
