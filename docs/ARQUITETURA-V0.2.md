> **Status (31/12/2025): implementado.** Este documento virou código em `superagente/mente/`
> (14 módulos) + `superagente/web2/` (interface) + `run.ps1`/`run.sh`. Guia de uso:
> [`COMO-USAR.md`](COMO-USAR.md). Onde o código se afastou do desenho, o comentário do módulo
> explica o porquê. Testes: `python -m pytest` (49).

# SuperAgente v0.2 — Decisões travadas
### O que muda quando o conselho roda 20 minutos, na sua máquina, com memória e Scout autônomo

> Complemento de [`ARQUITETURA.md`](ARQUITETURA.md) (v0.1).
> A v0.1 desenhou a "Mente Comum". Esta v0.2 trava as 4 decisões e mostra as consequências
> reais de cada uma — incluindo os três lugares onde essas escolhas criam perigo novo.

---

## 0. As decisões (e o que cada uma custa)

| # | Sua escolha | O que isso te dá | O que isso te cobra |
|---|---|---|---|
| **D1** | **Reunião de ~20 min** | profundidade de verdade: dá tempo de pesquisar, debater 2× e passar pelo Tribunal | não é mais "apertar e ver": precisa de fila, checkpoint, retomada e notificação |
| **D2** | **Só no seu computador**, web acessível por IP, **só você entra** | privacidade total, custo zero, nenhum dado sai para terceiros além das APIs de IA | precisa de login, HTTPS e — de preferência — Tailscale em vez de porta aberta |
| **D3** | **Scout instala sozinho** | o conselho ganha superpoderes sem você no meio | obriga **Docker** + jaula + cotas + botão de pânico. Sem isso, você está dando `sudo` a um estranho |
| **D4** | **Eles lembram** | o 10º conselho é muito melhor que o 1º | memória pode **apodrecer**: lição errada contamina todas as sessões futuras. Precisa de validade e reversão |

> **A soma disso:** você ganhou um sistema **assíncrono, autônomo e cumulativo**. É exatamente o
> que transforma "orquestrador de APIs" em agente de verdade. E é exatamente o que exige
> disciplina de isolamento — porque agora ele tem memória própria e pode instalar coisas.

---

## 1. O que muda em cada camada (delta em relação à v0.1)

| Camada | v0.1 | v0.2 (com suas decisões) |
|---|---|---|
| **Ágora** (quadro) | em memória | **persistente em disco por sessão** (`sessions/<id>.db`), porque a sessão dura 20 min e a aba pode fechar |
| **Mnemos** (banco) | temporário, morre no fim | temporário **por sessão** + **`mem.db` permanente** só para lições consolidadas |
| **Nomos** (constituição) | 1 versão | **v1 + atualizações versionadas**, com histórico (porque a memória vai reescrever cartuchos) |
| **Correio** (conversa) | turnos síncronos | **assíncrono**: mensagens viram fila com timestamp; nada depende da aba estar aberta |
| **Mercado** | leilão simples | + **fila serial de sessões** (1 por vez) para não queimar todas as cotas grátis em paralelo |
| **Novo: Jaula** | — | Docker obrigatório para o Scout e para toda ferramenta não-oficial |
| **Novo: Porteiro** | — | login, sessão de usuário único, HTTPS, rate limit |
| **Novo: Vigia** | — | job de consolidação, esquecimento, regressão de benchmark |
| **Novo: Notificador** | — | avisa quando os 20 min acabam (navegador + Telegram opcional) |

---

## 2. Sessão de 20 minutos (D1) — como o tempo é gasto

### 2.1 Linha do tempo alvo

```
min 0 ─────────────────────────────────────────────────────────────► min 20
│
├─ 0:00–1:30   PLANO ......... decompor, abrir salas, definir critérios
├─ 1:30–5:00   PESQUISA ...... web + Scout (paralelo, não bloqueia)
├─ 5:00–14:00  EXECUÇÃO ...... leilão, tarefas em paralelo, Tribunal no caminho
├─ 14:00–16:30 DEBATE ........ 1–2 rodadas de crítica cruzada
├─ 16:30–18:30 JULGAMENTO .... resposta única
├─ 18:30–19:30 AUDITORIA ..... auditor + red team
└─ 19:30–20:00 FECHAMENTO .... consolidação + snapshot + memória provisória
```

