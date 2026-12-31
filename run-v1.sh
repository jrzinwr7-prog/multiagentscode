#!/usr/bin/env bash
# Sobe a interface v1 (mantida para comparação). Uso: ./run-v1.sh [porta]
set -e
cd "$(dirname "$0")"
PORT="${1:-${SA_PORT:-8000}}"
exec python3 -m uvicorn superagente.server:app --host 0.0.0.0 --port "$PORT"
