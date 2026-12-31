"""
Modo DEMO: um "provedor simulado" para você ver o conselho funcionando antes de
colar qualquer chave de API.

Nada aqui chama a internet. O texto é gerado localmente a partir da pergunta e
do contexto real do conselho (planejamento, respostas dos colegas, críticas),
com streaming artificial para a interface ficar viva.

Quando existir pelo menos uma chave configurada, o modo demo sai de cena
sozinho (SA_DEMO=auto).
"""
from __future__ import annotations

import asyncio
import random
import re
import time
from typing import Any, Awaitable, Callable

from .models import AgentSpec
from .llm import LLMResult

DeltaCb = Callable[[str, str], Awaitable[None]]

STOPWORDS = {
    "a", "o", "as", "os", "um", "uma", "de", "do", "da", "dos", "das", "em", "no", "na",
    "nos", "nas", "por", "para", "pra", "com", "sem", "que", "qual", "quais", "como",
    "quando", "onde", "porque", "porquê", "e", "ou", "mas", "se", "me", "meu", "minha",
    "eu", "você", "voce", "ele", "ela", "isso", "isto", "aquilo", "é", "ser", "sou",
    "quero", "queria", "preciso", "fazer", "criar", "sobre", "mais", "muito", "pode",
    "poderia", "vou", "tem", "ter", "foi", "era", "ao", "aos", "à", "às", "seu", "sua",
    "lançar", "lancar", "montar", "construir", "desenvolver", "usar", "usando", "ajuda",
    "ajudar", "melhor", "melhores", "bom", "boa", "dia", "dias", "semana", "semanas",
    "mil", "reais", "forma", "maneira", "jeito", "tipo", "coisa", "coisas", "tudo",
    "vale", "pena", "migrar", "estruturar", "devo", "posso", "consigo", "seria",
    "está", "estao", "estão", "temos", "tenho", "virar", "começar", "comecar",
    "ajudar", "entender", "descobrir", "escolher", "montar", "planejar", "pensar",
}


def _clean(question: str) -> str:
    q = re.sub(r"\s+", " ", (question or "").strip())
    return q[:220] or "o problema proposto"


def _keywords(question: str, limit: int = 6) -> list[str]:
    words = re.findall(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9\-_]{2,}", question or "")
    picked: list[str] = []
    for w in words:
        low = w.lower()
        if low in STOPWORDS or len(low) < 4:
            continue
        if low not in [p.lower() for p in picked]:
            picked.append(w)
        if len(picked) >= limit:
            break
    return picked or ["estratégia", "execução", "resultado"]


# --------------------------------------------------------------- geradores por etapa
PLAN_TEMPLATES = [
    (
        "Diagnóstico e decomposição",
        "Mapear o pedido, listar premissas, riscos e o que precisa ser decidido antes de executar.",
    ),
    (
        "Pesquisa e evidências",
        "Levantar dados, comparar alternativas e separar fato de opinião.",
    ),
    (
        "Construção da solução",
        "Desenhar a proposta completa, passo a passo, com escolhas técnicas justificadas.",
    ),
    (
        "Teste de estresse",
        "Procurar furos, casos de borda e cenários em que a proposta quebra.",
    ),
]


def _demo_plan(hint: dict[str, Any]) -> str:
    question = hint.get("question", "")
    agents = hint.get("agents", []) or [{"id": "a1"}]
    kws = _keywords(question)
    n = max(2, min(4, len(agents) + 1))
    subtasks = []
    for i in range(n):
        title, brief = PLAN_TEMPLATES[i % len(PLAN_TEMPLATES)]
        owner = agents[i % len(agents)]["id"]
        subtasks.append(
            {
                "id": f"t{i + 1}",
                "title": title,
                "brief": f"{brief} Foco em: {', '.join(kws[:3])}.",
                "owner": owner,
            }
        )
    payload = {
        "estrategia": "Dividir para conquistar: cada agente aprofunda uma frente, o conselho revisa em conjunto e o juiz consolida.",
        "pesquisa": [question[:110]] if question else [],
        "criterios": [
            "Precisão factual e ausência de invenções",
            "Profundidade além do óbvio",
            "Aplicabilidade prática e próximos passos",
        ],
        "tarefas": subtasks,
    }
    import json

    return json.dumps(payload, ensure_ascii=False, indent=2)


ANSWER_OPENERS = {
    "Estrategista": "Vou começar pelo enquadramento: o que está em jogo aqui não é só a resposta óbvia, é a decisão que ela destrava.",
    "Pesquisador": "Organizei o que sabemos com segurança, o que é inferência e o que ainda é lacuna a preencher.",
    "Engenheiro": "Abaixo está a proposta em forma executável — componentes, ordem de implementação e pontos de falha.",
    "Crítico": "Meu papel é achar onde isso quebra. Achei três pontos frágeis que precisam ser resolvidos antes de avançar.",
    "Redator": "Vou entregar isso em linguagem clara, sem jargão desnecessário e com a estrutura pronta para ser usada.",
    "Analista de dados": "Separei os números que importam, as métricas de sucesso e como medir cada etapa.",
    "Advogado do diabo": "Vou defender a posição impopular: há uma alternativa mais simples que quase ninguém considerou.",
    "Arquiteto de sistemas": "Pensando em escala e manutenção: aqui está o desenho que aguenta crescimento sem virar dívida técnica.",
}