Regras de tempo (o Vigia aplica, não o modelo):

- **Timebox por fase.** Se uma fase estoura, ela é **cortada**, não esticada. Ex.: pesquisa que
  passa de 5 min entrega o que tem.
- **80% do tempo = fechamento garantido.** Aos 16 min, nenhuma tarefa nova nasce.
- **Replanejamento no meio:** se 40% das tarefas virarem beco, o planejador recebe mais 90s e
  um plano novo (máx. 1 replanejamento por sessão).
- **Sessão pode terminar antes.** Se o critério de parada disparar no minuto 9, fecha em 9.

### 2.2 O que muda na arquitetura: sessão virou *job*

```
        UI (aba aberta ou fechada)
              │  SSE (pode reconectar depois)
              ▼
   ┌─────────────────────┐      ┌──────────────────────────────┐
   │  FILA (1 por vez)   │─────▶│  STATE MACHINE da sessão     │
   └─────────────────────┘      │  fila → planejando → … → pronto
                                └───────────────┬──────────────┘
                                                ▼
                                ┌──────────────────────────────┐
                                │  LOG DE EVENTOS (append-only)│  ← fonte da verdade
                                │  sessions/<id>/events.jsonl  │
                                └───────────────┬──────────────┘
                                                ▼
                                ┌──────────────────────────────┐
                                │  CHECKPOINT a cada passo     │
                                │  estado derivado do log      │
                                └──────────────────────────────┘
```

- **Fechou a aba?** A sessão continua. Ao voltar, você cai no meio do streaming (replay + ao vivo).
- **Caiu a luz / travou o PC?** Ao subir, o app lê o log, vê onde parou e **retoma** (ou fecha
  com o que tem, se passou do prazo — você escolhe na config).
- **Watchdog por chamada:** modelo que passa de 120s é cancelado, entra substituto, evento
  `chamada_estourou` registrado.
- **Cancelar/pausar** a qualquer momento pelo painel. Cancelar sempre gera snapshot do que existe.

### 2.3 Orçamento para 20 minutos (números de partida)

| Dimensão | Padrão 20 min | Teto duro |
|---|---|---|
| Tokens | 350k | 500k |
| Chamadas de modelo | 180 | 250 |
| Tempo de parede | 20 min | 25 min |
| Instalações de plugin | 2 | 3 |
| Sessões simultâneas | 1 | 2 (só se você liberar) |

**Detalhe que importa com API grátis:** fila **serial** por padrão. Rodar 3 conselhos ao mesmo
tempo em Groq/Gemini estoura a cota dos três e você perde a noite. Uma por vez, o dia inteiro.

### 2.4 Notificação (você não vai ficar olhando 20 min)

| Canal | Como | Observação |
|---|---|---|
| Navegador | `Notification` + título com `(1)` na aba | grátis, precisa de permissão |
| Telegram | bot seu, `TELEGRAM_TOKEN` + `CHAT_ID` no `.env` | funciona no celular, opcional |
| Som | bipe curto no navegador | desligável |
| Painel | badge "3 prontas" na lista de sessões | sempre |

Mensagem do Telegram: *"✅ Sessão #17 pronta em 18min42s — confiança 84% — 12 fontes. Abrir."*

---

## 3. Só você entra (D2) — o Porteiro

### 3.1 Regra de ouro

> **Nunca abrir porta no roteador.** "Só eu entro" não se resolve com senha e sim com **rede
> privada**. Senha protege contra gente; rede privada protege contra varredura automatizada do
> mundo inteiro — que é o risco real.

### 3.2 Três modos, do mais seguro ao menos

