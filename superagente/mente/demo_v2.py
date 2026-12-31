"""
Modo demonstração da v2: respostas simuladas no formato do conselho.

Serve para ver o sistema inteiro funcionando (quadro, claims, conflito, tribunal,
juiz, auditoria, memória) sem nenhuma chave de API e sem internet. Nada aqui é
uma chamada de rede — é texto gerado localmente a partir da pergunta real.
"""
from __future__ import annotations

import json
import random
import re

STOP = {
    "para", "com", "sem", "que", "qual", "quais", "como", "quando", "onde", "porque", "sobre",
    "meu", "minha", "meus", "minhas", "uma", "uns", "umas", "dos", "das", "por", "mais",
    "muito", "pode", "preciso", "quero", "fazer", "criar", "tenho", "estou", "isso", "essa",
    "esse", "aqui", "ali", "tipo", "coisa", "vale", "pena", "devo", "posso", "seria", "qual",
}


def palavras(pergunta: str, limite: int = 5) -> list[str]:
    achados = re.findall(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9\-_]{3,}", pergunta or "")
    out: list[str] = []
    for w in achados:
        if w.lower() in STOP or w.lower() in [o.lower() for o in out]:
            continue
        out.append(w)
        if len(out) >= limite:
            break
    return out or ["resultado", "processo", "decisão"]


def _q(hint: dict) -> str:
    return (hint.get("question") or "").strip()[:300]


def _tarefa(hint: dict) -> dict:
    return hint.get("minha_tarefa") or {}


