"""
API HTTP da v2 (FastAPI) + interface.

Tudo protegido por token, exceto /api/health, /api/setup e /api/login.
O app foi feito para rodar na SUA máquina: escute em 127.0.0.1 (padrão) ou no
IP privado do Tailscale/LAN (SA_HOST=0.0.0.0). Nunca exponha na internet.
"""
from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..catalog import PROVIDERS, resolve_provider
from ..config import SETTINGS
from ..connectivity import PROBE
from ..gateway import Gateway
from ..research import WebResearcher
from ..roster import AgentSpec, build_roster, demo_roster
from . import nomos, saidas
from .auth import Porteiro
from .budget import Orcamento
from .conselho import Conselho
from .db import DATA_DIR, DB
from .jobs import Trabalhos
from .scout import Scout
from .vigia import Vigia

WEB_DIR = Path(__file__).resolve().parent.parent / "web2"

app = FastAPI(title="SuperAgente 2", version="3.0.0", docs_url="/api/docs")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

db: DB | None = None
gateway: Gateway | None = None
researcher: WebResearcher | None = None
scout: Scout | None = None
vigia: Vigia | None = None
conselho: Conselho | None = None
trabalhos: Trabalhos | None = None
porteiro: Porteiro | None = None

# Login é OPCIONAL e vem desligado: o app nasce sem senha (roda na sua máquina,
# em 127.0.0.1). Para exigir senha: SA_AUTH=on no .env e configure pelo painel.
AUTH_PADRAO = os.getenv("SA_AUTH", "off").strip().lower() in {"1", "true", "sim", "yes", "on", "ligado"}


def auth_ligado() -> bool:
    """Só exige login se SA_AUTH=on E existir senha configurada."""
    s = servicos()
    return AUTH_PADRAO and s["porteiro"].configurado


def protecao() -> dict[str, Any]:
    s = servicos()
    p = s["porteiro"]
    return {
        "auth": auth_ligado(),
        "configurado": p.configurado,
        "setup_necessario": AUTH_PADRAO and not p.configurado,
        "totp": bool(p.data.get("totp")),
    }


# --------------------------------------------------------------------- serviços
def servicos() -> dict[str, Any]:
    global db, gateway, researcher, scout, vigia, conselho, trabalhos, porteiro
    if db is None:
        db = DB()
        gateway = Gateway(SETTINGS)
        researcher = WebResearcher(SETTINGS)
        scout = Scout(db)
        vigia = Vigia(db)
        conselho = Conselho(db, gateway, SETTINGS, researcher, scout, vigia)
        trabalhos = Trabalhos(db, conselho)
        porteiro = Porteiro()
    return {
        "db": db,
        "gateway": gateway,
        "researcher": researcher,
        "scout": scout,
        "vigia": vigia,
        "conselho": conselho,
        "trabalhos": trabalhos,
        "porteiro": porteiro,
    }


@app.on_event("startup")
async def _startup() -> None:
    s = servicos()
    s["db"].expirar()  # limpa sessões vencidas (snapshots ficam no disco)
    await s["trabalhos"].iniciar()


@app.on_event("shutdown")
async def _shutdown() -> None:
    s = servicos()
    await s["trabalhos"].desligar()
    if s["gateway"]:
        await s["gateway"].aclose()
    if s["researcher"]:
        await s["researcher"].aclose()


# --------------------------------------------------------------------- auth
def _token(request: Request) -> str | None:
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.query_params.get("t")


async def exigir_login(request: Request) -> str:
    if not AUTH_PADRAO:
        return ""  # sem login: o painel é aberto (uso local)
    p: Porteiro = servicos()["porteiro"]
    if not p.configurado:
        raise HTTPException(428, "configure a senha primeiro")
    token = _token(request)
    if not p.validar(token):
        raise HTTPException(401, "não autenticado")
    return token or ""


def _ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else "") or (request.client.host if request.client else "?")


