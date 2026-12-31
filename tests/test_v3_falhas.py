import asyncio

from test_v2_fluxo import _montar

from superagente.mente.conselho import _redigir


def test_provedores_fora_gera_diagnostico_sem_auditoria(tmp_path):
    db, gw, con, sid = _montar(tmp_path)

    async def falha(*a, **k):
        raise RuntimeError("HTTP 401 chave gsk_segredo123")

    gw.chat = falha
    eventos = []

    async def emit(ev):
        eventos.append(ev["type"])

    asyncio.run(con.executar(sid, emit))
    s = db.get_sessao(sid)
    assert s["estado"] == "falhou_por_provedor"
    assert "auditoria" not in eventos and "auditoria_pulada" in eventos
    assert s["meta_json"]["diagnostico"]
    assert "segredo123" not in str(s["meta_json"])


def test_redigir():
    assert "abc123" not in _redigir("erro ?key=abc123")