| Modo | Como funciona | Quando usar |
|---|---|---|
| **A. Tailscale (recomendado)** | instala Tailscale no PC e no celular; o app escuta só no IP `100.x.y.z` | quer acessar de qualquer lugar sem abrir nada |
| **B. Só LAN** | escuta em `0.0.0.0` mas o firewall só libera a porta na rede local | em casa, no mesmo Wi-Fi |
| **C. Público com senha** | VPS/túnel + HTTPS + senha + 2FA | **você disse que não quer** — fica fora do escopo |

### 3.3 O que o Porteiro implementa (modo A ou B)

| Item | Especificação |
|---|---|
| Usuário | 1 só. `SA_USER` e hash argon2 da senha no `.env` (nunca a senha em texto) |
| Sessão de login | cookie `HttpOnly`, `SameSite=Lax`, `Secure` quando HTTPS, validade 30 dias, revogável |
| 2FA | TOTP opcional (Google Authenticator) — 6 dígitos, janela 30s |
| Rate limit | 5 tentativas por 15 min por IP; bloqueio progressivo |
| HTTPS | Caddy com CA interna (ou certificado Tailscale) — 5 linhas de config |
| Chaves de API | **nunca chegam ao navegador**. Telas mostram `sk-…7f3a` mascarado |
| Rotas | tudo sob `/api/*` exige sessão, exceto `/login` e `/health` |
| Log de acesso | IP, hora, sucesso/falha — 30 dias |
| Botão de pânico | "encerrar todas as sessões + derrubar login" em 1 clique |

### 3.4 O que muda na interface

Uma tela de login **antes** de tudo. Nada de dashboard público. E o app passa a ter
**aba de config** com as chaves mascaradas e o interruptor geral de autonomia.

---

## 4. Scout autônomo (D3) — a parte que exige mais rigor

> Você liberou a instalação. Então a jaula não é mais "boa prática": é **o que separa o projeto
> de um incidente**. A regra que passa a valer:
>
> **O Scout pode instalar. Ele nunca pode instalar *fora* da jaula, e nunca com acesso aos seus dados.**

### 4.1 A jaula (Docker), com números

```yaml
container: "scout-tool-<id>"
  imagem:      base mínima (python:3.12-slim ou node:20-slim), sem cache compartilhado
  rede:        ETAPA 1 (baixar): allowlist de 3 domínios (pypi, npm, github)
               ETAPA 2 (testar): --network=none   ← sempre
  filesystem:  rootfs read-only, tmpfs /tmp 256MB, /dados somente leitura (exemplos do teste)
  memória:     512MB      cpu: 1.0      pids: 128      timeout: 120s
  usuário:     nobody (uid 65534)
  caps:        --cap-drop ALL  --security-opt no-new-privileges
  segredos:    NENHUM. nem chave de IA, nem .env, nem home montado
  saída:       apenas .tools/<tool_id>/ (lockfile + SBOM + relatório de teste)
```

**A frase que resume:** o plugin vê uma caixa vazia, sem internet e sem nome. Se ele for
malicioso, o estrago máximo é sujar um diretório que se apaga com um comando.

### 4.2 Fluxo autônomo (o que muda em relação à v0.1)

```
falta capacidade
      │
      ▼
  DESCOBERTA ─▶ TRIAGEM ─▶ AUDITORIA ─▶ JAULA ─▶ INSTALA (em .tools/, pinado)
                                                      │
                                          ┌───────────┴───────────┐
                                          ▼                       ▼
                                   passou 3/3              falhou < 3/3
                                          │                       │
                                          ▼                       ▼
                                  QUARENTENA              descarta + beco
                                          │               (motivo + números)
                                          ▼
                            OBSERVAÇÃO (5 usos reais)
                              ├─ 5 sucessos ─▶ OFICIAL (todos os agentes usam)
                              ├─ 3 falhas ───▶ APOSENTADA (remove .tools/)
                              └─ 30 dias sem uso ─▶ ARQUIVADA
```

**Nada disso espera você.** Ao terminar, aparece em **Ferramentas** com tudo registrado:
o que baixou, o que rodou, o que passou, o que foi bloqueado.

### 4.3 Cotas e freios (para não virar festa)

