"""Servidor falso compatível com a API da OpenAI, para testar o caminho HTTP real."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLAN_JSON = {
    "estrategia": "dividir e revisar",
    "pesquisa": ["teste"],
    "criterios": ["correção", "profundidade"],
    "tarefas": [
        {"id": "t1", "title": "Diagnóstico", "brief": "entender o problema", "owner": "a1"},
        {"id": "t2", "title": "Solução", "brief": "propor caminho", "owner": "a2"},
    ],
}

ANSWER = (
    "## Resposta do agente falso\n\n"
    "- Ponto um sobre o problema\n"
    "- Ponto dois com número 42\n\n"
    "**Risco principal:** nada foi testado de verdade.\n"
)

REVIEW = {
    "nota_geral": 7,
    "concordancias": ["o diagnóstico está correto"],
    "erros": ["faltou citar a fonte"],
    "lacunas": ["sem plano B"],
    "melhorias": ["adicionar métrica"],
    "veredito": "bom, melhora com dados",
}

JUDGE = (
    "## Resposta final do juiz\n\n"
    "1. Primeiro passo concreto.\n"
    "2. Segundo passo mensurável.\n\n"
    "| fase | meta |\n| --- | --- |\n| 1 | provar |\n\n"
    "```meta\n"
    '{"confianca": 88, "concordancias": ["a"], "discordancias": ["b"], '
    '"lacunas": ["c"], "proximos_passos": ["d"]}\n'
    "```\n"
)

VERIFY = {"ok": True, "problemas": [], "correcoes": [], "nota": 9}


def _reply_for(messages: list[dict]) -> str:
    system = (messages[0].get("content", "") if messages else "") or ""
    if "PLANEJADOR" in system:
        return json.dumps(PLAN_JSON, ensure_ascii=False)
    if "JUIZ" in system:
        return JUDGE
    if "REVISOR" in system:
        return json.dumps(REVIEW, ensure_ascii=False)
    if "VERIFICADOR" in system:
        return json.dumps(VERIFY, ensure_ascii=False)
    return ANSWER


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):  # silencia o log
        pass

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            return self._json({"data": [{"id": "fake-a"}, {"id": "fake-b"}]})
        return self._json({"error": "not found"}, 404)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            payload = {}

        if getattr(self.server, "fail_next", 0):
            self.server.fail_next -= 1  # type: ignore[attr-defined]
            return self._json({"error": {"message": "rate limit"}}, 429)

        text = _reply_for(payload.get("messages", []))

        if not payload.get("stream"):
            return self._json(
                {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 10, "completion_tokens": 20}}
            )

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        piece_size = max(1, len(text) // 6)
        for i in range(0, len(text), piece_size):
            chunk = {"choices": [{"delta": {"content": text[i : i + piece_size]}}]}
            self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()
            time.sleep(0.001)
        self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":20}}\n\n')
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class FakeServer:
    def __init__(self) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.fail_next = 0  # type: ignore[attr-defined]
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self) -> "FakeServer":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
