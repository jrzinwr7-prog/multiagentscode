"""
Tribunal de fatos — como o conselho resolve contradição.

Duas afirmações que se opõem não podem virar média. Elas vão a julgamento:
acusador (ataca a mais frágil), defensor (defende a mesma) e juiz (que não é
autor de nenhuma das duas). O veredito volta para o quadro e para a reputação.
"""
from __future__ import annotations

import re
from typing import Any

from ..llm import extract_json
from . import nomos
from .db import DB
from .envelope import PEDIDO_FORMATO, parse

NEGACOES = {
    "nao", "não", "nunca", "jamais", "impossivel", "impossível", "errado", "pior", "falha",
    "contra", "evitar", "erro", "nunca", "nem",
}
VAZIAS = {
    "a", "o", "as", "os", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas", "por",
    "para", "com", "sem", "que", "e", "ou", "um", "uma", "ao", "aos", "se", "ja", "já", "mais",
    "menos", "muito", "pouco", "é", "e", "ser", "sao", "são", "esta", "está", "isso", "isto",
}


def _tokens(texto: str) -> set[str]:
    palavras = re.findall(r"[a-zà-ÿ0-9]+", (texto or "").lower())
    return {p for p in palavras if p not in VAZIAS and len(p) > 2}


def _negado(texto: str) -> bool:
    palavras = re.findall(r"[a-zà-ÿ0-9]+", (texto or "").lower())
    return any(p in NEGACOES for p in palavras)


def conflitam(a: str, b: str, limiar: float = 0.45) -> bool:
    """Heurística determinística: mesmo assunto + polaridade oposta."""
    ta, tb = _tokens(a), _tokens(b)
    if len(ta) < 3 or len(tb) < 3:
        return False
    inter = len(ta & tb)
    base = min(len(ta), len(tb))
    if base == 0:
        return False
    if inter / base < limiar:
        return False
    return _negado(a) != _negado(b)


def detectar(db: DB, sid: str, dominio: str, maximo: int = 3) -> list[str]:
    """Varre os claims do quadro em pares e abre conflito onde houver contradição."""
    ja: set[tuple[str, str]] = set()
    for k in db.conflitos(sid):
        ja.add((k["claim_a"], k["claim_b"]))
        ja.add((k["claim_b"], k["claim_a"]))

    claims = [
        c
        for c in db.claims(sid, limite=300)
        if c["status"] in ("proposta", "confirmada") and c["dominio"] in (dominio, "geral")
    ]
    criados: list[str] = []
    for i in range(len(claims)):
        for j in range(i + 1, len(claims)):
            a, b = claims[i], claims[j]
            if a["autor"] == b["autor"]:
                continue
            if (a["id"], b["id"]) in ja:
                continue
            if conflitam(a["texto"], b["texto"]):
                criados.append(db.add_conflict(sid, a["id"], b["id"]))
                ja.add((a["id"], b["id"]))
                if len(criados) >= maximo:
                    return criados
    return criados


def _claims_do_conflito(db: DB, sid: str, conflito: dict) -> tuple[dict | None, dict | None]:
    todos = {c["id"]: c for c in db.claims(sid, limite=500)}
    return todos.get(conflito["claim_a"]), todos.get(conflito["claim_b"])