| Freio | Valor | Por quê |
|---|---|---|
| Instalações por sessão | 2 | sessão de 20 min não é hora de explorar o GitHub inteiro |
| Instalações por dia | 5 | limite de sanidade |
| Ferramentas ativas | 20 | acima disso, aposenta a menos usada |
| Disco para `.tools/` | 2 GB | aviso em 80%, bloqueio em 100% |
| Tempo de janela do Scout | 5 min por sessão | depois disso ele para e reporta |
| Botão **CONGELAR** | arquivo `STOP` ou clique no painel | mata o Scout imediatamente, no meio |
| Verificação pós-instalação | diff do que apareceu em `.tools/` | se aparecer algo fora do esperado → rollback |

### 4.4 O risco novo que a autonomia criou (e o antídoto)

**Risco:** plugin malicioso + memória permanente = o estrago **composto**. Ele não precisa
exfiltrar agora; basta escrever algo errado na memória e envenenar as próximas 50 sessões.

**Antídoto estrutural (não-negociável na v0.2):**

1. **Ferramenta nunca escreve na memória.** Só o Vigia escreve, e só a partir de evidência de sessão.
2. Saída de ferramenta entra sempre com `tainted=1`.
3. Lição que nasceu de conteúdo tainted nasce **provisória** e precisa de 3 sessões sem contradição.
4. Toda ferramenta oficial é re-testada na jaula a cada 30 dias (o repo pode ter mudado).

---

## 5. Memória permanente (D4) — e como impedir que ela apodreça

### 5.1 O que fica guardado (`mem.db`)

| Tipo | Exemplo | Validade |
|---|---|---|
| `principio` | "nesse domínio, sempre listar custo antes de prazo" | longa, revisada a cada 30 dias |
| `armadilha` | "nunca usar X para Y: quebra com Z" | longa |
| `beco_recorrente` | "3 sessões tentaram A e falharam por B" | 90 dias |
| `ferramenta_util` | "parse_xml resolveu 5/5 casos de XML grande" | atrelada à ferramenta |
| `preferencia` | "o usuário quer resposta em tabela, sem introdução" | longa, revisada por você |
| `reputacao` | quem acerta o quê, no seu tipo de problema | permanente |

**O que NÃO fica guardado:** seus dados brutos, o texto das suas perguntas, conteúdo de
documentos. Só **lições generalizadas**. (E existe o interruptor "modo amnésia": uma sessão
que não lê nem escreve memória — para quando você tratar de algo sensível.)

### 5.2 O ciclo: Provisória → Estável → Arquivada

```
fim da sessão
     │
     ▼
[CONSOLIDAÇÃO]  agente barato lê a sessão e propõe 0–5 lições
     │
     ▼
PROVISÓRIA ──── 3 sessões sem contradição ────▶ ESTÁVEL (entra nos cartuchos)
     │                                              │
     │ 1 contradição forte                          │ 60 dias sem uso
     ▼                                              ▼
REVOGADA (com registro do porquê)              ARQUIVADA (não some, hiberna)
```

### 5.3 Anti-envenenamento (o item mais importante da v0.2)

Toda memória é tratada como **hipótese**, não como verdade:

1. Cada lição tem `evidencia[]`, `confianca` e `usos/acertos`.
2. **Teste de regressão:** a cada 10 sessões (ou 1× por semana), o Vigia roda o benchmark de 10
   tarefas **com** e **sem** as lições ativas. Se a média caiu, as lições suspeitas são revogadas
   automaticamente e aparece um aviso para você.
3. **Dedupe semântico** na entrada: lição parecida com uma existente não entra, só reforça a nota.
4. **Teto por domínio:** 100 lições. Passou disso, as menos usadas vão para arquivo.
5. **Você tem a palavra final:** em Memória, cada lição tem `aprovar / revogar / fixar`.

---

## 6. As 8 telas (desenho)

