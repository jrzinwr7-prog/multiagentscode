"""Arquivos gerados: extração do código da resposta, gravação no disco e download."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from superagente.config import Settings
from superagente.gateway import Gateway
from superagente.mente import saidas
from superagente.mente.conselho import Conselho
from superagente.mente.db import DB
from superagente.mente.scout import Scout
from superagente.mente.vigia import Vigia

HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Jogo</title></head>
<body><canvas id="c"></canvas><script>console.log("oi")</script></body></html>"""

TEXTO = f"""## Pronto

jogo.html
```html
{HTML}
```

estilo.css
```css
body {{ margin: 0; background: #111; color: #eee; font-family: sans-serif; }}
```

```meta
{{"confianca": 80, "concordancias": ["a"]}}
```
"""


def test_extrai_arquivos_com_nome_na_linha_de_cima():
    arquivos = saidas.extrair_arquivos(TEXTO)
    nomes = [a["nome"] for a in arquivos]
    assert nomes == ["jogo.html", "estilo.css"], nomes
    assert "<!DOCTYPE html>" in arquivos[0]["conteudo"]
    assert arquivos[0]["bytes"] > 50


def test_ignora_bloco_meta_e_trechos_curtos():
    texto = '```meta\n{"confianca": 50, "lacunas": []}\n```\n\n```html\n<p>oi</p>\n```'
    assert saidas.extrair_arquivos(texto) == []


def test_nome_padrao_quando_nao_ha_dica():
    texto = '```html\n' + HTML + '\n```'
    assert saidas.extrair_arquivos(texto)[0]["nome"] == "index.html"


def test_salva_no_disco_e_le_de_volta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(saidas, "SAIDAS_DIR", tmp_path / "saidas")
    gravados = saidas.salvar("s_teste", TEXTO)
    assert [g["nome"] for g in gravados] == ["jogo.html", "estilo.css"]
    pasta = tmp_path / "saidas" / "s_teste"
    assert (pasta / "jogo.html").read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    assert saidas.abrir("s_teste", "jogo.html") is not None
    assert saidas.abrir("s_teste", "../../etc/passwd") is None
    assert len(saidas.arquivos_no_disco("s_teste")) == 2


def test_final_de_emergencia_quando_juiz_falha(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(saidas, "SAIDAS_DIR", tmp_path / "saidas")
    db = DB(tmp_path / "emb.db")
    st = Settings(demo="on", max_tokens=500, research=False)
    gw = Gateway(st)
    con = Conselho(db, gw, st, None, Scout(db, ensaio=True, tools_dir=tmp_path / "t"), Vigia(db))

    sess = db.criar_sessao("crie um jogo 2d", "codigo", {"agentes": 2}, {"segundos": 300}, demo=True)
    # entrega com código, como se um agente tivesse gerado o jogo
    db.add_artifact(sess["id"], "jogo", "jogo.html\n```html\n" + HTML + "\n```", autor="a1", etapa="entrega")
    ctx = {
        "sid": sess["id"],
        "dominio": "codigo",
        "agentes": [{"id": "a1", "nome": "Engenheiro"}],
        "emit": None,
        "sess": sess,
        "fontes": [],
    }
    corpo = con._final_de_emergencia(ctx, "provedor devolveu texto vazio")
    assert "sem o juiz" in corpo and "<!DOCTYPE html>" in corpo
    assert "provedor devolveu texto vazio" in corpo

    async def publicar():
        async def emit(ev):
            return None

        ctx["emit"] = emit
        await con._publicar_arquivos(ctx, corpo)
        await gw.aclose()

    asyncio.run(publicar())
    assert [a["nome"] for a in saidas.arquivos_no_disco(sess["id"])] == ["jogo.html"]


def test_api_lista_e_baixa_o_arquivo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from fastapi.testclient import TestClient

    from superagente.mente import api as A
    from superagente.mente.auth import Porteiro

    monkeypatch.setattr(saidas, "SAIDAS_DIR", tmp_path / "saidas")
    db = DB(tmp_path / "api.db")
    st = Settings(demo="on", max_tokens=500, research=False)
    gw = Gateway(st)
    scout = Scout(db, ensaio=True, tools_dir=tmp_path / "tools")
    vigia = Vigia(db)
    monkeypatch.setattr(A, "db", db)
    monkeypatch.setattr(A, "gateway", gw)
    monkeypatch.setattr(A, "researcher", None)
    monkeypatch.setattr(A, "scout", scout)
    monkeypatch.setattr(A, "vigia", vigia)
    monkeypatch.setattr(A, "conselho", Conselho(db, gw, st, None, scout, vigia))
    monkeypatch.setattr(A, "trabalhos", __import__("superagente.mente.jobs", fromlist=["Trabalhos"]).Trabalhos(db, A.conselho))
    monkeypatch.setattr(A, "porteiro", Porteiro(tmp_path / "auth.json"))
    monkeypatch.setattr(A, "AUTH_PADRAO", False)

    sess = db.criar_sessao("crie um jogo 2d", "codigo", {}, {}, demo=True)
    saidas.salvar(sess["id"], TEXTO)

    c = TestClient(A.app)
    with c:
        r = c.get(f"/api/sessoes/{sess['id']}/arquivos")
        assert r.status_code == 200
        dados = r.json()
        assert [a["nome"] for a in dados["arquivos"]] == ["estilo.css", "jogo.html"]

        r = c.get(f"/api/sessoes/{sess['id']}/arquivos/jogo.html")
        assert r.status_code == 200
        assert "html" in r.headers["content-type"]
        assert "attachment" in r.headers["content-disposition"]
        assert b"<!DOCTYPE html>" in r.content

        r = c.get(f"/api/sessoes/{sess['id']}/arquivos/jogo.html?inline=1")
        assert "inline" in r.headers["content-disposition"]

        assert c.get(f"/api/sessoes/{sess['id']}/arquivos/nao-existe.html").status_code == 404
        assert c.get("/api/sessoes/s_inexistente/arquivos").status_code == 404

        d = c.get(f"/api/sessoes/{sess['id']}").json()
        assert d["arquivos"] and d["pasta_saidas"]
    asyncio.run(gw.aclose())
