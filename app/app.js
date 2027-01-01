"use strict";
// IdeaScrapper phone app. Static shell (public); all data comes from YOUR private repo through
// the GitHub API with a token stored only on this device. No server, no third parties.

const UI_VERSION = "ui-3.0.0";   // shown in Ajustes: tells which interface the phone loaded
const DEFAULTS = { owner: "HugoLopezGon", code: "IdeaScrapper", data: "IdeaScrapper-data", workflow: "run.yml" };
const CAT = { quick_win: ["Quick Win", 0], commercial_venture: ["Commercial Venture", 1], engineering_challenge: ["Engineering Challenge", 2],
  high_risk_high_upside: ["High-Risk High-Upside", 3], experimental_concept: ["Experimental", 4] };
const SCORE = [["commercial", "Comercial"], ["engineering_growth", "Crecimiento"], ["career_capital", "Carrera"],
  ["execution_risk", "Riesgo"], ["novelty", "Novedad"], ["evidence_confidence", "Evidencia"]];
const OUTCOME_ES = { accepted: "👍 Me interesa", pursuing: "🚀 La voy a construir", learning_project: "🎓 Para aprender / portfolio", bad_idea: "👎 Mala idea", commercial_risk: "💸 Riesgo comercial",
  missing_current_skills: "📚 Me faltan conocimientos", high_technical_complexity: "🧩 Muy compleja", missing_evidence: "🔍 Falta evidencia",
  premature_opportunity: "⏳ Prematura", wrong_hypothesis: "🔄 Hipótesis errónea", inaccessible_dependency: "🔒 Dependencia inaccesible",
  bad_implementation: "🛠 Mala implementación", acceptable_risk: "✅ Riesgo asumible", not_interested: "🙅 No me interesa" };

const STRAT_ES = { deterministic: "Determinista", analogical_transfer: "Analogía", concept_combination: "Combinación",
  counterfactual: "Contrafactual", cross_sector: "Otro sector", evolutionary: "Evolutiva", rejected_recombination: "Rechazadas",
  llm_divergent: "Claude creativo", llm_discovery: "Claude conexiones", founder_refinement: "Tu nota" };

// "Mi objetivo": GitHub evidence first, money second. Shown to the user in the Ideas tab.
const GOAL = { career_capital: 0.4, engineering_growth: 0.3, commercial: 0.2, execution_risk: -0.1 };
const SORTS = { agent: "Orden del agente", goal: "🎯 Mi objetivo", career_capital: "💼 Carrera", engineering_growth: "🧠 Crecimiento",
  commercial: "💰 Comercial", risk: "🛡️ Menor riesgo", novelty: "✨ Novedad", evidence_confidence: "🔎 Evidencia", recent: "🕒 Más recientes" };
const goalScore = (i) => Object.entries(GOAL).reduce((a, [k, w]) => a + w * (k === "execution_risk" ? i.scores[k].v - 10 : i.scores[k].v), 0) + 1;

const S = {
  cfg: Object.assign({}, DEFAULTS, JSON.parse(localStorage.getItem("is_cfg") || "{}")),
  token: localStorage.getItem("is_token") || "",
  notesToken: localStorage.getItem("is_token_notes") || "",
  sort: localStorage.getItem("is_sort") || "agent",
  reports: {},
  outbox: loadOutbox(), sent: load("is_sent", []),
  catalog: null, learning: null, view: "portfolio", filters: emptyFilters(), filtersOpen: false, shown: PAGE, discarding: null, openCard: null,
  learnTab: "events", eventsShown: 15,
  tab: "home", kpis: null, runs: [], jobs: null, poll: null, lastSeenRun: localStorage.getItem("is_last_run") || "",
};

const $ = (s) => document.querySelector(s);
const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (x, d = 1) => (x === null || x === undefined || Number.isNaN(x)) ? "—" : Number(x).toFixed(d);
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => (t.style.display = "none"), 3500); }