# --------------------------------------------------------------------- plano
def plano(hint: dict) -> str:
    q = _q(hint)
    kws = palavras(q, 4)
    agentes = hint.get("agents") or [{"id": "a1"}]
    n = max(2, min(4, len(agentes) + 1))
    moldes = [
        ("Enquadrar o problema e o critério de sucesso", f"Definir o que conta como resposta boa para: {', '.join(kws[:2])}."),
        ("Levantar evidências e referências", f"Buscar dados verificáveis sobre {kws[0]}, separando fato de opinião."),
        ("Desenhar o caminho de execução", "Passo a passo com pré-requisitos, dono e critério de verificação."),
        ("Testar onde isso quebra", "Casos de borda, limites e o cenário em que a proposta falha."),
    ]
    tarefas = []
    for i in range(n):
        titulo, brief = moldes[i]
        tarefas.append(
            {
                "titulo": titulo,
                "brief": brief,
                "owner": agentes[i % len(agentes)]["id"],
                "pesquisa": kws[:2] if i == 1 else [],
            }
        )
    return json.dumps(
        {
            "estrategia": "Dividir em frentes independentes, cruzar as conclusões e resolver as contradições antes de fechar.",
            "criterios": [
                "Responder à pergunta com algo aplicável nesta semana",
                "Toda afirmação forte ancorada em fonte ou cálculo",
                "Dizer explicitamente o que ainda é incerteza",
            ],
            "falsificacao": f"A proposta estaria errada se {kws[0].lower()} já estivesse resolvido por quem tenta hoje.",
            "tarefas": tarefas,
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------- entrega
ABERTURA = {
    "Estrategista": "O ponto decisivo não é *o que* fazer, é *em que ordem* fazer.",
    "Pesquisador": "Separei o que tem lastro do que é só plausível — e a diferença importa aqui.",
    "Engenheiro": "Converti o pedido em passos executáveis com ponto de verificação em cada um.",
    "Crítico": "Vou atacar o caminho óbvio primeiro, porque é onde o custo do erro mora.",
    "Analista": "Quantifiquei o que dava para quantificar e marquei o resto como estimativa.",
    "Advogado do diabo": "A resposta confortável aqui provavelmente está errada. Vou pelo outro lado.",
    "Arquiteto de sistemas": "Pensando em escala e manutenção, o desenho muda bastante.",
    "Consolidador de memória": "Vou extrair o que serve para sessões futuras, não para esta pergunta.",
}

PAR_OPOSTO = [
    ("Vale priorizar validação antes de construção: errar barato é mais inteligente que acertar caro.",
     "Não vale priorizar validação antes de construção: sem algo funcionando, a validação mede opinião, não demanda."),
    ("O gargalo é confiança, não funcionalidade: resolver confiança destrava o resto.",
     "Não é a confiança o gargalo, é a distribuição: sem canal, a confiança não gera resultado."),
    ("A melhor decisão é reduzir escopo: entregar uma coisa bem feita vence cinco pela metade.",
     "Reduzir escopo é o erro clássico: o mercado compra amplitude primeiro e profundidade depois."),
]


def entrega(agente_nome: str, persona: str, hint: dict) -> str:
    q = _q(hint)
    t = _tarefa(hint)
    kws = palavras(q, 4)
    titulo = t.get("titulo") or "a frente que me coube"
    idx = hint.get("indice", 0)
    abertura = ABERTURA.get(persona, "Minha leitura, do ângulo que me coube:")

    corpo = [
        f"**Frente: {titulo}**",
        "",
        abertura,
        "",
        f"### O que eu faria",
        f"1. **Definir o teste mais barato** para {kws[0].lower()}: algo que caiba em poucos dias e que possa dar errado. "
        f"Sem isso, a decisão vira aposta.",
        f"2. **Medir a linha de base hoje** — sem número inicial, nenhum resultado depois é interpretável.",
        f"3. **Só então comprometer recurso** com {kws[1] if len(kws) > 1 else 'a solução'}: primeiro o que é reversível, "
        f"depois o que é irreversível.",
        "",
        "### Onde isso quebra",
        "- Se o prazo real for metade do declarado, o passo 1 é o primeiro a ser cortado — e é justamente o que protege o resto.",
        f"- Se {kws[0].lower()} depender de um terceiro (fornecedor, plataforma, pessoa), o cronograma não é seu.",
        "",
        "### O que eu não sei",
        f"Não tenho dado sobre o contexto específico de {kws[-1].lower()}. Tudo acima é método, não previsão.",
    ]

    claims = []
    # par 0 = a discussão principal; o resto dos agentes varia sobre ela
    oposto = PAR_OPOSTO[0] if idx < 2 else PAR_OPOSTO[idx % len(PAR_OPOSTO)]
    escolha = oposto[0] if idx % 2 == 0 else oposto[1]
    claims.append({"texto": escolha, "confianca": "media", "fonte": ""})
    claims.append(
        {
            "texto": f"Definir a linha de base antes de agir muda a decisão em {kws[0].lower()}.",
            "confianca": "alta" if hint.get("tem_fontes") else "media",
            "fonte": (hint.get("fonte_ids") or [""])[0] if hint.get("tem_fontes") else "",
        }
    )
    becos = []
    if idx == 2:
        becos.append(
            {
                "tentativa": "Tentar uma solução completa de uma vez, sem fase de teste.",
                "por_que_falhou": "Sem ponto de medição, não dá para saber qual parte funcionou.",
            }
        )
    perguntas = []
    if idx == 1 and (hint.get("agents") or []):
        outro = (hint.get("agents") or [{}])[0]
        perguntas.append(f"{outro.get('nome', 'colega')}: qual número você usaria como linha de base de {kws[0].lower()}?")

    return json.dumps(
        {
            "tipo": "contribuicao",
            "entrega": "\n".join(corpo),
            "claims": claims,
            "becos": becos,
            "perguntas": perguntas,
            "precisa_de": [],
            "auto_avaliacao": {
                "onde_eu_blefei": "Afirmei viabilidade sem conhecer seu contexto real.",
                "confianca_no_todo": ["alta", "media", "baixa"][idx % 3],
            },
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------- crítica
def critica(agente_nome: str, persona: str, hint: dict) -> str:
    outros = [a for a in (hint.get("agents") or []) if a.get("id") != hint.get("eu")]
    alvo = outros[0].get("nome") if outros else "o conselho"
    return json.dumps(
        {
            "tipo": "critica",
            "alvo": alvo,
            "erros": [
                {
                    "trecho": "“Só então comprometer recurso”",
                    "problema": "Não diz quanto recurso, nem qual seria o teto para desistir.",
                    "correcao": "Fixar um limite explícito (tempo/dinheiro) e a condição de parada.",
                },
                {
                    "trecho": "“a linha de base hoje”",
                    "problema": "Assume que existe dado histórico acessível; em projeto novo não existe.",
                    "correcao": "Definir como coletar a linha de base em 48h, mesmo que por amostragem.",
                },
            ],
            "lacunas": [
                "Ninguém disse quem decide quando o teste falhar.",
                "Faltou o custo de oportunidade de fazer isso agora.",
            ],
            "nota": random.choice([6, 7, 7, 8]),
            "veredito": "Direção correta, operacionalização vaga. Serve como base, não como plano.",
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------- revisão (v2)
def revisao(agente_nome: str, persona: str, hint: dict) -> str:
    q = _q(hint)
    kws = palavras(q, 3)
    corpo = [
        "**Versão 2 — o que mudou e por quê**",
        "",
        "Aceitei duas críticas e rejeitei uma:",
        "1. **Aceito** o teto de desistência. Passa a existir: se em 2 semanas o teste não mostrar sinal mínimo, a frente morre.",
        "2. **Aceito** que a linha de base pode não existir. Vira tarefa de 48h com amostragem pequena, não premissa.",
        "3. **Rejeito** a crítica sobre custo de oportunidade: adiar essa decisão tem custo maior, e isso não foi argumentado com número.",
        "",
        f"**Plano revisado para {kws[0].lower()}:**",
        "- 48h: definir métrica e coletar amostra inicial",
        "- 2 semanas: teste barato e reversível, com teto declarado",
        "- Depois: escalar só o que passou, com dono e prazo por item",
    ]
    return json.dumps(
        {
            "tipo": "contribuicao",
            "entrega": "\n".join(corpo),
            "claims": [
                {
                    "texto": "Um teto de desistência declarado antes do teste evita escalada de custo.",
                    "confianca": "alta",
                    "fonte": "",
                }
            ],
            "becos": [],
            "perguntas": [],
            "precisa_de": [],
            "auto_avaliacao": {"onde_eu_blefei": "Mantive a estimativa de 2 semanas sem base.", "confianca_no_todo": "media"},
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------- tribunal
def tribunal(papel: str, hint: dict) -> str:
    a = (hint.get("claim_a") or {}).get("texto", "")
    b = (hint.get("claim_b") or {}).get("texto", "")
    if papel == "acusador":
        return json.dumps(
            {
                "tipo": "contribuicao",
                "entrega": f"O claim A (\"{a[:120]}\") está apoiado em generalização, não em evidência observável. "
                f"Exijo dado que separe opinião de medição. Sem isso, é preferência, não fato.",
                "claims": [{"texto": "Afirmação sem fonte explícita não pode ser confirmada como fato.", "confianca": "alta", "fonte": ""}],
                "becos": [],
                "perguntas": [],
                "precisa_de": [],
                "auto_avaliacao": {"onde_eu_blefei": "", "confianca_no_todo": "alta"},
            },
            ensure_ascii=False,
        )
    if papel == "defensor":
        return json.dumps(
            {
                "tipo": "contribuicao",
                "entrega": f"O claim B (\"{b[:120]}\") descreve um caso particular como se fosse regra geral. "
                f"Ambos são parciais: um vale para fase de descoberta, outro para fase de escala. "
                f"A contradição é de contexto, não de fato.",
                "claims": [{"texto": "Os dois claims descrevem fases diferentes do mesmo processo.", "confianca": "media", "fonte": ""}],
                "becos": [],
                "perguntas": [],
                "precisa_de": [],
                "auto_avaliacao": {"onde_eu_blefei": "", "confianca_no_todo": "media"},
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "veredito": "ambos_refutados",
            "justificativa": "Nenhum dos dois foi sustentado com evidência do contexto real. O correto é "
            "tratar como hipóteses e testar: nenhum entra como base da resposta final.",
            "vencedor": "",
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------- juiz
def juiz(hint: dict) -> str:
    q = _q(hint)
    kws = palavras(q, 4)
    entregas = hint.get("entregas") or {}
    claims_ok = hint.get("claims_confirmados") or []
    bullets: list[str] = []
    for texto in entregas.values():
        for linha in str(texto).splitlines():
            s = linha.strip()
            if s.startswith(("- ", "1. ", "2. ", "3. ")) and len(s) > 25:
                item = re.sub(r"^(-\s+|\d+\.\s+)", "", s).replace("**", "")
                if item not in bullets:
                    bullets.append(item)
    bullets = bullets[:5] or ["Definir o critério de sucesso antes de agir.", "Testar barato antes de comprometer recurso."]

    corpo = [
        f"## Resposta",
        "",
        f"Para {kws[0].lower()}, o caminho é **provar barato antes de comprometer caro**. "
        f"Todo o resto é consequência dessa ordem.",
        "",
        "### O que fazer, em ordem",
        "",
    ]
    for i, b in enumerate(bullets, 1):
        corpo.append(f"{i}. **{b}**")
    corpo += [
        "",
        "### O teste que decide",
        "",
        "| Fase | Objetivo | Como saber que passou |",
        "| --- | --- | --- |",
        f"| 0 (48h) | Medir a linha de base de {kws[0].lower()} | Existe um número inicial registrado |",
        "| 1 (2 semanas) | Teste reversível com teto de custo | Sinal mínimo atingido ou frente encerrada |",
        "| 2 | Escalar o que passou | Resultado repetível, com dono e prazo |",
        "",
        "### Limites desta resposta",
        "",
        "- Não sei seu contexto específico de mercado nem seu caixa; os prazos são método, não previsão.",
        "- Há desacordo real sobre *onde* começar (validação vs. construção). Tratei como hipótese, não como fato.",
        "",
        f"**Próximo passo:** escrever hoje, em uma página, qual decisão sobre {kws[0].lower()} você quer destravar "
        "e como saberá que funcionou.",
        "",
        "```meta",
        json.dumps(
            {
                "confianca": random.choice([78, 82, 86]),
                "concordancias": ["Provar antes de escalar", "Teto de desistência declarado"],
                "discordancias": ["Ordem entre validação e construção", "Prazo realista"],
                "lacunas": ["Dados do seu contexto", "Orçamento disponível"],
                "proximos_passos": ["Escrever a métrica", "Coletar amostra em 48h", "Rodar o teste reversível"],
                "hipoteses": [c.get("texto", "")[:160] for c in claims_ok[:2]],
            },
            ensure_ascii=False,
        ),
        "```",
    ]
    return "\n".join(corpo)


# --------------------------------------------------------------------- auditoria
def auditoria(hint: dict) -> str:
    return json.dumps(
        {
            "ok": True,
            "problemas": [],
            "correcoes": [],
            "nota": 8.5,
            "observacoes": "Nenhuma invenção detectada. As discordâncias ficaram explícitas, o que é correto.",
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------- consolidação
def consolidacao(hint: dict) -> str:
    dom = hint.get("dominio", "geral")
    return json.dumps(
        {
            "licoes": [
                {
                    "tipo": "principio",
                    "texto": "Antes de recomendar execução, exigir que o critério de sucesso seja mensurável.",
                    "dominio": dom,
                    "confianca": "alta",
                },
                {
                    "tipo": "armadilha",
                    "texto": "Plano com prazo declarado sem dono e sem teto de desistência costuma falhar no primeiro atraso.",
                    "dominio": dom,
                    "confianca": "media",
                },
            ]
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------- resposta a pergunta
def resposta_ask(hint: dict) -> str:
    pergunta = hint.get("pergunta", "")
    return json.dumps(
        {
            "tipo": "contribuicao",
            "entrega": f"Sobre \"{pergunta[:120]}\": eu usaria o número disponível mais próximo e marcaria como estimativa. "
            f"Se não houver número, a primeira tarefa é produzir um em 48h — não avançar no escuro.",
            "claims": [
                {
                    "texto": "Estimativa sem base declarada deve ser tratada como hipótese, não como dado.",
                    "confianca": "alta",
                    "fonte": "",
                }
            ],
            "becos": [],
            "perguntas": [],
            "precisa_de": [],
            "auto_avaliacao": {"onde_eu_blefei": "", "confianca_no_todo": "alta"},
        },
        ensure_ascii=False,
    )


def gerar(kind: str, agent_nome: str, persona: str, hint: dict) -> str | None:
    hint = hint or {}
    if kind == "plano":
        return plano(hint)
    if kind == "entrega":
        return entrega(agent_nome, persona, hint)
    if kind == "critica":
        return critica(agent_nome, persona, hint)
    if kind == "revisao":
        return revisao(agent_nome, persona, hint)
    if kind == "tribunal":
        return tribunal(hint.get("papel_tribunal", "juiz"), hint)
    if kind == "juiz":
        return juiz(hint)
    if kind == "auditoria":
        return auditoria(hint)
    if kind == "consolidacao":
        return consolidacao(hint)
    if kind == "resposta_ask":
        return resposta_ask(hint)
    return None