```
┌─ 1. LOGIN ─────────────────────────────────────────────┐
│  senha (e 2FA se ligado) · "manter conectado" ·         │
│  aviso de que este painel escuta só na rede privada     │
└────────────────────────────────────────────────────────┘

┌─ 2. SESSÕES (home) ────────────────────────────────────┐
│  [ + Nova reunião ]                    fila: 1 · feitas: 34
│  ┌───────────────────────────────────────────────────┐ │
│  │ #34 ● rodando  09:12/20:00 ── 62% · 128k tok      │ │
│  │ "Como lançar app financeiro em 90 dias…"  [abrir] │ │
│  ├───────────────────────────────────────────────────┤ │
│  │ #33 ✅ pronta  18m42s · confiança 84% · 12 fontes │ │
│  │ #32 ✅ pronta  15m03s · confiança 71% · 4 plugins │ │
│  │ #31 ⚠ falhou   3m11s · cota estourada no Gemini   │ │
│  └───────────────────────────────────────────────────┘ │
│  custo do dia: 1.2M tokens · 0 chamadas pagas           │
└────────────────────────────────────────────────────────┘

┌─ 3. SESSÃO AO VIVO ────────────────────────────────────┐
│  linha do tempo: plano ▸ pesquisa ▸ execução ▸ debate   │
│  ▸ juiz ▸ auditoria (com tempo restante de cada fase)   │
│  ┌───────────── grafo do conselho (ao vivo) ─────────┐  │
│  │  a1 ──challenge──▶ a3 ──handoff──▶ a2  ⚡conflito │  │
│  └───────────────────────────────────────────────────┘  │
│  cards dos agentes (streaming) · quadro de claims       │
│  barra: tokens usados / chamadas / tempo restante       │
│  botões: pausar · cancelar · "não me avise, estou aqui" │
└────────────────────────────────────────────────────────┘

┌─ 4. RESULTADO ─────────────────────────────────────────┐
│  resposta final · confiança · consenso/discordâncias    │
│  fontes · bastidores · baixar .md · "rodar de novo com  │
│  outro juiz" (fork/time-travel)                         │
└────────────────────────────────────────────────────────┘

┌─ 5. FERRAMENTAS (Scout) ───────────────────────────────┐
│  quarentena: 2 · oficiais: 7 · aposentadas: 3           │
│  [fast-xml-parser] ⏳ observação 3/5 usos · MIT · 3/3   │
│    ▸ o que baixou · o que rodou · o que foi bloqueado   │
│  [pdf-miner] ⚠ rejeitado: postinstall + 2 binários      │
│  🛑 CONGELAR SCOUT      [instalar manualmente por URL]  │
└────────────────────────────────────────────────────────┘

┌─ 6. MEMÓRIA ───────────────────────────────────────────┐
│  provisórias: 12 · estáveis: 41 · arquivadas: 88        │
│  "nesse domínio, listar custo antes de prazo" (34 usos) │
│     [fixar] [revogar] [ver evidências]                  │
│  ⚠ regressão detectada: 2 lições revogadas hoje         │
└────────────────────────────────────────────────────────┘

┌─ 7. REPUTAÇÃO ─────────────────────────────────────────┐
│  por agente × domínio: acertos, brier, tokens, custo    │
│  "Gemini Flash acerta 78% em código, 41% em direito"    │
│  sugestão de elenco para o próximo conselho             │
└────────────────────────────────────────────────────────┘

┌─ 8. SAÚDE ─────────────────────────────────────────────┐
│  [rodar benchmark] · histórico · regressões             │
│  saúde das chaves: Groq 82% · Gemini 64% · NVIDIA off   │
│  disco .tools: 340MB / 2GB · mem.db: 1.1MB              │
└────────────────────────────────────────────────────────┘
```

---

## 7. Contratos de dados finais

### 7.1 Envelope de contribuição

```json
{
  "tipo": "contribuicao",
  "artefato": { "tipo": "markdown", "conteudo": "…" },
  "claims": [
    { "texto": "…", "confianca": "alta", "fonte": "s_12", "dominio": "codigo" }
  ],
  "becos": [{ "tentativa": "…", "por_que_falhou": "…" }],
  "perguntas": ["…"],
  "precisa_de": ["ferramenta:parse_xml"],
  "auto_avaliacao": { "onde_eu_blefei": "…", "confianca_no_todo": "media" },
  "custo": { "tokens_entrada": 2100, "tokens_saida": 480, "ms": 9200 }
}
```
Schema: `texto` 10–400 chars · `confianca` enum 3 valores · `fonte` casa `^s_\w+$` ou `"ausente"` ·
`claims` 0–12 itens · `precisa_de` 0–4 itens.

