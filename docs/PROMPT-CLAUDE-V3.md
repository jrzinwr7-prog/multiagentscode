# BRIEFING — SuperAgente v3

> **Como usar:** cole este arquivo inteiro como primeira mensagem para o outro modelo de código,
> junto com o `superagente-2.zip` (v2.1.0). Ele foi escrito para ser autossuficiente: contexto,
> mapa do código, bugs com sintoma e causa, invariantes, critérios de aceite e formato de entrega.

---

## 0. O que eu quero de você

Você vai receber o código de um app local chamado **SuperAgente 2** (Python + FastAPI + JS puro).
Ele funciona, mas tem um defeito grave de experiência: **quando as chamadas de IA falham, o usuário
recebe uma resposta vazia e um "parecer do auditor" em vez de um erro claro com ação**. Além disso,
a interface é competente mas não é bonita nem profissional o suficiente.

Sua tarefa, em uma frase: **tornar o produto confiável e bonito** — corrigir os bugs abaixo,
fazer a interface parecer um produto de verdade, e deixar a base de código mais limpa — **sem
reescrever a arquitetura** e **sem quebrar os testes existentes**.

Prioridade, nesta ordem:

1. **Nunca entregar resposta vazia nem parecer técnico como resposta final.** Falha vira diagnóstico acionável.
2. **Pedido de código vira arquivo real** (jogo/página/script) com preview e download impecáveis.
3. **Estética e polimento de UI/UX** até parecer produto comercial.
4. **Qualidade de engenharia** (tipos, testes, logs, segurança de segredos, performance).
5. **Documentação e changelog** do que você mudou.

---

## 1. O que é o projeto

Um "conselho" de IAs gratuitas. O usuário faz uma pergunta; 2 a 6 modelos de provedores diferentes
(Google, Groq, Cerebras, OpenRouter, Mistral, GitHub Models…) dividem a tarefa, trocam informação por
um quadro negro compartilhado (SQLite), julgam contradições num tribunal, escrevem uma resposta final,
auditam essa resposta e guardam lições de memória para as próximas sessões. Roda **só na máquina do
usuário**, sem nuvem, sem cadastro, sem telemetria.

O dono do produto **não é programador**. Ele instala no Windows com `run.ps1`, cola chaves grátis e
usa pelo navegador. Toda a UI, docs e mensagens de erro são em **português do Brasil**, em linguagem
leiga.

**Estado atual (v2.1.0):** 56 testes passando, 32 rotas HTTP, ~7.600 linhas.

```
superagente-2/
├── run.ps1                    # Windows: instala deps, sobe em 127.0.0.1:8100
├── run.sh                     # Linux/macOS (--rede, --demo, --senha)
├── run-v1.sh                  # sobe a interface antiga (v1) na 8000
├── requirements.txt           # fastapi, uvicorn, httpx, python-dotenv, pytest, pytest-asyncio
├── LEIA-ME.txt                # instruções para leigos
├── docs/COMO-USAR.md          # guia do usuário (pt-BR, leigo)
├── docs/ARQUITETURA*.md       # desenho da arquitetura
├── superagente/               # v1 (pipeline simples) — NÃO é o foco, mas não pode quebrar
│   ├── catalog.py config.py connectivity.py gateway.py llm.py research.py roster.py
│   ├── demo.py                # cliente simulado (também serve a v2)
│   └── server.py web/         # UI antiga
├── superagente/mente/         # ★ v2: o conselho
│   ├── api.py         (676)   # FastAPI: 32 rotas + monta web2
│   ├── conselho.py    (937)   # motor das 7 fases (núcleo)
│   ├── db.py          (841)   # SQLite WAL, 13 tabelas, eventos append-only
│   ├── demo_v2.py     (569)   # respostas simuladas (modo demo/offline)
│   ├── scout.py       (469)   # caça/audita/instala plugins em jaula Docker
│   ├── vigia.py       (274)   # memória de longo prazo + teste A/B
│   ├── tribunal.py    (240)   # contradição: acusador × defensor × juiz
│   ├── envelope.py    (221)   # formato JSON obrigatório + parser tolerante
│   ├── nomos.py       (215)   # Constituição (15 regras) + 10 cartuchos de papel
│   ├── saidas.py      (161)   # extrai código da resposta → arquivos no disco
│   ├── auth.py        (187)   # login OPCIONAL (desligado por padrão)
│   ├── jobs.py        (150)   # fila serial + barramento SSE
│   ├── budget.py      (143)   # orçamento por fase (timebox)
│   └── bench.py       (135)   # 10 tarefas fixas para medir regressão
├── superagente/web2/          # ★ UI v2 (JS puro, sem framework, sem build)
│   ├── index.html     (306)
│   ├── style.css      (465)
│   └── app.js        (1068)
└── tests/                     # 56 testes (test_core, test_v2_core, test_v2_fluxo, test_v2_saidas)
```

