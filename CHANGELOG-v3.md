# v3.0.0 — o que mudou

Esta versão junta duas partes: a entrega do Claude (que veio incompleta e assumiu isso no
relatório) e a revisão feita aqui, que completou o que faltava do lado da entrega de arquivos
e da tela.

## Resposta nunca mais fica vazia

- **B1 — o parecer do auditor não vira mais resposta.** Quando o juiz não consegue produzir a
  resposta final, o texto de emergência passa a ser o resumo do conselho com o aviso do que
  falhou. O parecer da auditoria fica **recolhido** (botão "ver parecer"), nunca no lugar da
  resposta. (`mente/conselho.py`, `web2/app.js`, `web2/index.html`)
- **B2 — falha com nome e sobrenome.** Cada erro guarda provedor, modelo, fase e motivo. O
  estado novo `falhou_por_provedor` aparece na tela com:
  - a lista de falhas (quem falhou, em que fase, com qual mensagem);
  - botão **Testar de verdade** (chama o provedor agora e mostra o erro cru);
  - botão **Salvar diagnóstico** (um `.md` com tudo, pronto para colar num chat);
  - botão **Retomar** (refaz a sessão do zero, com aviso claro).
  Chaves nunca entram no diagnóstico: tudo passa por `_redigir()` (`gsk_…`, `sk-…`, `AIza…`,
  `ghp_…`, `Bearer …`, `?key=…` viram `«chave removida»`).
- **B3 — o juiz nunca é pulado por orçamento.** O corte de tokens vale para o debate; a
  consolidação final sempre roda.
- **B6 — a tela não repete mais evento.** Cada evento do servidor tem número (`seq`); a tela
  ignora o que já viu, então reconectar não duplica log, fala de IA nem barra de progresso.

## Arquivo de verdade no seu disco

- **B5 — prévia embutida.** Toda sessão que gerou página (`html`, `htm`, `svg`) mostra o
  arquivo **dentro do painel**, num quadro com rolagem, além de:
  - **ver aqui** — troca a prévia para outro arquivo da mesma sessão;
  - **abrir** — abre em aba nova, servido como página de verdade (rota `/preview/{sessão}/{arquivo}`)
    em vez de forçar download;
  - **baixar** — salva no computador com o nome certo.
  O cartão de arquivos mostra ainda a pasta exata no disco
  (`data\saidas\<sessão>\`).
- A prévia roda em `iframe` com `sandbox`: o jogo gerado não acessa a rede nem o painel.

## Visual

- Tema preto neutro (`#000` / `#0d0d0d`), fonte **Geist** e **Geist Mono** embarcadas no
  projeto (funciona sem internet), emojis fora do menu e dos cartões, `prefers-reduced-motion`
  respeitado, foco visível para teclado.
- **Resposta e arquivos primeiro**; bastidores (debate, auditoria, log) depois — em coluna
  única no celular.
- Telas vazias agora explicam o que fazer em vez de mostrar caixa branca.

## Testes

`python -m pytest -q` → **60 passaram** (56 antigos + 2 do Claude + 2 novos):

- `tests/test_v3_falhas.py` — provedores fora → estado `falhou_por_provedor`, auditoria pulada,
  diagnóstico sem segredo; `_redigir` limpa `?key=`.
- `tests/test_v3_entrega.py` — a rota de prévia entrega HTML como HTML, sem forçar download, e
  o cartão de arquivos vem com `preview`/`url_inline`; falha total não coloca parecer no lugar
  da resposta e não vaza chave.

## O que ficou de fora (registrado em `RELATORIO-BUGS.md`)

B4 (reescrever referências entre arquivos quando o projeto tem vários), tema claro, onboarding
guiado, tela Saúde por modelo, ruff/mypy, paginação de eventos.
Nada disso atrapalha o caso principal: pedir um jogo/página e receber o arquivo.
