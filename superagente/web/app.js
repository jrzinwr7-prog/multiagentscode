/* =============================================================================
   SuperAgente — front-end sem build, sem dependências
   ============================================================================= */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const ui = {
  question: $("#question"),
  runBtn: $("#runBtn"),
  runHint: $("#runHint"),
  agentPills: $("#agentPills"),
  depthPills: $("#depthPills"),
  researchPills: $("#researchPills"),
  agentCount: $("#agentCount"),
  modeBadge: $("#modeBadge"),
  modeText: $("#modeText"),
  hero: $("#hero"),
  heroChips: $("#heroChips"),
  run: $("#run"),
  runQuestion: $("#runQuestion"),
  runBadges: $("#runBadges"),
  phases: $("#phases"),
  planCard: $("#planCard"),
  plannerName: $("#plannerName"),
  planStrategy: $("#planStrategy"),
  planTasks: $("#planTasks"),
  planCriteria: $("#planCriteria"),
  researchCard: $("#researchCard"),
  researchNote: $("#researchNote"),
  researchIcon: $("#researchIcon"),
  sources: $("#sources"),
  solveTitle: $("#solveTitle"),
  solveSub: $("#solveSub"),
  reviewTitle: $("#reviewTitle"),
  debateTitle: $("#debateTitle"),
  judgeWrap: $("#judgeWrap"),
  judgeBy: $("#judgeBy"),
  agentsGrid: $("#agentsGrid"),
  reviewGrid: $("#reviewGrid"),
  debateGrid: $("#debateGrid"),
  judgeGrid: $("#judgeGrid"),
  verifyBox: $("#verifyBox"),
  finalCard: $("#finalCard"),
  finalBody: $("#finalBody"),
  metaGrid: $("#metaGrid"),
  finalSources: $("#finalSources"),
  confidence: $("#confidence"),
  backstage: $("#backstage"),
  log: $("#log"),
  toasts: $("#toasts"),
  histList: $("#histList"),
  keysModal: $("#keysModal"),
  helpModal: $("#helpModal"),
  providers: $("#providers"),
};

const app = {
  runId: null,
  es: null,
  agents: {},
  cards: new Map(),
  options: { agents: 3, depth: "padrao", research: "auto" },
  maxAgents: 6,
  providers: [],
  demo: true,
  running: false,
  lastRun: null,
};

const PHASES = [
  ["plan", "Planejando"],
  ["research", "Pesquisando"],
  ["solve", "Executando"],
  ["review", "Revisando"],
  ["debate", "Debatendo"],
  ["judge", "Julgando"],
  ["verify", "Verificando"],
  ["revise", "Corrigindo"],
];

const ACCENTS = [
  "linear-gradient(135deg,#5eead4,#22d3ee)",
  "linear-gradient(135deg,#818cf8,#a78bfa)",
  "linear-gradient(135deg,#f472b6,#fb7185)",
  "linear-gradient(135deg,#a3e635,#34d399)",
  "linear-gradient(135deg,#fbbf24,#fb923c)",
  "linear-gradient(135deg,#38bdf8,#818cf8)",
];

/* ------------------------------------------------------------------ utils */
function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function inlineFmt(s) {
  let t = esc(s);
  t = t.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  t = t.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  t = t.replace(/__([^_\n]+)__/g, "<strong>$1</strong>");
  t = t.replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,;:!?]|$)/g, "$1<em>$2</em>");
  t = t.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
  t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  t = t.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g,
    '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>');
  return t;
}

