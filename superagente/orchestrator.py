"""
O conselho: orquestração multiagente de verdade.

Fluxo (profundidade "profundo"):

    1. PLANEJAR   – um agente decompõe o pedido em subtarefas e distribui entre o elenco
    2. PESQUISAR  – ferramenta web coleta fontes reais (opcional)
    3. EXECUTAR   – cada IA resolve sua frente, em paralelo, com streaming
    4. REVISAR    – cada IA audita o trabalho das outras (crítica cruzada, em JSON)
    5. DEBATER    – cada IA responde às críticas e entrega a versão 2
    6. JULGAR     – a IA mais forte consolida tudo numa resposta única
    7. VERIFICAR  – auditoria final; se reprovar, há uma rodada de correção
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Callable

from . import prompts
from .config import Settings
from .gateway import Gateway
from .llm import LLMResult, extract_json
from .models import DEPTHS, AgentSpec, Emit, Plan, RunOptions, RunState, Subtask
from .research import WebResearcher
from .roster import build_roster

FENCE_META = re.compile(r"```(?:meta|json)?\s*(\{.*?\})\s*```", re.S)


# --------------------------------------------------------------------- parsing
def parse_plan(raw: str, agents: list[AgentSpec]) -> Plan:
    data: Any
    try:
        data = extract_json(raw)
    except Exception:
        data = {}
    if isinstance(data, list):
        data = {"tarefas": data}
    if not isinstance(data, dict):
        data = {}

    def pick(*keys: str) -> Any:
        for k in keys:
            if k in data and data[k]:
                return data[k]
        return None

    strategy = str(pick("estrategia", "strategy", "approach") or "").strip()
    criteria = [str(c).strip() for c in (pick("criterios", "criteria") or []) if str(c).strip()][:6]
    queries = [str(q).strip() for q in (pick("pesquisa", "research", "queries", "buscas") or []) if str(q).strip()][:4]

    raw_tasks = pick("tarefas", "subtasks", "tasks", "plano") or []
    ids = {a.id for a in agents}
    subtasks: list[Subtask] = []
    if isinstance(raw_tasks, list):
        for i, item in enumerate(raw_tasks):
            if isinstance(item, str):
                item = {"title": item}
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or item.get("titulo") or item.get("task") or f"Frente {i + 1}").strip()
            brief = str(item.get("brief") or item.get("descricao") or item.get("detail") or "").strip()
            owner = str(item.get("owner") or item.get("agente") or item.get("assigned_to") or "").strip()
            if owner not in ids:
                owner = agents[i % len(agents)].id if agents else ""
            subtasks.append(Subtask(id=f"t{i + 1}", title=title[:120], brief=brief[:400], owner=owner))
    if not subtasks:
        for i, a in enumerate(agents):
            subtasks.append(
                Subtask(
                    id=f"t{i + 1}",
                    title=f"Resolver o pedido (visão {a.persona.lower()})",
                    brief="Entregue a melhor solução completa do seu ponto de vista.",
                    owner=a.id,
                )
            )
    return Plan(subtasks=subtasks, research_queries=queries, criteria=criteria, strategy=strategy)


def split_meta(text: str) -> tuple[str, dict[str, Any]]:
    meta: dict[str, Any] = {}
    body = text or ""
    matches = FENCE_META.findall(body)
    for candidate in reversed(matches):
        try:
            obj = extract_json(candidate)
        except Exception:
            continue
        if isinstance(obj, dict) and any(k in obj for k in ("confianca", "confidence", "concordancias")):
            meta = obj
            body = body.replace(f"```meta\n{candidate}\n```", "").replace(candidate, "", 1)
            body = FENCE_META.sub("", body)
            break
    body = re.sub(r"```meta\s*$", "", body).strip()
    return body.strip(), meta


def _review_summary(reviews: dict[str, str], names: dict[str, str]) -> str:
    chunks: list[str] = []
    for aid, raw in reviews.items():
        if not raw:
            continue
        try:
            data = extract_json(raw)
            if isinstance(data, dict):
                parts = []
                for key in ("erros", "lacunas", "melhorias"):
                    vals = data.get(key) or []
                    if isinstance(vals, str):
                        vals = [vals]
                    for v in vals[:4]:
                        parts.append(f"  - {v}")
                if parts:
                    chunks.append(f"De {names.get(aid, aid)}:\n" + "\n".join(parts))
                    continue
        except Exception:
            pass
        chunks.append(f"De {names.get(aid, aid)}: {raw[:700]}")
    return "\n".join(chunks)


# --------------------------------------------------------------------- conselho
class Council:
    def __init__(self, settings: Settings, gateway: Gateway, researcher: WebResearcher | None = None):
        self.settings = settings
        self.gateway = gateway
        self.researcher = researcher
        self._spare: list[AgentSpec] = []

    # ------------------------------------------------------------------ helpers
    async def _call(
        self,
        agent: AgentSpec,
        make_messages: Callable[[AgentSpec], list[dict[str, str]]],
        *,
        stage: str,
        emit: Emit,
        kind: str,
        hint: dict[str, Any] | None = None,
        visible: bool = True,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResult:
        if visible:
            await emit({"type": "agent_start", "stage": stage, "agent": agent.public()})

        buffer: list[str] = []
        last_flush = [0.0]

        async def flush() -> None:
            if not buffer:
                return
            text = "".join(buffer)
            buffer.clear()
            last_flush[0] = time.time()
            await emit({"type": "delta", "stage": stage, "agent": agent.id, "channel": "content", "text": text})

        async def on_delta(text: str, channel: str) -> None:
            if not visible:
                return
            if channel == "thought":
                await emit({"type": "delta", "stage": stage, "agent": agent.id, "channel": "thought", "text": text})
                return
            buffer.append(text)
            if len("".join(buffer)) >= 28 or (time.time() - last_flush[0]) > 0.12:
                await flush()

        res = await self.gateway.chat(
            agent,
            make_messages(agent),
            max_tokens=max_tokens or self.settings.max_tokens,
            temperature=self.settings.temperature if temperature is None else temperature,
            on_delta=on_delta,
            kind=kind,
            hint=hint,
        )
        if visible:
            if res.ok:
                await flush()
            else:
                await flush()
                await emit(
                    {
                        "type": "notice",
                        "level": "warn",
                        "msg": f"{agent.name} falhou em {stage}: {res.error}",
                    }
                )
            await emit(
                {
                    "type": "agent_done",
                    "stage": stage,
                    "agent": agent.id,
                    "ok": res.ok,
                    "elapsed": round(res.elapsed, 1),
                    "chars": len(res.text),
                    "error": res.error,
                    "tokens_out": res.tokens_out,
                }
            )
        return res

    async def _call_with_fallback(
        self,
        agent: AgentSpec,
        make_messages: Callable[[AgentSpec], list[dict[str, str]]],
        *,
        stage: str,
        emit: Emit,
        kind: str,
        hint: dict[str, Any] | None = None,
        visible: bool = True,
        max_tokens: int | None = None,
    ) -> tuple[LLMResult, AgentSpec]:
        res = await self._call(
            agent,
            make_messages,
            stage=stage,
            emit=emit,
            kind=kind,
            hint=hint,
            visible=visible,
            max_tokens=max_tokens,
        )
        if res.ok or not self._spare:
            return res, agent
        backup = self._spare.pop(0)
        await emit(
            {
                "type": "notice",
                "level": "warn",
                "msg": f"Trocando {agent.name} por {backup.name} e tentando de novo…",
            }
        )
        res2 = await self._call(
            backup,
            make_messages,
            stage=stage,
            emit=emit,
            kind=kind,
            hint=hint,
            visible=visible,
            max_tokens=max_tokens,
        )
        return res2, backup

    def _phase(self, emit: Emit, pid: str, label: str, status: str, detail: str = "") -> Any:
        return emit({"type": "phase", "id": pid, "label": label, "status": status, "detail": detail})

    # ------------------------------------------------------------------ run
    async def run(self, state: RunState, emit: Emit) -> RunState:
        opts = state.options
        depth = DEPTHS.get(opts.depth, DEPTHS["padrao"])
        started = time.time()

        try:
            await emit(
                {
                    "type": "run_start",
                    "id": state.id,
                    "question": state.question,
                    "demo": state.demo,
                    "agents": [a.public() for a in state.agents],
                    "options": opts.__dict__,
                    "depth": depth,
                }
            )

            # ---------------------------------------------------- 1. planejar
            await self._phase(emit, "plan", "Planejando", "running", "dividindo o pedido em frentes")
            planner = min(state.agents, key=lambda a: (a.tier, a.id))
            research_allowed = self._research_on(opts) and self.researcher is not None

            plan_res = await self._call(
                planner,
                lambda a: prompts.planner_messages(state.question, state.agents, opts, research_allowed),
                stage="plan",
                emit=emit,
                kind="plan",
                hint={"question": state.question, "agents": [x.public() for x in state.agents]},
                visible=False,
                max_tokens=900,
                temperature=0.3,
            )
            plan = parse_plan(plan_res.text if plan_res.ok else "", state.agents)
            if not plan.strategy:
                plan.strategy = "Cada agente ataca um ângulo, o conselho revisa e o juiz consolida."
            state.plan = plan
            await emit(
                {
                    "type": "plan",
                    "strategy": plan.strategy,
                    "criteria": plan.criteria,
                    "research_queries": plan.research_queries,
                    "subtasks": [s.__dict__ for s in plan.subtasks],
                    "planner": planner.name,
                    "fallback": not plan_res.ok,
                }
            )
            await self._phase(
                emit,
                "plan",
                "Planejando",
                "done",
                f"{len(plan.subtasks)} frentes · planejador: {planner.name}",
            )

            # ---------------------------------------------------- 2. pesquisar
            dossier = ""
            if research_allowed:
                queries = plan.research_queries or [state.question[:140]]
                await self._phase(emit, "research", "Pesquisando", "running", f"{len(queries)} consultas")
                try:
                    d = await self.researcher.build_dossier(queries, emit=emit)  # type: ignore[union-attr]
                except Exception as exc:  # nunca derruba a run
                    d = None
                    await emit({"type": "notice", "level": "warn", "msg": f"pesquisa falhou: {exc}"})
                if d and d.ok:
                    dossier = d.text[:9000]
                    state.sources = d.sources
                    await emit({"type": "dossier", "ok": True, "note": d.note, "chars": len(dossier), "sources": d.sources})
                    await self._phase(emit, "research", "Pesquisando", "done", d.note)
                else:
                    note = (d.note if d else "pesquisa indisponível") or "sem resultados"
                    await emit({"type": "dossier", "ok": False, "note": note, "chars": 0, "sources": []})
                    await self._phase(emit, "research", "Pesquisando", "skip", note)
            else:
                await self._phase(emit, "research", "Pesquisando", "skip", "pesquisa desligada")

            # ---------------------------------------------------- 3. executar
            await self._phase(emit, "solve", "Executando", "running", f"{len(state.agents)} IAs em paralelo")
            names = {a.id: a.name for a in state.agents}
            by_owner: dict[str, list[Subtask]] = {a.id: [] for a in state.agents}
            for st in plan.subtasks:
                by_owner.setdefault(st.owner, []).append(st)

            async def solve(agent: AgentSpec) -> tuple[str, LLMResult]:
                mine = by_owner.get(agent.id, [])
                others = [st for st in plan.subtasks if st.owner != agent.id]
                peer_notes = ""
                if others:
                    peer_notes = "OUTRAS FRENTES (cobertas por colegas, não repita):\n" + "\n".join(
                        f"- {st.title}" for st in others[:5]
                    )
                res, used = await self._call_with_fallback(
                    agent,
                    lambda a: prompts.answer_messages(a, state.question, plan, mine, dossier, peer_notes),
                    stage="answer",
                    emit=emit,
                    kind="answer",
                    hint={
                        "question": state.question,
                        "agents": [x.public() for x in state.agents],
                        "subtasks": [s.__dict__ for s in plan.subtasks],
                    },
                )
                return used.id, res

            solved = await asyncio.gather(*[solve(a) for a in state.agents], return_exceptions=True)
            for item in solved:
                if isinstance(item, Exception):
                    continue
                aid, res = item
                if res.ok:
                    state.answers[aid] = res.text
                    state.usage["tokens_out"] = state.usage.get("tokens_out", 0) + res.tokens_out
                    state.usage["tokens_in"] = state.usage.get("tokens_in", 0) + res.tokens_in
            await self._phase(
                emit,
                "solve",
                "Executando",
                "done",
                f"{len(state.answers)}/{len(state.agents)} entregas",
            )
            if not state.answers:
                raise RuntimeError("nenhum agente conseguiu responder — verifique suas chaves de API")

            # ---------------------------------------------------- 4. revisar
            reviews: dict[str, str] = {}
            if depth["review"] and len(state.agents) >= 2:
                await self._phase(emit, "review", "Revisando", "running", "crítica cruzada entre as IAs")

                async def review(agent: AgentSpec) -> tuple[str, LLMResult]:
                    res, used = await self._call_with_fallback(
                        agent,
                        lambda a: prompts.review_messages(a, state.question, state.answers, names),
                        stage="review",
                        emit=emit,
                        kind="review",
                        hint={
                            "question": state.question,
                            "agents": [x.public() for x in state.agents],
                            "answers": state.answers,
                        },
                        max_tokens=900,
                    )
                    return used.id, res

                revs = await asyncio.gather(*[review(a) for a in state.agents], return_exceptions=True)
                for item in revs:
                    if isinstance(item, Exception):
                        continue
                    aid, res = item
                    if res.ok:
                        reviews[aid] = res.text
                state.reviews = reviews
                await self._phase(emit, "review", "Revisando", "done", f"{len(reviews)} críticas")
            else:
                await self._phase(emit, "review", "Revisando", "skip", "desligado nesta profundidade")

            critiques = _review_summary(reviews, names)

            # ---------------------------------------------------- 5. debater
            debate: dict[str, str] = {}
            # debate só existe se a profundidade pedir; o usuário escolhe 1 ou 2 rodadas
            rounds = 0 if not depth["debate"] else max(1, min(opts.debate_rounds or 1, 2))
            if rounds > 0 and state.answers and critiques:
                for r in range(min(rounds, 2)):
                    await self._phase(
                        emit, "debate", "Debatendo", "running", f"rodada {r + 1} — cada IA responde às críticas"
                    )

                    async def argue(agent: AgentSpec) -> tuple[str, LLMResult]:
                        own = debate.get(agent.id) or state.answers.get(agent.id, "")
                        res, used = await self._call_with_fallback(
                            agent,
                            lambda a: prompts.debate_messages(a, state.question, own, critiques, r + 1),
                            stage="debate",
                            emit=emit,
                            kind="debate",
                            hint={
                                "question": state.question,
                                "agents": [x.public() for x in state.agents],
                                "answers": state.answers,
                            },
                        )
                        return used.id, res

                    argued = await asyncio.gather(*[argue(a) for a in state.agents], return_exceptions=True)
                    for item in argued:
                        if isinstance(item, Exception):
                            continue
                        aid, res = item
                        if res.ok:
                            debate[aid] = res.text
                    state.debate = debate
                await self._phase(emit, "debate", "Debatendo", "done", f"{len(debate)} versões revisadas")
            else:
                await self._phase(emit, "debate", "Debatendo", "skip", "sem debate nesta profundidade")

            # ---------------------------------------------------- 6. julgar
            await self._phase(emit, "judge", "Julgando", "running", "consolidando a melhor resposta")
            judge = max(state.agents, key=lambda a: (a.tier, len(a.name)))
            judge_hint = {
                "question": state.question,
                "agents": [x.public() for x in state.agents],
                "answers": {**state.answers, **debate},
                "reviews": reviews,
                "subtasks": [s.__dict__ for s in plan.subtasks],
                "debated": bool(debate),
            }
            judge_res = await self._call(
                judge,
                lambda a: prompts.judge_messages(
                    state.question, plan, state.agents, state.answers, reviews, debate, dossier, opts
                ),
                stage="judge",
                emit=emit,
                kind="judge",
                hint=judge_hint,
                max_tokens=max(self.settings.max_tokens, 1500),
                temperature=0.4,
            )
            if not judge_res.ok:
                # último recurso: usa a melhor entrega individual
                best = max(state.answers.values(), key=len) if state.answers else ""
                state.final = best
                state.meta = {"confianca": 45, "nota": "juiz falhou; entreguei a melhor resposta individual"}
                state.ok = bool(best)
                await emit({"type": "notice", "level": "warn", "msg": f"juiz falhou ({judge_res.error}); usando melhor resposta individual"})
            else:
                body, meta = split_meta(judge_res.text)
                state.final = body or judge_res.text
                state.meta = meta
                state.usage["tokens_out"] = state.usage.get("tokens_out", 0) + judge_res.tokens_out
                state.usage["tokens_in"] = state.usage.get("tokens_in", 0) + judge_res.tokens_in
                state.ok = True
            await self._phase(emit, "judge", "Julgando", "done", f"juiz: {judge.name}")

            # ---------------------------------------------------- 7. verificar
            if depth["verify"] and state.final and len(state.agents) >= 2:
                await self._phase(emit, "verify", "Verificando", "running", "auditoria final")
                verifier = next((a for a in state.agents if a.id != judge.id), state.agents[0])
                ver = await self._call(
                    verifier,
                    lambda a: prompts.verify_messages(state.question, state.final, dossier),
                    stage="verify",
                    emit=emit,
                    kind="verify",
                    hint={"question": state.question},
                    visible=False,
                    max_tokens=700,
                    temperature=0.2,
                )
                problems: list[str] = []
                note = ""
                score = None
                approved = True
                if ver.ok:
                    try:
                        data = extract_json(ver.text)
                        if isinstance(data, dict):
                            problems = [str(p) for p in (data.get("problemas") or [])][:6]
                            approved = bool(data.get("ok", True))
                            score = data.get("nota")
                            raw_note = data.get("observacoes") or data.get("correcoes") or ""
                            if isinstance(raw_note, list):
                                raw_note = "; ".join(str(x) for x in raw_note)
                            note = str(raw_note)[:300]
                    except Exception:
                        note = ver.text[:300]
                else:
                    note = ver.error
                state.meta.setdefault("verificacao", {})
                state.meta["verificacao"] = {"ok": approved, "problemas": problems, "nota": score, "por": verifier.name}
                await emit(
                    {
                        "type": "verify",
                        "ok": approved,
                        "problems": problems,
                        "note": note,
                        "score": score,
                        "by": verifier.name,
                    }
                )
                await self._phase(
                    emit,
                    "verify",
                    "Verificando",
                    "done" if approved else "warn",
                    "aprovado" if approved else f"{len(problems)} pontos a corrigir",
                )

                if not approved and problems and (time.time() - started) < 420:
                    await self._phase(emit, "revise", "Corrigindo", "running", "rodada de correção do juiz")
                    fix_msgs = prompts.judge_messages(
                        state.question, plan, state.agents, state.answers, reviews, debate, dossier, opts
                    )
                    fix_msgs.append(
                        {
                            "role": "user",
                            "content": "O verificador apontou estes problemas na sua resposta final:\n- "
                            + "\n- ".join(problems)
                            + "\n\nReescreva a resposta final corrigindo cada ponto. Mantenha o bloco ```meta```.",
                        }
                    )
                    fix = await self._call(
                        judge,
                        lambda a: fix_msgs,
                        stage="revise",
                        emit=emit,
                        kind="judge",
                        hint=judge_hint,
                        max_tokens=max(self.settings.max_tokens, 1500),
                        temperature=0.35,
                    )
                    if fix.ok:
                        body, meta = split_meta(fix.text)
                        if body:
                            state.final = body
                        if meta:
                            state.meta = {**state.meta, **meta}
                    await self._phase(emit, "revise", "Corrigindo", "done", "resposta revisada")

            # ---------------------------------------------------- fim
            state.usage["seconds"] = int(time.time() - started)
            await emit(
                {
                    "type": "final",
                    "final": state.final,
                    "meta": state.meta,
                    "sources": state.sources,
                    "usage": state.usage,
                    "elapsed": round(time.time() - started, 1),
                    "answers": state.answers,
                    "debate": state.debate,
                    "reviews": state.reviews,
                }
            )
            await emit({"type": "done", "ok": state.ok})
        except Exception as exc:  # noqa: BLE001
            state.error = f"{type(exc).__name__}: {exc}"
            await emit({"type": "error", "msg": state.error})
            await emit({"type": "done", "ok": False})
        finally:
            state.usage["seconds"] = int(time.time() - started)
        return state

    def _research_on(self, opts: RunOptions) -> bool:
        if opts.research == "on":
            return True
        if opts.research == "off":
            return False
        return bool(self.settings.research)
