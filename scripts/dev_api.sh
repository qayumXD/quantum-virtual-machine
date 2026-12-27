#!/usr/bin/env bash
set -euo pipefail
HOST=${1:-127.0.0.1}
PORT=${2:-8000}
RELOAD=${3:-}

echo "Starting QVM API at http://$HOST:$PORT ..."
if [ -n "$RELOAD" ]; then
  PYTHONPATH=src python3 -m uvicorn api.app:app --host "$HOST" --port "$PORT" "$RELOAD"
else
  PYTHONPATH=src python3 -m uvicorn api.app:app --host "$HOST" --port "$PORT"
fi
