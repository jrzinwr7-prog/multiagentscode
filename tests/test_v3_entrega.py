"""v3: prévia embutida dos arquivos e estado falhou_por_provedor."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from superagente.config import Settings
from superagente.gateway import Gateway
from superagente.mente import saidas
from superagente.mente.conselho import Conselho
from superagente.mente.db import DB
from superagente.mente.jobs import Trabalhos
from superagente.mente.scout import Scout
from superagente.mente.vigia import Vigia

HTML = "<!DOCTYPE html><html><head><meta charset='utf-8'><title>jogo</title></head><body><h1>oi</h1></body></html>"
TEXTO = f"jogo.html\n```html\n{HTML}\n```\n"


def _app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from superagente.mente import api as A
    from superagente.mente.auth import Porteiro

    monkeypatch.setattr(saidas, "SAIDAS_DIR", tmp_path / "saidas")
    db = DB(tmp_path / "v3.db")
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
    monkeypatch.setattr(A, "porteiro", Porteiro(tmp_path / "auth.json"))
    monkeypatch.setattr(A, "AUTH_PADRAO", False)
    return A, db, gw


def test_preview_serve_html_sem_forcar_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from fastapi.testclient import TestClient

    A, db, gw = _app(tmp_path, monkeypatch)
    sess = db.criar_sessao("crie um jogo", "codigo", {}, {}, demo=True)
    saidas.salvar(sess["id"], TEXTO)

    c = TestClient(A.app)
    with c:
        r = c.get(f"/preview/{sess['id']}/jogo.html")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/html")
        assert "content-disposition" not in {k.lower() for k in r.headers}
        assert "<h1>oi</h1>" in r.text

        lista = c.get(f"/api/sessoes/{sess['id']}/arquivos").json()["arquivos"]
        assert lista[0]["preview"] is True
        assert lista[0]["url_inline"].startswith(f"/preview/{sess['id']}/")

        assert c.get(f"/preview/{sess['id']}/nao-existe.html").status_code == 404
    asyncio.run(gw.aclose())


def test_falha_total_marca_estado_e_nao_audita(tmp_path: Path):
    """B1/B2: sem provedor, o parecer do auditor NÃO vira resposta."""
    db = DB(tmp_path / "f.db")
    st = Settings(demo="on", max_tokens=400, research=False)
    gw = Gateway(st)
    con = Conselho(db, gw, st, None, Scout(db, ensaio=True, tools_dir=tmp_path / "t"), Vigia(db))

    from superagente.roster import demo_roster

    sess = db.criar_sessao("crie um jogo 2d", "codigo", {"agentes": 2, "pesquisa": False, "scout": False}, {}, demo=True)
    for a in demo_roster(2):
        db.add_agente(sess["id"], {"id": a.id, "nome": a.name, "papel": a.persona, "provedor": a.provider, "modelo": a.model, "tier": a.tier, "demo": True})

    async def falha(*a, **k):
        raise RuntimeError("HTTP 401 chave sk-abc123segredo")

    gw.chat = falha
    eventos: list[str] = []

    async def emit(ev):
        eventos.append(ev["type"])

    asyncio.run(con.executar(sess["id"], emit))
    s = db.get_sessao(sess["id"])
    assert s["estado"] == "falhou_por_provedor"
    assert "auditoria" not in eventos and "auditoria_pulada" in eventos
    assert s["meta_json"]["diagnostico"], "o diagnóstico precisa dizer qual provedor falhou"
    assert "segredo" not in str(s["meta_json"]), "chave nunca pode vazar no diagnóstico"
    assert "sem o juiz" in (s["final"] or "")
    asyncio.run(gw.aclose())
