"""Fluxo completo (modo demo): conselho, memória, fila e API HTTP."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest

from superagente.config import Settings
from superagente.gateway import Gateway
from superagente.mente.budget import Orcamento
from superagente.mente.conselho import Conselho
from superagente.mente.db import DB
from superagente.mente.jobs import Trabalhos
from superagente.mente.scout import Scout
from superagente.mente.vigia import Vigia
from superagente.roster import demo_roster


def _montar(tmp: Path, *, amnesia: bool = False, agentes: int = 2):
    db = DB(tmp / "fluxo.db")
    st = Settings(demo="on", max_tokens=600, research=False)
    gw = Gateway(st)
    scout = Scout(db, ensaio=True, tools_dir=tmp / "tools")
    vigia = Vigia(db)
    con = Conselho(db, gw, st, None, scout, vigia)
    sess = db.criar_sessao(
        "Como validar um app de finanças para pequenos comerciantes com R$ 5 mil?",
        "negocio",
        {"agentes": agentes, "duracao_min": 10, "pesquisa": False, "scout": False, "amnesia": amnesia},
        Orcamento(tokens=120000, chamadas=60, segundos=600).dict(),
        demo=True,
    )
    for a in demo_roster(agentes):
        db.add_agente(
            sess["id"],
            {"id": a.id, "nome": a.name, "papel": a.persona, "provedor": a.provider, "modelo": a.model, "tier": a.tier, "demo": True},
        )
    return db, gw, con, sess["id"]


def test_conselho_completo_demo(tmp_path: Path):
    db, gw, con, sid = _montar(tmp_path)
    eventos: list[str] = []

    async def go():
        async def emit(ev: dict[str, Any]) -> None:
            eventos.append(ev["type"])

        await con.executar(sid, emit)
        await gw.aclose()

    asyncio.run(go())
    sess = db.get_sessao(sid)
    assert sess["estado"] == "concluida"
    assert len(sess["final"]) > 200
    assert sess["meta_json"].get("confianca")
    assert db.claims(sid), "o quadro precisa de claims"
    assert any(c["status"] == "fechado" for c in db.conflitos(sid)), "o tribunal deve julgar"
    etapas = {a["etapa"] for a in db.artefatos(sid)}
    assert {"entrega", "final"} <= etapas
    assert set(sess["checkpoint"]) >= {"plano", "execucao", "juiz", "consolidacao"}
    for fase in ("fase_inicio", "plano_criado", "entrega_recebida", "juiz_resposta", "sessao_concluida"):
        assert fase in eventos
    assert db.mem("provisoria"), "sessão normal grava memória"


def test_conselho_modo_amnesia_nao_grava(tmp_path: Path):
    db, gw, con, sid = _montar(tmp_path, amnesia=True)

    async def go():
        async def emit(ev):
            return None

        await con.executar(sid, emit)
        await gw.aclose()

    asyncio.run(go())
    assert db.get_sessao(sid)["estado"] == "concluida"
    assert db.mem() == [], "modo amnésia não pode gravar nada"


def test_vigia_promove_apos_tres_sessoes(tmp_path: Path):
    db = DB(tmp_path / "v.db")
    vigia = Vigia(db)
    mid = db.add_memory("principio", "Antes de precificar, exigir o custo unitário real.", "negocio")
    assert mid
    assert vigia.promover()["promovidas"] == 0
    for i in range(3):
        db.criar_sessao(f"pergunta {i}", "negocio", {}, {}, demo=True)
    assert vigia.promover()["promovidas"] == 1
    assert db.mem("estavel")[0]["id"] == mid


def test_jobs_executa_na_fila_e_grava_eventos(tmp_path: Path):
    db = DB(tmp_path / "j.db")
    vistos: list[str] = []

    class Motor:
        async def executar(self, sid: str, emit) -> None:
            await emit({"type": "fase_inicio", "fase": "plano"})
            await emit({"type": "sessao_concluida", "sid": sid})
            vistos.append(sid)

    sess = db.criar_sessao("pergunta de fila?", "geral", {}, {}, demo=True)

    async def go():
        t = Trabalhos(db, Motor())
        await t.iniciar()
        await t.enfileirar(sess["id"])
        for _ in range(100):
            if vistos:
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)  # garante que não roda duas vezes
        st = t.status()
        await t.desligar()
        return st

    st = asyncio.run(go())
    assert vistos == [sess["id"]], "a sessão não pode rodar duas vezes"
    assert st["rodando"] is False
    tipos = [e["tipo"] for e in db.events(sess["id"])]
    assert tipos == ["sessao_na_fila", "fase_inicio", "sessao_concluida"], tipos


def test_api_http_ponta_a_ponta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from fastapi.testclient import TestClient

    from superagente.mente import api as A
    from superagente.mente.auth import Porteiro

    db = DB(tmp_path / "api.db")
    st = Settings(demo="on", max_tokens=600, research=False)
    gw = Gateway(st)
    scout = Scout(db, ensaio=True, tools_dir=tmp_path / "tools")
    vigia = Vigia(db)
    monkeypatch.setattr(A, "db", db)
    monkeypatch.setattr(A, "gateway", gw)
    monkeypatch.setattr(A, "researcher", None)
    monkeypatch.setattr(A, "scout", scout)
    monkeypatch.setattr(A, "vigia", vigia)
    monkeypatch.setattr(A, "conselho", Conselho(db, gw, st, None, scout, vigia))
    monkeypatch.setattr(A, "trabalhos", Trabalhos(db, A.conselho))
    monkeypatch.setattr(A, "porteiro", Porteiro(tmp_path / "auth.json"))

    c = TestClient(A.app)
    with c:
        # login é opcional e nasce desligado: o painel abre direto
        h_health = c.get("/api/health").json()
        assert h_health["auth"] is False and h_health["setup_necessario"] is False
        assert c.get("/api/estado").status_code == 200, "sem login por padrão"
        assert c.get("/api/sessoes").json()["sessoes"] == []

        r = c.post("/api/sessoes", json={"pergunta": "Como precificar um app de bairro?", "agentes": 2, "duracao_min": 5})
        assert r.status_code == 200
        sid = r.json()["sid"]

        tipos: list[str] = []
        with c.stream("GET", f"/api/sessoes/{sid}/stream") as s:
            for linha in s.iter_lines():
                if not linha or linha.startswith(":"):
                    continue
                import json as _json

                ev = _json.loads(linha[5:])
                tipos.append(ev["type"])
                if ev["type"] == "fim":
                    break
        assert "sessao_concluida" in tipos and "delta" in tipos

        d = c.get(f"/api/sessoes/{sid}").json()
        assert d["sessao"]["estado"] == "concluida"
        assert d["artefatos"] and d["claims"]
        assert c.get("/").status_code == 200
        assert c.get("/static2/app.js").status_code == 200
    asyncio.run(gw.aclose())


def test_api_com_login_ligado_exige_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """SA_AUTH=on: aí sim o painel pede senha (e o token vale)."""
    from fastapi.testclient import TestClient

    from superagente.mente import api as A
    from superagente.mente.auth import Porteiro

    db = DB(tmp_path / "api2.db")
    st = Settings(demo="on", max_tokens=400, research=False)
    gw = Gateway(st)
    scout = Scout(db, ensaio=True, tools_dir=tmp_path / "tools")
    vigia = Vigia(db)
    monkeypatch.setattr(A, "db", db)
    monkeypatch.setattr(A, "gateway", gw)
    monkeypatch.setattr(A, "researcher", None)
    monkeypatch.setattr(A, "scout", scout)
    monkeypatch.setattr(A, "vigia", vigia)
    monkeypatch.setattr(A, "conselho", Conselho(db, gw, st, None, scout, vigia))
    monkeypatch.setattr(A, "trabalhos", Trabalhos(db, A.conselho))
    monkeypatch.setattr(A, "porteiro", Porteiro(tmp_path / "auth2.json"))
    monkeypatch.setattr(A, "AUTH_PADRAO", True)

    c = TestClient(A.app)
    with c:
        h_health = c.get("/api/health").json()
        assert h_health["auth"] is False and h_health["setup_necessario"] is True, "liga o login mas ainda sem senha"
        assert c.get("/api/estado").status_code == 428

        r = c.post("/api/setup", json={"senha": "senha-bem-comprida"})
        assert r.status_code == 200 and r.json()["auth"] is True
        tok = r.json()["token"]

        assert c.get("/api/estado").status_code == 401, "sem token, nega"
        assert c.get("/api/estado", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
        assert c.get(f"/api/estado?t={tok}").status_code == 200, "token por query (EventSource)"
    asyncio.run(gw.aclose())
