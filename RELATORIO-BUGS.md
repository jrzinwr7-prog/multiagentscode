# Relatório de bugs — conferência da v3.0.0

Escrito depois de rodar a entrega do Claude aqui, mesclar no branch e testar de ponta a ponta.
Serve para você saber **o que está resolvido, como foi provado e o que ainda não está**.

Data da conferência: 31/12/2026 · branch `arena/0f53832d-multiagentscode`

## Situação bug a bug

| # | Bug do briefing | Situação | Como foi provado |
|---|---|---|---|
| B1 | parecer da auditoria aparecia como resposta final | **resolvido** | `test_falha_total_marca_estado_e_nao_audita` + tela: parecer recolhido |
| B2 | falha sem motivo, resposta vazia | **resolvido** | estado `falhou_por_provedor`, `meta.diagnostico`, painel de falhas, `.md` |
| B3 | juiz pulado quando o orçamento estourava | **resolvido** | `if fase != "juiz" and not ctl.pode_chamar(...)` em `conselho.py` |
| B4 | arquivos que se referenciam entre si (`index.html` + `style.css`) | **parcial** | extração e gravação funcionam; **referências entre arquivos não são reescritas** — se a IA salvar `style.css` mas o HTML apontar para `estilo.css`, a página abre sem estilo |
| B5 | não dava para ver/baixar o que foi gerado | **resolvido** | rota `/preview/{sessão}/{arquivo}`, botões ver aqui / abrir / baixar, prévia embutida |
| B6 | evento repetido ao reconectar | **resolvido** | filtro por `seq` na tela (`S.ultimoSeq`) |
| B7 | chave de API aparecendo na tela | **resolvido (no servidor)** | as rotas devolvem só a **quantidade** de chaves; mensagens passam por `_redigir()` |
| B8 | tela vazia sem explicação | **resolvido** | estados vazios com ação em pt-BR |

## O que eu corrigi nesta revisão (além do que o Claude entregou)

1. **O cartão de arquivos não mostrava a prévia**: a lista de arquivos vinha do servidor sem os
   campos de endereço. Criei `_com_urls()` em `mente/api.py` e usei nos dois lugares (detalhe da
   sessão e `/arquivos`). Sem isso, o botão "ver aqui" e o quadro de prévia nunca apareciam.
2. **Rota de prévia**: `/preview/{sid}/{nome}` serve HTML como `text/html` (sem
   `Content-Disposition`), com `nosniff` e `no-store`. Antes, "abrir" caía no download.
3. **Prévia embutida** no cartão de arquivos, em `iframe` com `sandbox="allow-scripts
   allow-pointer-lock"` — dá para jogar o jogo gerado sem sair do painel.
4. **Dedupe de eventos** por `seq` (B6).
5. **Versão para 3.0.0** no `__init__.py` e na API.
6. **Dois testes novos** (`tests/test_v3_entrega.py`).

## Conferência ao vivo (modo demo, sem chaves)

Pedido: *"crie um jogo html bonito em 2d de qualquer genero"*

- sessão `s_03880d386d` terminou `concluida`, 18 chamadas, 5.260 tokens, ~9 s;
- arquivo real gravado: `data/saidas/s_03880d386d/jogo.html` (5.714 bytes);
- `GET /preview/s_03880d386d/jogo.html` → `200`, `text/html`, 5.714 bytes;
- `GET /api/sessoes/s_03880d386d` → `arquivos: [('jogo.html', preview=True, url_inline=/preview/...)]`;
- fonte local servida: `/static2/fonts/geist.woff2` → `200`, 29.836 bytes (painel não depende de CDN);
- teste de tela em jsdom: **TUDO OK** (23 checagens), nenhuma chamada a `/api/login`;
- `python -m pytest` → **60 passed**.

## Limitações conhecidas (assumidas, não escondidas)

- **B4 segue parcial**: projetos de vários arquivos podem abrir sem CSS/JS se a IA usar nomes
  diferentes dos gravados. Contorno atual: o cartão lista **todos** os arquivos com baixar, e o
  arquivo único (caso da maioria dos jogos) funciona sempre.
- **Sem tema claro, onboarding e tela Saúde por modelo** — ficaram fora do escopo desta rodada.
- **ruff/mypy não configurados**; a garantia hoje são os 60 testes e a checagem de sintaxe.
- **Provedores reais não foram exercitados daqui** (este ambiente não alcança as APIs). O caminho
  de falha é o que está coberto pelos testes; para saber se sua chave funciona, use
  **Configurações → Testar de verdade**.
- **Retomar** refaz a sessão desde o começo (o checkpoint é limpo de propósito, para não herdar
  resposta de um provedor que falhou).
