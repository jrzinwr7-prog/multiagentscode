"""
Vigia — o zelador da memória.

Três funções, nesta ordem de importância:
  1. CONSOLIDAR: transformar uma sessão em poucas lições generalizadas (provisórias).
  2. PROMOVER / ESQUECER: lição que sobrevive vira estável; lição esquecida hiberna.
  3. TESTAR: se a memória piorar o resultado, revogar automaticamente.

Sem o item 3, memória é veneno de ação lenta: uma lição errada contamina todas as
sessões seguintes e ninguém percebe.
"""
from __future__ import annotations

import random
import re
import time
from typing import Any

from ..llm import extract_json
from . import nomos
from .db import DB

PROVAS_MINIMAS = 3          # sessões até uma lição provisória virar estável
DIAS_ATE_ARQUIVAR = 60      # sem uso por tanto tempo → arquiva
MAX_POR_DOMINIO = 100


class Vigia:
    def __init__(self, db: DB):
        self.db = db

    # ------------------------------------------------------------------ consolidação
    async def consolidar(
        self,
        *,
        gateway,
        sessao: dict,
        agentes: list[dict],
        dominio: str,
        controle=None,
        emit=None,
    ) -> list[dict]:
        """Pede ao consolidador 0–5 lições e grava como provisórias."""
        if not agentes:
            return []
        if controle is not None and not controle.pode_chamar("consolidacao"):
            return []
        agente = min(agentes, key=lambda a: (int(a.get("tier", 2)), a["id"]))
        system = nomos.montar_system("consolidador", dominio, [])
        resumo = self._resumo_sessao(sessao)
        user = (
            "Esta sessão do conselho terminou. Extraia lições REUTILIZÁVEIS para problemas futuros.\n\n"
            f"{resumo}\n\n"
            "Regras: nada específico desta pergunta; nada sensível; cada lição em 1 frase acionável.\n"
            'Responda APENAS com: {"licoes":[{"tipo":"principio|armadilha|beco_recorrente",'
            '"texto":"...","dominio":"...","confianca":"alta|media|baixa"}]}'
        )
        if emit:
            await emit({"type": "chamada", "fase": "consolidacao", "agente": agente["id"], "papel": "consolidador"})
        try:
            res = await gateway.chat(
                _spec(agente),
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                kind="consolidacao",
                hint={"dominio": dominio, "question": sessao.get("pergunta", "")},
                max_tokens=600,
                timeout=60.0,
            )
        except Exception:
            return []
        if controle is not None:
            controle.registrar_chamada(res.tokens_in, res.tokens_out)
        if not res.ok:
            return []

        licoes: list[dict] = []
        try:
            dados = extract_json(res.text)
        except Exception:
            return []
        for item in (dados.get("licoes") if isinstance(dados, dict) else []) or []:
            if not isinstance(item, dict):
                continue
            texto = str(item.get("texto") or "").strip()
            if len(texto) < 12:
                continue
            tipo = str(item.get("tipo") or "principio")
            if tipo not in ("principio", "armadilha", "beco_recorrente"):
                tipo = "principio"
            mid = self.db.add_memory(
                tipo=tipo,
                texto=texto,
                dominio=str(item.get("dominio") or dominio)[:30],
                confianca=str(item.get("confianca") or "media"),
                evidencia={"sessao": sessao.get("id"), "pergunta": (sessao.get("pergunta") or "")[:120]},
                tainted=False,
            )
            if mid:
                licoes.append({"id": mid, "tipo": tipo, "texto": texto, "estado": "provisoria"})
        if emit:
            await emit({"type": "memoria_proposta", "licoes": licoes})
        return licoes

    def _resumo_sessao(self, sessao: dict) -> str:
        sid = sessao.get("id", "")
        final = (sessao.get("final") or "")[:1200]
        becos = self.db.becos(sid)[:5]
        conflitos = [c for c in self.db.conflitos(sid) if c.get("status") == "fechado"][:3]
        linhas = [f"PERGUNTA: {(sessao.get('pergunta') or '')[:300]}", f"DOMÍNIO: {sessao.get('dominio')}"]
        if final:
            linhas.append(f"RESPOSTA RESUMIDA: {final[:600]}")
        if becos:
            linhas.append("BECOS: " + "; ".join(f"{b['tentativa'][:80]} → {b['por_que'][:80]}" for b in becos))
        if conflitos:
            linhas.append(
                "CONFLITOS: " + "; ".join(f"{c['veredito']}: {c['justificativa'][:100]}" for c in conflitos)
            )
        return "\n".join(linhas)

    # ------------------------------------------------------------------ ciclo de vida
    def promover(self) -> dict[str, int]:
        """Provisória → estável quando sobreviveu a N sessões sem ser revogada."""
        agora = time.time()
        provisorias = self.db.mem("provisoria", limite=500)
        promovidas = 0
        for m in provisorias:
            n = self.db.one(
                "SELECT COUNT(*) AS n FROM sessions WHERE criado_em > ?", (m["criado_em"],)
            )
            if int((n["n"] if n else 0) or 0) >= PROVAS_MINIMAS:
                self.db.set_memoria_estado(m["id"], "estavel")
                promovidas += 1

        arquivadas = 0
        for m in self.db.mem(limite=800):
            if m["estado"] == "arquivada":
                continue
            revisar = float(m.get("revisar_em") or 0)
            if revisar and revisar < agora and int(m.get("usos") or 0) == 0:
                self.db.set_memoria_estado(m["id"], "arquivada")
                arquivadas += 1

        return {"promovidas": promovidas, "arquivadas": arquivadas}

    def limitar(self) -> int:
        """Teto por domínio: as menos usadas vão para arquivo."""
        removidas = 0
        for dom in ("geral", "codigo", "direito", "saude", "financas", "negocio", "educacao"):
            ativas = [m for m in self.db.mem(dominio=dom, limite=500) if m["estado"] != "arquivada"]
            if len(ativas) <= MAX_POR_DOMINIO:
                continue
            ativas.sort(key=lambda m: (m["estado"] == "estavel", int(m.get("usos") or 0)))
            for m in ativas[: len(ativas) - MAX_POR_DOMINIO]:
                self.db.set_memoria_estado(m["id"], "arquivada")
                removidas += 1
        return removidas

    def usar(self, licoes: list[dict], acertou: bool) -> None:
        for l in licoes:
            try:
                self.db.reforcar_memoria(l["id"], acertou)
            except Exception:
                pass

    # ------------------------------------------------------------------ teste de regressão
    async def regressao(
        self,
        *,
        gateway,
        agente: dict,
        dominio: str,
        tarefas: list[dict],
        controle=None,
    ) -> dict[str, Any]:
        """Compara desempenho COM e SEM a memória atual. Se piorar, revoga as suspeitas."""
        licoes = self.db.licoes_ativas(dominio, limite=15)
        if not licoes or not tarefas:
            return {"ok": False, "motivo": "sem lições ou sem tarefas de teste"}

        async def rodar(com_memoria: bool) -> tuple[float, list[dict]]:
            total, usadas = 0.0, []
            for t in tarefas[:3]:
                system = nomos.montar_system("juiz", dominio, licoes if com_memoria else [])
                try:
                    res = await gateway.chat(
                        _spec(agente),
                        [{"role": "system", "content": system}, {"role": "user", "content": t["pergunta"]}],
                        kind="juiz",
                        hint={"question": t["pergunta"], "entregas": {}, "claims_confirmados": []},
                        max_tokens=700,
                        timeout=90.0,
                    )
                except Exception:
                    continue
                if controle is not None:
                    controle.registrar_chamada(res.tokens_in, res.tokens_out)
                total += _pontuar(t, res.text)
                usadas = licoes if com_memoria else []
            return total / max(1, len(tarefas[:3])), usadas

        com, usadas = await rodar(True)
        sem, _ = await rodar(False)
        diferenca = round(com - sem, 3)
        revogadas = 0
        if diferenca < -0.05:
            for l in usadas:
                self.db.set_memoria_estado(l["id"], "revogada", "regressão no benchmark")
                revogadas += 1
        self.db.add_bench(
            "regressao-memoria",
            {"com": round(com, 3), "sem": round(sem, 3), "diferenca": diferenca, "revogadas": revogadas},
            com,
        )
        return {
            "ok": True,
            "com_memoria": round(com, 3),
            "sem_memoria": round(sem, 3),
            "diferenca": diferenca,
            "revogadas": revogadas,
            "veredito": "memória ajudou" if diferenca >= 0.05 else ("memória atrapalhou" if diferenca < -0.05 else "sem diferença clara"),
        }

    # ------------------------------------------------------------------ manutenção periódica
    def manutencao(self) -> dict[str, Any]:
        prom = self.promover()
        lim = self.limitar()
        return {**prom, "limitadas": lim, "memorias": len(self.db.mem(limite=2000))}