# --------------------------------------------------------------------- modelos
class SetupPayload(BaseModel):
    senha: str
    totp: bool = False


class LoginPayload(BaseModel):
    senha: str
    totp: str = ""


class SessaoPayload(BaseModel):
    pergunta: str
    agentes: int = 3
    duracao_min: int = 20
    dominio: str = ""
    pesquisa: bool = True
    scout: bool = True
    amnesia: bool = False


class EstadoPayload(BaseModel):
    estado: Literal["oficial", "aposentada", "observacao", "quarentena"]


class ChavesPayload(BaseModel):
    provider: str
    keys: list[str] = Field(default_factory=list)
    persist: bool = True


class ScoutPayload(BaseModel):
    capacidade: str


# --------------------------------------------------------------------- rotas base
@app.get("/api/health")
async def health() -> dict[str, Any]:
    s = servicos()
    return {"ok": True, **protecao(), "versao": app.version}


@app.post("/api/setup")
async def setup(payload: SetupPayload, request: Request) -> dict[str, Any]:
    s = servicos()
    p: Porteiro = s["porteiro"]
    if p.configurado:
        raise HTTPException(409, "senha já configurada")
    try:
        info = p.configurar(payload.senha, ativar_totp=payload.totp)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    token = p.login(payload.senha, ip=_ip(request))
    return {"ok": True, "token": token, "auth": auth_ligado(), **info}


@app.post("/api/login")
async def login(payload: LoginPayload, request: Request) -> dict[str, Any]:
    s = servicos()
    p: Porteiro = s["porteiro"]
    try:
        token = p.login(payload.senha, ip=_ip(request), codigo_totp=payload.totp)
    except PermissionError as exc:
        raise HTTPException(429, str(exc))
    if not token:
        raise HTTPException(401, "senha ou código incorretos")
    return {"ok": True, "token": token}


