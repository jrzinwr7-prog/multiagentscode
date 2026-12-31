# SuperAgente 2 — como usar (sem jargão)

Este guia é para você que só quer **abrir, perguntar e receber uma resposta que valha**.
Não precisa saber programar para usar — só para instalar, uma vez.

---

## 1. O que isto é, em uma frase

Você faz **uma pergunta**; várias IAs (de graça, de provedores diferentes) **dividem o trabalho**,
**conversam entre si**, **discutem**, **julgam** as próprias conclusões e entregam **uma resposta só** —
e na próxima sessão elas **lembram** do que aprenderam.

É diferente de perguntar para um chatbot: lá você recebe a primeira resposta de um modelo.
Aqui você recebe a resposta que **sobreviveu** a três IAs discordando.

---

## 2. Instalar (só na primeira vez)

1. Instale o **Python 3.10 ou mais novo**: <https://python.org/downloads>
   No instalador do Windows, **marque a caixinha “Add python.exe to PATH”**.
2. Baixe esta pasta do projeto (ou clone o repositório).
3. **Windows:** clique com o botão direito em `run.ps1` → *Executar com PowerShell*.
   Se aparecer erro de política de script, abra o PowerShell na pasta e rode:
   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\run.ps1
   ```
   **Linux/macOS:** `./run.sh`
4. O terminal mostra um endereço: **http://localhost:8100**. Abra no navegador.

**Não tem senha, não tem cadastro, não tem nuvem.** O painel abre direto, e só quem está
nesta máquina consegue acessar (ele escuta em `127.0.0.1`, que nem existe para os outros).

Quer senha mesmo assim (por exemplo se for abrir para o celular)? Rode `run.ps1 -Senha`
(ou `./run.sh --senha`) **uma vez** para criar a senha e entre com ela. Também dá para ligar
2FA. Sem isso, o login fica desligado e não existe tela de senha.

---

## 3. Ligar as IAs (chaves grátis)

Sem chave, o sistema abre em **modo demo**: as respostas são simuladas, só para você ver o
funcionamento e as telas. Para valer, cole pelo menos **duas chaves grátis** de provedores
diferentes:

1. Clique em **⚙ APIs** (canto inferior esquerdo).
2. Pegue uma chave grátis em um destes (todos têm camada gratuita de verdade):
   - **Groq** — <https://console.groq.com/keys> (rapidíssimo)
   - **Google Gemini** — <https://aistudio.google.com/apikey>
   - **Cerebras** — <https://cloud.cerebras.ai/>
   - **OpenRouter** — <https://openrouter.ai/keys> (vários modelos `:free`)
   - **Mistral** — <https://console.mistral.ai/api-keys/>
   - **GitHub Models** — <https://github.com/settings/tokens> (token com permissão `models`)
3. Cole no campo do provedor e clique **salvar**. Pode colar **várias chaves do mesmo provedor
   separadas por vírgula** — o sistema reveza entre elas e multiplica sua cota grátis.
4. Clique **testar conexões**. O nome do provedor fica verde quando responde.

**Regra prática:** 2 provedores já mudam o jogo (as IAs ficam diferentes de verdade).
4 ou mais é o ideal.

---

## 4. A primeira sessão (20 minutos)

1. Na tela **◈ Sessões**, escreva a pergunta. Quanto mais concreta, melhor:
   - bom: “Como validar em 30 dias se pequenos comerciantes pagariam R$ 39/mês por um app de caixa?”
   - fraco: “como ganhar dinheiro?”
2. Escolha:
   - **agentes** — 3 é o padrão. 4–5 dá mais diversidade e gasta mais cota.
   - **duração** — 20 min é o padrão. 5 min é para perguntas simples.
   - **domínio** — deixe em *automático* se estiver em dúvida.
   - **pesquisa web** — liga a busca de fontes reais (recomendado).
   - **Scout** — deixa o caçador de plugins propor ferramentas (veja §7).
   - **modo amnésia** — não lê nem grava nada na memória (use em assunto sensível).
3. Clique **✦ Convocar conselho**.

A sessão **continua rodando mesmo se você fechar a aba** — ela é um trabalho de fundo.
Ao voltar em **Sessões**, clique na sessão e você vê tudo o que aconteceu.

### O que você vai ver, na ordem

| Fase | O que acontece |
|---|---|
| **plano** | uma IA organiza a pergunta em tarefas e critérios de sucesso |
| **pesquisa** | busca fontes na web e anota de onde tirou cada coisa |
| **execução** | cada agente resolve sua tarefa e escreve **afirmações** com confiança declarada |
| **correio** | os agentes **conversam** entre si para preencher lacunas (ninguém fica de fora) |
| **tribunal** | se duas afirmações se contradizem, três IAs debatem e um juiz decide |
| **debate** | críticas com nota + revisão do que foi entregue |
| **juiz** | uma IA escreve a resposta final, dizendo o que concorda, discorda e o que **falta** |
| **auditoria** | outro agente confere a resposta contra a Constituição; se reprovar, ela é reescrita |
| **memória** | lições gerais são guardadas para as próximas sessões |

No painel direito aparece a **resposta final** com o nível de confiança e as lacunas assumidas.
É isso que você leva.

### E se você pedir algo que vira arquivo (jogo, página, script)?

O conselho não deixa o código preso no chat. Todo bloco de código da resposta final é
**gravado como arquivo de verdade** em `data/saidas/<sessão>/`, e aparece no painel no card
**⬇ arquivos gerados**, com dois botões:

- **abrir** — abre o arquivo numa aba nova (um `jogo.html` já roda ali);
- **baixar** — salva onde você quiser.

O caminho completo da pasta também aparece no card, para você ir direto pelo Explorer.

> Se o juiz não conseguir fechar a resposta (provedor fora do ar, cota estourada), o conselho
> **não devolve vazio**: ele monta a resposta com as entregas dos agentes, marca em vermelho
> “o juiz não respondeu” e grava os arquivos do mesmo jeito. Você vê o motivo no log e no
> `.md` exportado (seção *Diagnóstico da sessão*).

### Se o orçamento apertar
Ao chegar em **80%** do tempo/tokens, o conselho entra em **fechamento**: pula tribunal e debate
e corre para juiz → auditoria → memória, para não te deixar sem resposta.
O aviso aparece no log.

---

## 4b. Quando pedir código ou arquivo (novidade da v3)

Peça normalmente, em português: *"crie um jogo html bonito em 2d"*, *"faça uma página de
receitas"*, *"escreva um script que renomeia fotos"*.

O conselho grava o resultado na sua máquina, em `data\saidas\<sessão>\`, e o painel mostra:

- **ver aqui** — o jogo/página abre **dentro do painel**, num quadro; dá para jogar ali mesmo;
- **abrir** — abre em aba nova do navegador, como página de verdade;
- **baixar** — salva o arquivo no computador (com o nome certo);
- embaixo do cartão, o **caminho exato da pasta** — é só copiar e colar no Explorador de Arquivos.

Se a sessão terminar **sem arquivo**, o painel diz o motivo — não fica em branco.

### Quando uma IA falha

A tela mostra o quadro **"os provedores não responderam"** com:

- **quem** falhou (provedor + modelo), **em que etapa** e **o motivo** (ex.: chave inválida, 429,
  tempo esgotado);
- **Testar de verdade** — chama aquele provedor agora e mostra o erro real, sem enfeite;
- **Salvar diagnóstico** — baixa um `.md` com tudo, já sem nenhuma chave sua dentro;
- **Retomar** — refaz a sessão desde o começo (o antigo resultado é descartado de propósito,
  porque veio de um provedor que falhou).

O parecer da auditoria interna **nunca** é entregue no lugar da resposta: quando o juiz não
consegue fechar, você recebe o resumo do conselho com o aviso do que faltou, e o parecer fica
recolhido num botão.

---

## 5. As telas

- **◈ Sessões** — convocar e ver o histórico.
- **Sessão ao vivo** — fases, agentes escrevendo em tempo real, quadro de afirmações,
  conflitos julgados, entregas, resposta final, fontes e log. Botões: cancelar, retomar, baixar `.md`.
- **⚒ Ferramentas** — o que o Scout instalou, fichas de auditoria, botão **⛔ CONGELAR**.
- **◉ Memória** — o que o conselho aprendeu; você pode promover, arquivar ou revogar à mão.
- **◎ Reputação** — quem acerta no seu tipo de problema.
- **✚ Saúde** — chaves, conexão, disco, fila e benchmark.

---

## 6. A memória (por que ela não vira um papagaio)

Lição nova nasce **provisória**. Ela só vira **estável** depois de sobreviver a **3 sessões**
sem ser contraditada. Se ficar 30 dias sem uso, é **arquivada**. E se o teste A/B mostrar que a
memória **piora** o resultado, ela é **revogada** automaticamente.

O conselho guarda **lições gerais**, não o conteúdo das suas conversas
(ex.: “antes de precificar, exigir o custo unitário” — não “o cliente X paga Y”).

Para conferir: **◉ Memória → testar regressão**. Ele roda o mesmo benchmark com e sem memória
e diz se ela está ajudando. Se você não gostar de algo, **revogar** é um clique.

---

## 7. O Scout (caçador de plugins)

Quando o conselho percebe que falta uma capacidade (ex.: “extrair tabela de PDF”), o Scout:

1. procura no GitHub um projeto que faça aquilo;
2. **audita**: licença, se está abandonado, se roda script na instalação (`postinstall`),
   quantas dependências traz, se baixa binários, se fala com domínios estranhos;
3. se reprovar, **arquiva o motivo** e procura outro;
4. se aprovar, instala **dentro de uma jaula** (Docker: sem rede, somente leitura, 512 MB, 1 CPU,
   120 s, sem poderes) e deixa em **quarentena** até provar que funciona;
5. só depois vira **oficial** — e você pode **aposentar** quando quiser.

**Precisa de Docker Desktop** para instalar de verdade. Sem Docker, o Scout continua
**avaliando e explicando** por que aprovaria ou reprovaria — mas não instala nada.
Cotas: 2 por sessão, 5 por dia, 20 ativas, 2 GB.

Para pânico: **⛔ CONGELAR** — nada é instalado até você descongelar.

---

## 8. Segurança e privacidade (o combinado)

- Roda **no seu computador**. O painel escuta em `127.0.0.1` (só você) por padrão.
- Quer abrir no celular? Use **Tailscale** (rede privada) e rode `.\run.ps1 -Rede`.
  **Nunca** faça redirecionamento de porta no roteador.
- **Sem senha por padrão** (`SA_AUTH=off`): o painel só responde em `127.0.0.1`.
  Se for abrir para a rede (`-Rede`), rode com `-Senha` — o script avisa se você esquecer.
- Com senha ligada: token de 30 dias, limite de 5 tentativas/15 min e 2FA (TOTP) opcional.
- Botão de **pânico**: `POST /api/panico` derruba todos os logins ativos.
- Suas chaves ficam no `.env` da pasta e na memória do processo. Nenhuma chave é enviada
  para lugar nenhum além do próprio provedor.
- Ferramentas de terceiros rodam **sem rede** e **sem suas chaves**.

---

## 9. Perguntas rápidas

**Quanto custa?** Nada, se você usar as camadas grátis. O conselho foi feito para caber nelas
(350 mil tokens e 180 chamadas por sessão de 20 min).

**E se a internet cair no meio?** A sessão fica **interrompida** com tudo salvo. Clique em
**retomar** e ela continua de onde parou (não recomeça).

**Onde ficam meus dados?** Na pasta `data/`: `superagente.db` (banco), `snapshots/`
(cada sessão em `.md` + `.json`), `tools/` (plugins). Apagar a pasta = começar do zero.

**Posso rodar duas sessões ao mesmo tempo?** Elas entram numa fila e rodam uma por vez —
de propósito, para não estourar a cota grátis.

**Deu erro em tudo / resposta vazia.** Vá em **✚ Saúde → testar de verdade**: ele faz uma
chamada mínima em cada provedor e mostra o erro exato (chave inválida, cota, tempo esgotado).
O log da sessão e o `.md` exportado também trazem esses avisos.

**Como sei que está funcionando?** Em **✚ Saúde → benchmark**, ou no terminal:
```bash
python -m superagente.mente.bench --demo
```
Ele roda 10 tarefas fixas e mostra a média. É assim que a gente mede se o conselho está
melhorando de verdade (e não só “parecendo” melhor).

**Ele pediu senha na primeira vez (na versão anterior).** Agora não pede mais: login é opcional
e vem desligado. Se quiser, `run.ps1 -Senha`.

**Windows reclamou do `.ps1`.** É a política padrão do PowerShell. Use o comando do §2 ou
rode `python -m uvicorn superagente.mente.api:app --port 8100`.

**Quero ver o código da versão antiga.** `./run-v1.sh` sobe a v1 na porta 8000.