async def resolver(
    db: DB,
    sid: str,
    conflito: dict,
    a: dict,
    b: dict,
    *,
    gateway,
    controle,
    emit,
    dominio: str,
    licoes: list[dict],
    agente_acusador: dict,
    agente_defensor: dict,
    agente_juiz: dict,
) -> dict[str, Any] | None:
    """Três chamadas curtas. Devolve o veredito (ou None se estourou o tempo)."""
    if not controle.pode_chamar("tribunal"):
        return None

    hint_base = {"claim_a": a, "claim_b": b, "dominio": dominio, "question": a.get("texto", "")[:200]}

    async def falar(papel_envelope: str, agente: dict, papel_nomos: str) -> str:
        system = nomos.montar_system(papel_nomos, dominio, licoes)
        instrucao = (
            "Ataque o claim mais frágil, exigindo evidência."
            if papel_envelope == "acusador"
            else "Defenda o claim mais frágil, apresentando a melhor evidência possível."
        )
        user = (
            f"CONFLITO ABERTO NO CONSELHO\n\n"
            f"Claim A (autor {a.get('autor')}, confiança {a.get('confianca')}): {a.get('texto')}\n"
            f"Claim B (autor {b.get('autor')}, confiança {b.get('confianca')}): {b.get('texto')}\n\n"
            f"Seu papel: {papel_envelope}. {instrucao}\n\n" + PEDIDO_FORMATO
        )
        await emit({"type": "chamada", "fase": "tribunal", "agente": agente["id"], "papel": papel_envelope})
        res = await gateway.chat(
            _spec(agente),
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            kind="tribunal",
            hint={**hint_base, "papel_tribunal": papel_envelope},
            timeout=controle.timeout_chamada(),
        )
        controle.registrar_chamada(res.tokens_in, res.tokens_out)
        env = parse(res.text)
        return env.entrega or res.text[:1200]

    arg_a = await falar("acusador", agente_acusador, "advogado")
    arg_b = await falar("defensor", agente_defensor, "engenheiro")

    if not controle.pode_chamar("tribunal"):
        return None

    system = nomos.montar_system("auditor", dominio, licoes)
    user = (
        f"VOCÊ É O JUIZ DO TRIBUNAL. Não é autor de nenhum dos dois claims.\n\n"
        f"Claim A: {a.get('texto')} (confiança declarada: {a.get('confianca')}, fonte: {a.get('fonte') or 'nenhuma'})\n"
        f"Claim B: {b.get('texto')} (confiança declarada: {b.get('confianca')}, fonte: {b.get('fonte') or 'nenhuma'})\n\n"
        f"ACUSAÇÃO:\n{arg_a[:1200]}\n\nDEFESA:\n{arg_b[:1200]}\n\n"
        "Decida com base na força da evidência, não em quem falou mais bonito. "
        "Se nenhum dos dois tiver evidência, refute os dois — e isso é um resultado legítimo.\n\n"
        "Responda APENAS JSON:\n"
        '{"veredito":"A|B|ambos_refutados|inconclusivo","justificativa":"1-3 frases","vencedor":"A|B|nenhum"}'
    )
    await emit({"type": "chamada", "fase": "tribunal", "agente": agente_juiz["id"], "papel": "juiz do tribunal"})
    res = await gateway.chat(
        _spec(agente_juiz),
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        kind="tribunal",
        hint={**hint_base, "papel_tribunal": "juiz"},
        timeout=controle.timeout_chamada(),
    )
    controle.registrar_chamada(res.tokens_in, res.tokens_out)

    veredito = "inconclusivo"
    justificativa = res.text[:800]
    vencedor = "nenhum"
    try:
        dados = extract_json(res.text)
        if isinstance(dados, dict):
            veredito = str(dados.get("veredito") or "inconclusivo")
            justificativa = str(dados.get("justificativa") or "")[:1200]
            vencedor = str(dados.get("vencedor") or "nenhum")
    except Exception:
        pass

    venc_id = a["id"] if vencedor == "A" or veredito == "A" else b["id"] if vencedor == "B" or veredito == "B" else None
    perd_id = b["id"] if venc_id == a["id"] else a["id"] if venc_id == b["id"] else None
    if veredito == "ambos_refutados":
        venc_id, perd_id = None, None

    db.fechar_conflito(conflito["id"], veredito, justificativa, agente_juiz["id"], venc_id, perd_id)
    if veredito == "ambos_refutados":
        db.set_claim_status(a["id"], "refutada")
        db.set_claim_status(b["id"], "refutada")

    # reputação: quem acertou ganha, quem perdeu paga
    conf = {"alta": 0.9, "media": 0.6, "baixa": 0.3}.get(str(a.get("confianca")), 0.6)
    if venc_id:
        autor_venc = a["autor"] if venc_id == a["id"] else b["autor"]
        autor_perd = b["autor"] if venc_id == a["id"] else a["autor"]
        db.pontuar(autor_venc, dominio, conf, True)
        db.pontuar(autor_perd, dominio, conf, False)
    elif veredito == "ambos_refutados":
        for c in (a, b):
            db.pontuar(c["autor"], dominio, conf, False)

    return {
        "conflito": conflito["id"],
        "veredito": veredito,
        "justificativa": justificativa,
        "vencedor": venc_id,
        "a": a.get("texto", "")[:200],
        "b": b.get("texto", "")[:200],
        "juiz": agente_juiz["nome"],
    }


def _spec(agente: dict):
    from ..models import AgentSpec

    return AgentSpec(
        id=agente["id"],
        name=agente["nome"],
        provider=agente["provedor"],
        model=agente["modelo"],
        tier=int(agente.get("tier", 2)),
        persona=agente.get("papel", "Agente"),
        demo=bool(agente.get("demo")),
    )


def veredito_texto(resultado: dict) -> str:
    mapa = {
        "A": "O primeiro claim prevaleceu",
        "B": "O segundo claim prevaleceu",
        "ambos_refutados": "Nenhum dos dois tinha evidência suficiente",
        "inconclusivo": "Não foi possível decidir",
    }
    cabeca = mapa.get(str(resultado.get("veredito")), "Decisão registrada")
    return f"**{cabeca}.** {resultado.get('justificativa', '')}"


def resumo_conflictos(conflitos: list[dict]) -> str:
    if not conflitos:
        return ""
    linhas = ["CONFLITOS RESOLVIDOS NESTA SESSÃO:"]
    for c in conflitos:
        if c.get("status") != "fechado":
            continue
        linhas.append(f"- Veredito {c.get('veredito')}: {str(c.get('justificativa'))[:300]}")
    return "\n".join(linhas)


__all__ = ["detectar", "resolver", "conflitam", "veredito_texto", "resumo_conflictos", "_spec"]