---

## 2. Rodar e testar (faça isso antes de qualquer mudança)

```bash
python -m pip install -r requirements.txt
python -m pytest                    # esperado: 56 passed
SA_DEMO=on python -m uvicorn superagente.mente.api:app --port 8100   # abre em http://127.0.0.1:8100
```

- **`SA_DEMO=on` é o modo offline**: nenhuma chamada de rede, respostas simuladas. É assim que se testa
  o fluxo inteiro sem chave. `SA_DEMO=auto` (padrão) liga o demo só quando não há chave utilizável.
- Dados ficam em `SA_DATA_DIR` (padrão `./data`): `superagente.db`, `saidas/<sessão>/`, `snapshots/`, `tools/`.
- **Sem login por padrão** (`SA_AUTH=off`). Com `SA_AUTH=on` a API exige `Authorization: Bearer <token>`
  (aceita `?t=` para EventSource). Não reintroduza login obrigatório.
- Ferramentas de qualidade usadas hoje: nenhuma configurada além do pytest. Você pode adicionar
  `ruff`, `mypy` leve e `pyproject.toml` — desde que `pytest` continue sendo o portão.

---

## 3. Bugs conhecidos (corrija todos, com teste para cada)

### B1 — O parecer do auditor aparece como se fosse a resposta do usuário 🔴 crítico
**Sintoma relatado pelo dono:** pediu *“crie um jogo html bonito em 2d de qualquer gênero”*, recebeu
uma lista de problemas (“ausência total da resposta final… nenhum claim apresentado…”) e **nenhum arquivo**.

**Causa:** `conselho.executar` roda as fases em sequência. Quando a fase `juiz` volta vazia,
`_fase_juiz` monta `_final_de_emergencia` (correto) e marca `meta.fallback = true`. Mas a fase
`auditoria` roda em cima desse rascunho, reprova (é rascunho mesmo) e o card de auditoria — com a
lista de problemas — é o que o usuário lê como “resposta”.

**Correção esperada:**
- Se `meta.fallback` for verdadeiro, **não** executar a auditoria de mérito; emitir
  `auditoria_pulada` com motivo e **não** exibir parecer como resposta.
- O card de auditoria nunca ocupa o lugar da resposta final: ele é um **anexo colapsado**
  (“parecer técnico — clique para abrir”).
- Se a auditoria reprovar uma resposta **real** e a reescrita falhar, a resposta original permanece
  como final e o parecer fica anexado (nunca substitui).

### B2 — Falha de provedor não vira diagnóstico acionável 🔴 crítico
**Sintoma:** “deu erro em tudo” e o usuário não sabe o que fazer.
**Causa:** `Conselho._chamar` engole o erro (`aviso` no log) e devolve `(None, "", 0)`. O motivo real
(status HTTP, mensagem do provedor, timeout) se perde no caminho.
**Correção esperada:**
- Propagar `res.error` / exceção até um objeto de diagnóstico da sessão (provedor, modelo, fase, motivo).
- Quando **todas** as chamadas de uma fase falham, a sessão deve terminar em estado distinto
  (`falhou_por_provedor`) e a UI deve abrir um painel com: qual provedor falhou, o erro exato,
  botão **“testar de verdade”** (já existe: `POST /api/testar`) e botão **“salvar .md com diagnóstico”**.
- Nunca escrever “(o juiz não conseguiu produzir a resposta final)” cru. Fale em linguagem leiga.

### B3 — O juiz pode ser pulado 🟠
**Causa:** `_fase_*` respeitam `ctl.pode_chamar(fase)`; com orçamento no fim, o juiz pode não rodar e
o final fica vazio.
**Correção:** o **juiz é a fase que nunca pode ser pulada**. Se o orçamento acabar, corte debate,
tribunal e pesquisa — nesta ordem — e reserve sempre orçamento para `juiz` + publicação de arquivos.

