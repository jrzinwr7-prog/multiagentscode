/* ==========================================================================
   SuperAgente 2 — front sem framework
   ========================================================================== */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const esc = (t) =>
  String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ------------------------------------------------------------- markdown mínimo
function md(src) {
  if (!src) return "";
  let s = esc(src);
  const blocos = [];
  s = s.replace(/```(\w*)\n([\s\S]*?)```/g, (_, lang, code) => {
    blocos.push(`<pre><code data-lang="${lang}">${code.replace(/\n$/, "")}</code></pre>`);
    return `\u0000${blocos.length - 1}\u0000`;
  });
  s = s.replace(/^###### (.*)$/gm, "<h4>$1</h4>")
       .replace(/^#### (.*)$/gm, "<h4>$1</h4>")
       .replace(/^### (.*)$/gm, "<h3>$1</h3>")
       .replace(/^## (.*)$/gm, "<h2>$1</h2>")
       .replace(/^# (.*)$/gm, "<h2>$1</h2>");
  s = s.replace(/^\s*&gt;\s?(.*)$/gm, "<blockquote>$1</blockquote>");
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/(^|\W)\*([^*\n]+)\*/g, "$1<em>$2</em>");
  s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
  s = s.replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  s = s.replace(/^\s*([-*•])\s+(.*)$/gm, "<li>$2</li>");
  s = s.replace(/^\s*(\d+)[.)]\s+(.*)$/gm, "<li>$2</li>");
  s = s.replace(/(<li>[\s\S]*?<\/li>)(?!\s*<li>)/g, "<ul>$1</ul>");
  s = s.replace(/\n{2,}/g, "</p><p>").replace(/\n/g, "<br>");
  s = `<p>${s}</p>`.replace(/<p><(h[234]|ul|pre|blockquote)/g, "<$1").replace(/<\/(h[234]|ul|pre|blockquote)><\/p>/g, "</$1>");
  s = s.replace(/\u0000(\d+)\u0000/g, (_, i) => blocos[+i]);
  return s;
}

// ------------------------------------------------------------- estado
const S = {
  token: localStorage.getItem("sa2_token") || "",
  auth: false,
  view: "sessoes",
  estado: null,
  sid: null,
  det: null,
  es: null,
  live: {},
  ultimoSeq: 0,
  logEventos: [],
  filtroClaims: "todas",
  tabMemoria: "provisorias",
  mem: null,
  pensando: {},
};

function toast(msg, tipo = "") {
  const el = document.createElement("div");
  el.className = "toast " + tipo;
  el.innerHTML = md(msg);
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), 5200);
}

async function api(path, { metodo = "GET", corpo = null, silencioso = false } = {}) {
  const r = await fetch(path, {
    method: metodo,
    headers: { "Content-Type": "application/json", ...(S.token ? { Authorization: `Bearer ${S.token}` } : {}) },
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
  if (r.status === 401 && S.auth) {
    sair(false);
    throw new Error("sessão de login expirou");
  }
  let dados = null;
  try { dados = await r.json(); } catch { dados = null; }
  if (!r.ok) {
    const msg = (dados && (dados.detail || dados.msg)) || `erro ${r.status}`;
    if (!silencioso) toast(String(msg), "erro");
    throw new Error(msg);
  }
  return dados;
}

// ------------------------------------------------------------- login
async function boot() {
  try {
    const h = await api("/api/health", { silencioso: true });
    S.auth = !!h.auth;
    $("#loginTotpBox").hidden = !h.totp;

    if (h.setup_necessario) {
      $("#setupBox").hidden = false;
      $("#loginBox").hidden = true;
      return;
    }
    if (S.auth) {
      $("#setupBox").hidden = true;
      $("#loginBox").hidden = false;
      if (S.token) return entrar();
      return;
    }
    // sem login: entra direto (uso local)
    $("#setupBox").hidden = true;
    $("#loginBox").hidden = true;
    return entrar();
  } catch {
    $("#setupBox").hidden = false;
  }
}

async function entrar() {
  try {
    await Promise.all([carregarEstado(), carregarDominios()]);
    $("#telaLogin").hidden = true;
    $("#app").hidden = false;
    $("#btnSair").hidden = !S.auth;
    irPara("sessoes");
  } catch {
    sair(false);
  }
}

function sair(avisar = true) {
  if (!S.auth) return; // sem login não há de onde sair
  if (avisar && S.token) fetch("/api/logout", { method: "POST", headers: { Authorization: `Bearer ${S.token}` } });
  localStorage.removeItem("sa2_token");
  S.token = "";
  S.det = null;
  if (S.es) { S.es.close(); S.es = null; }
  $("#app").hidden = true;
  $("#telaLogin").hidden = false;
  $("#loginBox").hidden = false;
  $("#setupBox").hidden = true;
  $("#loginSenha").value = "";
}

$("#btnLogin").onclick = async () => {
  const senha = $("#loginSenha").value;
  const totp = $("#loginTotp").value.trim();
  try {
    const r = await api("/api/login", { metodo: "POST", corpo: { senha, totp } });
    S.token = r.token;
    localStorage.setItem("sa2_token", r.token);
    $("#loginErro").hidden = true;
    entrar();
  } catch (e) {
    $("#loginErro").hidden = false;
    $("#loginErro").textContent = e.message;
  }
};
$("#loginSenha").onkeydown = (e) => { if (e.key === "Enter") $("#btnLogin").click(); };

$("#btnSetup").onclick = async () => {
  const a = $("#setupSenha").value, b = $("#setupSenha2").value;
  if (a.length < 6) return toast("senha curta: use 6+ caracteres", "erro");
  if (a !== b) return toast("as senhas não coincidem", "erro");
  try {
    const r = await api("/api/setup", { metodo: "POST", corpo: { senha: a, totp: $("#setupTotp").checked } });
    S.token = r.token;
    localStorage.setItem("sa2_token", r.token);
    if (r.totp_secret) {
      toast(`2FA ativado. Segredo (guarde no autenticador): <code>${esc(r.totp_secret)}</code>`);
    }
    entrar();
  } catch (e) { toast(e.message, "erro"); }
};

$("#btnSair").onclick = () => sair();
$("#btnApis").onclick = () => irPara("saude");

// ------------------------------------------------------------- navegação
function irPara(view) {
  S.view = view;
  $$(".view").forEach((v) => (v.hidden = v.dataset.view !== view));
  $$(".nav-item").forEach((b) => b.classList.toggle("ativo", b.dataset.view === view || (view === "sessao" && b.dataset.view === "sessoes")));
  if (view === "sessoes") carregarSessoes();
  if (view === "ferramentas") carregarFerramentas();
  if (view === "memoria") carregarMemoria();
  if (view === "reputacao") carregarReputacao();
  if (view === "saude") carregarSaude();
}
$$(".nav-item").forEach((b) => (b.onclick = () => irPara(b.dataset.view)));

// ------------------------------------------------------------- estado global
async function carregarEstado() {
  S.estado = await api("/api/estado");
  const demo = S.estado.demo;
  $("#modoBadge").className = "modo " + (demo ? "demo" : "online");
  $("#modoTexto").textContent = demo ? "modo demo" : `${S.estado.usaveis.length} provedores`;
  const f = S.estado.fila || {};
  $("#filaInfo").textContent = f.rodando ? `rodando · ${f.segundos_no_job}s` : f.na_fila ? `${f.na_fila} na fila` : "fila vazia";
  $("#dbInfo").textContent = `${(S.estado.db_mb ?? 0).toFixed(1)} MB · ${S.estado.snapshots} snapshots`;
  const ac = $("#acessoInfo");
  if (ac) ac.textContent = S.auth ? "acesso: com senha" : "acesso: sem senha (local)";
}

async function carregarDominios() {
  if (!S.estado) S.estado = await api("/api/estado");
  const sel = $("#selDominio");
  if (sel.options.length > 1) return;
  (S.estado.dominios || []).forEach((d) => {
    const o = document.createElement("option");
    o.value = d;
    o.textContent = d;
    sel.appendChild(o);
  });
}

// ------------------------------------------------------------- sessões
const pillsAgentes = $("#pillsAgentes");
[2, 3, 4, 5].forEach((n) => {
  const b = document.createElement("button");
  b.className = "pill" + (n === 3 ? " on" : "");
  b.dataset.v = n;
  b.textContent = n;
  pillsAgentes.appendChild(b);
});
$$("#pillsAgentes .pill, #pillsDuracao .pill").forEach((b) => {
  b.onclick = () => {
    $$(".pill", b.parentElement).forEach((x) => x.classList.remove("on"));
    b.classList.add("on");
  };
});

$("#btnConvocar").onclick = async () => {
  const pergunta = $("#pergunta").value.trim();
  if (pergunta.length < 5) return toast("escreva a pergunta", "erro");
  const btn = $("#btnConvocar");
  btn.disabled = true;
  btn.textContent = "convocando…";
  try {
    const agentes = +($("#pillsAgentes .pill.on")?.dataset.v || 3);
    const duracao_min = +($("#pillsDuracao .pill.on")?.dataset.v || 20);
    const r = await api("/api/sessoes", {
      metodo: "POST",
      corpo: {
        pergunta,
        agentes,
        duracao_min,
        dominio: $("#selDominio").value,
        pesquisa: $("#optPesquisa").checked,
        scout: $("#optScout").checked,
        amnesia: $("#optAmnesia").checked,
      },
    });
    toast(r.demo ? "conselho convocado em <b>modo demo</b> (sem chaves)" : "conselho convocado");
    abrirSessao(r.sid);
  } catch (e) {
    toast(e.message, "erro");
  } finally {
    btn.disabled = false;
    btn.textContent = "✦ Convocar conselho";
  }
};

async function carregarSessoes() {
  try {
    const r = await api("/api/sessoes");
    const box = $("#listaSessoes");
    if (!r.sessoes.length) {
      box.innerHTML = `<div class="card" style="text-align:center;color:var(--dim)">Nenhuma sessão ainda. Convoque a primeira acima.</div>`;
      return;
    }
    box.innerHTML = r.sessoes
      .map((s) => {
        const c = s.consumo || {};
        const dur = ((s.encerrado_em || s.criado_em) - s.criado_em) || 0;
        return `<div class="sessao-item" data-sid="${s.id}">
          <div>
            <div class="q">${esc(s.pergunta)}</div>
            <div class="meta">
              <span>${esc(s.dominio)}</span>
              <span>${new Date(s.criado_em * 1000).toLocaleString("pt-BR")}</span>
              <span>${c.tokens || 0} tokens · ${c.chamadas || 0} chamadas</span>
              ${s.demo ? "<span>demo</span>" : ""}
            </div>
          </div>
          <div class="badge ${s.estado}">${s.estado}</div>
        </div>`;
      })
      .join("");
    $$(".sessao-item", box).forEach((el) => (el.onclick = () => abrirSessao(el.dataset.sid)));
  } catch { /* já avisado */ }
}

// ------------------------------------------------------------- sessão ao vivo
const FASES = ["plano", "pesquisa", "execucao", "debate", "juiz", "auditoria", "consolidacao"];
const NOME_FASE = {
  plano: "plano", pesquisa: "pesquisa", execucao: "execução", tribunal: "tribunal",
  debate: "debate", juiz: "juiz", auditoria: "auditoria", consolidacao: "memória",
};

$("#btnVoltar").onclick = () => { fecharSSE(); S.sid = null; irPara("sessoes"); };
$("#btnCancelar").onclick = async () => {
  if (!S.sid) return;
  await api(`/api/sessoes/${S.sid}/cancelar`, { metodo: "POST" });
  toast("sessão cancelada");
};
$("#btnRetomar").onclick = async () => {
  if (!S.sid) return;
  await api(`/api/sessoes/${S.sid}/retomar`, { metodo: "POST" });
  toast("sessão retomada");
  conectarSSE(S.det?.eventos_total || 0);
};
$("#btnBaixar").onclick = () => baixarSessao();

function fecharSSE() {
  if (S.es) { S.es.close(); S.es = null; }
  S.live = {};
  S.logEventos = [];
  $("#logConselho").innerHTML = "";
}

async function abrirSessao(sid) {
  S.sid = sid;
  S.filtroClaims = "todas";
  fecharSSE();
  irPara("sessao");
  await atualizarDetalhe(true);
  conectarSSE(S.det.eventos_total);
}

async function atualizarDetalhe(inicial = false) {
  if (!S.sid) return;
  try {
    S.det = await api(`/api/sessoes/${S.sid}`);
  } catch { return; }
  const d = S.det;
  if (!d || !d.sessao) return;
  $("#sessaoPergunta").textContent = d.sessao.pergunta;
  $("#sessaoBadges").innerHTML = [
    `<span class="badge ${d.sessao.estado}">${d.sessao.estado}</span>`,
    `<span class="badge">${esc(d.sessao.dominio)}</span>`,
    d.sessao.demo ? `<span class="badge demo">demo</span>` : "",
    `<span class="badge">${d.agentes.length} agentes</span>`,
  ].join("");
  $("#btnRetomar").hidden = !["interrompida", "falhou", "falhou_por_provedor"].includes(d.sessao.estado);
  renderOrcamento();
  renderFases();
  renderPlano();
  renderAgentes();
  renderClaims();
  renderConflitos();
  renderBecos();
  renderArtefatos();
  renderArquivos();
  renderFinal();
  renderFontes();
  renderLog();
  if (inicial) window.scrollTo({ top: 0 });
}

function renderOrcamento() {
  const s = S.det.sessao, o = s.orcamento || {}, c = s.consumo || {};
  const pctT = o.tokens ? Math.min(100, (100 * (c.tokens || 0)) / o.tokens) : 0;
  const pctC = o.chamadas ? Math.min(100, (100 * (c.chamadas || 0)) / o.chamadas) : 0;
  const pct = Math.max(pctT, pctC);
  $("#orcFill").style.width = pct + "%";
  $("#orcFill").className = "bo-fill" + (pct > 78 ? " alerta" : "");
  $("#orcTxt").textContent = `${c.tokens || 0}/${o.tokens || "?"} tokens · ${c.chamadas || 0}/${o.chamadas || "?"} chamadas`;
  const dur = Math.round(o.segundos || 0);
  $("#orcTempo").textContent = `${fmtSeg(c.segundos || 0)} / ${fmtSeg(dur)}`;
}

function fmtSeg(v) {
  v = Math.max(0, Math.round(v || 0));
  return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}`;
}

function renderFases() {
  const ck = S.det.sessao.checkpoint || {};
  const atual = S.det.sessao.fase || "";
  const box = $("#fases");
  box.innerHTML = FASES.map((f) => {
    const feito = !!ck[f];
    const ativa = atual === f || (atual === "tribunal" && f === "execucao");
    const cls = ativa ? "ativa" : feito ? "feita" : "";
    return `<div class="fase ${cls}"><div class="nome">${NOME_FASE[f]}</div><div class="st">${ativa ? "rodando" : feito ? "feito" : "—"}</div></div>`;
  }).join("");
}

function renderPlano() {
  const meta = S.det.sessao.meta_json || {};
  const plano = meta.plano;
  const card = $("#cardPlano");
  if (!plano) { card.hidden = true; return; }
  card.hidden = false;
  $("#planoEstrategia").textContent = plano.estrategia || "";
  const porId = Object.fromEntries(S.det.agentes.map((a) => [a.id, a.nome]));
  $("#listaTasks").innerHTML = (plano.tarefas || [])
    .map((t) => `<div class="task"><span class="quem">${esc(porId[t.agente] || t.agente || "?")}</span><span>${esc(t.tarefa || "")}</span></div>`)
    .join("");
  $("#listaCriterios").innerHTML = (plano.criterios || []).length
    ? `<b>critérios:</b><ul>${plano.criterios.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>`
    : "";
  $("#planoPor").textContent = plano.autor ? `por ${porId[plano.autor] || plano.autor}` : "";
}

function renderAgentes() {
  const d = S.det;
  $("#agentesContagem").textContent = `${d.agentes.length}`;
  const porId = Object.fromEntries(d.agentes.map((a) => [a.id, a]));
  $("#agentesCards").innerHTML = d.agentes
    .map((a) => {
      const live = S.live[a.id] || "";
      const pensando = S.pensando[a.id];
      const cls = pensando ? "trabalhando" : "";
      return `<div class="agente ${cls}" data-aid="${a.id}">
        <div class="agente-topo">
          <div>
            <div class="agente-nome">${esc(a.nome)}</div>
            <div class="agente-modelo">${esc(a.provedor)} · ${esc(a.modelo)} · ${esc(a.papel)}</div>
          </div>
          ${pensando ? `<span class="badge rodando">${esc(pensando)}</span>` : ""}
        </div>
        <div class="agente-tarefa">${esc(a.tarefa || "")}</div>
        ${live ? `<div class="agente-live">${esc(live.slice(-600))}</div>` : ""}
      </div>`;
    })
    .join("");
  const faltando = (d.agentes || []).filter((a) => !porId[a.id]);
}

function renderClaims() {
  const todos = S.det.claims || [];
  const lista = S.filtroClaims === "todas" ? todos : todos.filter((c) => c.status === S.filtroClaims);
  const conta = (st) => todos.filter((c) => c.status === st).length;
  $("#claimsContagem").textContent = `${conta("confirmada")} ok · ${conta("proposta")} prop · ${conta("refutada")} ref · ${todos.length} total`;
  if (!lista.length) {
    $("#listaClaims").innerHTML = `<div class="dim" style="font-size:.82rem">nada aqui ainda</div>`;
    return;
  }
  const porId = Object.fromEntries(S.det.agentes.map((a) => [a.id, a.nome]));
  $("#listaClaims").innerHTML = lista
    .map((c) => `<div class="claim ${c.status}">
      <div class="quem">${esc((porId[c.autor] || c.autor || "").split("·")[0])}</div>
      <div>${esc(c.texto)}${c.fonte ? `<div class="fonte">fonte: ${esc(String(c.fonte).slice(0, 90))}</div>` : ""}</div>
      <div class="cf">${esc(c.status)}<br>${esc(c.confianca)}</div>
    </div>`)
    .join("");
}

$$("#tabsClaims .pill").forEach((b) => {
  b.onclick = () => {
    $$("#tabsClaims .pill").forEach((x) => x.classList.remove("on"));
    b.classList.add("on");
    S.filtroClaims = b.dataset.f;
    if (S.det) renderClaims();
  };
});

function renderConflitos() {
  const k = S.det.conflitos || [];
  const card = $("#cardConflitos");
  if (!k.length) { card.hidden = true; return; }
  card.hidden = false;
  const porId = {};
  (S.det.claims || []).forEach((c) => (porId[c.id] = c));
  $("#listaConflitos").innerHTML = k
    .map((c) => {
      const a = porId[c.claim_a]?.texto || c.claim_a;
      const b = porId[c.claim_b]?.texto || c.claim_b;
      const v = c.veredito || "em julgamento";
      return `<div class="conflito">
        <div class="par"><b>A.</b> ${esc(a)}</div>
        <div class="par"><b>B.</b> ${esc(b)}</div>
        <div style="display:flex;gap:10px;align-items:center;margin-top:8px">
          <span class="veredito ${esc(c.veredito)}">${esc(v)}</span>
          <span class="dim">${esc(c.justificativa || "")}</span>
        </div>
      </div>`;
    })
    .join("");
}

function renderBecos() {
  const b = S.det.becos || [];
  const card = $("#cardBecos");
  if (!b.length) { card.hidden = true; return; }
  card.hidden = false;
  $("#listaBecos").innerHTML = b.map((x) => `<div class="beco">${esc(x.texto || x.descricao || "")}</div>`).join("");
}

function renderArtefatos() {
  const arts = S.det.artefatos || [];
  $("#artefatosContagem").textContent = `${arts.length}`;
  const porId = Object.fromEntries(S.det.agentes.map((a) => [a.id, a.nome]));
  const ordem = ["entrega", "correio", "critica", "revisao", "final"];
  const ordenados = arts.slice().sort((a, b) => ordem.indexOf(a.etapa) - ordem.indexOf(b.etapa) || a.criado_em - b.criado_em);
  $("#listaArtefatos").innerHTML = ordenados
    .map(
      (a) => `<details class="artefato">
        <summary><span class="et">${esc(a.etapa)}</span> <span>${esc(a.titulo || "")}</span>
          ${a.autor ? `<span class="dim">por ${esc(porId[a.autor] || a.autor)}</span>` : ""}</summary>
        <div class="corpo markdown">${md(a.conteudo || "")}</div>
      </details>`
    )
    .join("");
}

function renderArquivos() {
  const lista = (S.det && S.det.arquivos) || [];
  const card = $("#cardArquivos");
  if (!lista.length) { card.hidden = true; return; }
  card.hidden = false;
  $("#arquivosInfo").textContent = `${lista.length} arquivo(s) no seu disco`;
  $("#listaArquivos").innerHTML = lista
    .map((a) => {
      const base = `/api/sessoes/${S.sid}/arquivos/${encodeURIComponent(a.nome)}`;
      const ver = a.url_inline || `/preview/${S.sid}/${encodeURIComponent(a.nome)}`;
      return `<div class="arquivo">
        <div>
          <div class="nome">${esc(a.nome)}</div>
          <div class="tam">${(a.bytes / 1024).toFixed(1)} KB</div>
        </div>
        <div class="btns">
          ${a.preview ? `<button class="btn" data-ver="${esc(ver)}">ver aqui</button>` : ""}
          <button class="btn" data-abrir="${esc(ver)}">abrir</button>
          <a class="btn ghost" href="${esc(base)}" download="${esc(a.nome)}">baixar</a>
        </div>
      </div>`;
    })
    .join("");
  const primeiro = lista.find((a) => a.preview);
  $("#previaEmbed")?.remove();
  if (primeiro) {
    const wrap = document.createElement("div");
    wrap.id = "previaEmbed";
    wrap.className = "previa";
    wrap.innerHTML = `<div class="previa-topo"><span>prévia — ${esc(primeiro.nome)}</span>
      <button class="btn ghost" id="btnFecharPrevia">fechar</button></div>
      <iframe sandbox="allow-scripts allow-pointer-lock" title="prévia do arquivo gerado"
              src="/preview/${S.sid}/${encodeURIComponent(primeiro.nome)}"></iframe>`;
    $("#listaArquivos").after(wrap);
    $("#btnFecharPrevia").onclick = () => wrap.remove();
  }
  $$("#listaArquivos [data-ver]").forEach((b) => {
    b.onclick = () => {
      const w = $("#previaEmbed");
      if (w) w.querySelector("iframe").src = b.dataset.ver;
    };
  });
  $$("#listaArquivos [data-abrir]").forEach((b) => {
    b.onclick = () => window.open(b.dataset.abrir + "?inline=1", "_blank");
  });
  $("#pastaSaidas").textContent = S.det.pasta_saidas ? `pasta: ${S.det.pasta_saidas}` : "";
}

function renderFinal() {
  const s = S.det.sessao;
  const meta = s.meta_json || {};
  const card = $("#cardFinal");
  if (!s.final) { card.hidden = true; return; }
  card.hidden = false;
  $("#finalJuiz").textContent = meta.juiz ? `juiz: ${meta.juiz}` : "";
  const antes = $("#finalCorpo");
  if (meta.fallback && !$("#cardFinal .aviso-final")) {
    const box = document.createElement("div");
    box.className = "aviso-final";
    box.innerHTML = `<b>O juiz não respondeu.</b> Esta resposta foi montada com as entregas do conselho
      (sem consolidação final). Motivo: ${esc(meta.motivo_fallback || "provedor não devolveu texto")}.
      Vale como rascunho — confira antes de usar.`;
    antes.parentNode.insertBefore(box, antes);
  }
  const conf = Number(meta.confianca || meta.juiz?.confianca || 0);
  $("#confBar").innerHTML = conf
    ? `<span>confiança ${conf}%</span><div class="track"><div class="fill" style="width:${Math.min(100, conf)}%"></div></div>`
    : "";
  $("#cardFinal").querySelectorAll(".aviso-final").forEach((n) => n.remove());
  $("#finalCorpo").innerHTML = md(s.final);
  const blocos = [];
  const add = (t, arr) => { if (arr && arr.length) blocos.push(`<div class="meta-bloco"><div class="t">${t}</div><ul>${arr.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`); };
  add("concordâncias", meta.concordancias);
  add("discordâncias", meta.discordancias);
  add("lacunas", meta.lacunas);
  add("próximos passos", meta.proximos_passos);
  $("#metaGrid").innerHTML = blocos.join("");
  $("#painelFalha")?.remove();
  if (s.estado === "falhou_por_provedor") {
    const p = document.createElement("div");
    p.id = "painelFalha"; p.className = "aviso-final"; p.setAttribute("role", "alert");
    p.innerHTML = `<b>Nenhuma IA respondeu.</b> Confira suas chaves e a internet, teste e depois use "retomar". O guia está em docs/COMO-USAR.md.
      <ul>${(meta.diagnostico || []).slice(-8).map((f) => `<li>${esc(f.provedor)} (${esc(f.modelo)}), ${esc(f.fase)}: <code>${esc(f.motivo)}</code></li>`).join("")}</ul>
      <button class="btn primario">Testar de verdade</button> <button class="btn">Salvar diagnóstico (.md)</button>`;
    const [testar, salvar] = p.querySelectorAll("button");
    testar.onclick = () => { $('[data-view="saude"].nav-item').click(); $("#btnTestarModelos").click(); };
    salvar.onclick = () => $("#btnBaixar").click();
    $("#finalCorpo").before(p);
  }
  const aud = meta.auditoria;
  if (aud && !meta.fallback) {
    $("#cardAuditoria").hidden = false;
    $("#auditoriaCorpo").innerHTML = `
      <div class="kv"><span class="k">status</span><span class="v ${aud.ok ? "bom" : "ruim"}">${aud.ok ? "aprovado" : "revisado"}</span></div>
      <div class="kv"><span class="k">nota</span><span class="v">${aud.nota ?? "—"}</span></div>
      <div class="kv"><span class="k">por</span><span class="v">${esc(aud.por || "—")}</span></div>
      ${(aud.problemas || []).length ? `<div class="meta-bloco" style="margin-top:10px"><div class="t">problemas</div><ul>${aud.problemas.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></div>` : ""}`;
  } else {
    $("#cardAuditoria").hidden = true;
  }
}

function renderFontes() {
  const fs = S.det.sources || [];
  const card = $("#cardFontes");
  if (!fs.length) { card.hidden = true; return; }
  card.hidden = false;
  $("#listaFontes").innerHTML = fs
    .map((f) => `<div class="fonte-item">
      <span class="qual">${f.confiab}%</span>
      <a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.titulo || f.url)}</a>
    </div>`)
    .join("");
}

function renderLog() {
  const box = $("#logConselho");
  box.innerHTML = S.logEventos
    .slice(-140)
    .map((e) => `<div class="l ${e.cls || ""}"><span class="ts">${e.ts}</span><span class="ty">${esc(e.tipo)}</span><span>${esc(e.txt || "")}</span></div>`)
    .join("");
}

function logar(tipo, txt, cls = "") {
  const ts = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  S.logEventos.push({ ts, tipo, txt, cls });
  if (S.logEventos.length > 300) S.logEventos = S.logEventos.slice(-300);
  const box = $("#logConselho");
  const el = document.createElement("div");
  el.className = "l " + cls;
  el.innerHTML = `<span class="ts">${ts}</span><span class="ty">${esc(tipo)}</span><span>${esc(txt || "")}</span>`;
  box.prepend(el);
  while (box.children.length > 140) box.lastChild.remove();
}

// ------------------------------------------------------------- SSE
let agendarAtualizacao = null;
function marcarAtualizacao() {
  if (agendarAtualizacao) return;
  agendarAtualizacao = setTimeout(() => {
    agendarAtualizacao = null;
    atualizarDetalhe();
  }, 800);
}

function conectarSSE(desde = 0) {
  fecharSSE();
  if (!S.sid) return;
  const url = `/api/sessoes/${S.sid}/stream?t=${encodeURIComponent(S.token)}&desde=${desde}`;
  const es = new EventSource(url);
  S.es = es;
  es.onmessage = (ev) => {
    let e;
    try { e = JSON.parse(ev.data); } catch { return; }
    if (e.seq) {
      if (S.ultimoSeq && e.seq <= S.ultimoSeq) return; // reconexão não repete o que já foi visto
      S.ultimoSeq = e.seq;
    }
    tratarEvento(e);
  };
  es.onerror = () => {
    // reconecta uma vez; o navegador já tenta sozinho
    if (S.det && ["concluida", "falhou", "abortada", "falhou_por_provedor"].includes(S.det.sessao.estado)) {
      es.close();
    }
  };
}

function tratarEvento(e) {
  switch (e.type) {
    case "fase_inicio":
      logar("fase", `${NOME_FASE[e.fase] || e.fase} começou`);
      marcarAtualizacao();
      break;
    case "fase_fim":
      logar("fase", `${NOME_FASE[e.fase] || e.fase} concluída`, "ok");
      marcarAtualizacao();
      break;
    case "chamada":
      S.pensando[e.agente] = e.papel || "";
      logar("chamada", `${e.nome || e.agente} · ${e.papel || ""}`);
      renderAgentes();
      break;
    case "delta": {
      if (!e.agente) break;
      S.live[e.agente] = (S.live[e.agente] || "") + (e.texto || "");
      const el = $(`.agente[data-aid="${e.agente}"] .agente-live`);
      if (el) el.textContent = S.live[e.agente].slice(-600);
      break;
    }
    case "entrega_recebida":
      delete S.pensando[e.agente];
      logar("entrega", `${e.nome} entregou ${e.claims} claims`, "ok");
      marcarAtualizacao();
      break;
    case "plano_criado":
      logar("plano", "plano do conselho definido", "ok");
      marcarAtualizacao();
      break;
    case "pesquisa_inicio":
      logar("pesquisa", `buscando: ${(e.consultas || []).join(" · ")}`);
      break;
    case "pesquisa_fim":
      logar("pesquisa", e.ok ? `${(e.fontes || []).length} fontes` : `sem pesquisa: ${e.nota || ""}`, e.ok ? "ok" : "");
      marcarAtualizacao();
      break;
    case "conflitos_abertos":
      logar("tribunal", `${e.quantidade} contradição(ões) detectada(s)`, "aviso");
      marcarAtualizacao();
      break;
    case "tribunal_inicio":
      logar("tribunal", "aberto o julgamento de um conflito");
      break;
    case "veredito":
      logar("veredito", `${e.veredito}: ${(e.justificativa || "").slice(0, 90)}`, "ok");
      marcarAtualizacao();
      break;
    case "tribunal":
      if (e.msg) logar("tribunal", e.msg);
      marcarAtualizacao();
      break;
    case "critica":
      logar("crítica", `${e.nome} deu nota ${e.nota}`, "aviso");
      marcarAtualizacao();
      break;
    case "revisao":
      logar("revisão", `${e.nome} revisou`, "ok");
      marcarAtualizacao();
      break;
    case "juiz_resposta":
      logar("juiz", `${e.juiz} fechou a resposta`, "ok");
      marcarAtualizacao();
      break;
    case "auditoria":
      logar("auditoria", e.ok ? `aprovado (nota ${e.nota})` : `reescrevendo: ${(e.problemas || []).join("; ")}`, e.ok ? "ok" : "erro");
      marcarAtualizacao();
      break;
    case "consolidacao":
      logar("memória", e.amnesia ? "modo amnésia" : `${(e.licoes || []).length} lições propostas`, "ok");
      marcarAtualizacao();
      break;
    case "memoria_proposta":
      logar("memória", `${(e.licoes || []).length} lições gravadas`, "ok");
      break;
    case "mensagem":
      logar("correio", `${e.de} → ${e.para || "*"}: ${String(e.texto || "").slice(0, 70)}`);
      break;
    case "tool_proposta":
      logar("scout", `ferramenta ${e.instalada ? "instalada" : "proposta"}: ${e.nome || ""}`, "aviso");
      break;
    case "sessao_concluida":
      logar("fim", "conselho concluiu", "ok");
      toast("Conselho concluiu — resposta pronta.");
      atualizarDetalhe();
      break;
    case "sessao_abortada":
      logar("fim", "sessão cancelada", "erro");
      atualizarDetalhe();
      break;
    case "sessao_interrompida":
      logar("fim", "sessão interrompida (pode retomar)", "erro");
      atualizarDetalhe();
      break;
    case "arquivos_salvos":
      logar("arquivos", `${(e.arquivos || []).length} arquivo(s) gravados`, "ok");
      toast(`Arquivos salvos: ${(e.arquivos || []).join(", ")}`);
      marcarAtualizacao();
      break;
    case "juiz_falhou":
      logar("juiz", `falhou: ${e.motivo || ""}`, "erro");
      toast(`O juiz não respondeu (${esc(e.motivo || "sem texto")}). Montei a resposta com as entregas.`, "erro");
      marcarAtualizacao();
      break;
    case "erro":
      logar("erro", e.msg || "", "erro");
      break;
    case "aviso":
      logar("aviso", e.msg || "");
      break;
    case "fim":
      if (S.es) S.es.close();
      atualizarDetalhe();
      break;
    case "envelope_invalido":
      logar("formato", `resposta fora do formato: ${e.motivo || ""}`);
      break;
    default:
      break;
  }
}

// ------------------------------------------------------------- download
function baixarSessao() {
  if (!S.det) return;
  const s = S.det.sessao, m = s.meta_json || {};
  const L = [];
  L.push(`# ${s.pergunta}`, "", `- domínio: ${s.dominio}`, `- estado: ${s.estado}`, `- data: ${new Date(s.criado_em * 1000).toLocaleString("pt-BR")}`, "");
  if (s.final) L.push("## Resposta do conselho", "", s.final, "");
  if (m.confianca) L.push(`**Confiança:** ${m.confianca}%`, "");
  for (const k of ["concordancias", "discordancias", "lacunas", "proximos_passos"]) {
    if ((m[k] || []).length) L.push(`**${k.replace("_", " ")}**`, ...m[k].map((x) => `- ${x}`), "");
  }
  if ((S.det.conflitos || []).length) {
    L.push("## Conflitos julgados", "");
    const byId = Object.fromEntries((S.det.claims || []).map((c) => [c.id, c.texto]));
    S.det.conflitos.forEach((c) => {
      L.push(`- **${c.veredito}** — A: ${byId[c.claim_a] || ""} / B: ${byId[c.claim_b] || ""}`);
      if (c.justificativa) L.push(`  - ${c.justificativa}`);
    });
    L.push("");
  }
  if ((S.det.sources || []).length) {
    L.push("## Fontes", "", ...S.det.sources.map((f) => `- [${f.titulo || f.url}](${f.url})`), "");
  }
  const problemas = (S.logEventos || []).filter((e) => e.cls === "erro" || /aviso|falhou|erro/i.test(e.tipo));
  if (problemas.length) {
    L.push("## Diagnóstico da sessão", "");
    problemas.slice(-12).forEach((e) => L.push(`- \`${e.tipo}\` ${e.txt}`));
    L.push("");
  }
  if ((S.det.arquivos || []).length) {
    L.push("## Arquivos gerados", "", ...S.det.arquivos.map((a) => `- ${a.nome} (${(a.bytes / 1024).toFixed(1)} KB) — ${S.det.pasta_saidas}`), "");
  }
  L.push("---", `gerado por SuperAgente 2 · ${new Date().toLocaleString("pt-BR")}`);
  const blob = new Blob([L.join("\n")], { type: "text/markdown;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `conselho-${s.id}.md`;
  a.click();
  URL.revokeObjectURL(a.href);
}

// ------------------------------------------------------------- ferramentas
async function carregarFerramentas() {
  try {
    const st = await api("/api/ferramentas");
    $("#scoutEstado").innerHTML = [
      ["modo", st.ensaio ? "ensaio" : "real"],
      ["docker", st.docker ? "ok" : "ausente"],
      ["congelado", st.congelado ? "SIM" : "não"],
      ["plugins", `${(st.tools || []).length}`],
      ["espaço plugins", `${Math.round(st.tools_mb || 0)} MB`],
      ["disco livre", `${Math.round(st.disco_livre_mb || 0)} MB`],
    ]
      .map(([k, v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`)
      .join("");
    $("#btnCongelar").textContent = st.congelado ? "✅ descongelar Scout" : "⛔ CONGELAR Scout";
    const tools = st.tools || [];
    if (!tools.length) {
      $("#listaTools").innerHTML = `<div class="card dim">Nenhum plugin instalado. O Scout propõe uma ferramenta quando o conselho declara falta de capacidade — ou proponha você abaixo.</div>`;
      return;
    }
    $("#listaTools").innerHTML = tools
      .map((t) => {
        let caps = [], ficha = {};
        try { caps = JSON.parse(t.capacidades || "[]"); } catch {}
        try { ficha = JSON.parse(t.ficha || "{}"); } catch {}
        const ico = { oficial: "🟢", observacao: "🟡", quarentena: "🟠", aposentada: "⚫", recusada: "🔴" }[t.estado] || "⚪";
        return `<div class="tool ${t.estado}">
          <h4><span>${esc(t.nome)}</span><span class="badge">${ico} ${esc(t.estado)}</span></h4>
          <div class="repo">${esc(t.repo || "")}${t.licenca ? " · " + esc(t.licenca) : ""}</div>
          <div class="ficha">
            ${caps.length ? `<div class="r">capacidades: ${caps.map(esc).join(", ")}</div>` : ""}
            ${ficha.stars ? `<div class="r">${ficha.stars} estrelas · ${ficha.arquivado ? "arquivado ⚠" : "ativo"}</div>` : ""}
            ${ficha.postinstall ? `<div class="r">postinstall: ${esc(ficha.postinstall)}</div>` : ""}
            ${ficha.avisos && ficha.avisos.length ? `<div class="r">${ficha.avisos.map(esc).join(" · ")}</div>` : ""}
            <div class="r">testes ${t.testes_ok}/${t.testes_total} · usos ${t.usos_ok} ok / ${t.usos_falha} falhas</div>
          </div>
          <div class="acoes">
            ${t.estado !== "oficial" ? `<button class="btn" data-tool="${t.id}" data-est="oficial">promover</button>` : ""}
            ${t.estado !== "observacao" ? `<button class="btn ghost" data-tool="${t.id}" data-est="observacao">observação</button>` : ""}
            ${t.estado !== "aposentada" ? `<button class="btn perigo" data-tool="${t.id}" data-est="aposentada">aposentar</button>` : ""}
          </div>
        </div>`;
      })
      .join("");
    $$("#listaTools [data-tool]").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/ferramentas/${b.dataset.tool}/estado`, { metodo: "POST", corpo: { estado: b.dataset.est } });
        toast("estado atualizado");
        carregarFerramentas();
      };
    });
  } catch { /* avisado */ }
}

$("#btnCongelar").onclick = async () => {
  const st = await api("/api/ferramentas");
  await api("/api/scout/congelar", { metodo: "POST", corpo: { on: !st.congelado } });
  toast(!st.congelado ? "Scout congelado: nada será instalado" : "Scout liberado");
  carregarFerramentas();
};

$("#btnScoutPropor").onclick = async () => {
  const cap = $("#scoutCapacidade").value.trim();
  if (!cap) return toast("diga a capacidade", "erro");
  const btn = $("#btnScoutPropor");
  btn.disabled = true;
  btn.textContent = "caçando…";
  try {
    const r = await api("/api/scout/propor", { metodo: "POST", corpo: { capacidade: cap } });
    if (r.ok) toast(`Ferramenta <b>${esc(r.nome || "")}</b> ${r.instalada ? "instalada" : "proposta"}.`);
    else toast(`Sem instalação: ${esc(r.status || r.motivo || "sem candidato aprovado")}`, "aviso");
    carregarFerramentas();
  } finally {
    btn.disabled = false;
    btn.textContent = "propor ferramenta";
  }
};

// ------------------------------------------------------------- memória
const NOME_MEM = { provisorias: "provisórias", estaveis: "estáveis", arquivadas: "arquivadas", revogadas: "revogadas" };
async function carregarMemoria() {
  try {
    const m = await api("/api/memoria");
    S.mem = m;
    const aba = S.tabMemoria;
    const lista = m[aba] || [];
    $("#memResumo").textContent = `${m.provisorias.length} provisórias · ${m.estaveis.length} estáveis · ${m.arquivadas.length} arquivadas`;
    $("#listaMemoria").innerHTML = lista.length
      ? lista
          .map(
            (x) => `<div class="memoria ${x.estado}">
              <div class="tipo">${esc(x.tipo)}<br><span class="dim">${esc(x.dominio)}</span></div>
              <div>
                <div class="texto">${esc(x.texto)}</div>
                <div class="sub2">confiança ${esc(x.confianca)} · usos ${x.usos} · acertos ${x.acertos}</div>
              </div>
              <div class="acoes">
                ${x.estado !== "estavel" ? `<button class="btn" data-mem="${x.id}" data-est="estavel">estável</button>` : ""}
                ${x.estado !== "arquivada" ? `<button class="btn ghost" data-mem="${x.id}" data-est="arquivada">arquivar</button>` : ""}
                ${x.estado !== "revogada" ? `<button class="btn perigo" data-mem="${x.id}" data-est="revogada">revogar</button>` : ""}
              </div>
            </div>`
          )
          .join("")
      : `<div class="dim">nada em ${NOME_MEM[aba]}.</div>`;
    $$("#listaMemoria [data-mem]").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/memoria/${b.dataset.mem}/estado`, { metodo: "POST", corpo: { estado: b.dataset.est } });
        carregarMemoria();
      };
    });
  } catch { /* avisado */ }
}
$$("#tabsMemoria .pill").forEach((b) => {
  b.onclick = () => {
    $$("#tabsMemoria .pill").forEach((x) => x.classList.remove("on"));
    b.classList.add("on");
    S.tabMemoria = b.dataset.f;
    carregarMemoria();
  };
});
$("#btnManutencao").onclick = async () => {
  const r = await api("/api/memoria/manutencao", { metodo: "POST" });
  toast(`manutenção: ${r.promovidas || 0} promovidas · ${r.limitadas || 0} limitadas · ${r.arquivadas || 0} arquivadas`);
  carregarMemoria();
};
$("#btnRegressao").onclick = async () => {
  toast("rodando A/B da memória…");
  try {
    const r = await api("/api/memoria/regressao", { metodo: "POST" });
    if (r.ok === false) return toast(r.motivo || "sem lições para testar", "aviso");
    toast(`com memória ${r.com_memoria} × sem memória ${r.sem_memoria} → <b>${esc(r.veredito)}</b>` +
      (r.revogadas ? ` · ${r.revogadas} revogadas` : ""), r.revogadas ? "aviso" : "");
    carregarMemoria();
    carregarSaude();
  } catch { /* avisado */ }
};

// ------------------------------------------------------------- reputação
async function carregarReputacao() {
  try {
    const r = await api("/api/reputacao");
    const lista = r.reputacao || [];
    if (!lista.length) {
      $("#tabelaReputacao").innerHTML = `<div class="dim">Ainda sem histórico. A reputação nasce do que cada agente acerta nos seus problemas.</div>`;
      return;
    }
    $("#tabelaReputacao").innerHTML = `<table class="tab">
      <thead><tr><th>agente</th><th>papel</th><th>domínio</th><th>tarefas</th><th>acertos</th><th>brier</th></tr></thead>
      <tbody>${lista
        .map(
          (x) => `<tr>
            <td class="nome">${esc(x.agente)}</td>
            <td>${esc(x.papel || "")}</td>
            <td>${esc(x.dominio || "")}</td>
            <td class="num">${x.tarefas}</td>
            <td class="num">${x.taxa != null ? (x.taxa * 100).toFixed(0) + "%" : "—"}</td>
            <td class="num ${x.brier != null ? (x.brier < 0.25 ? "bom" : x.brier > 0.4 ? "ruim" : "") : ""}">${x.brier ?? "—"}</td>
          </tr>`
        )
        .join("")}</tbody></table>`;
  } catch { /* avisado */ }
}

// ------------------------------------------------------------- saúde
async function carregarSaude() {
  try {
    const s = await api("/api/saude");
    const kv = (k, v, cls = "") => `<div class="kv"><span class="k">${k}</span><span class="v ${cls}">${v}</span></div>`;
    $("#saudeAmbiente").innerHTML =
      kv("modo", s.demo ? "demo (sem chaves)" : "real") +
      kv("provedores ok", (s.usaveis || []).join(", ") || "nenhum") +
      kv("docker", s.docker ? "ok" : "ausente") +
      kv("scout", s.ensaio ? "ensaio" : "real") +
      kv("banco", `${(s.db_mb || 0).toFixed(2)} MB`) +
      kv("plugins", `${Math.round(s.tools_mb || 0)} MB / ${Math.round(s.disco_livre_mb || 0)} MB livres`) +
      kv("fila", s.fila?.rodando ? `rodando ${s.fila.segundos_no_job}s` : `${s.fila?.na_fila || 0} na fila`);
    const b = s.benchs || [];
    $("#saudeBench").innerHTML = b.length
      ? `<table class="tab"><thead><tr><th>data</th><th>versão</th><th>com memória</th><th>sem memória</th></tr></thead><tbody>${b
          .map((x) => {
            const r = x.resultado || {};
            return `<tr><td class="num">${new Date(x.ts * 1000).toLocaleDateString("pt-BR")}</td><td>${esc(x.rotulo || x.versao || "")}</td><td class="num">${(r.com ?? "—")}</td><td class="num">${(r.sem ?? "—")}</td></tr>`;
          })
          .join("")}</tbody></table>`
      : `<div class="dim">Nenhum benchmark rodado. Rode em Memória → "testar regressão".</div>`;

    const prov = await api("/api/providers");
    $("#listaProviders").innerHTML = prov.providers
      .map(
        (p) => `<div class="provider">
          <div class="provider-topo">
            <div>
              <div class="provider-nome">${esc(p.name)} ${p.configured ? '<span class="badge concluida">ligado</span>' : ""}</div>
              <div class="provider-nota">${esc(p.free_note || "")}${p.requires_key ? (p.reachable ? " · alcançável" : p.probe_error ? " · " + esc(p.probe_error) : "") : " · sem chave"}</div>
            </div>
            <div class="dim">${p.keys} chave(s) · ${p.models.length} modelos</div>
          </div>
          ${
            p.requires_key
              ? `<div class="provider-chaves">
                   <input id="k_${p.slug}" placeholder="cole as chaves (vírgula separa várias)" />
                   <button class="btn" data-prov="${p.slug}">salvar</button>
                 </div>`
              : ""
          }
        </div>`
      )
      .join("");
    $$("#listaProviders [data-prov]").forEach((b) => {
      b.onclick = async () => {
        const slug = b.dataset.prov;
        const raw = ($(`#k_${slug}`).value || "").trim();
        const chaves = raw.split(/[,\s]+/).filter((x) => x.length >= 8);
        const r = await api("/api/chaves", { metodo: "POST", corpo: { provider: slug, keys: chaves, persist: true } });
        toast(r.usaveis.length ? `ligado: ${r.usaveis.join(", ")}` : "chaves salvas, mas nenhum teste passou ainda");
        carregarSaude();
        carregarEstado();
      };
    });
  } catch { /* avisado */ }
}

