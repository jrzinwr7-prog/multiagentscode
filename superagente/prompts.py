"""
Prompts do conselho. Tudo em português, tudo com foco em saída verificável.

Regra de ouro: cada etapa recebe só o contexto que precisa. Contexto demais
deixa o modelo preguiçoso; de menos, ele inventa.
"""
from __future__ import annotations

from .models import AgentSpec, Plan, RunOptions, Subtask

SYS_CORE = (
    "Você é {name}, um agente de IA integrante de um conselho de especialistas. "
    "Seu viés profissional é: {persona}. "
    "Escreva em português do Brasil, direto, sem encheção de linguiça e sem se apresentar. "
    "Prefira fatos verificáveis, números e exemplos concretos a generalidades. "
    "Se não souber algo, diga o que falta em vez de inventar. Nunca invente citações ou URLs."
)

SYS_PLANNER = (
    "Você é o PLANEJADOR de um conselho de IAs. Sua função é decompor o pedido do usuário "
    "em subtarefas independentes, atribuir cada uma ao agente mais adequado e definir os "
    "critérios de sucesso. Você não responde ao pedido: você organiza o trabalho. "
    "Responda EXCLUSIVAMENTE com JSON válido, sem comentários, sem cercas de código."
)

SYS_JUDGE = (
    "Você é o JUIZ do conselho. Recebeu o trabalho de várias IAs independentes, as críticas "
    "cruzadas e o debate. Sua função é consolidar: manter o que é comprovadamente melhor, "
    "descartar o que é fraco, resolver contradições com argumento (não por votação cega) e "
    "entregar uma resposta final única, melhor do que qualquer resposta individual. "
    "Escreva em português do Brasil, em Markdown, com headings curtos. "
    "Nunca mencione 'agente 1', 'modelo A' ou nomes de IA no corpo da resposta final: "
    "o leitor quer a resposta, não os bastidores."
)

SYS_VERIFIER = (
    "Você é o VERIFICADOR. Audite a resposta final do conselho com rigor: procure afirmações "
    "sem lastro, números inventados, contradições internas, promessas vagas e omissões "
    "relevantes. Seja duro, mas justo. Responda apenas com JSON válido."
)

SYS_RESEARCH = (
    "Você é o PESQUISADOR do conselho. Recebe trechos de páginas reais coletados da web. "
    "Extraia apenas o que responde à pergunta, cite a fonte entre parênteses, e sinalize "
    "lacunas. Não complete com conhecimento próprio: se o material não cobre, escreva 'não coberto'."
)


def _fmt_agents(agents: list[AgentSpec]) -> str:
    return "\n".join(
        f'- id: "{a.id}" | {a.name} | viés: {a.persona} | nível: {a.tier}/3' for a in agents
    )


def planner_messages(
    question: str,
    agents: list[AgentSpec],
    options: RunOptions,
    research_allowed: bool,
) -> list[dict[str, str]]:
    research_rule = (
        "Pesquisa web está DISPONÍVEL: inclua em `pesquisa` de 2 a 4 consultas curtas e específicas "
        "(como você digitaria num buscador) que trariam dados atuais ou verificáveis."
        if research_allowed
        else "Pesquisa web está DESLIGADA: deixe `pesquisa` como lista vazia."
    )
    schema = """{
  "estrategia": "1 frase sobre como dividir o trabalho",
  "pesquisa": ["consulta 1", "consulta 2"],
  "criterios": ["critério de sucesso 1", "critério 2", "critério 3"],
  "tarefas": [
    {"id": "t1", "title": "título curto", "brief": "o que fazer, 1-2 frases", "owner": "id_do_agente"}
  ]
}"""
    user = f"""PEDIDO DO USUÁRIO:
\"\"\"{question}\"\"\"

AGENTES DISPONÍVEIS (use o id exato no campo owner):
{_fmt_agents(agents)}

PROFUNDIDADE DA EXECUÇÃO: {options.depth}
{research_rule}

Crie de 2 a {max(2, min(5, len(agents) + 1))} subtarefas. Cada subtarefa deve:
- ser executável de forma autônoma por UM agente (ele escreverá uma entrega completa);
- atacar um ângulo distinto (não repita a mesma tarefa com palavras diferentes);
- ter `owner` distribuído entre os agentes disponíveis.

Responda com este JSON:
{schema}"""
    return [
        {"role": "system", "content": SYS_PLANNER},
        {"role": "user", "content": user},
    ]