function md(src) {
  if (!src) return "";
  const lines = String(src).replace(/\r/g, "").split("\n");
  const out = [];
  let i = 0;
  let listType = null;
  const closeList = () => { if (listType) { out.push(`</${listType}>`); listType = null; } };

  while (i < lines.length) {
    const line = lines[i];

    // bloco de código
    if (/^\s*```/.test(line)) {
      closeList();
      const lang = line.replace(/^\s*```/, "").trim();
      const buf = [];
      i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) { buf.push(lines[i]); i++; }
      i++;
      out.push(`<pre><code data-lang="${esc(lang)}">${esc(buf.join("\n"))}</code></pre>`);
      continue;
    }

    // tabela
    if (/\|/.test(line) && i + 1 < lines.length && /^\s*\|?[\s:\-|]+\|[\s:\-|]*$/.test(lines[i + 1])) {
      closeList();
      const head = line.split("|").map((c) => c.trim()).filter((c) => c !== "");
      const rows = [];
      i += 2;
      while (i < lines.length && /\|/.test(lines[i]) && lines[i].trim() !== "") {
        rows.push(lines[i].split("|").map((c) => c.trim()).filter((c, idx, arr) =>
          !((idx === 0 || idx === arr.length - 1) && c === "")));
        i++;
      }
      out.push("<table><thead><tr>" + head.map((h) => `<th>${inlineFmt(h)}</th>`).join("") +
        "</tr></thead><tbody>" +
        rows.map((r) => "<tr>" + r.map((c) => `<td>${inlineFmt(c)}</td>`).join("") + "</tr>").join("") +
        "</tbody></table>");
      continue;
    }

    // títulos
    const h = /^(#{1,6})\s+(.*)$/.exec(line);
    if (h) {
      closeList();
      const lvl = Math.min(h[1].length, 4);
      out.push(`<h${lvl}>${inlineFmt(h[2])}</h${lvl}>`);
      i++;
      continue;
    }

    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) { closeList(); out.push("<hr/>"); i++; continue; }

    // citação
    if (/^\s*>\s?/.test(line)) {
      closeList();
      const buf = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) { buf.push(lines[i].replace(/^\s*>\s?/, "")); i++; }
      out.push(`<blockquote>${inlineFmt(buf.join(" "))}</blockquote>`);
      continue;
    }

    // listas
    const ul = /^\s*[-*+]\s+(.*)$/.exec(line);
    const ol = /^\s*\d+[.)]\s+(.*)$/.exec(line);
    if (ul || ol) {
      const type = ul ? "ul" : "ol";
      if (listType !== type) { closeList(); out.push(`<${type}>`); listType = type; }
      out.push(`<li>${inlineFmt((ul || ol)[1])}</li>`);
      i++;
      continue;
    }

    if (line.trim() === "") { closeList(); i++; continue; }

    // parágrafo
    closeList();
    const buf = [];
    while (i < lines.length && lines[i].trim() !== "" &&
      !/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) && !/^#{1,6}\s/.test(lines[i]) &&
      !/^\s*```/.test(lines[i]) && !/^\s*>/.test(lines[i])) {
      buf.push(lines[i]);
      i++;
    }
    out.push(`<p>${inlineFmt(buf.join(" "))}</p>`);
  }
  closeList();
  return out.join("\n");
}

function toast(msg, level = "") {
  const el = document.createElement("div");
  el.className = `toast ${level}`;
  el.textContent = msg;
  ui.toasts.appendChild(el);
  setTimeout(() => {
    el.style.transition = "opacity .3s, transform .3s";
    el.style.opacity = "0";
    el.style.transform = "translateX(16px)";
    setTimeout(() => el.remove(), 320);
  }, 4600);
}

function logLine(msg, level = "") {
  const el = document.createElement("div");
  el.className = `log-item ${level}`;
  el.textContent = msg;
  ui.log.appendChild(el);
  ui.log.scrollTop = ui.log.scrollHeight;
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { const j = await res.json(); detail = j.detail || JSON.stringify(j); } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

/* ------------------------------------------------------------------ boot */
async function boot() {
  buildPills();
  bindEvents();
  try {
    const st = await api("/api/state");
    app.demo = st.demo;
    app.maxAgents = st.defaults.max_agents || 6;
    app.options.depth = st.defaults.depth || "padrao";
    app.options.research = st.defaults.research ? "auto" : "off";
    setAgents(Math.min(st.defaults.agents || 3, app.maxAgents));
    setPills(ui.depthPills, app.options.depth);
    setPills(ui.researchPills, app.options.research);
    paintMode(st.configured || []);
    renderHistory(st.history || []);
    renderDepths(st.depths || {});
  } catch (err) {
    toast(`Servidor indisponível: ${err.message}`, "err");
  }
  loadProviders();
}

function buildPills() {
  const box = ui.agentPills;
  box.innerHTML = "";
  for (let n = 2; n <= 6; n++) {
    const b = document.createElement("button");
    b.className = "pill";
    b.dataset.v = n;
    b.textContent = n;
    b.title = n === 2 ? "dupla" : n <= 4 ? "trio/quarteto" : "conselho grande";
    box.appendChild(b);
  }
  const depths = [["rapido", "Rápido"], ["padrao", "Padrão"], ["profundo", "Profundo"]];
  ui.depthPills.innerHTML = "";
  depths.forEach(([v, label]) => {
    const b = document.createElement("button");
    b.className = "pill";
    b.dataset.v = v;
    b.textContent = label;
    ui.depthPills.appendChild(b);
  });
}

function renderDepths(depths) {
  $$("#depthPills .pill").forEach((b) => {
    const d = depths[b.dataset.v];
    if (d) b.title = d.desc;
  });
}

function setPills(container, value) {
  $$(".pill", container).forEach((p) => p.classList.toggle("on", p.dataset.v === String(value)));
}

function setAgents(n) {
  app.options.agents = n;
  ui.agentCount.textContent = n;
  setPills(ui.agentPills, n);
}

function paintMode(configured) {
  const live = (configured || []).length > 0 && !app.demo;
  ui.modeBadge.classList.toggle("live", live);
  ui.modeBadge.classList.toggle("demo", !live);
  if (live) {
    ui.modeText.textContent = `${configured.length} API${configured.length > 1 ? "s" : ""} conectada${configured.length > 1 ? "s" : ""}`;
    ui.modeBadge.title = configured.join(", ");
  } else {
    ui.modeText.textContent = "modo demo · sem chaves";
    ui.modeBadge.title = "Rode com IA real: clique em APIs e cole uma chave gratuita.";
  }
  ui.heroChips.innerHTML = "";
  if (live) {
    configured.forEach((slug) => {
      const p = app.providers.find((x) => x.slug === slug);
      const chip = document.createElement("div");
      chip.className = "hero-chip on";
      chip.innerHTML = `<b>${esc(p ? p.name : slug)}</b>`;
      ui.heroChips.appendChild(chip);
    });
  } else {
    const chip = document.createElement("div");
    chip.className = "hero-chip";
    chip.innerHTML = `<b>Modo demo</b> — funcionando simulado. <a href="#" id="chipKeys">Conectar API real →</a>`;
    ui.heroChips.appendChild(chip);
    const link = $("#chipKeys");
    if (link) link.onclick = (e) => { e.preventDefault(); openModal("keysModal"); };
  }
}

function renderHistory(list) {
  ui.histList.innerHTML = "";
  if (!list.length) {
    ui.histList.innerHTML = '<p class="empty">Nenhum conselho ainda.</p>';
    return;
  }
  list.forEach((r) => {
    const b = document.createElement("button");
    b.className = "hist-item";
    b.textContent = r.question || "(sem pergunta)";
    b.title = r.question;
    b.onclick = () => loadRun(r.id);
    ui.histList.appendChild(b);
  });
}

/* ------------------------------------------------------------------ eventos UI */
function bindEvents() {
  ui.agentPills.addEventListener("click", (e) => {
    const b = e.target.closest(".pill");
    if (b) setAgents(Number(b.dataset.v));
  });
  ui.depthPills.addEventListener("click", (e) => {
    const b = e.target.closest(".pill");
    if (b) { app.options.depth = b.dataset.v; setPills(ui.depthPills, b.dataset.v); }
  });
  ui.researchPills.addEventListener("click", (e) => {
    const b = e.target.closest(".pill");
    if (b) { app.options.research = b.dataset.v; setPills(ui.researchPills, b.dataset.v); }
  });

  ui.runBtn.addEventListener("click", startRun);
  ui.question.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") startRun();
  });

  $("#keysBtn").addEventListener("click", () => { openModal("keysModal"); loadProviders(); });
  $("#helpBtn").addEventListener("click", () => openModal("helpModal"));
  $$("[data-close]").forEach((b) => b.addEventListener("click", () => closeModal(b.dataset.close)));
  $$(".modal").forEach((m) => m.addEventListener("click", (e) => { if (e.target === m) closeModal(m.id); }));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") $$(".modal").forEach((m) => (m.hidden = true));
  });

  $("#copyBtn").addEventListener("click", async () => {
    const text = app.lastRun ? app.lastRun.final : ui.finalBody.innerText;
    try { await navigator.clipboard.writeText(text); toast("Resposta copiada."); }
    catch (_) { toast("Não deu para copiar; selecione o texto.", "warn"); }
  });
  $("#downloadBtn").addEventListener("click", downloadRun);
  $("#backstageBtn").addEventListener("click", () => {
    ui.backstage.hidden = !ui.backstage.hidden;
  });
  $("#refreshProviders").addEventListener("click", loadProviders);
  $("#testProviders").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = "testando…";
    try {
      const res = await api("/api/probe");
      const bad = Object.entries(res.results || {}).filter(([, r]) => !r.ok);
      if (!Object.keys(res.results || {}).length) toast("Nenhuma chave configurada ainda.", "warn");
      else if (!bad.length) toast(`${Object.keys(res.results).length} provedor(es) respondendo ✓`);
      else toast(bad.map(([k, r]) => `${k}: ${r.error}`).join(" · "), "warn");
      await loadProviders();
    } catch (err) {
      toast(err.message, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = "testar conexões";
    }
  });
}

function openModal(id) { $("#" + id).hidden = false; }
function closeModal(id) { $("#" + id).hidden = true; }

/* ------------------------------------------------------------------ execução */
async function startRun() {
  const question = ui.question.value.trim();
  if (question.length < 3) {
    toast("Escreva sua pergunta primeiro.", "warn");
    ui.question.focus();
    return;
  }
  if (app.running) return;
  app.running = true;
  ui.runBtn.disabled = true;
  ui.runBtn.innerHTML = '<span class="spark">✦</span> o conselho está reunido…';

  resetStage();
  ui.hero.hidden = true;
  ui.run.hidden = false;
  ui.runQuestion.textContent = question;

  try {
    const res = await api("/api/run", {
      method: "POST",
      body: JSON.stringify({
        question,
        agents: app.options.agents,
        depth: app.options.depth,
        research: app.options.research,
      }),
    });
    app.runId = res.run_id;
    connect(res.run_id);
  } catch (err) {
    toast(`Falha ao iniciar: ${err.message}`, "err");
    finishRun();
  }
}

function connect(runId) {
  if (app.es) app.es.close();
  const es = new EventSource(`/api/stream/${runId}`);
  app.es = es;
  es.onmessage = (msg) => {
    let ev;
    try { ev = JSON.parse(msg.data); } catch (_) { return; }
    try { handleEvent(ev); } catch (err) { console.error(err); }
    if (ev.type === "end") { es.close(); }
  };
  es.onerror = () => {
    if (app.running) logLine("conexão interrompida — o servidor segue trabalhando…", "warn");
  };
}

function finishRun() {
  app.running = false;
  ui.runBtn.disabled = false;
  ui.runBtn.innerHTML = '<span class="spark">✦</span> Convocar conselho';
  refreshHistory();
}

async function refreshHistory() {
  try {
    const data = await api("/api/runs");
    renderHistory(data.runs || []);
  } catch (_) {}
}

function resetStage() {
  app.cards.clear();
  app.agents = {};
  ["agentsGrid", "reviewGrid", "debateGrid", "judgeGrid"].forEach((k) => (ui[k].innerHTML = ""));
  ui.planCard.hidden = true;
  ui.researchCard.hidden = true;
  ui.finalCard.hidden = true;
  ui.verifyBox.hidden = true;
  ui.judgeWrap.hidden = true;
  ui.solveTitle.hidden = true;
  ui.reviewTitle.hidden = true;
  ui.debateTitle.hidden = true;
  ui.log.innerHTML = "";
  ui.phases.innerHTML = PHASES.map(
    ([id, label]) => `<div class="phase" data-phase="${id}"><span class="ic">○</span><span>${label}</span></div>`
  ).join("");
}

const PHASE_ICON = { pending: "○", running: "◐", done: "●", skip: "−", warn: "!" };

function setPhase(id, status, detail) {
  const el = ui.phases.querySelector(`[data-phase="${id}"]`);
  if (!el) return;
  el.className = `phase ${status}`;
  el.querySelector(".ic").textContent = PHASE_ICON[status] || "○";
  if (detail) el.title = detail;
}

/* ------------------------------------------------------------------ eventos do servidor */
function handleEvent(ev) {
  switch (ev.type) {
    case "run_start": {
      resetStage();
      app.agents = {};
      (ev.agents || []).forEach((a) => (app.agents[a.id] = a));
      ui.runBadges.innerHTML =
        `<span class="badge ${ev.demo ? "demo" : "live"}">${ev.demo ? "modo demo" : "IAs reais"}</span>` +
        `<span class="badge">${(ev.agents || []).length} agentes</span>` +
        `<span class="badge">${ev.options.depth}</span>` +
        `<span class="badge">${ev.options.research === "off" ? "sem pesquisa" : "com pesquisa"}</span>`;
      logLine(`conselho ${ev.id} convocado`);
      break;
    }
    case "phase":
      setPhase(ev.id, ev.status, ev.detail);
      if (ev.detail) logLine(`${ev.label}: ${ev.detail}`);
      break;
    case "plan":
      renderPlan(ev);
      break;
    case "research_hit":
      logLine(`pesquisa "${ev.query}" → ${ev.found} resultados`);
      break;
    case "research_sources":
      renderSources(ev.sources || []);
      break;
    case "dossier":
      renderDossier(ev);
      break;
    case "agent_start": {
      if (ev.stage === "answer") ui.solveTitle.hidden = false;
      if (ev.stage === "review") ui.reviewTitle.hidden = false;
      if (ev.stage === "debate") ui.debateTitle.hidden = false;
      if (ev.stage === "judge" || ev.stage === "revise") {
        ui.judgeWrap.hidden = false;
        ui.judgeBy.textContent = ev.agent.name;
      }
      card(ev.stage, ev.agent);
      break;
    }
    case "delta":
      appendDelta(ev.stage, ev.agent, ev.text, ev.channel);
      break;
    case "agent_done":
      doneCard(ev);
      break;
    case "verify":
      renderVerify(ev);
      break;
    case "final":
      renderFinal(ev);
      break;
    case "notice":
      toast(ev.msg, ev.level === "warn" ? "warn" : "");
      logLine(ev.msg, ev.level === "warn" ? "warn" : "");
      break;
    case "error":
      logLine(ev.msg, "err");
      toast(ev.msg, "err");
      finishRun();
      break;
    case "done":
      $$(".phase", ui.phases).forEach((p) => {
        if (p.className.trim() === "phase") setPhase(p.dataset.phase, "skip", "");
      });
      finishRun();
      break;
  }
}

/* ------------------------------------------------------------------ cards de agente */
function containerFor(stage) {
  if (stage === "review") return ui.reviewGrid;
  if (stage === "debate") return ui.debateGrid;
  if (stage === "judge" || stage === "revise") return ui.judgeGrid;
  return ui.agentsGrid;
}

function card(stage, agent) {
  const key = `${stage}:${agent.id}`;
  if (app.cards.has(key)) return app.cards.get(key);
  const idx = Number(String(agent.id).replace(/\D/g, "")) - 1 || 0;
  const wrap = document.createElement("div");
  wrap.className = "agent working" + (stage === "review" || stage === "debate" ? " compact" : "");
  wrap.style.setProperty("--accent", ACCENTS[idx % ACCENTS.length]);
  wrap.innerHTML = `
    <div class="agent-head">
      <div class="agent-avatar">${esc(agent.persona.slice(0, 2).toUpperCase())}</div>
      <div class="agent-id">
        <div class="agent-name">${esc(agent.name)}</div>
        <div class="agent-meta">${esc(agent.persona)} · ${esc(agent.model)}</div>
      </div>
      <div class="agent-state">pensando</div>
    </div>
    <div class="agent-body"><div class="thought" hidden></div><div class="content agent-empty">aguardando…</div></div>
    <div class="agent-foot"><span class="t">0.0s</span><span class="c">0</span></div>`;
  containerFor(stage).appendChild(wrap);

  const rec = {
    el: wrap,
    body: $(".agent-body", wrap),
    content: $(".content", wrap),
    thought: $(".thought", wrap),
    text: "",
    thoughtText: "",
    dirty: false,
    raf: null,
  };
  app.cards.set(key, rec);
  return rec;
}

function appendDelta(stage, agentId, text, channel) {
  const key = `${stage}:${agentId}`;
  let rec = app.cards.get(key);
  if (!rec) {
    const agent = app.agents[agentId] || { id: agentId, name: agentId, persona: "IA", model: "" };
    rec = card(stage, agent);
  }
  if (channel === "thought") {
    rec.thoughtText += text;
    rec.thought.hidden = false;
    rec.thought.textContent = rec.thoughtText.slice(-600);
  } else {
    rec.text += text;
    if (!rec.dirty) {
      rec.dirty = true;
      rec.raf = requestAnimationFrame(() => {
        rec.dirty = false;
        rec.content.classList.remove("agent-empty");
        rec.content.innerHTML = md(rec.text);
        rec.content.classList.add("caret");
        rec.body.scrollTop = rec.body.scrollHeight;
      });
    }
  }
}

function doneCard(ev) {
  const key = `${ev.stage}:${ev.agent}`;
  const rec = app.cards.get(key);
  if (!rec) return;
  rec.el.classList.remove("working");
  const state = $(".agent-state", rec.el);
  if (ev.ok) {
    state.textContent = "concluído";
    rec.content.classList.remove("caret");
    rec.content.innerHTML = md(rec.text || "");
  } else {
    rec.el.classList.add("error");
    state.textContent = "falhou";
    rec.content.classList.remove("caret");
    rec.content.innerHTML = `<span class="agent-empty">${esc(ev.error || "erro")}</span>`;
  }
  $(".t", rec.el).textContent = `${ev.elapsed}s`;
  $(".c", rec.el).textContent = `${ev.chars} car.`;
  rec.body.scrollTop = rec.body.scrollHeight;
}

/* ------------------------------------------------------------------ blocos */
function renderPlan(ev) {
  ui.planCard.hidden = false;
  ui.plannerName.textContent = ev.planner ? `· planejado por ${ev.planner}` : "";
  ui.planStrategy.textContent = ev.strategy || "";
  const names = {};
  Object.values(app.agents).forEach((a) => (names[a.id] = a.name));
  ui.planTasks.innerHTML = (ev.subtasks || [])
    .map((t) => {
      const owner = names[t.owner] || t.owner;
      return `<div class="task"><span class="owner">${esc(owner.split("·").pop().trim().slice(0, 18))}</span>
        <div class="t-body"><b>${esc(t.title)}</b><span>${esc(t.brief || "")}</span></div></div>`;
    })
    .join("");
  ui.planCriteria.innerHTML = (ev.criteria || []).map((c) => `<span>✓ ${esc(c)}</span>`).join("");
}

function renderDossier(ev) {
  ui.researchCard.hidden = false;
  ui.researchIcon.textContent = ev.ok ? "🔎" : "⚠";
  ui.researchNote.textContent = ev.note ? `· ${ev.note}` : "";
  if (!ev.ok) {
    ui.sources.innerHTML = `<div class="source"><span class="n">!</span><div>Nenhuma fonte externa disponível agora — o conselho segue usando o conhecimento dos modelos.<span class="sn">Em redes restritas isso é normal; ao rodar na sua máquina a pesquisa funciona.</span></div></div>`;
  }
}

function renderSources(sources) {
  ui.researchCard.hidden = false;
  ui.sources.innerHTML = sources
    .map(
      (s) => `<div class="source"><span class="n">[${esc(s.n)}]</span><div>
        <a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a>
        <span class="sn">${esc(s.snippet || "")}</span></div></div>`
    )
    .join("");
}

function renderVerify(ev) {
  ui.verifyBox.hidden = false;
  ui.verifyBox.classList.toggle("bad", !ev.ok);
  const problems = (ev.problems || []).map((p) => `<li>${esc(p)}</li>`).join("");
  ui.verifyBox.innerHTML = `
    <div class="vb-head">${ev.ok ? "✓ auditoria aprovada" : "! auditoria encontrou problemas"} ${ev.score ? `· nota ${esc(String(ev.score))}/10` : ""}</div>
    <div>Auditado por ${esc(ev.by || "agente")}${ev.note ? ` — ${esc(ev.note)}` : ""}</div>
    ${problems ? `<ul>${problems}</ul>` : ""}`;
}

function renderFinal(ev) {
  app.lastRun = ev;
  ui.finalCard.hidden = false;
  const conf = Number((ev.meta || {}).confianca ?? (ev.meta || {}).confidence ?? 0);
  ui.confidence.innerHTML = conf
    ? `<span>confiança do conselho</span><div class="conf-bar"><div class="conf-fill" style="width:${Math.max(3, Math.min(100, conf))}%"></div></div><span class="conf-val">${conf}%</span>`
    : "";
  ui.finalBody.innerHTML = md(ev.final || "");
  ui.finalCard.scrollIntoView({ behavior: "smooth", block: "start" });

  const meta = ev.meta || {};
  const blocks = [
    ["concordancias", "Consenso"],
    ["discordancias", "Discordâncias"],
    ["lacunas", "Lacunas honestas"],
    ["proximos_passos", "Próximos passos"],
  ];
  ui.metaGrid.innerHTML = blocks
    .map(([k, label]) => {
      const v = meta[k];
      if (!v || !v.length) return "";
      const items = Array.isArray(v) ? v : [v];
      return `<div class="meta-block"><h4>${label}</h4><ul>${items
        .map((x) => `<li>${esc(typeof x === "string" ? x : JSON.stringify(x))}</li>`)
        .join("")}</ul></div>`;
    })
    .join("");

  const src = ev.sources || [];
  ui.finalSources.innerHTML = src.length
    ? `<div class="meta-block" style="grid-column:1/-1"><h4>Fontes consultadas</h4>` +
      src.map((s) => `<div class="source" style="margin:5px 0"><span class="n">[${esc(s.n)}]</span>
        <div><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a></div></div>`).join("") +
      `</div>`
    : "";

  renderBackstage(ev);
  const secs = (ev.usage || {}).seconds;
  if (secs) logLine(`conselho concluído em ${secs}s`);
  finishRun();
}

function renderBackstage(ev) {
  const names = {};
  Object.values(app.agents).forEach((a) => (names[a.id] = a.name));
  const parts = [];

  const addGroup = (title, obj) => {
    const entries = Object.entries(obj || {}).filter(([, v]) => v);
    if (!entries.length) return;
    parts.push(`<h4>${title}</h4>`);
    entries.forEach(([id, text]) => {
      parts.push(`<div class="bs-item"><div class="who">${esc(names[id] || id)}</div><div class="markdown">${md(text)}</div></div>`);
    });
  };
  addGroup("Entregas individuais", ev.answers);
  addGroup("Versões pós-debate", ev.debate);
  addGroup("Críticas cruzadas", ev.reviews);
  ui.backstage.innerHTML = parts.join("");
}

function downloadRun() {
  if (!app.lastRun) return;
  const ev = app.lastRun;
  const names = {};
  Object.values(app.agents).forEach((a) => (names[a.id] = a.name));
  let out = `# ${ui.runQuestion.textContent}\n\n`;
  out += `_Conselho SuperAgente — ${(ev.agents || []).length || Object.keys(app.agents).length} IAs · ${ev.elapsed || ""}s_\n\n`;
  out += ev.final + "\n\n---\n\n";
  const meta = ev.meta || {};
  if (meta.concordancias) out += `## Consenso\n${meta.concordancias.map((x) => `- ${x}`).join("\n")}\n\n`;
  if (meta.discordancias) out += `## Discordâncias\n${meta.discordancias.map((x) => `- ${x}`).join("\n")}\n\n`;
  if (meta.lacunas) out += `## Lacunas\n${meta.lacunas.map((x) => `- ${x}`).join("\n")}\n\n`;
  if (meta.proximos_passos) out += `## Próximos passos\n${meta.proximos_passos.map((x) => `- ${x}`).join("\n")}\n\n`;
  if ((ev.sources || []).length) {
    out += `## Fontes\n${ev.sources.map((s) => `- [${s.title}](${s.url})`).join("\n")}\n\n`;
  }
  out += `## Bastidores\n\n`;
  Object.entries(ev.answers || {}).forEach(([id, t]) => (out += `### ${names[id] || id}\n\n${t}\n\n`));
  if (ev.debate && Object.keys(ev.debate).length) {
    out += `### Versões pós-debate\n\n`;
    Object.entries(ev.debate).forEach(([id, t]) => (out += `#### ${names[id] || id}\n\n${t}\n\n`));
  }
  if (ev.reviews && Object.keys(ev.reviews).length) {
    out += `### Críticas cruzadas\n\n`;
    Object.entries(ev.reviews).forEach(([id, t]) => (out += `#### ${names[id] || id}\n\n\`\`\`json\n${t}\n\`\`\`\n\n`));
  }
  const blob = new Blob([out], { type: "text/markdown" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `superagente-${app.runId || "run"}.md`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

/* ------------------------------------------------------------------ histórico */
async function loadRun(id) {
  try {
    const data = await api(`/api/runs/${id}`);
    app.runId = id;
    app.agents = {};
    (data.agents || []).forEach((a) => (app.agents[a.id] = a));
    ui.hero.hidden = true;
    ui.run.hidden = false;
    resetStage();
    ui.runQuestion.textContent = data.question;
    ui.runBadges.innerHTML =
      `<span class="badge ${data.demo ? "demo" : "live"}">${data.demo ? "modo demo" : "IAs reais"}</span>` +
      `<span class="badge">${(data.agents || []).length} agentes</span>` +
      `<span class="badge">${data.usage && data.usage.seconds ? data.usage.seconds + "s" : ""}</span>`;
    PHASES.forEach(([pid]) => setPhase(pid, "done", ""));

    if (data.plan) {
      renderPlan({
        strategy: data.plan.strategy,
        criteria: data.plan.criteria,
        subtasks: data.plan.subtasks,
        planner: "",
      });
    }
    Object.entries(data.answers || {}).forEach(([aid, text]) => {
      const agent = app.agents[aid];
      if (!agent) return;
      const rec = card("answer", agent);
      rec.text = text;
      rec.content.classList.remove("agent-empty");
      rec.content.innerHTML = md(text);
      rec.el.classList.remove("working");
      $(".agent-state", rec.el).textContent = "concluído";
    });
    ["review", "debate"].forEach((stage) => {
      Object.entries(data[stage === "review" ? "reviews" : "debate"] || {}).forEach(([aid, text]) => {
        const agent = app.agents[aid];
        if (!agent) return;
        const rec = card(stage, agent);
        rec.text = text;
        rec.content.classList.remove("agent-empty");
        rec.content.innerHTML = md(text);
        rec.el.classList.remove("working");
      });
      if (Object.keys(data[stage === "review" ? "reviews" : "debate"] || {}).length) {
        ui[stage === "review" ? "reviewTitle" : "debateTitle"].hidden = false;
      }
    });
    renderFinal({
      final: data.final,
      meta: data.meta,
      sources: data.sources,
      usage: data.usage,
      answers: data.answers,
      debate: data.debate,
      reviews: data.reviews,
      elapsed: data.elapsed,
    });
    setPhase("verify", "done", "");
  } catch (err) {
    toast(`Não consegui abrir: ${err.message}`, "err");
  }
}

/* ------------------------------------------------------------------ provedores */
async function loadProviders() {
  try {
    const data = await api("/api/providers");
    app.providers = data.providers || [];
    app.demo = data.demo;
    paintMode(app.providers.filter((p) => p.configured).map((p) => p.slug));
    renderProviders();
  } catch (err) {
    ui.providers.innerHTML = `<p class="modal-sub">Erro ao carregar provedores: ${esc(err.message)}</p>`;
  }
}

function renderProviders() {
  ui.providers.innerHTML = app.providers
    .map((p) => {
      const models = p.models
        .slice(0, 8)
        .map((m) => `<span>${esc(m.id)}${m.tier >= 3 ? " ★" : ""}</span>`)
        .join("");
      let note = p.free_note
        ? `${esc(p.free_note)}${p.console ? ` · <a href="${esc(p.console)}" target="_blank" rel="noopener noreferrer">pegar chave ↗</a>` : ""}`
        : "";
      if (p.requires_key && p.keys > 0 && p.reachable === false) {
        note += `<br/><b style="color:#fbbf24">⚠ ${esc(p.probe_error || "não respondeu")}</b> — a chave está salva, mas este ambiente não alcançou a API.`;
      }
      return `<div class="prov ${p.configured ? "on" : ""}" data-slug="${esc(p.slug)}">
        <div class="prov-head">
          <span class="prov-name">${esc(p.name)}</span>
          <span class="prov-status">${p.configured ? (p.requires_key ? `${p.keys} chave${p.keys > 1 ? "s" : ""} ✓` : "sem chave ✓") : "não ligada"}</span>
          ${p.hint ? `<span class="soft">${esc(p.hint)}</span>` : ""}
        </div>
        <div class="prov-note">${note}</div>
        <div class="prov-row">
          <input type="text" data-key-input="${esc(p.slug)}" placeholder="cole a chave (ou várias separadas por vírgula)" autocomplete="off" spellcheck="false" />
          <button class="btn-mini" data-save="${esc(p.slug)}">salvar + testar</button>
          ${p.configured && p.requires_key ? `<button class="btn-mini" data-clear="${esc(p.slug)}">limpar</button>` : ""}
        </div>
        <div class="prov-models">${models}</div>
      </div>`;
    })
    .join("");

  $$("[data-save]", ui.providers).forEach((btn) => {
    btn.onclick = () => saveKeys(btn.dataset.save, btn);
  });
  $$("[data-key-input]", ui.providers).forEach((inp) => {
    inp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") saveKeys(inp.dataset.keyInput, e.target.parentElement.querySelector("[data-save]"));
    });
  });
  $$("[data-clear]", ui.providers).forEach((btn) => {
    btn.onclick = async () => {
      try {
        const res = await api(`/api/keys/${btn.dataset.clear}`, { method: "DELETE" });
        toast("chave removida");
        app.demo = res.demo;
        await loadProviders();
      } catch (err) { toast(err.message, "err"); }
    };
  });
}

async function saveKeys(slug, btn) {
  const input = ui.providers.querySelector(`[data-key-input="${slug}"]`);
  const raw = (input.value || "").trim();
  if (!raw) { toast("cole a chave primeiro", "warn"); return; }
  const keys = raw.split(/[,\s]+/).map((k) => k.trim()).filter(Boolean);
  btn.disabled = true;
  const old = btn.textContent;
  btn.textContent = "testando…";
  try {
    const res = await api("/api/keys", {
      method: "POST",
      body: JSON.stringify({ provider: slug, keys, persist: $("#persistKeys").checked }),
    });
    if (res.error) {
      toast(`${slug}: ${res.error}`, "warn");
      btn.textContent = "erro";
    } else {
      toast(`${slug} conectado${res.models.length ? ` · ${res.models.length} modelos` : ""}`);
      btn.textContent = "ok ✓";
      input.value = "";
      app.demo = res.demo;
      await loadProviders();
    }
  } catch (err) {
    toast(err.message, "err");
    btn.textContent = old;
  } finally {
    btn.disabled = false;
    setTimeout(() => { if (btn.textContent !== old) btn.textContent = old; }, 2200);
  }
}

boot();