@app.post("/api/logout")
async def logout(request: Request, _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    tok = _token(request)
    if tok:
        s["porteiro"].sair(tok)
    return {"ok": True}


@app.post("/api/panico")
async def panico(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    s["porteiro"].derrubar_tudo()
    await s["trabalhos"].desligar()
    return {"ok": True, "msg": "todas as sessões de login caíram"}


# --------------------------------------------------------------------- estado geral
async def _demo_status() -> tuple[bool, set[str]]:
    resultados = await PROBE.run(SETTINGS)
    usaveis = {slug for slug, r in resultados.items() if r.get("ok")}
    if SETTINGS.demo_forced:
        return True, usaveis
    if SETTINGS.demo_disabled:
        return False, usaveis
    return (not usaveis), usaveis


@app.get("/api/estado")
async def estado(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    demo, usaveis = await _demo_status()
    d: DB = s["db"]
    t: Trabalhos = s["trabalhos"]
    return {
        "demo": demo,
        "usaveis": sorted(usaveis),
        "fila": t.status(),
        "sessoes": d.listar_sessoes(30),
        "memorias": {
            "provisoria": len(d.mem("provisoria")),
            "estavel": len(d.mem("estavel")),
            "arquivada": len(d.mem("arquivada")),
            "revogada": len(d.mem("revogada")),
        },
        "ferramentas": {
            "quarentena": len(d.tools("quarentena")),
            "observacao": len(d.tools("observacao")),
            "oficial": len(d.tools("oficial")),
            "aposentada": len(d.tools("aposentada")),
        },
        "scout": s["scout"].status() | {"tools": len(s["scout"].status()["tools"])},
        "dominios": list(nomos.DOMINIOS.keys()),
        "db_mb": d.tamanho_mb(),
        "snapshots": _contar(DATA_DIR / "snapshots"),
        "versao": app.version,
    }


# --------------------------------------------------------------------- sessões
@app.get("/api/sessoes")
async def listar(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    return {"sessoes": s["db"].listar_sessoes(40)}


@app.post("/api/sessoes")
async def criar(payload: SessaoPayload, _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    pergunta = (payload.pergunta or "").strip()
    if len(pergunta) < 5:
        raise HTTPException(400, "escreva a pergunta")
    n = max(2, min(6, payload.agentes))
    minutos = max(3, min(45, payload.duracao_min))
    demo, usaveis = await _demo_status()

    agentes = demo_roster(n) if demo else build_roster(SETTINGS, n, usable=usaveis)
    if agentes and all(a.demo for a in agentes):
        demo = True

    dominio = payload.dominio.strip() or nomos.detectar_dominio(pergunta)
    if dominio not in nomos.DOMINIOS:
        dominio = "geral"
    orcamento = Orcamento(
        tokens=minutos * 17_500,
        chamadas=minutos * 9,
        segundos=minutos * 60,
        plugins=2,
    )
    opts = {
        "agentes": n,
        "duracao_min": minutos,
        "pesquisa": payload.pesquisa,
        "scout": payload.scout,
        "amnesia": payload.amnesia,
    }
    sess = s["db"].criar_sessao(pergunta, dominio, opts, orcamento.dict(), demo)
    for a in agentes:
        s["db"].add_agente(
            sess["id"],
            {
                "id": a.id,
                "nome": a.name,
                "papel": a.persona,
                "provedor": a.provider,
                "modelo": a.model,
                "tier": a.tier,
                "demo": a.demo,
            },
        )
    await s["trabalhos"].enfileirar(sess["id"])
    return {"ok": True, "sid": sess["id"], "demo": demo, "dominio": dominio, "agentes": [a.public() for a in agentes]}


def _com_urls(sid: str, lista: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Anexa os endereços de cada arquivo: baixar, ver embutido, prévia."""
    for a in lista:
        nome = a["nome"]
        a["url"] = f"/api/sessoes/{sid}/arquivos/{nome}"
        a["url_inline"] = f"/preview/{sid}/{nome}"
        a["preview"] = nome.lower().endswith((".html", ".htm", ".svg"))
    return lista


@app.get("/api/sessoes/{sid}")
async def detalhe(sid: str, _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    sess = s["db"].get_sessao(sid)
    if not sess:
        raise HTTPException(404, "sessão não encontrada")
    d: DB = s["db"]
    return {
        "sessao": sess,
        "agentes": d.agentes(sid),
        "tasks": d.tasks(sid),
        "claims": d.claims(sid, limite=200),
        "sources": d.sources(sid),
        "conflitos": d.conflitos(sid),
        "artefatos": [
            {**a, "conteudo": d.conteudo_artefato(a["id"])} for a in d.artefatos(sid)
        ],
        "messages": d.messages(sid),
        "becos": d.becos(sid),
        "eventos_total": d.ultimo_seq(sid),
        "arquivos": _com_urls(sid, saidas.arquivos_no_disco(sid)),
        "pasta_saidas": str(saidas.pasta_da_sessao(sid)),
    }


@app.get("/api/sessoes/{sid}/arquivos")
async def arquivos(sid: str, _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    if not s["db"].get_sessao(sid):
        raise HTTPException(404, "sessão não encontrada")
    lista = _com_urls(sid, saidas.arquivos_no_disco(sid))
    return {"pasta": str(saidas.pasta_da_sessao(sid)), "arquivos": lista}


@app.get("/api/sessoes/{sid}/arquivos/{nome}")
async def baixar(sid: str, nome: str, inline: int = 0, _: str = Depends(exigir_login)) -> FileResponse:
    s = servicos()
    if not s["db"].get_sessao(sid):
        raise HTTPException(404, "sessão não encontrada")
    caminho = saidas.abrir(sid, nome)
    if caminho is None:
        raise HTTPException(404, "arquivo não encontrado")
    tipo = mimetypes.guess_type(caminho.name)[0] or "text/plain"
    if tipo.startswith("text/") or tipo in ("application/javascript", "application/json", "image/svg+xml"):
        tipo += "; charset=utf-8"
    disp = f'inline; filename="{caminho.name}"' if inline else f'attachment; filename="{caminho.name}"'
    return FileResponse(caminho, media_type=tipo, headers={"Content-Disposition": disp})


@app.get("/preview/{sid}/{nome}")
async def preview(sid: str, nome: str, _: str = Depends(exigir_login)) -> Response:
    """Prévia embutida: serve o arquivo gerado como página, sem forçar download."""
    caminho = saidas.abrir(sid, nome)
    if caminho is None:
        raise HTTPException(404, "arquivo não encontrado")
    if caminho.suffix.lower() in (".html", ".htm"):
        corpo = caminho.read_text(encoding="utf-8", errors="replace")
        return Response(
            content=corpo,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
    tipo = (mimetypes.guess_type(caminho.name)[0] or "text/plain") + "; charset=utf-8"
    return Response(content=caminho.read_bytes(), media_type=tipo, headers={"Cache-Control": "no-store"})


@app.get("/api/sessoes/{sid}/stream")
async def stream(sid: str, request: Request, desde: int = 0) -> StreamingResponse:
    s = servicos()
    p: Porteiro = s["porteiro"]
    if AUTH_PADRAO and not p.validar(_token(request)):
        raise HTTPException(401, "não autenticado")
    if not s["db"].get_sessao(sid):
        raise HTTPException(404, "sessão não encontrada")
    t: Trabalhos = s["trabalhos"]

    def _normal(ev: dict) -> dict:
        """Evento do banco ({seq,tipo,payload}) → formato do navegador ({type,...})."""
        if "type" in ev:
            return ev
        return {**(ev.get("payload") or {}), "type": ev.get("tipo", "?"), "seq": ev.get("seq"), "ts": ev.get("ts")}

    async def gen():
        fila = t.assinar(sid)
        try:
            for ev in t.eventos(sid, desde):
                yield f"data: {json.dumps(_normal(ev), ensure_ascii=False, default=str)}\n\n"
            sess = s["db"].get_sessao(sid) or {}
            if sess.get("estado") in ("concluida", "falhou", "abortada", "falhou_por_provedor"):
                yield f"data: {json.dumps({'type': 'fim'})}\n\n"
                return
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(fila.get(), timeout=15.0)
                    yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
                    if ev.get("type") in ("sessao_concluida", "sessao_abortada", "erro"):
                        sess = s["db"].get_sessao(sid) or {}
                        if sess.get("estado") in ("concluida", "falhou", "abortada", "falhou_por_provedor"):
                            yield f"data: {json.dumps({'type': 'fim'})}\n\n"
                            break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            t.desassinar(sid, fila)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


@app.post("/api/sessoes/{sid}/cancelar")
async def cancelar(sid: str, _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    ok = await s["trabalhos"].cancelar(sid)
    return {"ok": ok}


@app.post("/api/sessoes/{sid}/retomar")
async def retomar(sid: str, _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    ok = await s["trabalhos"].retomar(sid)
    return {"ok": ok}


# --------------------------------------------------------------------- ferramentas (Scout)
@app.get("/api/ferramentas")
async def ferramentas(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    return s["scout"].status()


@app.post("/api/ferramentas/{tid}/estado")
async def ferramenta_estado(tid: str, payload: EstadoPayload, _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    if not s["db"].tool(tid):
        raise HTTPException(404, "ferramenta não encontrada")
    s["db"].set_tool_estado(tid, payload.estado)
    return {"ok": True, "ferramenta": s["db"].tool(tid)}


@app.post("/api/scout/congelar")
async def scout_congelar(payload: dict[str, Any], _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    s["scout"].congelar(bool(payload.get("on", True)))
    return {"ok": True, "congelado": s["scout"].congelado()}


@app.post("/api/scout/propor")
async def scout_propor(payload: ScoutPayload, _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    if not payload.capacidade.strip():
        raise HTTPException(400, "diga qual capacidade você precisa")
    resultado = await s["scout"].propor(payload.capacidade.strip())
    return {"ok": resultado.get("ok", False), **resultado}


# --------------------------------------------------------------------- memória
@app.get("/api/memoria")
async def memoria(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    d: DB = s["db"]
    return {
        "provisorias": d.mem("provisoria"),
        "estaveis": d.mem("estavel"),
        "arquivadas": d.mem("arquivada", limite=80),
        "revogadas": d.mem("revogada", limite=80),
    }


@app.post("/api/memoria/{mid}/estado")
async def memoria_estado(mid: str, payload: dict[str, Any], _: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    novo = str(payload.get("estado") or "")
    if novo not in ("provisoria", "estavel", "arquivada", "revogada"):
        raise HTTPException(400, "estado inválido")
    s["db"].set_memoria_estado(mid, novo, motivo=str(payload.get("motivo") or "manual"))
    return {"ok": True}


@app.post("/api/memoria/manutencao")
async def memoria_manutencao(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    return {"ok": True, **s["vigia"].manutencao()}


@app.post("/api/memoria/regressao")
async def memoria_regressao(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    agentes = [
        {"id": "juiz", "nome": "Auditor de memória", "papel": "juiz", "provedor": "demo", "modelo": "demo", "tier": 3, "demo": True}
    ]
    demo, usaveis = await _demo_status()
    if not demo:
        reais = build_roster(SETTINGS, 1, usable=usaveis)
        if reais:
            a = reais[0]
            agentes = [{"id": a.id, "nome": a.name, "papel": "juiz", "provedor": a.provider, "modelo": a.model, "tier": a.tier, "demo": a.demo}]
    from collections import Counter
    from .bench import TAREFAS

    licoes = [m for m in s["db"].mem(limite=800) if m["estado"] in ("provisoria", "estavel")]
    dominio = Counter(m["dominio"] for m in licoes).most_common(1)[0][0] if licoes else "geral"
    resultado = await s["vigia"].regressao(
        gateway=s["gateway"], agente=agentes[0], dominio=dominio, tarefas=TAREFAS[:3]
    )
    return {**resultado, "dominio": dominio}


# --------------------------------------------------------------------- reputação / saúde
@app.get("/api/reputacao")
async def reputacao(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    return {"reputacao": s["db"].reputacao_todas()}


@app.get("/api/saude")
async def saude(_: str = Depends(exigir_login)) -> dict[str, Any]:
    s = servicos()
    demo, usaveis = await _demo_status()
    resultados = PROBE.data
    d: DB = s["db"]
    return {
        "demo": demo,
        "protecao": protecao(),
        "probe": resultados,
        "usaveis": sorted(usaveis),
        "chaves": {p.slug: len(SETTINGS.keys_for(p.slug)) for p in PROVIDERS},
        "db_mb": d.tamanho_mb(),
        "tools_mb": s["scout"].tools_mb(),
        "disco_livre_mb": s["scout"].espaco_livre_mb(),
        "docker": s["scout"].docker_ok(),
        "ensaio": s["scout"].ensaio,
        "benchs": d.benchs(10),
        "fila": s["trabalhos"].status(),
    }


@app.post("/api/saude/probe")
async def saude_probe(_: str = Depends(exigir_login)) -> dict[str, Any]:
    resultados = await PROBE.run(SETTINGS, force=True)
    return {"ok": True, "probe": resultados, "usaveis": sorted(PROBE.usable())}


@app.post("/api/testar")
async def testar(payload: dict[str, Any] | None = None, _: str = Depends(exigir_login)) -> dict[str, Any]:
    """Faz uma chamada real mínima em cada provedor e devolve o erro, se houver."""
    s = servicos()
    gw: Gateway = s["gateway"]
    pedido = (payload or {}).get("provider") or ""
    slugs = [pedido] if pedido else [p.slug for p in PROVIDERS if SETTINGS.keys_for(p.slug) or not p.requires_key]
    resultados = []
    for slug in slugs:
        prov = resolve_provider(slug)
        if prov is None:
            resultados.append({"provider": slug, "ok": False, "erro": "provedor desconhecido"})
            continue
        modelo = prov.models[0].id
        spec = AgentSpec(id="teste", name="teste", provider=slug, model=modelo, tier=2, persona="juiz")
        try:
            res = await gw.chat(
                spec,
                [{"role": "user", "content": "responda apenas: ok"}],
                kind="teste",
                max_tokens=12,
                timeout=25.0,
                temperature=0.0,
            )
            resultados.append(
                {
                    "provider": slug,
                    "modelo": modelo,
                    "ok": bool(res.ok),
                    "erro": (res.error or "")[:300],
                    "texto": (res.text or "").strip()[:60],
                    "tokens": (res.tokens_in or 0) + (res.tokens_out or 0),
                }
            )
        except Exception as exc:  # noqa: BLE001
            resultados.append({"provider": slug, "modelo": modelo, "ok": False, "erro": f"{type(exc).__name__}: {exc}"[:300]})
    return {"resultados": resultados, "demo": (await _demo_status())[0]}


@app.get("/api/providers")
async def providers(_: str = Depends(exigir_login)) -> dict[str, Any]:
    demo, usaveis = await _demo_status()
    saida = []
    for p in PROVIDERS:
        chaves = SETTINGS.keys_for(p.slug)
        probe = PROBE.data.get(p.slug, {})
        saida.append(
            {
                "slug": p.slug,
                "name": p.name,
                "console": p.console,
                "free_note": p.free_note,
                "requires_key": p.requires_key,
                "configured": (p.slug in usaveis) or (not p.requires_key),
                "reachable": bool(probe.get("ok")) if p.requires_key else None,
                "probe_error": probe.get("error", ""),
                "keys": len(chaves),
                "models": [{"id": m.id, "tier": m.tier, "note": m.note} for m in p.models],
            }
        )
    saida.sort(key=lambda x: (not x["configured"], x["name"]))
    return {"providers": saida, "demo": demo, "usaveis": sorted(usaveis)}


@app.post("/api/chaves")
async def chaves(payload: ChavesPayload, _: str = Depends(exigir_login)) -> dict[str, Any]:
    provider = resolve_provider(payload.provider)
    if provider is None:
        raise HTTPException(404, "provedor desconhecido")
    limpas = [k.strip() for k in payload.keys if k and len(k.strip()) >= 8]
    n = SETTINGS.set_keys(provider.slug, limpas, persist=payload.persist)
    await PROBE.run(SETTINGS, force=True)
    demo, usaveis = await _demo_status()
    return {
        "ok": True,
        "salvas": n,
        "demo": demo,
        "usaveis": sorted(usaveis),
        "probe": PROBE.data.get(provider.slug, {}),
    }


def _contar(pasta: Path) -> int:
    try:
        return len(list(pasta.glob("*.md")))
    except OSError:
        return 0


# --------------------------------------------------------------------- interface
app.mount("/static2", StaticFiles(directory=str(WEB_DIR)), name="static2")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(str(WEB_DIR / "index.html"))


@app.get("/favicon.ico")
async def favicon() -> Response:
    return Response(status_code=204)


def main() -> None:
    import uvicorn

    host = os.getenv("SA_HOST", "127.0.0.1")
    porta = int(os.getenv("SA_PORT", "8100") or 8100)
    print(f"→ SuperAgente 2 em http://{host}:{porta}")
    uvicorn.run("superagente.mente.api:app", host=host, port=porta, log_level=os.getenv("SA_LOG", "info"))


if __name__ == "__main__":
    main()
