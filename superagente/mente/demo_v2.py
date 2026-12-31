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

_JOGO = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Estrelas do Vale — jogo 2D</title>
<style>
  :root { --ceu:#0b1026; --noite:#141a3a; --menta:#5eead4; --ouro:#fbbf24; }
  * { box-sizing:border-box; }
  body { margin:0; height:100vh; display:grid; place-items:center; background:radial-gradient(circle at 50% 0%, #1b2350, var(--ceu) 70%); font-family:system-ui,sans-serif; color:#e8ecf4; overflow:hidden; }
  #palco { position:relative; width:min(92vw,760px); height:min(70vh,460px); border-radius:16px; overflow:hidden;
           border:1px solid rgba(94,234,212,.35); box-shadow:0 30px 80px -30px rgba(94,234,212,.45); background:linear-gradient(#101736,#070a18); }
  canvas { display:block; width:100%; height:100%; }
  .hud { position:absolute; inset:12px 14px auto; display:flex; justify-content:space-between; font-size:.82rem; letter-spacing:.08em; text-transform:uppercase; color:#9fb0c9; pointer-events:none; }
  .hud b { color:var(--menta); }
  #fim { position:absolute; inset:0; display:none; place-items:center; text-align:center; background:rgba(4,7,18,.82); }
  #fim.on { display:grid; }
  #fim h1 { margin:0 0 6px; font-size:1.6rem; color:var(--ouro); }
  #fim button { margin-top:14px; padding:10px 18px; border-radius:10px; border:0; font-weight:700; cursor:pointer;
                background:linear-gradient(140deg,var(--menta),#38b2a4); color:#04231f; }
  .dica { position:absolute; bottom:10px; width:100%; text-align:center; font-size:.72rem; color:#6b7488; }
</style>
</head>
<body>
<div id="palco">
  <canvas id="c" width="760" height="460"></canvas>
  <div class="hud"><span>✦ <b id="pts">0</b> estrelas</span><span>vidas <b id="vidas">3</b></span></div>
  <div id="fim"><div><h1>Fim de jogo</h1><p id="recorde">Você coletou 0 estrelas.</p><button onclick="reiniciar()">jogar de novo</button></div></div>
  <div class="dica">setas / A-D para mover · espaço para saltar</div>
</div>
<script>
const cv = document.getElementById("c"), cx = cv.getContext("2d");
const W = cv.width, H = cv.height;
let jogador, estrelas, pontos, vidas, chao, rodando, t;

function reiniciar() {
  jogador = { x: 80, y: 0, vx: 0, vy: 0, r: 14, noChao: false };
  chao = 60;
  estrelas = [];
  pontos = 0; vidas = 3; rodando = true; t = 0;
  document.getElementById("fim").classList.remove("on");
  for (let i = 0; i < 7; i++) estrelas.push({ x: 120 + i * 90, y: 120 + Math.random() * 180, r: 9, pega: false, fase: Math.random() * 6 });
}
const teclas = {};
addEventListener("keydown", (e) => { teclas[e.key.toLowerCase()] = true; if (e.key === " ") e.preventDefault(); });
addEventListener("keyup", (e) => { teclas[e.key.toLowerCase()] = false; });

function passo() {
  if (!rodando) return;
  t += 0.016;
  const vel = 3.2;
  if (teclas["arrowleft"] || teclas["a"]) jogador.vx = -vel;
  else if (teclas["arrowright"] || teclas["d"]) jogador.vx = vel;
  else jogador.vx *= 0.8;

  jogador.vy += 0.55;
  jogador.x += jogador.vx;
  jogador.y += jogador.vy;
  jogador.x = Math.max(20, Math.min(W - 20, jogador.x));
  if (jogador.y > H - chao - jogador.r) { jogador.y = H - chao - jogador.r; jogador.vy = 0; jogador.noChao = true; }
  else jogador.noChao = false;
  if ((teclas[" "] || teclas["arrowup"] || teclas["w"]) && jogador.noChao) { jogador.vy = -11; jogador.noChao = false; }

  for (const e of estrelas) {
    if (e.pega) continue;
    const d = Math.hypot(e.x - jogador.x, e.y - jogador.y);
    if (d < e.r + jogador.r) { e.pega = true; pontos++; document.getElementById("pts").textContent = pontos; }
  }
  if (estrelas.every((e) => e.pega)) { vidas = Math.max(0, vidas - 0); terminar("Você pegou TODAS as estrelas!"); }
  if (t > 45) terminar("O tempo acabou.");
  requestAnimationFrame(() => { desenhar(); passo(); });
}

function terminar(msg) {
  rodando = false;
  document.getElementById("recorde").textContent = msg + " Estrelas: " + pontos + ".";
  document.getElementById("fim").classList.add("on");
}

function desenhar() {
  cx.clearRect(0, 0, W, H);
  // céu com estrelas de fundo
  cx.fillStyle = "#0a0f24"; cx.fillRect(0, 0, W, H);
  for (let i = 0; i < 60; i++) {
    const x = (i * 137.5) % W, y = (i * 71.3) % (H - chao);
    cx.globalAlpha = 0.25 + 0.35 * Math.abs(Math.sin(t + i));
    cx.fillStyle = "#9fb0c9"; cx.fillRect(x, y, 1.6, 1.6);
  }
  cx.globalAlpha = 1;
  // chão
  const g = cx.createLinearGradient(0, H - chao, 0, H);
  g.addColorStop(0, "#123"); g.addColorStop(1, "#0a1220");
  cx.fillStyle = g; cx.fillRect(0, H - chao, W, chao);
  cx.strokeStyle = "rgba(94,234,212,.35)"; cx.lineWidth = 1.5;
  cx.beginPath(); cx.moveTo(0, H - chao); cx.lineTo(W, H - chao); cx.stroke();

  // estrelas coletáveis
  for (const e of estrelas) {
    if (e.pega) continue;
    const oy = Math.sin(t * 2 + e.fase) * 5;
    cx.save(); cx.translate(e.x, e.y + oy); cx.rotate(t + e.fase);
    cx.beginPath();
    for (let i = 0; i < 10; i++) {
      const r = i % 2 ? e.r * 0.45 : e.r;
      const a = (Math.PI / 5) * i - Math.PI / 2;
      cx[i ? "lineTo" : "moveTo"](Math.cos(a) * r, Math.sin(a) * r);
    }
    cx.closePath();
    cx.fillStyle = "#fbbf24"; cx.shadowColor = "#fbbf24"; cx.shadowBlur = 18; cx.fill();
    cx.restore();
  }
  // jogador
  cx.save();
  cx.shadowColor = "#5eead4"; cx.shadowBlur = 22;
  cx.beginPath(); cx.arc(jogador.x, jogador.y, jogador.r, 0, Math.PI * 2);
  cx.fillStyle = "#5eead4"; cx.fill();
  cx.restore();
  cx.fillStyle = "#04231f";
  cx.beginPath(); cx.arc(jogador.x - 4, jogador.y - 3, 2.2, 0, 7); cx.fill();
  cx.beginPath(); cx.arc(jogador.x + 4, jogador.y - 3, 2.2, 0, 7); cx.fill();
}

reiniciar(); passo();
</script>
</body>
</html>"""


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

    if any(k in q.lower() for k in ("jogo", "game", "html", "site", "página", "pagina", "app")):
        return (
            "## Pronto: um jogo 2D completo, em um arquivo só\n\n"
            "Salve como `jogo.html` e abra com dois cliques. Sem instalação, sem internet, sem dependência.\n"
            "Setas ou A/D para mover, espaço para pular, pegue as 7 estrelas.\n\n"
            "jogo.html\n```html\n" + _JOGO + "\n```\n\n"
            "```meta\n"
            '{"confianca": 88, "concordancias": ["arquivo autocontido", "roda offline"], '
            '"discordancias": [], "lacunas": ["não testei no seu navegador"], '
            '"proximos_passos": ["abrir o jogo.html", "dizer o que mudar"]}\n```'
        )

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
