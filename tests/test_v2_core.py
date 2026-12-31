"""Testes do núcleo da v2: banco, nomos, envelope, orçamento, tribunal, bench, scout."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from superagente.mente import bench, envelope, nomos
from superagente.mente.budget import Consumo, Controle, Orcamento
from superagente.mente.db import DB
from superagente.mente.scout import CASOS_ENSAIO, Scout
from superagente.mente import tribunal


@pytest.fixture()
def db(tmp_path: Path) -> DB:
    return DB(tmp_path / "t.db")


# ------------------------------------------------------------------ banco
def test_sessao_ciclo(db: DB):
    s = db.criar_sessao("pergunta de teste?", "geral", {"agentes": 2}, {"tokens": 100}, demo=True)
    assert s["estado"] in ("fila", "rodando")
    db.set_sessao(s["id"], estado="rodando", final="ok")
    lido = db.get_sessao(s["id"])
    assert lido["final"] == "ok"
    assert lido["opts"]["agentes"] == 2


def test_claims_dedupe_por_hash(db: DB):
    s = db.criar_sessao("q?", "geral", {}, {}, demo=True)
    a = db.add_claim(s["id"], "O céu é azul por dispersão de Rayleigh.", autor="a1")
    b = db.add_claim(s["id"], "O céu é azul por dispersão de Rayleigh.", autor="a2")
    assert a and b is None, "mesma afirmação não deve virar duas linhas"


def test_memoria_dedupe_parecido(db: DB):
    m1 = db.add_memory("principio", "Antes de recomendar preço, exigir o custo unitário.", "negocio")
    m2 = db.add_memory("principio", "Antes de recomendar o preço, exigir custo unitário", "negocio")
    assert m1 and m2 is None, "quase-igual não entra duas vezes"


def test_eventos_append_only(db: DB):
    s = db.criar_sessao("q?", "geral", {}, {}, demo=True)
    n1 = db.add_event(s["id"], "fase_inicio", {"fase": "plano"})
    n2 = db.add_event(s["id"], "fase_fim", {"fase": "plano"})
    assert n2 > n1
    evs = db.events(s["id"], desde=n1)
    assert len(evs) == 1 and evs[0]["tipo"] == "fase_fim"


def test_artefato_versionado(db: DB):
    s = db.criar_sessao("q?", "geral", {}, {}, demo=True)
    aid = db.add_artifact(s["id"], "tarefa 1", "texto v1", autor="a1", etapa="entrega")
    db.nova_versao(aid, "texto v2", autor="a1", motivo="revisão")
    arts = db.artefatos(s["id"])
    assert len(arts) == 1 and arts[0]["versao"] == 2
    assert db.conteudo_artefato(aid) == "texto v2"


# ------------------------------------------------------------------ nomos
def test_nomos_system_tem_constituicao_e_cartucho():
    sys_prompt = nomos.montar_system("critico", "negocio", [{"texto": "lição X", "estado": "estavel"}])
    assert "CONSTITUIÇÃO" in sys_prompt.upper()
    assert "lição X" in sys_prompt
    assert nomos.detectar_dominio("como cobrar por um app de finanças") in nomos.DOMINIOS


# ------------------------------------------------------------------ envelope
def test_envelope_json_direto():
    e = envelope.parse('{"tipo":"contribuicao","entrega":"olá","claims":[{"texto":"afirmação longa o suficiente para entrar","confianca":"alta"}]}')
    assert not e.erro and e.entrega == "olá" and e.claims


def test_envelope_com_close_alucinado():
    e = envelope.parse('claro! ```json\n{"tipo":"contribuicao","entrega":"y"}\n```')
    assert e.entrega == "y" and e.reparado


def test_envelope_markdown_com_meta_nao_vira_critica():
    txt = "## Resposta\n\nTexto útil.\n\n```meta\n{\"confianca\": 70, \"lacunas\": [\"a\"]}\n```"
    e = envelope.parse(txt)
    assert e.critica == {} and "Texto útil" in e.entrega


def test_envelope_texto_puro_nao_levanta():
    e = envelope.parse("só texto, sem json")
    assert e.erro and "só texto" in e.entrega


# ------------------------------------------------------------------ orçamento
def test_orcamento_limites():
    o = Orcamento(tokens=1000, chamadas=10, segundos=600, plugins=1)
    c = Controle(o, Consumo())
    c.marcar_fase()
    assert c.pode_chamar("plano") and c.pode_plugin()
    assert not c.em_fechamento()
    c.registrar_chamada(400, 400)
    assert c.fracao_tokens() == 0.8
    assert c.em_fechamento(), "80% dos tokens = fechamento"
    c.registrar_chamada(400, 400)
    assert c.esgotado() and not c.pode_chamar("plano")
    assert c.restante_fase("plano") >= 0
    assert c.timeout_chamada() > 0


# ------------------------------------------------------------------ tribunal
def test_tribunal_detecta_oposicao():
    a = "Vale validar antes de construir, errar barato é melhor."
    b = "Não vale validar antes de construir, sem produto a validação mede opinião."
    assert tribunal.conflitam(a, b)


def test_tribunal_nao_inventa_conflito_em_textos_distintos():
    assert not tribunal.conflitam("O café colhe em junho.", "Kubernetes escala contêineres.")


def test_tribunal_fecha_conflito(db: DB):
    s = db.criar_sessao("q?", "geral", {}, {}, demo=True)
    a = db.add_claim(s["id"], "Vale validar antes de construir.", autor="a1")
    b = db.add_claim(s["id"], "Não vale validar antes de construir.", autor="a2")
    cid = db.add_conflict(s["id"], a, b)
    assert tribunal.detectar(db, s["id"], "geral") == [], "não deve duplicar conflito já aberto"
    db.fechar_conflito(cid, "A", "A tinha fonte; B não", "a3", a, b)
    k = db.conflitos(s["id"])[0]
    assert k["status"] == "fechado" and k["veredito"] == "A"
    status = {c["id"]: c["status"] for c in db.claims(s["id"])}
    assert status[a] == "confirmada" and status[b] == "refutada"


# ------------------------------------------------------------------ bench
def test_bench_pontua_e_media():
    t = bench.TAREFAS[0]
    assert bench.pontuar(t, "guido van rossum criou em 1991") == 1.0
    assert bench.pontuar(t, "não sei") == 0.0
    assert bench.media({"a": 1.0, "b": 0.0, "c": None}) == 0.5


# ------------------------------------------------------------------ scout
def test_scout_triagem_ensaio_casos(db: DB):
    s = Scout(db, ensaio=True)
    avals = [s.avaliar(c) for c in CASOS_ENSAIO]
    reprovadas = [a for a in avals if not a.aprovado]
    assert len(reprovadas) >= 2
    motivos = " ".join(" ".join(a.motivos) for a in reprovadas).lower()
    assert "postinstall" in motivos or "arquivad" in motivos or "binári" in motivos or "licen" in motivos


def test_scout_nao_instala_sem_docker(db: DB):
    async def go():
        s = Scout(db, ensaio=True)
        return await s.propor("extrai_pdf")

    r = asyncio.run(go())
    assert r["ok"] is False
    assert any(k in str(r).lower() for k in ("docker", "ensaio", "aprovad"))