$("#btnTestarModelos").onclick = async () => {
  const box = $("#resultadoTeste");
  const btn = $("#btnTestarModelos");
  btn.disabled = true;
  box.innerHTML = `<div class="dim">chamando cada provedor de verdade… (pode levar ~30s)</div>`;
  try {
    const r = await api("/api/testar", { metodo: "POST", corpo: {} });
    const lista = r.resultados || [];
    if (!lista.length) {
      box.innerHTML = `<div class="dim">nenhum provedor com chave configurada. Cole uma chave acima.</div>`;
      return;
    }
    box.innerHTML = lista
      .map(
        (x) => `<div class="teste-linha ${x.ok ? "ok" : "falha"}">
          <span>${esc(x.provider)}</span>
          <span>${x.ok ? `✅ respondeu: ${esc(x.texto || "(vazio)")} · ${x.tokens} tokens` : `❌ ${esc(x.erro || "sem resposta")}`}</span>
        </div>`
      )
      .join("");
  } catch (e) {
    box.innerHTML = `<div class="teste-linha falha"><span>erro</span><span class="err">${esc(e.message)}</span></div>`;
  } finally {
    btn.disabled = false;
  }
};

$("#btnProbe").onclick = async () => {
  const r = await api("/api/saude/probe", { metodo: "POST" });
  toast(r.usaveis.length ? `ok: ${r.usaveis.join(", ")}` : "nenhum provedor respondeu (modo demo)", r.usaveis.length ? "" : "aviso");
  carregarSaude();
};

// ------------------------------------------------------------- atalhos
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && S.view === "sessao") $("#btnVoltar").click();
});

setInterval(() => {
  if (S.view === "sessao" && S.det) renderOrcamento();
}, 1000);

setInterval(() => {
  if (!S.token) return;
  carregarEstado().catch(() => {});
  if (S.view === "sessoes") carregarSessoes();
}, 15000);

boot();
