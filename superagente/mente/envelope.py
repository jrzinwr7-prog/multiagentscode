"""
Envelopes — o formato único de saída de todo agente.

Se o modelo devolver texto solto, tentamos reparar: extrair o JSON, preencher o
que faltar e normalizar. Se não der, a resposta é rejeitada com motivo registrado
(em vez de entrar lixo no quadro).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ..llm import extract_json

CONFIANCAS = {"alta", "media", "média", "baixa"}
TIPOS = {"contribuicao", "critica", "voto", "escalada"}


@dataclass
class Envelope:
    tipo: str = "contribuicao"
    entrega: str = ""
    claims: list[dict[str, Any]] = field(default_factory=list)
    becos: list[dict[str, str]] = field(default_factory=list)
    perguntas: list[str] = field(default_factory=list)
    precisa_de: list[str] = field(default_factory=list)
    auto_avaliacao: dict[str, Any] = field(default_factory=dict)
    critica: dict[str, Any] = field(default_factory=dict)
    voto: dict[str, Any] = field(default_factory=dict)
    escalada: dict[str, Any] = field(default_factory=dict)
    reparado: bool = False
    erro: str = ""

    def ok(self) -> bool:
        if self.erro:
            return False
        if self.tipo == "contribuicao":
            return bool(self.entrega.strip() or self.claims or self.critica)
        return True


def _norm_confianca(valor: Any) -> str:
    v = str(valor or "media").strip().lower()
    v = v.replace("é", "e").replace("í", "i")
    if v in ("alta", "high", "3"):
        return "alta"
    if v in ("baixa", "low", "1"):
        return "baixa"
    return "media"


def _lista(valor: Any) -> list:
    if valor is None:
        return []
    if isinstance(valor, list):
        return valor
    if isinstance(valor, (str, int, float)):
        return [valor]
    return []


def normalizar(dados: dict[str, Any], texto_original: str = "") -> Envelope:
    tipo = str(dados.get("tipo") or "").strip().lower()
    if tipo not in TIPOS:
        if "erros" in dados or "lacunas" in dados:
            tipo = "critica"
        elif "opcao" in dados:
            tipo = "voto"
        elif "pergunta_ao_humano" in dados:
            tipo = "escalada"
        else:
            tipo = "contribuicao"

    env = Envelope(tipo=tipo)
    env.entrega = str(dados.get("entrega") or dados.get("resposta") or dados.get("texto") or "").strip()
    if not env.entrega and tipo == "contribuicao":
        env.entrega = (texto_original or "").strip()[:4000]

    for item in _lista(dados.get("claims"))[:12]:
        if isinstance(item, str):
            item = {"texto": item}
        if not isinstance(item, dict):
            continue
        texto = str(item.get("texto") or item.get("claim") or "").strip()
        if len(texto) < 6:
            continue
        env.claims.append(
            {
                "texto": texto[:600],
                "confianca": _norm_confianca(item.get("confianca")),
                "fonte": str(item.get("fonte") or "").strip()[:200],
                "dominio": str(item.get("dominio") or "").strip()[:40],
            }
        )

    for item in _lista(dados.get("becos"))[:5]:
        if isinstance(item, str):
            item = {"tentativa": item, "por_que": ""}
        if isinstance(item, dict):
            tent = str(item.get("tentativa") or item.get("o_que") or "").strip()
            if tent:
                env.becos.append(
                    {
                        "tentativa": tent[:400],
                        "por_que": str(item.get("por_que_falhou") or item.get("por_que") or "")[:400],
                    }
                )

    env.perguntas = [str(p).strip()[:300] for p in _lista(dados.get("perguntas"))[:3] if str(p).strip()]
    env.precisa_de = [str(p).strip()[:60] for p in _lista(dados.get("precisa_de"))[:4] if str(p).strip()]

    aa = dados.get("auto_avaliacao")
    if isinstance(aa, dict):
        env.auto_avaliacao = {
            "onde_eu_blefei": str(aa.get("onde_eu_blefei") or "")[:400],
            "confianca_no_todo": _norm_confianca(aa.get("confianca_no_todo")),
        }
    elif isinstance(aa, str):
        env.auto_avaliacao = {"onde_eu_blefei": aa[:400], "confianca_no_todo": "media"}

    if tipo == "critica":
        env.critica = {
            "alvo": str(dados.get("alvo") or "")[:60],
            "erros": [
                {
                    "trecho": str(e.get("trecho") or "")[:200],
                    "problema": str(e.get("problema") or "")[:400],
                    "correcao": str(e.get("correcao") or "")[:400],
                }
                for e in _lista(dados.get("erros"))[:8]
                if isinstance(e, dict)
            ],
            "lacunas": [str(x)[:300] for x in _lista(dados.get("lacunas"))[:6]],
            "nota": _num(dados.get("nota")),
            "veredito": str(dados.get("veredito") or "")[:400],
        }
        if not env.entrega:
            env.entrega = env.critica.get("veredito", "") or texto_original[:1500]

    if tipo == "voto":
        env.voto = {
            "questao": str(dados.get("questao") or "")[:120],
            "opcao": str(dados.get("opcao") or "")[:80],
            "motivo": str(dados.get("motivo") or "")[:600],
            "confianca": _norm_confianca(dados.get("confianca")),
        }

    if tipo == "escalada":
        env.escalada = {
            "pergunta_ao_humano": str(dados.get("pergunta_ao_humano") or "")[:300],
            "opcoes": [str(o)[:120] for o in _lista(dados.get("opcoes"))[:4]],
            "por_que_travei": str(dados.get("por_que_travei") or "")[:400],
        }
    return env


def _num(valor: Any) -> float:
    try:
        return float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def parse(texto: str) -> Envelope:
    """Texto do modelo → Envelope. Nunca levanta exceção."""
    bruto = (texto or "").strip()
    if not bruto:
        return Envelope(erro="resposta vazia")
    try:
        dados = extract_json(bruto)
    except Exception:
        return Envelope(erro="sem JSON no formato esperado", entrega=bruto[:4000])
    if isinstance(dados, list):
        dados = {"claims": dados, "entrega": ""}
    if not isinstance(dados, dict):
        return Envelope(erro="JSON não é objeto", entrega=bruto[:4000])
    chaves_envelope = {"tipo", "entrega", "claims", "becos", "erros", "critica", "voto", "escalada", "opcao"}
    if not (set(dados) & chaves_envelope):
        # markdown com um bloco ```meta``` no fim, por exemplo: o texto todo é a entrega
        return Envelope(entrega=bruto[:8000], reparado=True)
    env = normalizar(dados, bruto)
    env.reparado = not bruto.startswith("{")
    return env


def to_json(env: Envelope) -> dict[str, Any]:
    return {
        "tipo": env.tipo,
        "entrega": env.entrega,
        "claims": env.claims,
        "becos": env.becos,
        "perguntas": env.perguntas,
        "precisa_de": env.precisa_de,
        "auto_avaliacao": env.auto_avaliacao,
        "critica": env.critica,
        "voto": env.voto,
        "escalada": env.escalada,
    }


def resumo_para_juiz(env: Envelope, maximo: int = 900) -> str:
    """Versão compacta da entrega + claims para caber no contexto do juiz."""
    linhas = [env.entrega[:maximo]]
    if env.claims:
        linhas.append("Claims:")
        for c in env.claims[:6]:
            linhas.append(f"- [{c['confianca']}] {c['texto'][:200]}" + (f" (fonte: {c['fonte']})" if c["fonte"] else ""))
    return "\n".join(linhas)


PEDIDO_FORMATO = """Responda EXCLUSIVAMENTE com um objeto JSON (sem cercas de código, sem texto antes ou depois):
{
  "tipo": "contribuicao",
  "entrega": "sua resposta em markdown, direta, sem introdução",
  "claims": [{"texto": "afirmação atômica", "confianca": "alta|media|baixa", "fonte": "id_da_fonte ou vazio"}],
  "becos": [{"tentativa": "o que você tentou e não funcionou", "por_que_falhou": "motivo"}],
  "perguntas": ["pergunta direta a um colega (máx 2)"],
  "precisa_de": ["ferramenta:alguma_coisa"],
  "auto_avaliacao": {"onde_eu_blefei": "seja honesto", "confianca_no_todo": "alta|media|baixa"}
}"""