### B4 — Extração de arquivos frágil 🟡
`saidas.extrair_arquivos` adivinha o nome pela linha acima do bloco. Falha quando:
o modelo escreve `### jogo.html` longe do bloco; há vários arquivos com o mesmo nome; o HTML referencia
`estilo.css`/`script.js` com nomes diferentes dos gravados; o bloco tem ` ```html ` maiúsculo; o código
vem com `…` de elipse no meio.
**Correção:** nomear por (a) linha imediatamente acima, (b) comentário na primeira linha do bloco
(`<!-- jogo.html -->`, `// jogo.html`), (c) atributo `id`/`title` do bloco, (d) heurística por
linguagem; e **reescrever referências** `<link href>`/`<script src>` para os nomes realmente gravados.
Se o HTML for autocontido, ótimo; se não, garantir que abrir o `index.html` da pasta funcione.

### B5 — “Abrir” o HTML gerado não é confiável 🟠
**Sintoma:** o botão abre uma aba com o arquivo servido pelo backend. Em `text/html` isso funciona,
mas em `?inline=1` sem charset pode virar texto puro em alguns navegadores, e o `Content-Disposition`
com nome acentuado quebra no Windows.
**Correção:** rota dedicada de **preview** (`/preview/{sid}/{arquivo}`) servindo com `text/html; charset=utf-8`,
sem `Content-Disposition`, e uma **prévia embutida (iframe sandbox)** no painel, além de “abrir em nova aba”.

### B6 — SSE duplica eventos em reconexão 🟡
O cliente reconecta com `desde=<eventos_total>`, mas o snapshot do `eventos_total` é lido antes da
conexão. Eventos repetidos aparecem no log. **Correção:** deduplicar por `seq` no cliente e no servidor
(`Last-Event-ID`).

### B7 — Chaves de API em texto claro na UI e possibilidade de vazar em log 🟠
`POST /api/chaves` grava no `.env`. Mascarar na resposta (`gsk_…abc`), nunca logar, e nunca incluir
chave em mensagem de erro. Adicionar `redact` central no `api.py`.

### B8 — Estados vazios e de erro da UI são pobres 🟡
Toda tela precisa de: estado vazio explicativo, estado de carregamento (skeleton), estado de erro com
**ação** (“tentar de novo”, “testar provedores”), e mensagem em linguagem leiga — nunca stack trace.

---

## 4. Melhorias de produto (é aqui que o “10x” acontece)

### 4.1 Estética (o pedido explícito do dono)
- **Design system**: tokens de cor/espaçamento/raio/tipografia num único `:root`; escalas consistentes
  (4/8/12/16/24/32); duas famílias no máximo (uma sans + uma mono). Hoje há ~465 linhas de CSS com
  valores soltos — organize sem introduzir framework.
- **Hierarquia**: uma ação primária por tela. Hoje há botões competindo em todas as telas.
- **Microinterações**: transições 120–200 ms, foco visível, hover sutil, skeletons no carregamento,
  toasts que não cobrem conteúdo.
- **Tema claro opcional** (o escuro é o padrão) e respeito a `prefers-reduced-motion`.
- **Acessibilidade**: contraste AA, `aria-live` no log e no streaming, navegação por teclado em todas
  as listas, `label` de verdade nos inputs, foco preso em diálogos.
- **Responsivo real**: hoje colapsa em 1 coluna em @860px; a sessão ao vivo precisa ser usável no
  celular (o dono quer abrir via Tailscale).

### 4.2 A tela de sessão (a mais importante)
Hoje: fases, agentes, claims, conflitos, artefatos, final, fontes e log — tudo em cards empilhados.
Reorganize para contar uma história:
1. **Cabeçalho**: pergunta, estado, tempo, custo (tokens/chamadas), ações.
2. **Linha do tempo horizontal** com as fases (feito/ativo/pulado) e o que cada uma produziu.
3. **Resposta final** em destaque, com confiança, “o que falta” e **arquivos gerados** com prévia.
4. **Bastidores** (claims, tribunal, entregas, log) em abas ou acordeões — não competindo com a resposta.
5. **Parecer técnico** (auditoria) sempre colapsado.
6. Estados: `fila`, `executando`, `concluída`, `concluída_com_ressalvas`, `falhou_por_provedor`.
   Cada um com mensagem própria em linguagem leiga e ação sugerida.

### 4.3 Entrega de código (o caso que quebrou)
- Card **Arquivos gerados** com: prévia embutida (iframe `sandbox="allow-scripts"`), botão
  *abrir em nova aba*, *baixar*, *copiar caminho*, e **“baixar tudo (.zip)”** (pode gerar zip no servidor
  com `zipfile`, sem nova dependência).