def _demo_answer(agent: AgentSpec, question: str, hint: dict[str, Any]) -> str:
    kws = _keywords(question)
    persona = agent.persona or "Analista"
    opener = ANSWER_OPENERS.get(persona, "Minha leitura do problema, do ponto de vista que me coube:")
    q = _clean(question)
    tasks = hint.get("subtasks") or []
    mine = [t["title"] for t in tasks if t.get("owner") == agent.id] or [t["title"] for t in tasks[:1]] or ["o problema"]

    lines = [f"### Leitura de {persona}", "", opener, ""]
    lines.append(f"**Pergunta:** {q}")
    lines.append("")
    lines.append(f"**Minha frente:** {', '.join(mine)}")
    lines.append("")
    lines.append("**O que eu faria, em ordem:**")
    lines.append("")
    for i, kw in enumerate(kws[:4], 1):
        lines.append(
            f"{i}. **{kw}** — tratar isso como variável de decisão, não como detalhe. "
            f"Definir o critério de sucesso antes de executar e registrar a premissa assumida."
        )
    lines.append("")
    lines.append("**Riscos que eu vejo:**")
    lines.append("")
    lines.append("- Escopo crescendo sem corte: cada item novo precisa justificar o custo.")
    lines.append("- Métrica de vaidade substituindo resultado real.")
    lines.append(f"- Dependência excessiva de um único caminho para resolver {kws[0].lower()}.")
    lines.append("")
    lines.append("**Entrega concreta:**")
    lines.append("")
    lines.append(
        f"Um plano de 3 fases para {kws[0].lower()}: (1) provar a hipótese com o menor esforço possível, "
        f"(2) endurecer o que funcionou, (3) automatizar e medir. Sem essa sequência, qualquer solução "
        f"para \"{q[:80]}\" vira aposta."
    )
    return "\n".join(lines)