### 7.2 Envelope de crítica

```json
{
  "tipo": "critica",
  "alvo": "art_12",
  "erros":     [{ "trecho": "…", "problema": "…", "correcao": "…" }],
  "lacunas":   ["…"],
  "nota": 7,
  "veredito": "…"
}
```

### 7.3 Envelope de voto / escalada

```json
{ "tipo": "voto", "questao": "q_5", "opcao": "A", "motivo": "…", "confianca": "alta" }
```
```json
{ "tipo": "escalada", "pergunta_ao_humano": "uma frase", "opcoes": ["A","B"], "por_que_travei": "…" }
```

### 7.4 Ficha de ferramenta instalada pelo Scout

```json
{
  "id": "tool_parse_xml",
  "nome": "fast-xml-parser",
  "repo": "https://github.com/NaturalIntelligence/fast-xml-parser",
  "commit_sha": "9f2c1ab…",
  "licenca": "MIT",
  "capacidades": ["parse_xml"],
  "schema_in":  { "type": "object", "required": ["xml"] },
  "schema_out": { "type": "object" },
  "jaula": {
    "imagem": "node:20-slim",
    "rede_instalacao": ["registry.npmjs.org"],
    "rede_teste": "none",
    "limites": { "mem_mb": 512, "cpu": 1.0, "timeout_s": 120 }
  },
  "auditoria": {
    "deps_diretas": 3, "postinstall": false, "binarios": 0,
    "dominios_estranhos": [], "ofuscacao": "baixa",
    "achados": ["usa eval em modo debug (desativável)"]
  },
  "testes": { "passou": 3, "total": 3, "ms": 240, "mem_mb": 88 },
  "estado": "quarentena",
  "usos": { "sucesso": 0, "falha": 0 },
  "rollback": "rm -rf .tools/tool_parse_xml && registry.remove('tool_parse_xml')"
}
```

### 7.5 Entrada de memória

```json
{
  "id": "mem_0441",
  "tipo": "armadilha",
  "texto": "nunca usar streaming SSE sem keepalive atrás de proxy",
  "dominio": "codigo",
  "confianca": "alta",
  "estado": "estavel",
  "evidencia": { "sessoes": ["s_7f3a", "s_81bc"], "claims": ["c_88"] },
  "tainted": false,
  "usos": 34,
  "acertos": 31,
  "criado_em": "2026-12-20",
  "revisar_em": "2027-01-19"
}
```

### 7.6 Estado da sessão (job)

```json
{
  "id": "s_7f3a",
  "estado": "executando",
  "fase": "execucao",
  "iniciado_em": "2026-12-31T14:02:00Z",
  "prazo_em":    "2026-12-31T14:22:00Z",
  "orcamento": { "tokens": 350000, "chamadas": 180, "segundos": 1200, "plugins": 2 },
  "consumo":   { "tokens": 128400, "chamadas": 61, "segundos": 552, "plugins": 1 },
  "checkpoint": { "ultimo_passo": "tarefa:t7", "evento_seq": 1841 }
}
```

### 7.7 Eventos SSE (união, resumida)

```
sessao_aberta · fase_inicio · fase_fim · plano_criado · tarefa_criada · leilao_aberto
lance_dado · tarefa_atribuida · contexto_montado · chamada_modelo · token_delta
entrega_recebida · claim_escrita · claim_confirmada · conflito_aberto · veredito
mensagem · beco_registrado · scout_busca · scout_triagem · scout_jaula · tool_instalada
tool_aposentada · orcamento_alerta · criterio_parada · juiz_resposta · auditoria
memoria_proposta · escalada · sessao_concluida · sessao_abortada
```
Todo evento carrega `{seq, ts, tipo, sessao, payload}`. `seq` é o que permite replay e retomada.

