#!/usr/bin/env bash
# Sobe o SuperAgente. Uso: ./run.sh [porta]
set -e
cd "$(dirname "$0")"
PORT="${1:-${SA_PORT:-8000}}"
command -v python3 >/dev/null || { echo "python3 não encontrado"; exit 1; }
python3 -c "import fastapi, uvicorn, httpx" 2>/dev/null || {
  echo "→ instalando dependências…"
  python3 -m pip install --quiet -r requirements.txt || python3 -m pip install --quiet --break-system-packages -r requirements.txt
}
echo "→ SuperAgente em http://localhost:${PORT}"
exec python3 -m uvicorn superagente.server:app --host 0.0.0.0 --port "$PORT"
