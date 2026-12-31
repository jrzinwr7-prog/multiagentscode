#!/usr/bin/env bash
# Sobe o SuperAgente 2 (Linux/macOS/WSL). Uso: ./run.sh [porta] [--rede] [--demo]
set -e
cd "$(dirname "$0")"

PORT="${1:-${SA_PORT:-8100}}"
[[ "$PORT" == --* ]] && PORT=8100
REDE=0; DEMO=0
for a in "$@"; do
  [[ "$a" == "--rede" ]] && REDE=1
  [[ "$a" == "--demo" ]] && DEMO=1
done

command -v python3 >/dev/null || { echo "python3 não encontrado"; exit 1; }
python3 -c "import fastapi, uvicorn, httpx" 2>/dev/null || {
  echo "→ instalando dependências…"
  python3 -m pip install --quiet -r requirements.txt || \
    python3 -m pip install --quiet --break-system-packages -r requirements.txt
}

export SA_PORT="$PORT"
export SA_HOST=$([[ $REDE == 1 ]] && echo "0.0.0.0" || echo "127.0.0.1")
[[ $DEMO == 1 ]] && export SA_DEMO=on
export SA_DATA_DIR="${SA_DATA_DIR:-$PWD/data}"

echo ""
echo "  SUPERAGENTE 2 · mente comum"
echo "  Painel:  http://localhost:${PORT}"
if [[ $REDE == 1 ]]; then
  for ip in $(hostname -I 2>/dev/null || ipconfig getifaddr en0 2>/dev/null); do
    case "$ip" in 127.*|169.254.*) ;; *) echo "  Na rede: http://${ip}:${PORT}" ;; esac
  done
  echo "  (só use --rede em rede privada: Tailscale, Wi-Fi de casa)"
fi
echo "  Ctrl+C para parar."
echo ""
exec python3 -m uvicorn superagente.mente.api:app --host "$SA_HOST" --port "$PORT"
