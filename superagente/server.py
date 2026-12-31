"""Servidor FastAPI + interface web do SuperAgente."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .catalog import PROVIDERS, resolve_provider
from .connectivity import PROBE
from .config import SETTINGS
from .gateway import Gateway
from .models import DEPTHS, RunOptions, RunState
from .orchestrator import Council
from .research import WebResearcher
from .roster import build_roster

WEB_DIR = Path(__file__).resolve().parent / "web"

app = FastAPI(title="SuperAgente", version="1.0.0", docs_url="/api/docs")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

gateway: Gateway | None = None
council: Council | None = None
researcher: WebResearcher | None = None
store = None


def get_services() -> tuple[Gateway, Council, Any]:
    global gateway, council, researcher, store
    if gateway is None:
        from .store import RunStore

        gateway = Gateway(SETTINGS)
        researcher = WebResearcher(SETTINGS)
        council = Council(SETTINGS, gateway, researcher)
        store = RunStore()
    return gateway, council, store  # type: ignore[return-value]


@app.on_event("startup")
async def _startup() -> None:
    get_services()


@app.on_event("shutdown")
async def _shutdown() -> None:
    if gateway is not None:
        await gateway.aclose()
    if researcher is not None:
        await researcher.aclose()


# --------------------------------------------------------------------- modelos HTTP
class KeyPayload(BaseModel):
    provider: str
    keys: list[str] = Field(default_factory=list)
    persist: bool = False


class RunPayload(BaseModel):
    question: str
    agents: int = SETTINGS.default_agents
    depth: Literal["rapido", "padrao", "profundo"] = "padrao"  # type: ignore[assignment]
    research: Literal["auto", "on", "off"] = "auto"
    debate_rounds: int = 1
    roster: list[str] = Field(default_factory=list)
    max_tokens: int | None = None
    temperature: float | None = None
    force_demo: bool = False


# --------------------------------------------------------------------- estado
async def _demo_status(force_probe: bool = False) -> tuple[bool, set[str]]:
    """Modo demo? Só quando nenhum provedor com chave estiver realmente acessível."""
    results = await PROBE.run(SETTINGS, force=force_probe)
    usable = {slug for slug, res in results.items() if res.get("ok")}
    if SETTINGS.demo_forced:
        return True, usable
    if SETTINGS.demo_disabled:
        return False, usable
    return (not usable), usable


@app.get("/api/health")
async def health() -> dict[str, Any]:
    _, _, store_ = get_services()
    demo, usable = await _demo_status()
    return {
        "ok": True,
        "demo": demo,
        "active_runs": store_.active_count(),
        "providers_configured": len(SETTINGS.configured_providers()),
        "providers_usable": sorted(usable),
    }


@app.get("/api/state")
async def state() -> dict[str, Any]:
    _, _, store_ = get_services()
    demo, usable = await _demo_status()
    return {
        "demo": demo,
        "demo_mode": SETTINGS.demo,
        "configured": sorted(usable),
        "probe": PROBE.data,
        "defaults": {
            "agents": SETTINGS.default_agents,
            "max_agents": SETTINGS.max_agents,
            "depth": SETTINGS.default_depth,
            "research": SETTINGS.research,
            "max_tokens": SETTINGS.max_tokens,
            "temperature": SETTINGS.temperature,
        },
        "depths": DEPTHS,
        "history": store_.history()[:12],
        "version": app.version,
    }


@app.get("/api/providers")
async def providers() -> dict[str, Any]:
    demo, usable = await _demo_status()
    out = []
    for p in PROVIDERS:
        keys = SETTINGS.keys_for(p.slug)
        probe = PROBE.data.get(p.slug, {})
        out.append(
            {
                "slug": p.slug,
                "name": p.name,
                "console": p.console,
                "free_note": p.free_note,
                "requires_key": p.requires_key,
                "hint": p.hint,
                "configured": (p.slug in usable) or (not p.requires_key),
                "reachable": bool(probe.get("ok")) if p.requires_key else None,
                "probe_error": probe.get("error", ""),
                "keys": len(keys),
                "key_env": p.key_env[0] if p.key_env else "",
                "models": [{"id": m.id, "tier": m.tier, "note": m.note} for m in p.models],
            }
        )
    out.sort(key=lambda x: (not x["configured"], -max([m["tier"] for m in x["models"]] or [0]), x["name"]))
    return {"providers": out, "demo": demo, "usable": sorted(usable)}


@app.get("/api/probe")
async def probe(force: bool = True) -> dict[str, Any]:
    """Refaz o teste de conexão de todos os provedores com chave."""
    demo, usable = await _demo_status(force_probe=force)
    return {"demo": demo, "usable": sorted(usable), "results": PROBE.data}


@app.post("/api/keys")
async def set_keys(payload: KeyPayload) -> dict[str, Any]:
    provider = resolve_provider(payload.provider)
    if provider is None:
        raise HTTPException(404, f"provedor desconhecido: {payload.provider}")
    clean = [k.strip() for k in payload.keys if k and len(k.strip()) >= 8]
    count = SETTINGS.set_keys(provider.slug, clean, persist=payload.persist)
    gateway_, _, _ = get_services()
    models: list[str] = []
    error = ""
    if clean:
        try:
            models = await asyncio.wait_for(gateway_.list_models(provider.slug), timeout=15)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)[:300]
    demo, usable = await _demo_status(force_probe=True) if clean else await _demo_status()
    return {
        "ok": not error or not clean,
        "provider": provider.slug,
        "saved": count,
        "models": models[:80],
        "error": error,
        "demo": demo,
        "configured": sorted(usable),
    }


@app.delete("/api/keys/{slug}")
async def clear_keys(slug: str) -> dict[str, Any]:
    provider = resolve_provider(slug)
    if provider is None:
        raise HTTPException(404, "provedor desconhecido")
    SETTINGS.set_keys(provider.slug, [], persist=False)
    demo, usable = await _demo_status(force_probe=True)
    return {"ok": True, "demo": demo, "configured": sorted(usable)}


@app.get("/api/models/{slug}")
async def discover_models(slug: str) -> dict[str, Any]:
    gateway_, _, _ = get_services()
    try:
        models = await asyncio.wait_for(gateway_.list_models(slug), timeout=20)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, str(exc)[:300])
    return {"provider": slug, "models": models}


# --------------------------------------------------------------------- execução
@app.post("/api/run")
async def start_run(payload: RunPayload) -> dict[str, Any]:
    question = (payload.question or "").strip()
    if len(question) < 3:
        raise HTTPException(400, "escreva uma pergunta")

    _, council_, store_ = get_services()
    if store_.active_count() >= 3:
        raise HTTPException(429, "já existem 3 conselhos rodando; espere um terminar")

    demo_now, usable = await _demo_status()
    force_demo = bool(payload.force_demo or demo_now)
    if force_demo:
        from .roster import demo_roster

        agents = demo_roster(max(2, min(payload.agents, SETTINGS.max_agents)))
    else:
        agents = build_roster(SETTINGS, payload.agents, payload.roster, usable=usable)
        if agents and all(a.demo for a in agents):
            force_demo = True

    opts = RunOptions(
        agents=len(agents),
        depth=payload.depth,
        research=payload.research,
        debate_rounds=max(0, min(payload.debate_rounds, 2)),
        roster=payload.roster,
        max_tokens=payload.max_tokens or SETTINGS.max_tokens,
        temperature=SETTINGS.temperature if payload.temperature is None else payload.temperature,
    )
    state = RunState.new(question, opts)
    state.agents = agents
    state.demo = force_demo
    rec = store_.add(state)

    async def runner() -> None:
        try:
            await council_.run(state, rec.emit)
        finally:
            rec.done = True

    rec.task = asyncio.create_task(runner())
    return {"run_id": state.id, "agents": [a.public() for a in agents], "demo": force_demo}


@app.get("/api/stream/{run_id}")
async def stream(run_id: str, request: Request) -> StreamingResponse:
    _, _, store_ = get_services()
    rec = store_.get(run_id)
    if rec is None:
        raise HTTPException(404, "execução não encontrada")

    async def gen():
        queue = rec.subscribe()
        try:
            for ev in list(rec.events):
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            if rec.done:
                yield f"data: {json.dumps({'type': 'end'})}\n\n"
                return
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    if ev.get("type") in ("done", "error"):
                        yield f"data: {json.dumps({'type': 'end'})}\n\n"
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            rec.unsubscribe(queue)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


@app.get("/api/runs")
async def runs() -> dict[str, Any]:
    _, _, store_ = get_services()
    return {"runs": store_.history()}


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    _, _, store_ = get_services()
    rec = store_.get(run_id)
    if rec is None:
        raise HTTPException(404, "execução não encontrada")
    return rec.state.public()


# --------------------------------------------------------------------- interface
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(str(WEB_DIR / "index.html"))


@app.get("/favicon.ico")
async def favicon() -> JSONResponse:
    return JSONResponse({}, status_code=204)


def main() -> None:
    import uvicorn

    port = int(os.getenv("SA_PORT", SETTINGS.port) or 8000)
    uvicorn.run(
        "superagente.server:app",
        host=os.getenv("SA_HOST", "0.0.0.0"),
        port=port,
        log_level=SETTINGS.log_level,
        reload=False,
    )


if __name__ == "__main__":
    main()
