"""
O Conselho — motor da v2.

Uma sessão é um job de ~20 minutos que passa por 7 fases:

    plano → pesquisa → execução (+correio +tribunal) → debate → juiz → auditoria → consolidação

Tudo o que os agentes produzem entra no quadro (SQLite): claims com fonte,
artefatos versionados, becos, mensagens, conflitos e o veredito do tribunal.
O juiz consolida usando apenas claims confirmadas — o resto aparece como hipótese.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

from ..config import Settings
from ..llm import extract_json
from ..models import AgentSpec
from . import nomos, tribunal
from .budget import Controle, Consumo, Orcamento
from . import saidas
from .db import DATA_DIR, DB
from .envelope import PEDIDO_FORMATO, Envelope, parse, resumo_para_juiz
from .scout import Scout
from .vigia import Vigia, escolher_por_reputacao, melhor_agente

SNAP_DIR = DATA_DIR / "snapshots"
FASES = ["plano", "pesquisa", "execucao", "debate", "juiz", "auditoria", "consolidacao"]
FASES_FINAIS = {"juiz", "auditoria", "consolidacao"}
CONF_VALOR = {"alta": 0.9, "media": 0.6, "baixa": 0.3}


class Conselho:
    def __init__(
        self,
        db: DB,
        gateway,
        settings: Settings,
        researcher=None,
        scout: Scout | None = None,
        vigia: Vigia | None = None,
    ):
        self.db = db
        self.gateway = gateway
        self.settings = settings
        self.researcher = researcher
        self.scout = scout
        self.vigia = vigia or Vigia(db)

    # ================================================================== entrada
    async def executar(self, sid: str, emit) -> None:
        sess = self.db.get_sessao(sid)
        if not sess:
            return
        inicio = sess.get("iniciado_em") or time.time()
        self.db.set_sessao(sid, estado="executando", iniciado_em=inicio, fase="plano", erro="")
        consumo = Consumo.de_dict(sess.get("consumo"), inicio)
        ctl = Controle(Orcamento.de_dict(sess.get("orcamento")), consumo)
        agentes = self.db.agentes(sid)
        dominio = sess.get("dominio") or "geral"
        ckpt: dict[str, str] = dict(sess.get("checkpoint") or {})
        opts = sess.get("opts") or {}
        # modo amnésia: não lê nem escreve memória nesta sessão
        licoes = [] if opts.get("amnesia") else self.db.licoes_ativas(dominio)

        ctx = {
            "sid": sid,
            "sess": sess,
            "dominio": dominio,
            "agentes": agentes,
            "ctl": ctl,
            "emit": emit,
            "licoes": licoes,
            "dossier": "",
            "fontes": [],
        }

        try:
            for fase in FASES:
                if ckpt.get(fase) == "done":
                    continue
                if ctl.esgotado():
                    await emit({"type": "aviso", "msg": "orçamento esgotado: fechando com o que existe"})
                    if fase not in FASES_FINAIS:
                        ckpt["juiz_fechamento"] = "pendente"
                        await self._fase_juiz(ctx)
                        await self._fase_auditoria(ctx)
                        await self._fase_consolidacao(ctx)
                        break
                ctl.marcar_fase()
                self.db.set_sessao(sid, fase=fase, consumo=ctl.c.dict())
                await emit(
                    {
                        "type": "fase_inicio",
                        "fase": fase,
                        "orcamento": ctl.resumo(),
                        "restante_s": round(ctl.restante_fase(fase), 1),
                    }
                )
                await self._executar_fase(fase, ctx)
                ckpt[fase] = "done"
                self.db.set_sessao(sid, checkpoint=ckpt, consumo=ctl.c.dict())
                await emit({"type": "fase_fim", "fase": fase, "consumo": ctl.c.dict()})

                if ctl.em_fechamento() and fase not in FASES_FINAIS:
                    await emit({"type": "aviso", "msg": "80% do orçamento usado: entrando em fechamento"})
                    # executa só o essencial e marca o resto como pulado
                    for pulada in ("tribunal", "debate"):
                        ckpt[pulada] = "pulada"
                    if not ckpt.get("juiz"):
                        ctl.marcar_fase()
                        await self._fase_juiz(ctx)
                        ckpt["juiz"] = "done"
                    if not ckpt.get("auditoria"):
                        await self._fase_auditoria(ctx)
                        ckpt["auditoria"] = "done"
                    if not ckpt.get("consolidacao"):
                        await self._fase_consolidacao(ctx)
                        ckpt["consolidacao"] = "done"
                    break

            s = self.db.get_sessao(sid) or {}
            estado = "concluida" if s.get("final") else "falhou"
            if (s.get("meta_json") or {}).get("sem_provedor"):
                estado, ckpt = "falhou_por_provedor", {}  # vazio: "retomar" refaz tudo
            self.db.set_sessao(
                sid,
                estado=estado,
                encerrado_em=time.time(),
                consumo=ctl.c.dict(),
                checkpoint=ckpt,
            )
            await emit(
                {
                    "type": "sessao_concluida",
                    "sid": sid,
                    "final": (self.db.get_sessao(sid) or {}).get("final", ""),
                    "meta": (self.db.get_sessao(sid) or {}).get("meta_json", {}),
                    "consumo": ctl.c.dict(),
                }
            )
        except asyncio.CancelledError:
            self.db.set_sessao(sid, estado="interrompida", consumo=ctl.c.dict(), checkpoint=ckpt)
            await emit({"type": "sessao_interrompida", "sid": sid})
            raise
        except Exception as exc:  # noqa: BLE001
            self.db.set_sessao(sid, estado="falhou", erro=f"{type(exc).__name__}: {exc}", consumo=ctl.c.dict())
            await emit({"type": "erro", "msg": f"{type(exc).__name__}: {exc}"})

    async def _executar_fase(self, fase: str, ctx: dict) -> None:
        handler = {
            "plano": self._fase_plano,
            "pesquisa": self._fase_pesquisa,
            "execucao": self._fase_execucao,
            "debate": self._fase_debate,
            "juiz": self._fase_juiz,
            "auditoria": self._fase_auditoria,
            "consolidacao": self._fase_consolidacao,
        }[fase]
        await handler(ctx)

    # ================================================================== chamada de modelo
    async def _chamar(
        self,
        ctx: dict,
        agente: dict,
        papel: str,
        user: str,
        *,
        kind: str,
        hint: dict | None = None,
        fase: str = "",
        max_tokens: int | None = None,
        temperatura: float | None = None,
    ) -> tuple[Envelope | None, str, float]:
        ctl: Controle = ctx["ctl"]
        emit = ctx["emit"]
        if fase != "juiz" and not ctl.pode_chamar(fase or ctx.get("fase", "")):  # o juiz nunca é pulado
            return None, "", 0.0

        system = nomos.montar_system(papel, ctx["dominio"], ctx["licoes"])
        buf: list[str] = []
        ultimo = [0.0]

        async def on_delta(texto: str, canal: str) -> None:
            if canal != "content":
                return
            buf.append(texto)
            if len("".join(buf)) >= 40 or (time.time() - ultimo[0]) > 0.15:
                pedaco = "".join(buf)
                buf.clear()
                ultimo[0] = time.time()
                await emit({"type": "delta", "fase": fase, "agente": agente["id"], "texto": pedaco})

        await emit({"type": "chamada", "fase": fase, "agente": agente["id"], "nome": agente["nome"], "papel": papel})
        try:
            res = await self.gateway.chat(
                _spec(agente),
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                kind=kind,
                hint={**(hint or {}), "question": ctx["sess"].get("pergunta", ""), "dominio": ctx["dominio"]},
                max_tokens=max_tokens or self.settings.max_tokens,
                temperature=temperatura,
                on_delta=on_delta,
                timeout=ctl.timeout_chamada(),
            )
        except Exception as exc:  # noqa: BLE001
            _falha(ctx, agente, fase or papel, f"{type(exc).__name__}: {exc}")
            await emit({"type": "aviso", "msg": f"{agente['nome']} não respondeu em {papel}"})
            return None, "", 0.0

        if buf:
            await emit({"type": "delta", "fase": fase, "agente": agente["id"], "texto": "".join(buf)})
        ctl.registrar_chamada(res.tokens_in, res.tokens_out)
        ctx["sess"]["consumo"] = ctl.c.dict()

        if not res.ok:
            _falha(ctx, agente, fase or papel, res.error)
            await emit({"type": "aviso", "msg": f"{agente['nome']} ({papel}): {_redigir(res.error)[:160]}"})
            return None, res.text, res.elapsed

        ctx["ok_chamadas"] = ctx.get("ok_chamadas", 0) + bool(res.text.strip())
        env = parse(res.text)
        if env.erro:
            await emit({"type": "envelope_invalido", "fase": fase, "agente": agente["id"], "motivo": env.erro})
        return env, res.text, res.elapsed

    # ================================================================== absorver no quadro
    def _absorver(self, ctx: dict, env: Envelope, autor: str, fase: str) -> list[str]:
        db, sid, dominio = self.db, ctx["sid"], ctx["dominio"]
        novos: list[str] = []
        for c in env.claims:
            conf = c["confianca"]
            fonte = c.get("fonte") or ""
            if conf == "alta" and not fonte:
                conf = "media"  # regra da Constituição aplicada em código
            dom = c.get("dominio") or dominio
            cid = db.add_claim(
                sid,
                c["texto"],
                autor=autor,
                confianca=conf,
                fonte=fonte,
                dominio=dom if dom in nomos.DOMINIOS else dominio,
            )
            if cid:
                novos.append(cid)
        for b in env.becos:
            db.add_beco(sid, tema=(b.get("tentativa") or "")[:120], tentativa=b.get("tentativa", ""),
                        por_que=b.get("por_que", ""), autor=autor)
        return novos

    def _contexto(self, ctx: dict, extra: str = "") -> str:
        """Contexto como serviço: só o recorte que importa, nunca tudo."""
        sid, dominio = ctx["sid"], ctx["dominio"]
        partes: list[str] = []
        confirmados = self.db.claims_confirmados(sid, dominio, limite=12)
        if confirmados:
            partes.append("CLAIMS CONFIRMADAS:")
            for c in confirmados:
                partes.append(f"- [{c['confianca']}] {c['texto'][:220]}")
        conflitos = [c for c in self.db.conflitos(sid, "aberto")]
        if conflitos:
            todas = {c["id"]: c for c in self.db.claims(sid, limite=400)}
            partes.append("CONFLITOS ABERTOS (não use como base):")
            for k in conflitos[:3]:
                a = todas.get(k["claim_a"], {})
                b = todas.get(k["claim_b"], {})
                partes.append(f"- \"{a.get('texto','')[:120]}\" vs \"{b.get('texto','')[:120]}\"")
        becos = self.db.becos(sid)[:5]
        if becos:
            partes.append("BECOS JÁ TENTADOS (não repita):")
            for b in becos:
                partes.append(f"- {b['tentativa'][:120]}")
        if ctx.get("dossier"):
            partes.append("DOSSIÊ DE PESQUISA:\n" + ctx["dossier"][:4000])
        if extra:
            partes.append(extra)
        return "\n".join(partes)

    # ================================================================== fase: plano
    async def _fase_plano(self, ctx: dict) -> None:
        emit, agentes = ctx["emit"], ctx["agentes"]
        if not agentes:
            raise RuntimeError("elenco vazio")
        planejador = min(agentes, key=lambda a: (int(a.get("tier", 2)), a["id"]))
        lista = "\n".join(f'- id "{a["id"]}" | {a["nome"]} | viés: {a["papel"]}' for a in agentes)
        user = (
            f'PEDIDO DO USUÁRIO:\n"""{ctx["sess"]["pergunta"]}"""\n\n'
            f"AGENTES DISPONÍVEIS:\n{lista}\n\n"
            "Responda APENAS com JSON:\n"
            "{\n"
            '  "estrategia": "1 frase sobre como dividir o trabalho",\n'
            '  "criterios": ["critério de sucesso verificável"],\n'
            '  "falsificacao": "o que provaria que a resposta está errada",\n'
            '  "ferramenta": "capacidade que falta (ex: parse_xml) ou vazio",\n'
            '  "tarefas": [{"titulo": "...", "brief": "...", "owner": "id do agente", "pesquisa": ["consulta"]}]\n'
            "}\n"
            "De 2 a 5 tarefas, cada uma com um ângulo distinto. Pesquisa só se dado externo ajudar."
        )
        env, texto, _ = await self._chamar(
            ctx, planejador, "planejador", user, kind="plano", fase="plano",
            hint={"agents": agentes}, max_tokens=900, temperatura=0.3,
        )
        plano = _parse_plano(texto if not env else (env.entrega or texto), agentes)
        ctx["plano"] = plano

        for t in plano["tarefas"]:
            self.db.add_task(ctx["sid"], t["titulo"], t["brief"], t["owner"], ordem=plano["tarefas"].index(t))
        self.db.set_sessao(ctx["sid"], meta_json={**(ctx["sess"].get("meta_json") or {}), "plano": plano})
        ctx["sess"]["meta_json"] = {**(ctx["sess"].get("meta_json") or {}), "plano": plano}
        await emit(
            {
                "type": "plano_criado",
                "estrategia": plano["estrategia"],
                "criterios": plano["criterios"],
                "falsificacao": plano["falsificacao"],
                "ferramenta": plano.get("ferramenta", ""),
                "tarefas": plano["tarefas"],
                "planejador": planejador["nome"],
            }
        )

    # ================================================================== fase: pesquisa
    async def _fase_pesquisa(self, ctx: dict) -> None:
        emit, ctl = ctx["emit"], ctx["ctl"]
        plano = ctx.get("plano") or (ctx["sess"].get("meta_json") or {}).get("plano") or {}
        tarefas = plano.get("tarefas") or []
        consultas: list[str] = []
        for t in tarefas:
            consultas.extend(t.get("pesquisa") or [])
        consultas = [c for c in consultas if c][:4] or [ctx["sess"]["pergunta"][:120]]

        # ---- pesquisa web (nunca derruba a sessão)
        quer_pesquisa = (ctx["sess"].get("opts") or {}).get("pesquisa", True)
        if self.researcher is not None and self.settings.research and quer_pesquisa and not ctl.em_fechamento():
            await emit({"type": "pesquisa_inicio", "consultas": consultas})
            try:
                dossie = await asyncio.wait_for(
                    self.researcher.build_dossier(consultas, emit=_wrap_pesquisa(emit, ctx)),
                    timeout=max(20.0, ctl.restante_fase("pesquisa")),
                )
            except (asyncio.TimeoutError, Exception) as exc:  # noqa: BLE001
                dossie = None
                await emit({"type": "aviso", "msg": f"pesquisa indisponível ({type(exc).__name__})"})
            if dossie and dossie.ok:
                fontes = []
                for s in dossie.sources[:6]:
                    sid_src = self.db.add_source(ctx["sid"], s["url"], s["title"], s.get("snippet", ""), confiab=60)
                    fontes.append({"id": sid_src, "titulo": s["title"], "url": s["url"]})
                ctx["fontes"] = fontes
                ctx["dossier"] = dossie.text[:6000]
                await emit({"type": "pesquisa_fim", "ok": True, "fontes": fontes, "nota": dossie.note})
            else:
                await emit({"type": "pesquisa_fim", "ok": False, "fontes": [], "nota": (dossie.note if dossie else "sem rede")})
        else:
            await emit({"type": "pesquisa_fim", "ok": False, "fontes": [], "nota": "pesquisa desligada"})

        # ---- Scout (bounded, nunca bloqueia)
        capacidade = str(plano.get("ferramenta") or "").strip()
        quer_scout = (ctx["sess"].get("opts") or {}).get("scout", True)
        if self.scout is not None and capacidade and quer_scout and ctl.pode_plugin():
            try:
                await asyncio.wait_for(
                    self.scout.propor(capacidade, emit=_wrap_scout(emit), controle=ctl, sid=ctx["sid"]),
                    timeout=min(90.0, max(20.0, ctl.restante_fase("pesquisa"))),
                )
            except (asyncio.TimeoutError, Exception) as exc:  # noqa: BLE001
                await emit({"type": "aviso", "msg": f"Scout encerrou: {type(exc).__name__}"})

    # ================================================================== fase: execução
    async def _fase_execucao(self, ctx: dict) -> None:
        emit, db, sid = ctx["emit"], self.db, ctx["sid"]
        tarefas = db.tasks(sid)
        if not tarefas:
            tarefas = [{"id": "t0", "titulo": "Resolver o pedido", "brief": "", "dono": ctx["agentes"][0]["id"], "depende": []}]
        mapa = {a["id"]: a for a in ctx["agentes"]}
        sem = asyncio.Semaphore(max(1, min(4, len(ctx["agentes"]))))

        async def uma(tarefa: dict) -> None:
            agente = mapa.get(tarefa.get("dono")) or escolher_por_reputacao(db, ctx["agentes"], ctx["dominio"])
            if not agente:
                return
            async with sem:
                if not ctx["ctl"].pode_chamar("execucao"):
                    db.fechar_task(tarefa["id"], "cortada")
                    return
                indice = list(mapa).index(agente["id"]) if agente["id"] in mapa else 0
                outras = [t["titulo"] for t in tarefas if t["id"] != tarefa["id"]][:4]
                extra = ""
                if outras:
                    extra = "OUTRAS FRENTES (não repita): " + "; ".join(outras)
                user = (
                    f'PEDIDO DO USUÁRIO:\n"""{ctx["sess"]["pergunta"]}"""\n\n'
                    f"SUA FRENTE: {tarefa['titulo']}\n{tarefa.get('brief','')}\n\n"
                    f"{self._contexto(ctx, extra)}\n\n"
                    "Entregue essa frente com profundidade, em markdown enxuto (~300 palavras).\n\n"
                    + PEDIDO_FORMATO
                )
                env, texto, _ = await self._chamar(
                    ctx, agente, agente["papel"] if agente["papel"] in nomos.CARTOCHOS else "engenheiro",
                    user, kind="entrega", fase="execucao",
                    hint={
                        "agents": ctx["agentes"],
                        "indice": indice,
                        "eu": agente["id"],
                        "minha_tarefa": tarefa,
                        "tem_fontes": bool(ctx["fontes"]),
                        "fonte_ids": [f["id"] for f in ctx["fontes"]],
                    },
                )
                if env is None:
                    db.fechar_task(tarefa["id"], "falhou")
                    return
                aid = db.add_artifact(sid, tarefa["titulo"], env.entrega or texto, agente["id"], etapa="entrega")
                novos = self._absorver(ctx, env, agente["id"], "execucao")
                db.fechar_task(tarefa["id"], "feita")
                await emit(
                    {
                        "type": "entrega_recebida",
                        "fase": "execucao",
                        "agente": agente["id"],
                        "nome": agente["nome"],
                        "tarefa": tarefa["titulo"],
                        "artefato": aid,
                        "claims": len(novos),
                        "preview": (env.entrega or "")[:240],
                        "auto_avaliacao": env.auto_avaliacao,
                        "perguntas": env.perguntas,
                    }
                )
                for p in env.perguntas[:1]:
                    db.add_message(sid, agente["id"], "todos", "pergunta", assunto=p[:120], corpo=p)

        await asyncio.gather(*[uma(t) for t in tarefas], return_exceptions=True)

        # ---- correio: 1 rodada de perguntas entre agentes
        await self._rodada_correio(ctx)

        # ---- tribunal
        await self._fase_tribunal(ctx)

    async def _rodada_correio(self, ctx: dict) -> None:
        db, ctl, sid, emit = self.db, ctx["ctl"], ctx["sid"], ctx["emit"]
        perguntas = db.q(
            "SELECT * FROM messages WHERE sessao=? AND tipo='pergunta' AND resposta_a='' ORDER BY ts LIMIT 2",
            (sid,),
        )
        if not perguntas or not ctl.pode_chamar("execucao"):
            return
        mapa = {a["id"]: a for a in ctx["agentes"]}
        for msg in perguntas:
            alvo = escolher_por_reputacao(db, ctx["agentes"], ctx["dominio"], excluir={msg["de"]})
            if not alvo:
                continue
            env, texto, _ = await self._chamar(
                ctx, alvo, "analista",
                f"Um colega do conselho perguntou:\n\"{msg['assunto']}\"\n\n"
                f"Contexto do quadro:\n{self._contexto(ctx)}\n\nResponda em 5 linhas, direto.\n\n" + PEDIDO_FORMATO,
                kind="resposta_ask", fase="execucao",
                hint={"pergunta": msg["assunto"], "agents": ctx["agentes"], "eu": alvo["id"]},
                max_tokens=700,
            )
            if env is None:
                continue
            db.x("UPDATE messages SET resposta_a=? WHERE id=?", (env.entrega[:2000], msg["id"]))
            db.add_message(sid, alvo["id"], msg["de"], "concede", assunto=f"re: {msg['assunto'][:100]}",
                           corpo=env.entrega[:2000], resposta_a=msg["id"])
            db.add_artifact(sid, f"resposta: {msg['assunto'][:60]}", env.entrega, alvo["id"], etapa="correio")
            self._absorver(ctx, env, alvo["id"], "execucao")
            await emit({"type": "mensagem", "de": alvo["id"], "para": msg["de"], "tipo": "concede",
                        "assunto": f"re: {msg['assunto'][:100]}", "preview": env.entrega[:200]})

    async def _fase_tribunal(self, ctx: dict) -> None:
        db, ctl, emit = self.db, ctx["ctl"], ctx["emit"]

        # 1) detecta contradições no quadro (pares de claims, autores diferentes)
        novos = tribunal.detectar(db, ctx["sid"], ctx["dominio"])
        if novos:
            await emit({"type": "conflitos_abertos", "quantidade": len(novos)})

        # 2) julga (no máximo 2)
        abertos = db.conflitos(ctx["sid"], "aberto")
        if not abertos:
            await emit({"type": "tribunal", "conflitos": [], "msg": "nenhum conflito"})
            return

        resultados = []
        for conflito in abertos[:2]:
            if not ctl.pode_chamar("tribunal"):
                break
            a, b = tribunal._claims_do_conflito(db, ctx["sid"], conflito)  # type: ignore[attr-defined]
            if not a or not b:
                continue
            autores = {a["autor"], b["autor"]}
            acusador = escolher_por_reputacao(db, ctx["agentes"], ctx["dominio"], excluir=autores)
            defensor = escolher_por_reputacao(db, ctx["agentes"], ctx["dominio"], excluir=autores | {acusador.get("id", "")})
            juiz = escolher_por_reputacao(db, ctx["agentes"], ctx["dominio"], excluir=autores | {acusador.get("id", ""), defensor.get("id", "")})
            if not (acusador and defensor and juiz):
                continue
            await emit({"type": "tribunal_inicio", "a": a["texto"][:160], "b": b["texto"][:160]})
            resultado = await tribunal.resolver(
                db, ctx["sid"], conflito, a, b,
                gateway=self.gateway, controle=ctl, emit=emit, dominio=ctx["dominio"],
                licoes=ctx["licoes"], agente_acusador=acusador, agente_defensor=defensor, agente_juiz=juiz,
            )
            if resultado:
                resultados.append(resultado)
                await emit({"type": "veredito", **resultado})
        await emit({"type": "tribunal", "conflitos": resultados})

    # ================================================================== fase: debate
    async def _fase_debate(self, ctx: dict) -> None:
        db, emit, ctl = self.db, ctx["emit"], ctx["ctl"]
        entregas = db.artefatos(ctx["sid"], etapa="entrega")
        if not entregas or not ctl.pode_chamar("debate"):
            return

        resumos = {a["id"]: self.db.conteudo_artefato(a["id"]) for a in entregas[:4]}
        nome_por_autor = {a["id"]: a["nome"] for a in ctx["agentes"]}

        async def criticar(agente: dict) -> None:
            if not ctl.pode_chamar("debate"):
                return
            blocos = "\n\n".join(
                f"--- ENTREGA DE {nome_por_autor.get(e['autor'], e['autor'])} ---\n{resumos[e['id']][:1800]}"
                for e in entregas
                if e["autor"] != agente["id"]
            )
            if not blocos:
                return
            user = (
                f'PEDIDO:"""{ctx["sess"]["pergunta"]}"""\n\nENTREGAS DOS COLEGAS:\n{blocos}\n\n'
                "Audite com honestidade brutal. Aponte erro, lacuna e correção concreta.\n"
                'Responda APENAS JSON: {"tipo":"critica","alvo":"nome","erros":[{"trecho":"","problema":"","correcao":""}],'
                '"lacunas":[""],"nota":0-10,"veredito":""}'
            )
            env, texto, _ = await self._chamar(
                ctx, agente, "critico", user, kind="critica", fase="debate",
                hint={"agents": ctx["agentes"], "eu": agente["id"]}, max_tokens=800,
            )
            if env is None:
                return
            db.add_artifact(ctx["sid"], f"crítica de {agente['nome']}", env.entrega or texto, agente["id"], etapa="critica")
            await emit(
                {
                    "type": "critica",
                    "agente": agente["id"],
                    "nome": agente["nome"],
                    "nota": env.critica.get("nota"),
                    "erros": env.critica.get("erros", [])[:4],
                    "lacunas": env.critica.get("lacunas", [])[:4],
                    "veredito": env.critica.get("veredito", ""),
                }
            )

        await asyncio.gather(*[criticar(a) for a in ctx["agentes"]], return_exceptions=True)

        criticas = db.artefatos(ctx["sid"], etapa="critica")
        if not criticas or not ctl.pode_chamar("debate"):
            return
        texto_criticas = "\n\n".join(self.db.conteudo_artefato(c["id"])[:900] for c in criticas[:4])

        async def revisar(agente: dict) -> None:
            if not ctl.pode_chamar("debate"):
                return
            meu = next((e for e in entregas if e["autor"] == agente["id"]), None)
            if not meu:
                return
            user = (
                f'PEDIDO:"""{ctx["sess"]["pergunta"]}"""\n\n'
                f"SUA ENTREGA ANTERIOR:\n{self.db.conteudo_artefato(meu['id'])[:2000]}\n\n"
                f"CRÍTICAS RECEBIDAS:\n{texto_criticas}\n\n"
                "Aceite o que procede e corrija de fato. Rejeite o improcedente com argumento. "
                "Entregue a VERSÃO 2 (máx 300 palavras), dizendo em 1 linha o que mudou.\n\n" + PEDIDO_FORMATO
            )
            env, texto, _ = await self._chamar(
                ctx, agente, "engenheiro", user, kind="revisao", fase="debate",
                hint={"agents": ctx["agentes"], "eu": agente["id"], "indice": 0},
            )
            if env is None:
                return
            v = db.nova_versao(meu["id"], env.entrega or texto, agente["id"], motivo="pós-crítica")
            self._absorver(ctx, env, agente["id"], "debate")
            await emit(
                {
                    "type": "revisao",
                    "agente": agente["id"],
                    "nome": agente["nome"],
                    "versao": v,
                    "artefato": meu["id"],
                    "preview": (env.entrega or "")[:240],
                }
            )

        await asyncio.gather(*[revisar(a) for a in ctx["agentes"]], return_exceptions=True)

    # ================================================================== fase: juiz
    async def _fase_juiz(self, ctx: dict) -> None:
        db, emit = self.db, ctx["emit"]
        juiz = melhor_agente(ctx["agentes"])
        if not juiz:
            return
        entregas = db.artefatos(ctx["sid"], etapa="entrega")
        blocos = []
        for e in entregas[:6]:
            nome = next((a["nome"] for a in ctx["agentes"] if a["id"] == e["autor"]), e["autor"])
            blocos.append(f"--- {nome} ---\n{db.conteudo_artefato(e['id'])[:2500]}")
        confirmados = db.claims_confirmados(ctx["sid"], ctx["dominio"], limite=15)
        conflitos = [c for c in db.conflitos(ctx["sid"], "fechado")]
        plano = (ctx["sess"].get("meta_json") or {}).get("plano") or ctx.get("plano") or {}
        criterios = "\n".join(f"- {c}" for c in (plano.get("criterios") or [])) or "- Ser útil de verdade"
        claims_txt = "\n".join(f"- [{c['confianca']}] {c['texto']}" for c in confirmados) or "(nenhuma confirmada)"
        vereditos = tribunal.resumo_conflictos(conflitos) or "(sem conflitos)"
        fontes_txt = "\n".join(f"[{i+1}] {f['titulo']} — {f['url']}" for i, f in enumerate(ctx["fontes"])) or "(sem fontes externas)"

        user = (
            f'PEDIDO DO USUÁRIO:\n"""{ctx["sess"]["pergunta"]}"""\n\n'
            f"CRITÉRIOS DE SUCESSO:\n{criterios}\n\n"
            f"CLAIMS CONFIRMADAS (base permitida):\n{claims_txt}\n\n"
            f"{vereditos}\n\n"
            f"FONTES:\n{fontes_txt}\n\n"
            f"ENTREGAS DO CONSELHO:\n{chr(10).join(blocos)[:9000]}\n\n"
            "Escreva a RESPOSTA FINAL. Regras: use só as claims confirmadas como fato; hipótese precisa ser "
            "marcada como hipótese; resolva contradições com argumento; corte o genérico; markdown com headings "
            "curtos; máximo ~450 palavras. Termine com um bloco ```meta``` contendo JSON com "
            "confianca (0-100), concordancias, discordancias, lacunas, proximos_passos."
        )
        env, texto, _ = await self._chamar(
            ctx, juiz, "juiz", user, kind="juiz", fase="juiz",
            hint={
                "agents": ctx["agentes"],
                "entregas": {a["id"]: db.conteudo_artefato(next((e["id"] for e in entregas if e["autor"] == a["id"]), ""))[:1200] if any(e["autor"] == a["id"] for e in entregas) else "" for a in ctx["agentes"]},
                "claims_confirmados": confirmados,
                "fontes": ctx["fontes"],
            },
            max_tokens=max(1500, self.settings.max_tokens),
            temperatura=0.4,
        )
        corpo, meta = _split_meta(texto)
        if not corpo.strip() and env and env.entrega:
            corpo, meta = _split_meta(env.entrega)
        if not corpo.strip():
            # o juiz não respondeu: não deixa o usuário na mão
            motivo = (env.erro if env and env.erro else "").strip() or "o provedor não devolveu texto"
            falhas = ctx.get("falhas", [])
            if falhas:
                motivo = falhas[-1]["motivo"]
            corpo = self._final_de_emergencia(ctx, motivo)
            meta = {**meta, "fallback": True, "motivo_fallback": motivo, "diagnostico": falhas,
                    "sem_provedor": not ctx.get("ok_chamadas")}
            await emit({"type": "juiz_falhou", "motivo": motivo})
            await emit({"type": "aviso", "msg": f"juiz não respondeu ({motivo}) — montei a resposta com as entregas"})
        db.set_sessao(ctx["sid"], final=corpo, meta_json={**(ctx["sess"].get("meta_json") or {}), **meta, "juiz": juiz["nome"]})
        ctx["sess"]["final"] = corpo
        ctx["sess"]["meta_json"] = {**(ctx["sess"].get("meta_json") or {}), **meta}
        db.add_artifact(ctx["sid"], "resposta final", corpo, juiz["id"], etapa="final")
        await emit({"type": "juiz_resposta", "juiz": juiz["nome"], "final": corpo, "meta": meta})
        await self._publicar_arquivos(ctx, corpo)

    def _final_de_emergencia(self, ctx: dict, motivo: str) -> str:
        """Junta o que existe (entregas + claims) quando o juiz não responde."""
        db = self.db
        entregas = db.artefatos(ctx["sid"], etapa="entrega")
        melhor, melhor_tam = None, -1
        for e in entregas:
            txt = db.conteudo_artefato(e["id"]) or ""
            if len(txt) > melhor_tam:
                melhor, melhor_tam = (e, txt), len(txt)
        confirmados = db.claims_confirmados(ctx["sid"], ctx["dominio"], limite=12)
        conflitos = [c for c in db.conflitos(ctx["sid"], "fechado")]
        L = [
            "## Resposta montada sem o juiz",
            "",
            f"> O juiz não respondeu ({motivo}). Isto é o material do conselho **sem a consolidação final**:",
            "> o conteúdo está aí, mas ninguém passou o pente. Vale como rascunho — não como resposta fechada.",
            "",
        ]
        if melhor:
            nome = next((a["nome"] for a in ctx["agentes"] if a["id"] == melhor[0]["autor"]), melhor[0]["autor"])
            L += [f"### Entrega principal — {nome}", "", melhor[1], ""]
        outros = [e for e in entregas if melhor and e["id"] != melhor[0]["id"]]
        for e in outros[:2]:
            txt = (db.conteudo_artefato(e["id"]) or "").strip()
            if not txt:
                continue
            nome = next((a["nome"] for a in ctx["agentes"] if a["id"] == e["autor"]), e["autor"])
            L += [f"### Complemento — {nome}", "", txt[:2500], ""]
        if confirmados:
            L += ["### Pontos que sobreviveram", ""]
            L += [f"- {c['texto']}" for c in confirmados]
            L.append("")
        if conflitos:
            L += ["### Contradições julgadas", ""]
            L += [f"- **{c['veredito']}** — {c['justificativa'][:200]}" for c in conflitos]
            L.append("")
        L += ["```meta", '{"confianca": 0, "fallback": true, "lacunas": ["consolidação final não executada"]}', "```"]
        return "\n".join(L)

    async def _publicar_arquivos(self, ctx: dict, texto: str) -> None:
        """Extrai o código da resposta e grava como arquivo de verdade no disco."""
        sid = ctx["sid"]
        fonte = texto or ""
        if not saidas.extrair_arquivos(fonte):
            # resposta sem código: tenta a maior entrega (pode ser onde o código está)
            maior = ""
            for e in self.db.artefatos(sid, etapa="entrega"):
                t = self.db.conteudo_artefato(e["id"]) or ""
                if len(t) > len(maior):
                    maior = t
            fonte = maior
        try:
            gravados = saidas.salvar(sid, fonte)
        except Exception as exc:  # nunca derruba a sessão por causa disso
            await ctx["emit"]({"type": "aviso", "msg": f"não consegui gravar arquivos: {type(exc).__name__}"})
            return
        if not gravados:
            return
        existentes = {a["titulo"]: a for a in self.db.artefatos(sid, etapa="arquivo")}
        for g in gravados:
            velho = existentes.get(g["nome"])
            if velho:
                self.db.nova_versao(velho["id"], g["conteudo"], autor="juiz", motivo="regravado")
            else:
                aid = self.db.add_artifact(sid, g["nome"], g["conteudo"], autor="juiz", etapa="arquivo", tipo="arquivo")
                # guarda o caminho no próprio artefato (via tabela de versões não cabe; usa meta do título)
                self.db.x("UPDATE artifacts SET tipo=? WHERE id=?", (f"arquivo:{g['caminho']}", aid))
        await ctx["emit"]({"type": "arquivos_salvos", "pasta": gravados[0]["pasta"], "arquivos": [g["nome"] for g in gravados]})

    # ================================================================== fase: auditoria
    async def _fase_auditoria(self, ctx: dict) -> None:
        db, ctl, emit = self.db, ctx["ctl"], ctx["emit"]
        sess = db.get_sessao(ctx["sid"]) or {}
        final = sess.get("final") or ""
        if (sess.get("meta_json") or {}).get("fallback"):
            await emit({"type": "auditoria_pulada", "motivo": "resposta de emergência: não há o que auditar"})
            return
        if not final or not ctl.pode_chamar("auditoria"):
            return
        juiz_id = (sess.get("meta_json") or {}).get("juiz")
        auditor = escolher_por_reputacao(
            db, ctx["agentes"], ctx["dominio"],
            excluir={a["id"] for a in ctx["agentes"] if a["nome"] == juiz_id},
        )
        user = (
            f'PEDIDO:"""{ctx["sess"]["pergunta"]}"""\n\nRESPOSTA FINAL A AUDITAR:\n{final[:6000]}\n\n'
            f"CLAIMS CONFIRMADAS:\n" + "\n".join(f"- {c['texto'][:200]}" for c in db.claims_confirmados(ctx["sid"], ctx["dominio"], limite=15)) + "\n\n"
            "Procure invenção, número sem lastro, contradição e omissão séria. Reprovar por estilo é abuso.\n"
            'Responda APENAS JSON: {"ok":true,"problemas":["..."],"correcoes":["..."],"nota":0-10}'
        )
        env, texto, _ = await self._chamar(
            ctx, auditor, "auditor", user, kind="auditoria", fase="auditoria", max_tokens=700, temperatura=0.2,
        )
        dados: dict[str, Any] = {}
        try:
            dados = extract_json(texto) or {}
        except Exception:
            try:
                dados = extract_json(env.entrega) if env else {}
            except Exception:
                dados = {}
        if not isinstance(dados, dict):
            dados = {}
        aprovado = bool(dados.get("ok", True))
        problemas = [str(p)[:300] for p in (dados.get("problemas") or [])][:6]
        nota = dados.get("nota")
        meta = dict(sess.get("meta_json") or {})
        meta["auditoria"] = {"ok": aprovado, "problemas": problemas, "nota": nota, "por": auditor["nome"]}
        db.set_sessao(ctx["sid"], meta_json=meta)
        ctx["sess"]["meta_json"] = meta
        await emit({"type": "auditoria", "ok": aprovado, "problemas": problemas, "nota": nota, "por": auditor["nome"]})

        if not aprovado and problemas and ctl.pode_chamar("auditoria"):
            juiz = next((a for a in ctx["agentes"] if a["nome"] == juiz_id), melhor_agente(ctx["agentes"]))
            user2 = (
                f'PEDIDO:"""{ctx["sess"]["pergunta"]}"""\n\nSUA RESPOSTA ANTERIOR:\n{final[:5000]}\n\n'
                "O auditor reprovou pelos motivos abaixo. Corrija cada um e reescreva a resposta completa:\n- "
                + "\n- ".join(problemas)
                + "\n\nMantenha o bloco ```meta``` no fim."
            )
            env2, texto2, _ = await self._chamar(
                ctx, juiz, "juiz", user2, kind="juiz", fase="auditoria",
                hint={"agents": ctx["agentes"], "entregas": {}, "claims_confirmados": db.claims_confirmados(ctx["sid"], ctx["dominio"])},
                max_tokens=max(1500, self.settings.max_tokens),
            )
            if env2 and (env2.entrega or texto2):
                corpo2, meta2 = _split_meta(texto2 or env2.entrega)
                if corpo2:
                    db.set_sessao(ctx["sid"], final=corpo2, meta_json={**meta, **meta2})
                    ctx["sess"]["final"] = corpo2
                    db.add_artifact(ctx["sid"], "resposta final (revisada)", corpo2, juiz["id"], etapa="final")
                    await emit({"type": "juiz_resposta", "juiz": juiz["nome"], "final": corpo2, "meta": {**meta, **meta2}, "revisada": True})
                    await self._publicar_arquivos(ctx, corpo2)

    # ================================================================== fase: consolidação
    async def _fase_consolidacao(self, ctx: dict) -> None:
        db, emit = self.db, ctx["emit"]
        sess = db.get_sessao(ctx["sid"]) or {}
        amnesia = bool((sess.get("opts") or {}).get("amnesia"))
        licoes: list[dict] = []
        if amnesia:
            await emit({"type": "aviso", "msg": "modo amnésia: nada foi gravado na memória do conselho"})
        else:
            licoes = await self.vigia.consolidar(
                gateway=self.gateway, sessao=sess, agentes=ctx["agentes"], dominio=ctx["dominio"],
                controle=ctx["ctl"], emit=emit,
            )
            self.vigia.manutencao()
        caminho = await self._snapshot(sess)
        await emit({"type": "consolidacao", "licoes": licoes, "snapshot": str(caminho), "amnesia": amnesia})

    async def _snapshot(self, sess: dict) -> Path:
        SNAP_DIR.mkdir(parents=True, exist_ok=True)
        sid = sess.get("id", "sessao")
        dados = self.db.snapshot(sid)
        (SNAP_DIR / f"{sid}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        linhas = [
            f"# Conselho {sid}",
            "",
            f"**Pergunta:** {sess.get('pergunta','')}",
            f"**Domínio:** {sess.get('dominio')} · **Estado:** {sess.get('estado')}",
            "",
            "## Resposta final",
            "",
            sess.get("final") or "(sem resposta)",
            "",
            "## Metadados",
            "",
            "```json",
            json.dumps(sess.get("meta_json") or {}, ensure_ascii=False, indent=2),
            "```",
            "",
            "## Fontes",
            "",
        ]
        for s in dados.get("sources", []):
            linhas.append(f"- [{s['titulo']}]({s['url']})")
        linhas += ["", "## Claims confirmadas", ""]
        for c in [c for c in dados.get("claims", []) if c["status"] == "confirmada"]:
            linhas.append(f"- [{c['confianca']}] {c['texto']} (por {c['autor']})")
        linhas += ["", "## Conflitos", ""]
        for k in dados.get("conflitos", []):
            linhas.append(f"- {k['status']}: {k['veredito']} — {k['justificativa'][:300]}")
        linhas += ["", "## Becos sem saída", ""]
        for b in dados.get("becos", []):
            linhas.append(f"- {b['tentativa'][:200]} → {b['por_que'][:200]}")
        linhas += ["", "## Bastidores (entregas)", ""]
        for a in dados.get("artefatos", []):
            linhas += [f"### {a['titulo']} ({a['autor']}, {a['etapa']}, v{a['versao']})", "", a["conteudo"][:3000], ""]
        caminho = SNAP_DIR / f"{sid}.md"
        caminho.write_text("\n".join(linhas), encoding="utf-8")
        return caminho


# ---------------------------------------------------------------------- helpers
def _redigir(texto: str) -> str:
    """Remove chaves e tokens antes de guardar ou mostrar um erro."""
    return re.sub(r"(gsk_|sk-|csk-|AIza|ghp_|github_pat_|Bearer\s+|[?&](?:key|t)=)[\w\-.]+", r"\1…", str(texto or ""))


def _falha(ctx: dict, agente: dict, fase: str, motivo: str) -> None:
    ctx.setdefault("falhas", []).append(
        {"provedor": agente["provedor"], "modelo": agente["modelo"], "fase": fase,
         "motivo": _redigir(motivo)[:300] or "resposta vazia"}
    )


def _spec(agente: dict) -> AgentSpec:
    return AgentSpec(
        id=agente["id"],
        name=agente["nome"],
        provider=agente["provedor"],
        model=agente["modelo"],
        tier=int(agente.get("tier", 2)),
        persona=agente.get("papel", "Agente"),
        demo=bool(agente.get("demo")),
    )


def _parse_plano(texto: str, agentes: list[dict]) -> dict[str, Any]:
    dados: dict[str, Any] = {}
    try:
        bruto = extract_json(texto or "")
        if isinstance(bruto, dict):
            dados = bruto
    except Exception:
        dados = {}
    ids = {a["id"] for a in agentes}
    tarefas = []
    for i, t in enumerate(dados.get("tarefas") or []):
        if isinstance(t, str):
            t = {"titulo": t}
        if not isinstance(t, dict):
            continue
        titulo = str(t.get("titulo") or t.get("title") or f"Frente {i+1}").strip()
        owner = str(t.get("owner") or t.get("dono") or "").strip()
        if owner not in ids:
            owner = agentes[i % len(agentes)]["id"]
        tarefas.append(
            {
                "titulo": titulo[:140],
                "brief": str(t.get("brief") or "")[:500],
                "owner": owner,
                "pesquisa": [str(p)[:120] for p in (t.get("pesquisa") or [])][:2],
            }
        )
    if not tarefas:
        for i, a in enumerate(agentes):
            tarefas.append(
                {
                    "titulo": f"Resolver o pedido (visão {a['papel'].lower()})",
                    "brief": "Entregue a melhor solução completa do seu ponto de vista.",
                    "owner": a["id"],
                    "pesquisa": [],
                }
            )
    return {
        "estrategia": str(dados.get("estrategia") or "Dividir em frentes, cruzar e resolver contradições.")[:400],
        "criterios": [str(c)[:160] for c in (dados.get("criterios") or [])][:5],
        "falsificacao": str(dados.get("falsificacao") or "")[:400],
        "ferramenta": str(dados.get("ferramenta") or "")[:60],
        "tarefas": tarefas,
    }


def _split_meta(texto: str) -> tuple[str, dict[str, Any]]:
    """Separa a resposta em markdown + bloco ```meta``` (JSON) do fim."""
    corpo = texto or ""
    meta: dict[str, Any] = {}
    blocos = re.findall(r"```(?:meta)?\s*(\{.*?\})\s*```", corpo, re.S)
    for bloco in reversed(blocos):
        try:
            obj = extract_json(bloco)
        except Exception:
            continue
        if isinstance(obj, dict) and any(k in obj for k in ("confianca", "concordancias", "confidence")):
            meta = obj
            break
    corpo = re.sub(r"```(?:meta)?\s*\{.*?\}\s*```", "", corpo, flags=re.S)
    corpo = re.sub(r"```meta\s*$", "", corpo).strip()
    return corpo.strip(), meta

def _wrap_pesquisa(emit, ctx: dict):
    async def inner(ev: dict) -> None:
        tipo = ev.get("type")
        if tipo == "research_sources":
            await emit({"type": "pesquisa_fontes", "fontes": ev.get("sources", [])})
        elif tipo == "research_hit":
            await emit({"type": "pesquisa_hit", "consulta": ev.get("query"), "achados": ev.get("found")})

    return inner


def _wrap_scout(emit):
    async def inner(ev: dict) -> None:
        await emit({**ev, "fase": "pesquisa"})

    return inner