- Se a resposta trouxer vários arquivos, mostrar a árvore e destacar o ponto de entrada (`index.html`).
- Se o pedido for claramente de código (“jogo”, “site”, “app”, “script”), o juiz deve ser instruído a
  entregar **um arquivo autocontido** — já existe a regra 15 em `nomos.py`; reforce no prompt do juiz
  e valide no código: se o pedido é de código e não há bloco de código no final, o conselho **refaz**
  (uma tentativa extra com instrução explícita).

### 4.4 Onboarding e confiança
- Checklist na primeira abertura: (1) colar 2 chaves, (2) testar de verdade, (3) rodar sessão demo,
  (4) rodar sessão real. Sem chaves, o app deve dizer claramente “modo demo”.
- Tela **Saúde** com diagnóstico de verdade: último erro por provedor, latência média, cota estimada,
  disco, e botão “testar de verdade” com resultado por modelo (hoje só testa 1 modelo por provedor).
- **Custo/tempo visível** durante a sessão (barra já existe; deixar legível e honesta).

---

## 5. Qualidade de engenharia

- **Tipos**: type hints completos nos módulos de `mente/`; `mypy --ignore-missing-imports` sem erros novos.
- **Lint**: `ruff` com config em `pyproject.toml`; corrigir imports não usados e linhas longas.
- **Testes**: manter os 56 verdes e adicionar, no mínimo:
  - juiz vazio → `meta.fallback` + sem auditoria + arquivos ainda gravados (B1);
  - falha de todos os provedores → estado `falhou_por_provedor` + diagnóstico populado (B2);
  - juiz nunca pulado com orçamento apertado (B3);
  - extração com os 5 casos frágeis de B4 (incluindo referência a `estilo.css`);
  - preview de HTML com charset e sem `Content-Disposition` (B5);
  - reconexão SSE sem duplicar (B6);
  - chaves mascaradas na resposta da API (B7);
  - contrato das 32 rotas (status + schema mínimo).
- **Logs**: logging estruturado (JSON opcional) com `sid`, `fase`, `provedor`, `modelo`, `ms`, `tokens`;
  `redact` para chaves e URLs com token; nada de `print`.
- **Performance**: paginar eventos (`/api/sessoes/{sid}` devolve até 200 claims e todos os eventos —
  limite!), índices SQLite para as consultas quentes, evitar `SELECT *` nas listas, `VACUUM`/retenção.
- **Migração de banco**: `db.py` cria tabelas com `CREATE TABLE IF NOT EXISTS`. Qualquer coluna nova
  entra por migração **aditiva** (`ALTER TABLE ... ADD COLUMN`), versionada em `meta`/`SCHEMA_VERSION`.
  **Nunca** `DROP`/recriar: o usuário tem dados e memória acumulada.
- **Segurança**: validar `sid`/`nome` de arquivo (já há proteção contra traversal em `saidas.abrir`,
  mantenha), escapar todo texto vindo de modelo no front (`esc()` existe — use sempre), CSP básica na
  resposta do `/` (o app é local, mas ainda), e limite de corpo de requisição.

---

## 6. Invariantes — não quebre

1. **Local-first**: escuta em `127.0.0.1` por padrão; `0.0.0.0` só com `-Rede`/`--rede`. Nada de nuvem,
   telemetria, contas ou upload de dados.
2. **Login opcional e desligado por padrão** (`SA_AUTH=off`). Com `SA_AUTH=on`, deve exigir token.
3. **Modo demo** (`SA_DEMO=on`) continua funcionando 100% offline, inclusive gerando o jogo de exemplo —
   é a suíte de testes viva do produto.
4. **pt-BR** na UI, docs e mensagens de erro, em linguagem leiga (sem jargão de engenharia).
5. **Sem framework JS e sem build**: `web2/` é HTML+CSS+JS servidos direto por `StaticFiles`. Não
   introduza React/Vite/Tailwind build. (CSS utilitário escrito à mão é ok.)
6. **Dependências**: pode adicionar no máximo `ruff`, `mypy` (dev). Nada de Playwright/Selenium
   obrigatório — se adicionar teste E2E, deixe opcional e fora do `pytest` padrão.
7. **Nomes públicos**: `superagente/mente/`, `superagente/web2/`, `run.ps1`, `run.sh`, `data/` e as rotas
   `/api/...` existentes não mudam de nome (scripts e docs do usuário dependem disso). Pode adicionar rotas.