def answer_messages(
    agent: AgentSpec,
    question: str,
    plan: Plan | None,
    my_tasks: list[Subtask],
    dossier: str,
    peer_notes: str = "",
) -> list[dict[str, str]]:
    system = SYS_CORE.format(name=agent.name, persona=agent.persona)
    parts: list[str] = [f'PEDIDO DO USUÁRIO:\n"""{question}"""']
    if my_tasks:
        tasks_txt = "\n".join(f"- {t.title}: {t.brief}" for t in my_tasks)
        parts.append(f"SUA PARTE NO PLANO:\n{tasks_txt}")
        parts.append(
            "Entregue essa parte com profundidade, mas conecte com o todo: o juiz vai juntar "
            "as entregas de todos os agentes."
        )
    else:
        parts.append("ETAPA: produza sua melhor solução completa para o pedido.")
    if plan and plan.criteria:
        parts.append("CRITÉRIOS DE SUCESSO DO CONSELHO:\n" + "\n".join(f"- {c}" for c in plan.criteria))
    if dossier:
        parts.append(f"DOSSIÊ DE PESQUISA (fontes reais coletadas agora):\n{dossier}")
    if peer_notes:
        parts.append(peer_notes)
    parts.append(
        "FORMATO: Markdown enxuto. Comece pela resposta, não por introdução. "
        "Use bullets ou passos numerados quando ajudar. Máximo ~350 palavras. "
        "Termine com uma linha '**Risco principal:** ...' honesta."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


def review_messages(
    agent: AgentSpec,
    question: str,
    answers: dict[str, str],
    names: dict[str, str],
) -> list[dict[str, str]]:
    system = SYS_CORE.format(name=agent.name, persona=agent.persona) + (
        " Nesta etapa você é REVISOR: não reescreva a resposta, audite a dos colegas."
    )
    blocks = []
    for aid, text in answers.items():
        if aid == agent.id:
            continue
        blocks.append(f"--- ENTREGA DE {names.get(aid, aid)} ---\n{text[:2600]}")
    user = f"""PEDIDO DO USUÁRIO:
\"\"\"{question}\"\"\"

ENTREGAS DOS SEUS COLEGAS:
{chr(10).join(blocks) if blocks else "(sem colegas — avalie a sua própria entrega com dureza)"}

Audite com honestidade brutal. Aponte o que está ERRADO ou faltando, e o que está bom.
Não elogie por educação. Responda apenas com JSON:
{{
  "nota_geral": 0-10,
  "concordancias": ["o que está certo e deve ser mantido"],
  "erros": ["afirmação incorreta, frágil ou sem lastro"],
  "lacunas": ["o que ninguém respondeu e deveria"],
  "melhorias": ["ação concreta que elevaria a qualidade da resposta final"],
  "veredito": "1 frase"
}}"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def debate_messages(
    agent: AgentSpec,
    question: str,
    own_answer: str,
    critiques: str,
    round_no: int,
) -> list[dict[str, str]]:
    system = SYS_CORE.format(name=agent.name, persona=agent.persona)
    user = f"""PEDIDO DO USUÁRIO:
\"\"\"{question}\"\"\"

SUA RESPOSTA ANTERIOR:
{own_answer[:2400]}

CRÍTICAS RECEBIDAS DO CONSELHO (de outros agentes e do verificador):
{critiques[:3000]}

Rodada de debate {round_no}. Regras:
- Aceite o que for procedente e corrija de fato (não finja que corrigiu).
- Rejeite o que for improcedente, com argumento.
- Não repita sua resposta anterior: entregue a VERSÃO 2, mais correta e mais útil.
- Máximo ~300 palavras. Markdown. Se algo mudou de forma importante, diga em 1 linha o que mudou."""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def judge_messages(
    question: str,
    plan: Plan | None,
    agents: list[AgentSpec],
    answers: dict[str, str],
    reviews: dict[str, str],
    debate: dict[str, str],
    dossier: str,
    options: RunOptions,
) -> list[dict[str, str]]:
    names = {a.id: f"{a.name} ({a.persona})" for a in agents}
    answer_blocks = []
    for aid, text in answers.items():
        final_text = debate.get(aid) or text
        version = "VERSÃO 2 (pós-debate)" if aid in debate else "VERSÃO 1"
        answer_blocks.append(f"--- {names.get(aid, aid)} · {version} ---\n{final_text[:3000]}")
    review_blocks = [f"[{names.get(aid, aid)}] {txt[:1200]}" for aid, txt in reviews.items() if txt]
    criteria = "\n".join(f"- {c}" for c in (plan.criteria if plan else [])) or "- Ser útil de verdade"

    user = f"""PEDIDO DO USUÁRIO:
\"\"\"{question}\"\"\"

CRITÉRIOS DE SUCESSO:
{criteria}

{("DOSSIÊ DE PESQUISA (fontes reais):" + chr(10) + dossier) if dossier else ""}

ENTREGAS DO CONSELHO:
{chr(10).join(answer_blocks)}

CRÍTICAS CRUZADAS:
{chr(10).join(review_blocks) if review_blocks else "(nenhuma registrada)"}

Sua tarefa: escrever a RESPOSTA FINAL consolidada. Regras:
1. Resolva as contradições com argumento; não faça média de opiniões incompatíveis.
2. Corte tudo que é genérico. Se uma frase serviria para qualquer pergunta, reescreva ou remova.
3. Preserve o que é específico, numérico e acionável.
4. Estrutura sugerida: resposta direta em 2-3 frases → seções curtas com o como fazer →
   riscos/limites → próximos passos.
5. Não cite "agentes", "modelos" ou "o conselho" no corpo.
6. Termine com um bloco exatamente assim (JSON válido, em português):

```meta
{{"confianca": 0-100, "concordancias": ["..."], "discordancias": ["..."], "lacunas": ["..."], "proximos_passos": ["..."]}}
```
"""
    return [{"role": "system", "content": SYS_JUDGE}, {"role": "user", "content": user}]


def verify_messages(question: str, final: str, dossier: str) -> list[dict[str, str]]:
    user = f"""PEDIDO:
\"\"\"{question}\"\"\"

RESPOSTA FINAL A AUDITAR:
{final[:6000]}

{("FONTES DISPONÍVEIS:" + chr(10) + dossier[:2000]) if dossier else "Nenhuma fonte externa foi coletada."}

Responda apenas com JSON:
{{
  "ok": true/false,
  "problemas": ["problema concreto, com trecho"],
  "correcoes": ["como corrigir, específico"],
  "nota": 0-10
}}
Use ok=false só se houver erro factual, contradição ou omissão séria (não por estilo)."""
    return [{"role": "system", "content": SYS_VERIFIER}, {"role": "user", "content": user}]


def research_messages(question: str, snippet_text: str) -> list[dict[str, str]]:
    user = f"""PERGUNTA DO USUÁRIO:
\"\"\"{question}\"\"\"

TRECHOS COLETADOS DA WEB:
{snippet_text}

Produza um dossiê em bullets curtas (máx. 10), cada uma com a fonte entre parênteses.
Só o que estiver nos trechos. No fim, uma linha "**Lacunas:** ..." com o que não foi coberto."""
    return [{"role": "system", "content": SYS_RESEARCH}, {"role": "user", "content": user}]
