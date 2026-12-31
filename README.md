# ⚡ SuperAgente — conselho de IAs gratuitas

> Conecte 2, 3, 4… APIs de IA **grátis**. Elas **dividem a tarefa**, trabalham **em paralelo**,
> trocam informação entre si **sem barreiras**, **debatem**, **julgam** as contradições e o juiz
> entrega uma resposta única — que é auditada antes de te chegar. E o conselho **lembra** entre sessões.

![pipeline](https://img.shields.io/badge/plano→pesquisa→execução→correio→tribunal→debate→juiz→auditoria→memória-5eead4?style=flat-square)
![python](https://img.shields.io/badge/python-3.10+-3776AB?style=flat-square)
![licença](https://img.shields.io/badge/licen%C3%A7a-MIT-818cf8?style=flat-square)

## 🚀 Começar por aqui

| Você quer… | Vá para |
|---|---|
| **usar** (sem jargão, passo a passo) | [`docs/COMO-USAR.md`](docs/COMO-USAR.md) |
| **entender o desenho** da v2 | [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md) + [`docs/ARQUITETURA-V0.2.md`](docs/ARQUITETURA-V0.2.md) |
| **rodar a v1** (pipeline simples) | [`run-v1.sh`](run-v1.sh) · porta 8000 |
| **ver o que mudou na v3.0.0** | [`CHANGELOG-v3.md`](CHANGELOG-v3.md) |
| **saber o que ainda está pendente** | [`RELATORIO-BUGS.md`](RELATORIO-BUGS.md) |

```powershell
# Windows
.\run.ps1            # painel em http://localhost:8100
```
```bash
# Linux / macOS / WSL
./run.sh              # painel em http://localhost:8100
```

O painel abre **sem senha** (login é opcional: `run.ps1 -Senha` / `./run.sh --senha`),
escutando em `127.0.0.1` — visível só para esta máquina.
Sem chaves de API, entra em **modo demo** — o pipeline inteiro roda com respostas simuladas.

---

## 🆕 O que a v3.0.0 resolve

- **Acabou a "resposta vazia".** Se todos os provedores falharem, a tela mostra **quem falhou,
  em que fase e por quê**, com botões *Testar de verdade*, *Salvar diagnóstico* e *Retomar*.
  O parecer da auditoria **nunca** é entregue como resposta final — ele fica recolhido.
- **O que você pede vira arquivo.** Pediu jogo/página/script? O painel mostra o arquivo com
  **prévia embutida** (dá para jogar ali mesmo), *abrir*, *baixar* e a pasta exata no seu disco
  (`data\saidas\<sessão>\`).
- **O juiz não é mais pulado** por orçamento estourado: o corte vale para o debate, a
  consolidação final sempre acontece.
- **Visual novo**: preto neutro, fonte Geist embarcada (funciona offline), resposta e arquivos
  antes dos bastidores, celular em coluna única.
- **Rede de segurança**: 60 testes automatizados (`python -m pytest`).

---

## 🧠 O que a v2 adiciona

```
            ┌───────────────────────────────────────────────────────────────┐
 pergunta → │  NOMOS — a Constituição (14 regras) + 10 cartuchos de papel   │
            │  injetada na mente de TODA IA (planejador, crítico, juiz…)   │
            └───────────────────────┬───────────────────────────────────────┘
                                    ▼
      ┌─────────────────────── 7 FASES, ~20 MIN, ASSÍNCRONO ───────────────────────┐
      │ plano (1:30) → pesquisa (3:30) → execução (9:00) → debate (2:30)          │
      │ → juiz (2:00) → auditoria (1:00) → memória      [80% = fechamento]        │
      └───────────────┬──────────────────────────┬────────────────────────────────┘
                      │                          │
      ┌───────────────▼──────────┐   ┌───────────▼─────────────────────────────┐
      │ MNEMOS (SQLite WAL)      │   │ TRIBUNAL                                │
      │ quadro negro compartilhado│   │ acusador × defensor × juiz por conflito │
      │ claims + fontes + becos  │   │ + reputação (Brier) de quem acertou     │
      └───────────────┬──────────┘   └───────────┬─────────────────────────────┘
                      │                          │
      ┌───────────────▼──────────┐   ┌───────────▼─────────────────────────────┐
      │ CORREIO                  │   │ SCOUT                                   │
      │ IAs conversam entre si   │   │ caça plugin no GitHub, audita e instala │
      │ (pedido/concessão)       │   │ dentro de jaula Docker (sem rede)       │
      └───────────────┬──────────┘   └───────────┬─────────────────────────────┘
                      │                          │
      ┌───────────────▼──────────────────────────▼─────────────────────────────┐
      │ VIGIA — memória de longo prazo                                          │
      │ provisória → estável (3 sessões) → arquivada (30 dias)                 │
      │ + teste A/B de regressão: se a memória piora, é revogada               │
      └────────────────────────────────────────────────────────────────────────┘
```

**O que muda na prática em relação a um chatbot:**

1. **Sem barreiras** — os agentes leem o mesmo quadro negro e podem pedir informação uns aos outros.
2. **Contradição é tratada** — duas afirmações opostas vão para o tribunal; “os dois estão errados”
   é um veredito legítimo e frequente.
3. **Quem fala tem histórico** — a reputação (Brier) decide quem o juiz tende a ouvir.
4. **Resposta auditada** — um agente separado confere a resposta contra a Constituição e manda reescrever.
5. **Memória com freio** — o conselho aprende lições gerais, nunca o conteúdo cru das suas conversas,
   e desaprende sozinho o que não ajuda.
6. **Código vira arquivo** — pediu um jogo/página/script? O código sai do chat e é gravado em
   `data/saidas/<sessão>/` (botões *abrir* e *baixar* no painel). Se o juiz falhar, a resposta é
   montada com as entregas e os arquivos são gravados do mesmo jeito.
7. **Ferramentas com jaula** — plugin só entra auditado, em Docker, sem rede, e nasce em quarentena.

---

---

### 2. A v2: telas, API e testes

**8 telas:** sessões · sessão ao vivo (fases, agentes, claims, conflitos, resposta, fontes, log) ·
ferramentas/Scout · memória · reputação · saúde · chaves de API · login.

**Endpoints** (todos com `Authorization: Bearer <token>`, exceto `health/setup/login`):

| método | rota | o que faz |
|---|---|---|
| `GET` | `/api/health` | está configurado? tem 2FA? |
| `POST` | `/api/setup` · `/api/login` · `/api/logout` | Porteiro **opcional** (`SA_AUTH=on`): senha scrypt, token 30 d, rate limit, TOTP |
| `GET` | `/api/estado` | modo, fila, contadores, domínios, tamanho do banco |
| `POST` | `/api/sessoes` | convoca o conselho `{pergunta, agentes, duracao_min, dominio, pesquisa, scout, amnesia}` |
| `GET` | `/api/sessoes` · `/api/sessoes/{sid}` | histórico · quadro completo (claims, conflitos, artefatos, fontes) |
| `GET` | `/api/sessoes/{sid}/stream?t=<token>&desde=<seq>` | **SSE**: replay do banco + ao vivo |
| `POST` | `/api/sessoes/{sid}/cancelar` · `/retomar` | cancelar · retomar do checkpoint |
| `GET` | `/api/sessoes/{sid}/arquivos` · `/api/sessoes/{sid}/arquivos/{nome}[?inline=1]` | **arquivos gerados** (código da resposta gravado no disco): listar, baixar, abrir |
| `POST` | `/api/testar` | chamada real mínima em cada provedor → mostra o erro exato |
| `GET` | `/api/ferramentas` | status do Scout (ensaio/docker/congelado/cotas) + plugins |
| `POST` | `/api/ferramentas/{tid}/estado` · `/api/scout/congelar` · `/api/scout/propor` | governar plugins |
| `GET` | `/api/memoria` | provisórias, estáveis, arquivadas, revogadas |
| `POST` | `/api/memoria/{mid}/estado` · `/api/memoria/manutencao` · `/api/memoria/regressao` | curadoria + teste A/B |
| `GET` | `/api/reputacao` · `/api/saude` · `/api/providers` | quem acerta · diagnóstico + benchmark · chaves por provedor |
| `POST` | `/api/chaves` · `/api/saude/probe` · `/api/panico` | salvar chaves · testar conexões · derrubar todos os logins |

**Testes** (v1 + v2):

```bash
python -m pytest -q          # 56 testes
python -m superagente.mente.bench --demo   # benchmark de 10 tarefas
```

Os testes da v2 cobrem: banco (dedupe de claims/memória, artefatos versionados, eventos
append-only), Constituição/cartuchos, parser de envelope (inclusive o caso “markdown + bloco meta”),
orçamento (80% = fechamento), tribunal (detecção e fechamento), triagem do Scout,
sessão completa em modo demo, modo amnésia, promoção de memória em 3 sessões,
fila sem execução dupla e a API HTTP ponta a ponta com SSE.

---

## 📦 Apêndice — a v1 (mantida em paralelo)

> Do que vem abaixo em diante, o texto descreve a **v1** (pipeline simples, 7 passos, sem memória
> e sem tribunal). Ela continua funcionando: `./run-v1.sh` na porta 8000.

### Rodar a v1 agora (30 segundos, sem nenhuma chave)

```bash
pip install -r requirements.txt
./run.sh                      # ou: python3 -m uvicorn superagente.server:app --port 8000
```

Abra <http://localhost:8000>. Sem chaves configuradas, o app entra em **modo demo**
(agentes simulados, streaming de verdade, pipeline completo) — só para você ver o fluxo funcionando.
Tudo o que aparece é gerado localmente; nada de rede.

### 2. Ligar as IAs de verdade

Clique em **⚙︎ APIs** dentro do app, cole a chave e clique em *salvar + testar*. Ou use o `.env`:

```bash
cp .env.example .env
# edite o .env e preencha o que você tiver
```

### Onde pegar chave grátis (nenhum cartão de crédito)

| Provedor | Onde | Por que vale | Modelos no catálogo |
|---|---|---|---|
| **Groq** | [console.groq.com/keys](https://console.groq.com/keys) | absurdamente rápido (LPU) | 9 (Llama 4, GPT-OSS 120B, Kimi K2…) |
| **Google Gemini** | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | contexto gigante, free tier generoso | 5 (2.5 Pro, 2.5 Flash…) |
| **NVIDIA NIM** | [build.nvidia.com](https://build.nvidia.com/) | 1.000 créditos, catálogo enorme | 9 (Llama 405B, DeepSeek…) |
| **Cerebras** | [cloud.cerebras.ai](https://cloud.cerebras.ai/) | ~2.000 tokens/s | 4 |
| **OpenRouter** | [openrouter.ai/keys](https://openrouter.ai/keys) | 1 chave = dezenas de modelos `:free` | 9 |
| **Mistral** | [console.mistral.ai](https://console.mistral.ai/api-keys/) | plano *Experiment* grátis | 4 |
| **SambaNova** | [cloud.sambanova.ai](https://cloud.sambanova.ai/apis) | free tier com modelos grandes | 4 |
| **GitHub Models** | [github.com/settings/tokens](https://github.com/settings/tokens) | grátis com seu PAT (scope `models`) | 7 (GPT-4.1, Grok…) |
| **Nebius / Hyperbolic / Together / HF** | ver catálogo no app | créditos iniciais | 2–3 cada |
| **Pollinations** | — | **sem chave**, funciona direto | 5 |
| **Ollama** | [ollama.com](https://ollama.com/download) | 100% local e offline | ilimitado |

> **Dica de ouro:** conselho bom é conselho **diverso**. Llama + Gemini + Qwen + DeepSeek
> discordam o suficiente para o debate render. Três clones do mesmo modelo só confirmam o bias.

### Multiplicando a cota grátis

Você pode colar **várias chaves do mesmo provedor**, separadas por vírgula:

```env
GROQ_API_KEY="gsk_chave1,gsk_chave2,gsk_chave3"
```

O cliente reveza entre elas automaticamente (rotação com cooldown por modelo quando bate
`429`). Três contas Groq = 3× a cota, sem mudar nada no código.

---

### 3. A interface

| Área | O que faz |
|---|---|
| **Painel esquerdo** | pergunta, tamanho do conselho (2–6), profundidade, pesquisa on/off, histórico |
| **Fases** | planejar → pesquisar → executar → revisar → debater → julgar → verificar (ao vivo) |
| **Plano** | subtarefas com o agente responsável e critérios de sucesso definidos antes de responder |
| **Cards** | cada IA escrevendo em tempo real (com canal de "pensamento" dos modelos que raciocinam) |
| **Crítica cruzada** | JSON estruturado: nota, erros, lacunas, melhorias |
| **Debate** | versão 2 de cada IA depois das críticas |
| **Veredito** | resposta final em Markdown, barra de confiança, consenso/discordâncias/lacunas |
| **Bastidores** | todas as entregas, críticas e versões pós-debate; botão *baixar .md* |

### Profundidades

| | fases | tempo típico |
|---|---|---|
| **Rápido** | planejar → executar → julgar | ~20–40 s |
| **Padrão** | + crítica cruzada + verificação | ~1 min |
| **Profundo** | + debate (1–2 rodadas) + correção | ~2–3 min |

---

### 4. CLI (mesmo motor, sem navegador)

```bash
python -m superagente.cli "Como validar minha ideia de SaaS em 2 semanas?"
python -m superagente.cli "pergunta" --agentes 4 --profundidade profundo --pesquisa on
python -m superagente.cli --provedores      # status das chaves
python -m superagente.cli --servidor        # sobe a interface web
```

---

### 5. Arquitetura

```
superagente/
├── catalog.py        catálogo dos provedores (URL, modelos, tier, onde pegar chave)
├── config.py         .env, múltiplas chaves por provedor, preferências
├── connectivity.py   sonda: quem tem chave E responde? (evita paredes de erro)
├── llm.py            cliente OpenAI-compatível: streaming, retry, rotação de chave, cooldown
├── demo.py           provedor simulado (modo demo, streaming artificial)
├── gateway.py        roteia real ↔ demo
├── roster.py         monta o elenco (diversidade de provedores + personas)
├── prompts.py        todos os prompts (planejador, revisor, debatedor, juiz, verificador)
├── research.py       pesquisa web sem chave (DDG, Wikipedia, Tavily/Brave opcionais)
├── orchestrator.py   o conselho: 7 fases, eventos em tempo real
├── store.py          armazenamento das execuções + fan-out de eventos
├── server.py         FastAPI + SSE + API
├── cli.py            interface de terminal
└── web/              interface (HTML/CSS/JS puro — zero build, zero CDN)
```

**Princípios de projeto**

1. **Tudo é OpenAI-compatível.** Um adaptador atende 14 provedores. Adicionar um novo é
   escrever 6 linhas em `catalog.py`.
2. **Falha é normal, e é tratada.** Rate limit → troca de chave. Modelo fora → agente substituto.
   Provedor sem rede → sai do elenco. Zero agentes → modo demo. A execução nunca "morre calada".
3. **Contexto cirúrgico.** Cada etapa recebe só o que precisa (sem dossiê de 50k tokens).
4. **JSON onde dá, Markdown onde importa.** Críticas e verificações em JSON (fáceis de cruzar);
   resposta final em Markdown (fácil de ler).
5. **Sem esconder o bastidor.** Consenso, discordâncias e lacunas ficam visíveis na resposta.

### Adicionar um provedor novo

```python
# superagente/catalog.py
Provider(
    slug="meuprovedor",
    name="Meu Provedor",
    base_url="https://api.meuprovedor.com/v1",       # precisa ser OpenAI-compatível
    key_env=("MEUPROVEDOR_API_KEY",),
    console="https://meuprovedor.com/keys",
    free_note="grátis até X requisições/dia",
    models=(P("modelo-forte", 3), P("modelo-leve", 1)),
),
```

Pronto: aparece no app, entra no elenco automático se a chave existir, a sonda testa sozinha.

---

### 6. API HTTP

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/state` | modo (demo/real), padrões, profundidades, histórico, sonda |
| `GET` | `/api/providers` | catálogo + status + modelos + erro de conexão |
| `POST` | `/api/keys` | `{provider, keys:[...], persist}` — salva e testa |
| `DELETE` | `/api/keys/{slug}` | remove chaves do provedor |
| `GET` | `/api/probe` | refaz o teste de conexão |
| `POST` | `/api/run` | `{question, agents, depth, research, debate_rounds, roster}` → `run_id` |
| `GET` | `/api/stream/{run_id}` | **SSE** com todos os eventos (replay + ao vivo) |
| `GET` | `/api/runs`, `/api/runs/{id}` | histórico e resultado completo |
| `GET` | `/api/health` | healthcheck |

Exemplo:

```bash
curl -X POST localhost:8000/api/run -H 'Content-Type: application/json' \
  -d '{"question":"Como reduzir churn num app de finanças?","agents":3,"depth":"profundo"}'
# {"run_id":"a1b2c3d4e5f6", ...}
curl -N localhost:8000/api/stream/a1b2c3d4e5f6
```

Eventos: `run_start`, `phase`, `plan`, `research_*`, `dossier`, `agent_start`, `delta`,
`agent_done`, `verify`, `final`, `notice`, `error`, `done`.

---

### 7. Testes

```bash
pip install pytest pytest-asyncio
python -m pytest        # 27 testes
```

A suíte cobre parsing de JSON dos modelos, cliente com streaming, retry em `429`,
rotação de chave, roster, pesquisa, o pipeline inteiro em modo demo **e** contra um
servidor falso que imita a API da OpenAI (caminho HTTP real).

---

### 8. Custos e segurança

- **Custo:** R$ 0,00. Todos os provedores do catálogo têm camada gratuita. O app não faz
  fallback silencioso para serviços pagos.
- **Chaves:** ficam no `.env` (que está no `.gitignore`) ou só na memória do processo, se você
  desmarcar "salvar no .env". O servidor escuta em `0.0.0.0` — em rede pública, coloque atrás
  de um proxy com autenticação.
- **Privacidade:** sua pergunta vai para os provedores que você configurar. Nada é enviado
  a mais ninguém.
- **Modo demo** não faz nenhuma chamada de rede (nem pesquisa).

---

### 9. Onde isso pode crescer

- [ ] Ferramentas reais para os agentes (executar código em sandbox, ler arquivos, chamar APIs)
- [ ] Memória de longo prazo entre conselhos (SQLite + embeddings locais)
- [ ] Votação ponderada por histórico de acerto de cada modelo
- [ ] Streaming de imagem/voz (Gemini e outros já aceitam áudio)
- [ ] Modo "torre de controle": N conselhos em paralelo comparando abordagens
- [ ] Custo/latência por agente no rodapé de cada card

PRs são bem-vindos — a arquitetura foi feita para isso.

---

### 10. Problemas comuns

| Sintoma | Causa provável | Solução |
|---|---|---|
| "nenhum agente conseguiu responder" | chave inválida ou rede bloqueada | abra **⚙︎ APIs → testar conexões** |
| badge "modo demo" com chave salva | a API não respondeu daquele ambiente | veja o ⚠ no card do provedor |
| pesquisa sempre vazia | rede restrita/offline | normal em sandbox; na sua máquina funciona |
| respostas parecidas entre agentes | modelos da mesma família | troque para provedores diferentes |
| `429` frequente | cota diária estourada | cole 2–3 chaves do mesmo provedor |

---

Feito para provar uma coisa: **você não precisa pagar para ter um agente bom.**
Precisa de orquestração.