8. **Windows** é a plataforma do dono: caminhos, encoding UTF-8, `run.ps1`. Não quebrar Linux.
9. **A resposta do usuário é a resposta final** — pareceres internos (auditoria, tribunal, críticas)
   nunca ocupam esse lugar.
10. **Toda falha tem ação**: erro na tela sempre oferece “o que fazer agora”.

---

## 7. Critérios de aceite (verificáveis)

```bash
python -m pip install -r requirements.txt
python -m pytest -q                 # 100% verde (56 + novos)
ruff check .                        # sem erros
SA_DEMO=on python -m uvicorn superagente.mente.api:app --port 8100
```

- [ ] Pedir **“crie um jogo html bonito em 2d de qualquer gênero”** em modo demo:
      sessão conclui, `data/saidas/<sid>/jogo.html` existe, card de arquivos mostra prévia,
      “abrir” funciona, “baixar tudo” baixa um zip, e o jogo roda no navegador sem erro de console.
- [ ] Simular juiz vazio: **não** aparece parecer de auditor como resposta; aparece aviso claro,
      a resposta de emergência com as entregas e os arquivos são gravados.
- [ ] Simular todos os provedores fora: estado `falhou_por_provedor`, painel com erro exato por
      provedor, botão de teste e link para o guia. Nada de texto técnico solto.
- [ ] Orçamento apertado: juiz roda sempre; fases cortadas aparecem como “pulada” na linha do tempo.
- [ ] Nenhuma tela com estado vazio sem explicação; nenhum erro sem ação.
- [ ] Teclado: dá para operar sessão, ferramentas e memória sem mouse. Contraste AA.
- [ ] Celular (390px): sessão ao vivo legível e operável.
- [ ] `.md` exportado contém: resposta, confiança, lacunas, conflitos, fontes, arquivos e diagnóstico.

---

## 8. Como entregar

1. **Zip** com a mesma estrutura de pastas, pronto para `run.ps1`.
2. **`CHANGELOG-v3.md`** — o que mudou, por quê, e o que ficou de fora (com motivo).
3. **`RELATORIO-BUGS.md`** — uma seção por bug: sintoma → causa raiz (arquivo:linha) → correção →
   teste que prova. Formato curto e direto.
4. **Testes novos** no `tests/`, e a saída de `python -m pytest -q` no changelog.
5. **Nada de código morto**: se removeu algo, diga onde estava e por quê.
6. Se algo do briefing for tecnicamente ruim, **argumente e faça diferente** — mas registre a decisão
   no changelog. Não siga instrução só porque está escrita.
7. Não inclua `data/`, `.env`, `__pycache__`, `.venv` no zip. Não inclua chaves de API.

---

## 9. Contexto que economiza seu tempo

- A UI lê o estado por `GET /api/sessoes/{sid}` (retrato) + `GET /api/sessoes/{sid}/stream` (SSE).
  Eventos relevantes: `fase_inicio`, `fase_fim`, `chamada`, `delta`, `plano_criado`, `pesquisa_*`,
  `entrega_recebida`, `mensagem`, `conflitos_abertos`, `tribunal*`, `veredito`, `critica`, `revisao`,
  `juiz_resposta`, `juiz_falhou`, `auditoria`, `consolidacao`, `memoria_proposta`, `arquivos_salvos`,
  `sessao_concluida|sessao_abortada|sessao_interrompida`, `erro`, `aviso`, `fim`.
- O front é um único `app.js` com objeto de estado `S`, funções `render*` e um `tratarEvento(e)` —
  dá para evoluir sem framework. Se for dividir em módulos ES, use `<script type="module">` (sem build).
- Orçamento por fase em `budget.TIMEBOX`; fechamento aos 80% (`LIMITE_FECHAMENTO`); limite de plugins.
- `nomos.montar_system(papel, dominio, licoes)` monta o prompt de sistema de qualquer agente —
  é onde as regras de conduta (inclusive a de entregar arquivo completo) vivem.
- `envelope.parse(texto)` nunca levanta exceção e tolera markdown com bloco ```meta``` no fim.
- `tribunal.detectar(db, sid, dominio)` compara claims em pares (heurística de negação/polaridade).
- `demo_v2.gerar(kind, nome, persona, hint)` responde todos os papéis em modo demo, inclusive
  devolvendo um jogo HTML completo para pedidos de jogo/página.