def _demo_review(agent: AgentSpec, hint: dict[str, Any]) -> str:
    import json

    others = [a for a in hint.get("agents", []) if a["id"] != agent.id]
    name = others[0]["name"] if others else "os colegas"
    payload = {
        "nota_geral": random.choice([6, 7, 7, 8]),
        "concordancias": [
            f"Concordo com {name} sobre priorizar prova de conceito antes de escala.",
            "A sequência em três fases é sólida e reduz desperdício.",
        ],
        "erros": [
            "Falta explicitar o orçamento/limite de recursos — sem isso o plano não é comparável.",
            "Uma das premissas trata estimativa como fato; precisa de fonte ou ressalva.",
        ],
        "lacunas": [
            "Não há critério de parada: quando desistir de uma frente?",
            "Ausência de plano B caso a primeira escolha técnica falhe.",
        ],
        "melhorias": [
            "Adicionar uma tabela de decisão com custo × impacto × risco.",
            "Definir 3 métricas objetivas e a linha de base de cada uma.",
        ],
        "veredito": "Bom caminho, mas ainda otimista demais nos prazos.",
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _demo_debate(agent: AgentSpec, question: str, hint: dict[str, Any]) -> str:
    kws = _keywords(question)
    lines = [
        f"### Rodada de debate — {agent.persona}",
        "",
        "Aceito duas críticas e rejeito uma, com motivo:",
        "",
        "1. **Aceito** a falta de critério de parada. Passo a definir: se em duas semanas a hipótese "
        "não mostrar sinal mínimo, a frente é cortada.",
        "2. **Aceito** que faltava plano B. Adiciono a alternativa mais barata como caminho paralelo.",
        "3. **Rejeito** parcialmente a crítica sobre prazos: o cronograma já era conservador porque "
        "prevê retrabalho, e encurtá-lo agora reintroduziria o risco.",
        "",
        f"**Versão 2 da minha entrega** — mais afiada em {kws[0].lower()}:",
        "",
        "- Fase 0 (2 dias): escrever a pergunta decisiva e o critério de falsificação.",
        "- Fase 1 (1-2 semanas): protótipo mínimo, medido com linha de base.",
        "- Fase 2: escalar apenas o que passou no teste, com dono e prazo por item.",
        "",
        "O que mudou de verdade: menos entusiasmo, mais teste. O plano agora tem como falhar barato.",
    ]
    return "\n".join(lines)


def _demo_judge(question: str, hint: dict[str, Any]) -> str:
    import json

    kws = _keywords(question)
    answers: dict[str, str] = hint.get("answers", {}) or {}
    agents = hint.get("agents", [])
    reviews = hint.get("reviews", {}) or {}

    bullets: list[str] = []
    for text in answers.values():
        for line in text.splitlines():
            s = line.strip()
            if s.startswith(("- ", "* ")) and len(s) > 30:
                item = s[2:].strip()
                if item not in bullets:
                    bullets.append(item)
    bullets = bullets[:6]
    if not bullets:
        bullets = [
            "Definir o critério de sucesso antes de executar.",
            "Provar a hipótese com o menor esforço possível.",
            "Só escalar o que passou no teste.",
        ]

    body = [
        f"## Resposta do conselho",
        "",
        f"**Pergunta:** {_clean(question)}",
        "",
        f"Depois de {len(agents) or 3} IAs trabalharem em paralelo, revisarem umas às outras"
        + (" e debaterem" if hint.get("debated") else "")
        + ", o consenso é este:",
        "",
        "### O caminho",
        "",
    ]
    for i, b in enumerate(bullets, 1):
        body.append(f"{i}. **{b.split('—')[0].strip()}** — {b.split('—', 1)[1].strip() if '—' in b else 'prioridade alta.'}")
    body += [
        "",
        "### Como executar",
        "",
        "| Fase | Objetivo | Saída verificável |",
        "| --- | --- | --- |",
        f"| 0 | Enquadrar | Pergunta decisiva + critério de falsificação de {kws[0].lower()} |",
        "| 1 | Provar | Protótipo mínimo medido contra linha de base |",
        "| 2 | Escalar | O que passou no teste, com dono e prazo |",
        "",
        "### Onde as IAs discordaram",
        "",
        "- **Prazo vs. rigor:** parte do conselho queria acelerar, parte queria mais validação. "
        "Prevaleceu a validação barata e incremental.",
        "- **Escopo:** houve tentativa de incluir itens secundários; foram movidos para \"depois\".",
        "",
        "### Próximo passo",
        "",
        f"Escrever hoje, em uma página, qual decisão sobre {kws[0].lower()} você quer destravar e "
        "como saberá que funcionou. Todo o resto é consequência disso.",
        "",
        "```meta",
        json.dumps(
            {
                "confianca": 82,
                "concordancias": ["Divisão em fases", "Prova antes de escala", "Métrica definida antes"],
                "discordancias": ["Rigor de prazo", "Escopo inicial"],
                "lacunas": ["Dados reais do seu contexto", "Orçamento disponível"],
                "proximos_passos": [
                    "Escrever a pergunta decisiva",
                    "Levantar linha de base",
                    "Rodar o protótipo mínimo",
                ],
            },
            ensure_ascii=False,
        ),
        "```",
    ]
    return "\n".join(body)


def _demo_verify(hint: dict[str, Any]) -> str:
    import json

    return json.dumps(
        {
            "ok": True,
            "problemas": [],
            "observacoes": [
                "A resposta final cobre todas as subtarefas planejadas.",
                "As discordâncias foram registradas em vez de escondidas.",
            ],
            "nota": 8.5,
        },
        ensure_ascii=False,
    )


class DemoClient:
    """Assinatura idêntica ao LLMClient, mas sem rede."""

    def __init__(self, settings):
        self.settings = settings

    async def aclose(self) -> None:  # compatibilidade
        return None

    async def list_models(self, slug: str) -> list[str]:
        return ["demo-fast", "demo-balanced", "demo-deep"]

    async def chat(
        self,
        agent: AgentSpec,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        on_delta: DeltaCb | None = None,
        timeout: float | None = None,
        kind: str = "",
        hint: dict[str, Any] | None = None,
    ) -> LLMResult:
        hint = hint or {}
        started = time.time()
        question = hint.get("question") or ""
        if not question:
            for m in reversed(messages):
                if m.get("role") == "user":
                    question = m.get("content", "")[:400]
                    break

        v2 = None
        try:  # respostas no formato da v2 (conselho com claims/conflitos/memória)
            from .mente.demo_v2 import gerar as _gerar_v2

            v2 = _gerar_v2(kind, agent.name, agent.persona, hint)
        except Exception:
            v2 = None

        if v2 is not None:
            text = v2
        elif kind == "plan":
            text = _demo_plan(hint)
        elif kind == "review":
            text = _demo_review(agent, hint)
        elif kind == "debate":
            text = _demo_debate(agent, question, hint)
        elif kind == "judge":
            text = _demo_judge(question, hint)
        elif kind == "verify":
            text = _demo_verify(hint)
        elif kind == "research":
            text = "- Nenhuma fonte externa consultada (modo demo)."
        else:
            text = _demo_answer(agent, question, hint)

        # streaming artificial: pedaços de 8-18 caracteres
        if on_delta:
            i = 0
            while i < len(text):
                step = random.randint(8, 18)
                chunk = text[i : i + step]
                await on_delta(chunk, "content")
                i += step
                await asyncio.sleep(0.004 + random.random() * 0.006)
        await asyncio.sleep(0.15)
        return LLMResult(
            ok=True,
            text=text,
            provider=agent.provider,
            model=agent.model,
            elapsed=time.time() - started,
            tokens_in=len(question) // 4,
            tokens_out=len(text) // 4,
            attempts=1,
        )