// ---------------- GitHub API ----------------
async function gh(path, opts = {}) {
  const token = opts.token || S.token;
  if (!token) throw new Error("Configura tu token en Ajustes");
  const r = await fetch("https://api.github.com" + path, Object.assign({}, opts, {
    headers: Object.assign({ Authorization: "Bearer " + token, "X-GitHub-Api-Version": "2022-11-28", Accept: "application/vnd.github+json" }, opts.headers || {}),
  }));
  if (r.status === 204) return null;
  if (!r.ok) { const t = await r.text(); throw new Error(`GitHub ${r.status}: ${t.slice(0, 140)}`); }
  return (opts.raw ? r.text() : r.json());
}
const codeRepo = () => `/repos/${S.cfg.owner}/${S.cfg.code}`;
const dataRepo = () => `/repos/${S.cfg.owner}/${S.cfg.data}`;
const raw = (path) => gh(`${dataRepo()}/contents/${path}`, { raw: true, headers: { Accept: "application/vnd.github.raw+json" } });

async function loadRuns() {
  const j = await gh(`${codeRepo()}/actions/workflows/${S.cfg.workflow}/runs?per_page=10`);
  S.runs = j.workflow_runs || [];
  const active = S.runs.find((r) => r.status !== "completed");
  const finished = S.wasActive && !active; S.wasActive = !!active;
  S.jobs = active ? (await gh(`${codeRepo()}/actions/runs/${active.id}/jobs`)).jobs : null;
  notifyIfFinished();
  if (finished) await loadData();
  schedulePoll(!!active || S.sent.length > 0);
}
// Native-shell updates are rare (the UI updates itself). When one exists, offer it once.
async function checkNativeUpdate() {
  if (!window.IdeaAndroid?.version || S.nativeUpdate !== undefined) return;
  S.nativeUpdate = null;
  try {
    const rel = await gh(`/repos/${S.cfg.owner}/${S.cfg.code}/releases/latest`);
    const latest = parseInt(String(rel.tag_name).replace("app-", ""), 10);
    if (latest > window.IdeaAndroid.version()) S.nativeUpdate = latest;
  } catch (e) { /* no release yet */ }
}
// 404 = the agent has not written that file yet. Any other error is shown.
async function loadJson(name) { try { return JSON.parse(await raw(`site/${name}.json`)); } catch (e) { if (String(e.message).startsWith("GitHub 404")) return null; throw e; } }
async function loadData() {
  [S.kpis, S.catalog, S.learning] = await Promise.all(["kpis", "catalog", "learning"].map(loadJson));
  S.reports = {}; settleSent();
}
const b64 = (s) => { let bin = ""; new TextEncoder().encode(s).forEach((b) => (bin += String.fromCharCode(b))); return btoa(bin); };
// Notes go straight into the PRIVATE repo (inbox/), never through the public workflow's inputs or logs.
async function putInbox(items) {
  const name = new Date().toISOString().replace(/[:.]/g, "-") + "-" + Math.random().toString(16).slice(2, 8) + ".json";
  await gh(`${dataRepo()}/contents/inbox/${name}`, { method: "PUT", token: S.notesToken,
    body: JSON.stringify({ message: "app: notas y valoraciones", content: b64(JSON.stringify({ items, created_at: new Date().toISOString() })) }) });
}
async function getReport(path) { return (S.reports[path] ??= await raw(path)); }
// Copy/share: native bridge in the Android app (reliable), web APIs elsewhere.
async function copyText(text) {
  if (window.IdeaAndroid?.copy) { window.IdeaAndroid.copy(text); return; }
  try { await navigator.clipboard.writeText(text); return; } catch (e) { /* fall back */ }
  const ta = document.createElement("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
  document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
}
async function dispatch(inputs) {
  await gh(`${codeRepo()}/actions/workflows/${S.cfg.workflow}/dispatches`, { method: "POST", body: JSON.stringify({ ref: "main", inputs }) });
}

// ---------------- notifications while the app is open (background push comes from ntfy) ----------------
function notifyIfFinished() {
  const last = S.runs[0];
  if (!last || last.status !== "completed") return;
  if (S.lastSeenRun && S.lastSeenRun !== String(last.id) && "Notification" in window && Notification.permission === "granted") {
    const ok = last.conclusion === "success";
    navigator.serviceWorker?.ready.then((reg) => reg.showNotification(ok ? "IdeaScrapper terminó ✅" : `IdeaScrapper: ${last.conclusion}`,
      { body: ok ? "Nuevas oportunidades listas" : "Revisa el estado en la app", icon: "icons/icon-192.png", tag: "run" }));
  }
  S.lastSeenRun = String(last.id); localStorage.setItem("is_last_run", S.lastSeenRun);
}
function schedulePoll(active) {
  clearTimeout(S.poll);
  S.poll = setTimeout(async () => { try { await loadRuns(); if (S.sent.length && !S.wasActive) await loadData(); if (S.tab === "home" || (S.tab === "learn" && S.learnTab === "events" && !document.querySelector("#view details[open]"))) render(); } catch (e) { /* keep quiet */ } }, active ? 8000 : 60000);
}

// ---------------- views ----------------
function statusOf(run) {
  if (!run) return ["", "Sin ejecuciones"];
  if (run.status !== "completed") return ["run", run.status === "queued" ? "En cola…" : "Ejecutando…"];
  return run.conclusion === "success" ? ["ok", "Completada"] : ["ko", run.conclusion === "cancelled" ? "Cancelada" : "Falló"];
}
function delta(a, b, d = 2, invert = false) {
  if (a === null || a === undefined || b === null || b === undefined) return "";
  const x = a - b, good = invert ? x < 0 : x > 0;
  return x === 0 ? "=" : `<span class="${good ? "up" : "down"}">${x > 0 ? "▲" : "▼"} ${fmt(Math.abs(x), d)}</span>`;
}

function viewHome() {
  const last = S.runs[0], active = last && last.status !== "completed";
  const [cls, label] = statusOf(last);
  const k = S.kpis, r = k?.runs || [], cur = r[r.length - 1] || {}, prev = r[r.length - 2] || {};
  const steps = (S.jobs || []).flatMap((j) => j.steps || []).map((s) =>
    `<li>${s.status === "completed" ? (s.conclusion === "success" ? "✅" : s.conclusion === "skipped" ? "⏭" : "❌") : s.status === "in_progress" ? "⏳" : "▫️"} ${esc(s.name)}</li>`).join("");
  const upd = S.nativeUpdate ? `<div class="card alert"><b>Hay una versión nueva de la app</b> (#${S.nativeUpdate}).
    <p class="muted">Se instala encima de la actual: no pierdes nada.</p>
    <a href="https://github.com/${esc(S.cfg.owner)}/${esc(S.cfg.code)}/releases/latest/download/IdeaScrapper.apk" target="_blank" rel="noopener"><button class="primary">⬇ Descargar e instalar</button></a></div>` : "";
  return `${upd}
  <div class="card">
    <div class="row"><span class="status"><span class="dot ${cls}"></span>${label}</span><span class="grow"></span>
      <span class="muted">${last ? new Date(last.created_at).toLocaleString() : ""}</span></div>
    ${active ? `<ul class="steps">${steps}</ul>` : ""}
    <div style="margin-top:12px">${active
      ? `<button class="danger big" id="stop">■ Detener ejecución</button>`
      : `<button class="primary big" id="run">▶ Ejecutar ahora</button>`}</div>
    ${last ? `<p class="muted"><a href="${esc(last.html_url)}" target="_blank" rel="noopener">Ver en GitHub</a></p>` : ""}
  </div>
  ${k ? `
  <div class="tiles">
    <div class="card tile"><div class="k">Gasto del mes</div><div class="v">${fmt(k.budget.spent_eur, 2)} €</div><div class="d">tope ${fmt(k.budget.cap_eur, 0)} €</div></div>
    <div class="card tile"><div class="k">Oportunidades</div><div class="v">${k.portfolio.length}</div><div class="d">${cur.future ?? 0} futuras</div></div>
    <div class="card tile"><div class="k">Novedad portfolio</div><div class="v">${fmt(cur.novelty)}</div><div class="d">${delta(cur.novelty, prev.novelty, 1)} vs anterior</div></div>
    <div class="card tile"><div class="k">Ganancia vs azar</div><div class="v">${fmt((cur.quality ?? 0) - (cur.baseline_quality ?? 0), 2)}</div><div class="d">calidad adaptativa − baseline</div></div>
    <div class="card tile"><div class="k">Aceptación</div><div class="v">${k.feedback.acceptance === null ? "—" : Math.round(k.feedback.acceptance * 100) + "%"}</div><div class="d">${k.feedback.total} valoraciones</div></div>
    <div class="card tile"><div class="k">Ejecuciones</div><div class="v">${r.length}</div><div class="d">${cur.ideas ?? 0} ideas en la última</div></div>
  </div>
  <div class="card ${(k.health?.alerts || []).length ? "alert" : "ok"}"><b>Salud del aprendizaje</b><br>
    ${(k.health?.alerts || []).map(esc).join("<br>") || "Sin deriva conservadora detectada."}</div>
  ${opsCard(k)}
  <p class="muted">Datos actualizados: ${new Date(k.generated_at).toLocaleString()}</p>` : `<div class="card muted">Sin KPIs todavía (o falta configurar el token).</div>`}`;
}

function opsCard(k) {
  const o = k.ops; if (!o || !o.sources) return "";
  const MODE = { real: "señales reales", synthetic: "SOLO datos de demostración", mixed: "reales y de demostración mezcladas", none: "ninguna señal disponible" };
  const icon = (v) => v.startsWith("ok") ? "🟢" : v.startsWith("degraded") ? "🟡" : v === "disabled" ? "⚪" : "🔴";
  const secs = Object.entries(o.phase_seconds || {}).map(([p, v]) => ({ k: p, v }));
  const gen = Object.entries(o.generated_by_strategy || {}), llm = gen.filter(([n]) => n.startsWith("llm_") || n.startsWith("recipe:")).reduce((a, [, v]) => a + v, 0), all = gen.reduce((a, [, v]) => a + v, 0);
  const held = (k.budget.by_status?.unconfirmed || 0) + (k.budget.by_status?.reserved || 0);
  return `<div class="card"><b>Última ejecución completa</b><p class="muted">${dateTime(o.last_success)} · evidencia: ${MODE[o.data_mode] || "—"}${o.market_evidence ? "" : " · <b>no cuenta como validación de mercado</b>"}</p>
    <ul class="stages">${Object.entries(o.sources).map(([n, v]) => `<li><span>${icon(v)}</span><span class="grow"><b>${esc(pretty(n))}</b> <span class="muted">${esc(v)}</span></span></li>`).join("")}</ul>
    <p class="muted">${o.signals_new ?? 0} señales nuevas de ${o.signals_total ?? 0} · ${all - llm} ideas de algoritmos y ${llm} de Claude · ${o.repeated_ideas_dropped ?? 0} repetidas retiradas</p>
    <p class="muted">Claude: ${o.llm_calls ?? 0} llamadas, ${o.llm_skipped_for_budget ?? 0} omitidas por presupuesto, ${o.llm_invalid_answers ?? 0} respuestas no válidas${held ? ` · ${fmt(held, 3)} € sin confirmar por el proveedor` : ""}</p>
    ${secs.length ? `<details><summary>Tiempo por fase (segundos)</summary>${hbars(secs, { fmtv: (v) => fmt(v, 1) })}</details>` : ""}</div>`;
}

function viewSettings() {
  const c = S.cfg;
  const perm = "Notification" in window ? Notification.permission : "no soportado";
  return `
  <div class="card"><b>Conexión con GitHub</b>
    <p class="muted">El token se guarda solo en este teléfono. Permisos necesarios (fine-grained, repos IdeaScrapper + IdeaScrapper-data):
    <b>Actions: Read and write</b> y <b>Contents: Read-only</b>. Nada más.</p>
    <label>Token</label><input id="tok" type="password" autocomplete="off" placeholder="${S.token ? "•••••••• guardado" : "github_pat_…"}">
    <label>Token de notas (recomendado)</label>
    <p class="muted">Para enviar <b>notas en texto</b>: otro token fine-grained SOLO para IdeaScrapper-data con
    <b>Contents: Read and write</b>. Las notas van directas a tu repo privado; nunca pasan por el repo público.</p>
    <input id="tokn" type="password" autocomplete="off" placeholder="${S.notesToken ? "•••••••• guardado" : "github_pat_… (opcional)"}">
    <label>Usuario</label><input id="own" value="${esc(c.owner)}">
    <label>Repo de código (público)</label><input id="code" value="${esc(c.code)}">
    <label>Repo de datos (privado)</label><input id="data" value="${esc(c.data)}">
    <div class="row" style="margin-top:12px"><button class="primary grow" id="save">Guardar</button><button id="forget">Olvidar token</button></div>
  </div>
  <div class="card"><b>Notificaciones</b>
    <p class="muted">Con la app abierta: notificación local al terminar (estado: ${esc(perm)}).
    En segundo plano: instala la app <b>ntfy</b> y suscríbete a tu tema privado (ver docs/APP.md).</p>
    <button id="notif">Activar notificaciones</button></div>
  <div class="card muted">Interfaz: <b>${UI_VERSION}</b> · origen: ${esc(location.hostname)}<br>${window.IdeaAndroid?.version ? `App Android #${window.IdeaAndroid.version()} · la interfaz se actualiza sola al abrirla.`
    : 'Instalar: menú del navegador → "Añadir a pantalla de inicio".'}</div>`;
}

// ---------------- render & events ----------------
function render() {
  const v = { home: viewHome, learn: viewLearn, ideas: viewIdeas, settings: viewSettings }[S.tab]();
  $("#view").innerHTML = (S.tab === "settings" ? "" : pendingBar()) + v;
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.tab === S.tab));
}
async function refresh() {
  if (!S.token) { S.tab = "settings"; render(); return; }
  checkNativeUpdate().then(() => S.nativeUpdate && S.tab === "home" && render());
  try { await Promise.all([loadRuns(), loadData()]); }
  catch (e) { toast(e.message); }
  render();
}

document.addEventListener("click", async (ev) => {
  const t = ev.target.closest("button"); if (!t) return;
  try {
    if (t.dataset.tab) { S.tab = t.dataset.tab; render(); return; }
    if (t.id === "refresh") { await refresh(); toast("Actualizado"); }
    if (t.id === "run") { t.disabled = true; await dispatch({ mode: "run", feedback: "" }); toast("Ejecución lanzada"); setTimeout(refresh, 4000); }
    if (t.id === "stop") {
      const a = S.runs.find((r) => r.status !== "completed");
      if (a && confirm("¿Detener la ejecución en curso? Tu feedback ya está guardado; las ideas de esta ejecución no entrarán en el portfolio.")) {
        t.disabled = true; await gh(`${codeRepo()}/actions/runs/${a.id}/cancel`, { method: "POST" }); toast("Deteniendo…"); setTimeout(refresh, 3000);
      }
    }
    if (t.id === "sendfb") {
      t.disabled = true;
      const msg = await sendOutbox();
      toast(msg); S.tab = "learn"; S.learnTab = "events"; render(); setTimeout(refresh, 4000);
    }
    if (t.dataset.learn) { S.learnTab = t.dataset.learn; render(); return; }
    if (t.dataset.act === "sync") { t.disabled = true; await dispatch({ mode: "feedback", feedback: "" }); toast("Sincronización lanzada"); setTimeout(refresh, 4000); return; }
    if (t.dataset.act === "more-events") { S.eventsShown += 30; render(); return; }
    if (t.dataset.act === "revert") { queueRevert(t.dataset.idea, t.dataset.event); toast("Corrección lista: pulsa Enviar"); render(); return; }
    if (t.dataset.act) { ideaAction(t.dataset.act, t); return; }
    if (t.dataset.copy) { await copyText(await getReport(t.dataset.copy)); toast("Informe copiado: pégalo donde quieras"); }
    if (t.dataset.share) { window.IdeaAndroid.share(await getReport(t.dataset.share)); }
    if (t.dataset.report) {
      const box = document.getElementById("r-" + t.closest("[data-card]").dataset.card);
      if (box.innerHTML) { box.innerHTML = ""; return; }
      box.innerHTML = '<p class="muted">Cargando…</p>'; box.innerHTML = md(await getReport(t.dataset.report));
    }
    if (t.id === "save") {
      const tok = $("#tok").value.trim();
      if (tok) { S.token = tok; localStorage.setItem("is_token", tok); }
      const tokn = $("#tokn").value.trim();
      if (tokn) { S.notesToken = tokn; localStorage.setItem("is_token_notes", tokn); }
      S.cfg = { owner: $("#own").value.trim(), code: $("#code").value.trim(), data: $("#data").value.trim(), workflow: "run.yml" };
      S.privateOk = null; localStorage.setItem("is_cfg", JSON.stringify(S.cfg)); S.tab = "home"; await refresh(); toast("Guardado");
    }
    if (t.id === "forget") { localStorage.removeItem("is_token"); localStorage.removeItem("is_token_notes"); S.token = ""; S.notesToken = ""; toast("Token borrado de este teléfono"); render(); }
    if (t.id === "notif" && "Notification" in window) { await Notification.requestPermission(); render(); }
  } catch (e) { toast(e.message); t.disabled = false; }
});
document.addEventListener("change", (ev) => {
  const t = ev.target;
  if (t.id === "sort") { S.sort = t.value; localStorage.setItem("is_sort", S.sort); render(); return; }
  if (t.id === "view-sel") { S.view = t.value; S.shown = PAGE; render(); return; }
  if (t.dataset.filter) { S.filters[t.dataset.filter] = t.value; S.shown = PAGE; S.filtersOpen = true; render(); return; }
  const id = t.dataset.fb || t.dataset.state; if (!id) return;
  S.openCard = id;
  setDraft(id, t.dataset.fb ? { outcome: t.value } : { state: t.value }); render();
});
document.addEventListener("input", (ev) => {   // typing must not re-render (keeps the keyboard open)
  const t = ev.target;
  if (t.dataset.note) setDraft(t.dataset.note, { note: t.value });
  if (t.id === "search") { S.filters.q = t.value; S.shown = PAGE; refreshList(); }
});
document.addEventListener("focusout", (ev) => { if (ev.target.dataset?.note && draftOf(ev.target.dataset.note) && !$("#sendfb")) $("#view").insertAdjacentHTML("afterbegin", pendingBar()); });
document.addEventListener("toggle", (ev) => { if (ev.target.id === "filters") S.filtersOpen = ev.target.open; }, true);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
// Android app (live UI from Pages, or the bundled offline copy): no service worker needed.
const IN_APK = location.hostname === "appassets.androidplatform.net" || navigator.userAgent.includes("IdeaScrapperApp/");
if (!IN_APK && "serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
render(); refresh();