---

## 8. Ordem exata de implementação (Fase 1 da v0.2)

> Cada item tem que estar **pronto** (definição explícita) antes do próximo. Sem atalho.

| # | Tarefa | Pronto quando |
|---|---|---|
| 1 | **Porteiro** (login, cookie, rate limit) | sem login, nenhuma rota `/api/*` responde; 5 tentativas erradas bloqueiam |
| 2 | **Log de eventos + checkpoint** | matar o processo no meio e ao subir a sessão retoma do último passo |
| 3 | **Fila serial de sessões** | enfileirar 3 sessões roda uma por vez, na ordem |
| 4 | **Timebox por fase + orçamento 4D** | sessão de teste termina em ≤20min sempre, cortando fase estourada |
| 5 | **Notificação** (navegador + Telegram opcional) | aviso chega com a aba fechada |
| 6 | **Mnemos v2** (claim/artefato/conflito/beco + FTS5) | 100% das entregas geram claims com fonte ou marca "ausente" |
| 7 | **Envelope + validador + reparo** | resposta fora de formato é reparada 1× ou rejeitada com motivo |
| 8 | **Nomos v1** (constituição + 5 cartuchos) | trocar cartucho muda o comportamento de forma observável |
| 9 | **Correio** (ask/challenge/concede/handoff/beco) | duas IAs resolvem um conflito de claim sem intervenção |
| 10 | **Critério de parada** | 9 de 10 sessões de teste fecham sozinhas em ≤6 rodadas |
| 11 | **Snapshot + consolidação** | toda sessão gera `.md` + `.jsonl`; lições propostas ao fim |
| 12 | **Jaula Docker + Scout** | 3 repos maliciosos rejeitados, 2 plugins úteis promovidos |
| 13 | **mem.db + Vigia (regressão + esquecimento)** | lição ruim é revogada automaticamente no teste de regressão |
| 14 | **Benchmark de 10 tarefas** | 3 execuções por versão, média registrada, gráfico de evolução |

**Estimativa honesta:** 1 a 3 semanas de trabalho, sendo **6–12** o núcleo e **12–13** o que dá
poder. Os itens 1–5 podem ser feitos em paralelo ao resto (são "encanamento").

---

## 9. O que ainda preciso saber antes de codar

1. **Docker está instalado** na sua máquina? (Sem isso, o Scout autônomo não pode existir — só "propõe".)
2. **Sistema:** Windows com WSL, Linux ou macOS? (muda o caminho da jaula e do instalador)
3. **Tailscale** pode ser usado? É o que permite "só eu entro" de qualquer lugar sem abrir porta.
4. **Telegram** para as notificações, ou só navegador?
5. **Quanto de disco** você topa dar para memória + ferramentas? (sugestão: 2 GB)
6. **Domínios** que você realmente usa: código? direito? saúde? finanças? marketing?
   (cada domínio ganha um cartucho próprio — quanto mais focado, mais forte o conselho)
7. **Modo amnésia:** quer o interruptor por sessão (recomendo sim)?

---

## 10. Riscos atualizados por essas decisões

| Risco | Ficou maior ou menor? | Mitigação na v0.2 |
|---|---|---|
| Loop infinito | **menor** | timebox + fila + critério de parada |
| Custo de API grátis | **maior** (20 min consome muito) | fila serial, orçamento 4D, leilão, fallback entre provedores |
| Plugin malicioso | **muito maior** (agora instala) | jaula §4.1, cotas §4.3, ferramenta nunca escreve memória |
| Memória podre | **novo** | provisória→estável, teste de regressão, revogação automática |
| Exposição na rede | **novo** | Tailscale + login + HTTPS + rate limit |
| Complexidade | **maior** (mais peças) | camadas isoladas, 14 itens com definição de pronto |

---

### Fim da v0.2

**O que falta:** as 7 respostas da seção 9. Com elas eu entrego a **v0.3** já com:
desenho de tela de cada página (wireframe), o texto final da Constituição v1 e dos 5 cartuchos,
e o `.env` completo com todas as variáveis do sistema.