def _pontuar(tarefa: dict, resposta: str) -> float:
    """Pontuação automática e grosseira — serve para comparar A/B, não para julgar qualidade."""
    if not resposta:
        return 0.0
    texto = resposta.lower()
    esperados = [str(k).lower() for k in tarefa.get("esperado", [])]
    if not esperados:
        return 0.5
    acertos = sum(1 for k in esperados if k in texto)
    base = acertos / len(esperados)
    bonus = 0.1 if len(resposta) > 200 else 0.0
    return round(min(1.0, base + bonus), 3)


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


def melhor_agente(agentes: list[dict]) -> dict:
    return max(agentes, key=lambda a: (int(a.get("tier", 2)), len(a.get("nome", "")))) if agentes else {}


def escolher_por_reputacao(db: DB, agentes: list[dict], dominio: str, excluir: set[str] | None = None) -> dict:
    """Leilão sem custo de chamada: escolhe pelo histórico + rotação."""
    excluir = excluir or set()
    candidatos = [a for a in agentes if a["id"] not in excluir] or agentes
    if not candidatos:
        return {}
    return max(
        candidatos,
        key=lambda a: (db.reputacao_valor(a["id"], dominio), int(a.get("tier", 2)), random.random() * 0.05),
    )


__all__ = ["Vigia", "melhor_agente", "escolher_por_reputacao", "_spec", "_pontuar", "re"]
