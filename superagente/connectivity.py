"""
Sonda de conectividade.

Ter a chave não garante que a API esteja acessível: pode ser rede corporativa,
sandbox sem saída, firewall, chave errada. Antes de montar o conselho o
SuperAgente faz um GET /models em cada provedor com chave (em paralelo, com
timeout curto) e guarda o resultado por alguns minutos.

Provedores que não respondem saem do elenco automático — e se nenhum responder,
o app entra em modo demo em vez de te entregar uma parede de erros.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from .catalog import PROVIDERS, resolve_provider
from .config import Settings

TTL = 240.0


class ProbeCache:
    def __init__(self, ttl: float = TTL):
        self.ttl = ttl
        self.data: dict[str, dict[str, Any]] = {}
        self.at: float = 0.0
        self._lock = asyncio.Lock()

    async def run(self, settings: Settings, force: bool = False) -> dict[str, dict[str, Any]]:
        if not force and self.data and (time.time() - self.at) < self.ttl:
            return self.data
        async with self._lock:
            if not force and self.data and (time.time() - self.at) < self.ttl:
                return self.data
            slugs = [p.slug for p in PROVIDERS if p.requires_key and settings.has_keys(p.slug)]
            if not slugs:
                self.data = {}
                self.at = time.time()
                return self.data
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(7.0, connect=5.0), follow_redirects=True
            ) as client:
                results = await asyncio.gather(
                    *[self._one(client, settings, s) for s in slugs], return_exceptions=True
                )
            out: dict[str, dict[str, Any]] = {}
            for slug, res in zip(slugs, results):
                if isinstance(res, Exception):
                    out[slug] = {"ok": False, "status": None, "error": type(res).__name__, "ms": 0}
                else:
                    out[slug] = res
            self.data = out
            self.at = time.time()
            return out

    async def _one(self, client: httpx.AsyncClient, settings: Settings, slug: str) -> dict[str, Any]:
        provider = resolve_provider(slug)
        if provider is None:
            return {"ok": False, "status": None, "error": "desconhecido", "ms": 0}
        key = (settings.keys_for(slug) or [""])[0]
        headers = {"User-Agent": "SuperAgente/1.0"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        for k, v in provider.headers:
            headers[k] = v
        url = f"{provider.base_url.rstrip('/')}/models"
        started = time.time()
        try:
            r = await client.get(url, headers=headers)
            ms = int((time.time() - started) * 1000)
            if r.status_code < 400:
                try:
                    payload = r.json()
                    items = payload.get("data", payload if isinstance(payload, list) else [])
                    n = len(items) if isinstance(items, list) else 0
                except Exception:
                    n = 0
                return {"ok": True, "status": r.status_code, "ms": ms, "models": n, "error": ""}
            if r.status_code in (401, 403):
                return {
                    "ok": False,
                    "status": r.status_code,
                    "ms": ms,
                    "error": "chave recusada (inválida, expirada ou sem permissão)",
                }
            if r.status_code in (404, 405):
                # rede OK, só não existe /models nesse provedor: dá para usar
                return {
                    "ok": True,
                    "status": r.status_code,
                    "ms": ms,
                    "models": 0,
                    "error": f"sem endpoint /models (HTTP {r.status_code}) — chat deve funcionar",
                }
            return {"ok": False, "status": r.status_code, "ms": ms, "error": f"HTTP {r.status_code}"}
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "status": None,
                "ms": int((time.time() - started) * 1000),
                "error": f"sem conexão ({type(exc).__name__})",
            }

    def usable(self) -> set[str]:
        return {slug for slug, res in self.data.items() if res.get("ok")}


PROBE = ProbeCache()
