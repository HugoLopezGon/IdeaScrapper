"use strict";
// IdeaScrapper phone app. Static shell (public); all data comes from YOUR private repo through
// the GitHub API with a token stored only on this device. No server, no third parties.

const UI_VERSION = "ui-2026-12-14b";   // shown in Ajustes: tells which interface the phone loaded
const DEFAULTS = { owner: "HugoLopezGon", code: "IdeaScrapper", data: "IdeaScrapper-data", workflow: "run.yml" };
const CAT = { quick_win: ["Quick Win", 0], commercial_venture: ["Commercial Venture", 1], engineering_challenge: ["Engineering Challenge", 2],
  high_risk_high_upside: ["High-Risk High-Upside", 3], experimental_concept: ["Experimental", 4] };
const SCORE = [["commercial", "Comercial"], ["engineering_growth", "Crecimiento"], ["career_capital", "Carrera"],
  ["execution_risk", "Riesgo"], ["novelty", "Novedad"], ["evidence_confidence", "Evidencia"]];
const OUTCOME_ES = { accepted: "👍 Me interesa", pursuing: "🚀 La voy a construir", learning_project: "🎓 Para aprender / portfolio", bad_idea: "👎 Mala idea", commercial_risk: "💸 Riesgo comercial",
  missing_current_skills: "📚 Me faltan conocimientos", high_technical_complexity: "🧩 Muy compleja", missing_evidence: "🔍 Falta evidencia",
  premature_opportunity: "⏳ Prematura", wrong_hypothesis: "🔄 Hipótesis errónea", inaccessible_dependency: "🔒 Dependencia inaccesible",
  bad_implementation: "🛠 Mala implementación", acceptable_risk: "✅ Riesgo asumible" };

const STRAT_ES = { deterministic: "Determinista", analogical_transfer: "Analogía", concept_combination: "Combinación",
  counterfactual: "Contrafactual", cross_sector: "Otro sector", evolutionary: "Evolutiva", rejected_recombination: "Rechazadas",
  llm_divergent: "Claude creativo", llm_discovery: "Claude conexiones" };

// "Mi objetivo": GitHub evidence first, money second. Shown to the user in the Ideas tab.
const GOAL = { career_capital: 0.4, engineering_growth: 0.3, commercial: 0.2, execution_risk: -0.1 };
const SORTS = { agent: "Orden del agente", goal: "🎯 Mi objetivo", career_capital: "💼 Carrera", engineering_growth: "🧠 Crecimiento",
  commercial: "💰 Comercial", risk: "🛡️ Menor riesgo", novelty: "✨ Novedad" };
const goalScore = (i) => Object.entries(GOAL).reduce((a, [k, w]) => a + w * (k === "execution_risk" ? i.scores[k].v - 10 : i.scores[k].v), 0) + 1;

// queue: idea_id → {o: outcome or "", n: note}. Old versions stored a plain outcome string.
const loadQueue = () => Object.fromEntries(Object.entries(JSON.parse(localStorage.getItem("is_queue") || "{}"))
  .map(([k, v]) => [k, typeof v === "string" ? { o: v, n: "" } : v]));

const S = {
  cfg: Object.assign({}, DEFAULTS, JSON.parse(localStorage.getItem("is_cfg") || "{}")),
  token: localStorage.getItem("is_token") || "",
  notesToken: localStorage.getItem("is_token_notes") || "",
  sort: localStorage.getItem("is_sort") || "agent",
  reports: {},
  queue: loadQueue(),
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
  S.jobs = active ? (await gh(`${codeRepo()}/actions/runs/${active.id}/jobs`)).jobs : null;
  notifyIfFinished();
  schedulePoll(!!active);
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
async function loadKpis() { S.kpis = JSON.parse(await raw("site/kpis.json")); }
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
  S.poll = setTimeout(async () => { try { await loadRuns(); if (S.tab === "home") render(); } catch (e) { /* keep quiet */ } }, active ? 8000 : 60000);
}

// ---------------- charts (vanilla SVG; tap a chart for its table) ----------------
function lineChart(series, { yMax, yMin = 0, ref, fmtv = (v) => fmt(v, 2) } = {}) {
  const W = 340, H = 150, L = 30, R = 46, T = 10, B = 20;
  const n = Math.max(...series.map((s) => s.values.length));
  if (n < 1) return `<p class="muted">Aún no hay datos: aparecerán tras la primera ejecución.</p>`;
  const vals = series.flatMap((s) => s.values).filter((v) => v !== null && v !== undefined).concat(ref ? [ref.v] : []);
  const hi = yMax ?? (Math.max(...vals) * 1.1 || 1), lo = yMin;
  const x = (i) => L + (n === 1 ? (W - L - R) / 2 : i * (W - L - R) / (n - 1));
  const y = (v) => T + (H - T - B) * (1 - (v - lo) / ((hi - lo) || 1));
  let g = "";
  for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4; g += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/><text x="${L - 4}" y="${y(v) + 3}" text-anchor="end">${fmtv(v)}</text>`; }
  if (ref) g += `<line x1="${L}" x2="${W - R}" y1="${y(ref.v)}" y2="${y(ref.v)}" stroke="var(--crit)" stroke-dasharray="4 3"/><text x="${W - R + 3}" y="${y(ref.v) + 3}">${esc(ref.label)}</text>`;
  for (const s of series) {
    const pts = s.values.map((v, i) => (v === null || v === undefined) ? null : [x(i), y(v)]).filter(Boolean);
    if (!pts.length) continue;
    g += `<polyline fill="none" stroke="${s.color}" stroke-width="2" ${s.dash ? 'stroke-dasharray="5 4"' : ""} stroke-linejoin="round" points="${pts.map((p) => p.join(",")).join(" ")}"/>`;
    const lp = pts[pts.length - 1];
    g += `<circle cx="${lp[0]}" cy="${lp[1]}" r="4" fill="${s.color}" stroke="var(--surface)" stroke-width="2"/>`;
  }
  g += `<text x="${L}" y="${H - 4}">run 1</text><text x="${W - R}" y="${H - 4}" text-anchor="end">run ${n}</text>`;
  const legend = series.length > 1 ? `<div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)} </span>`).join("")}</div>` : "";
  const rows = Array.from({ length: n }, (_, i) => `<tr><td>${i + 1}</td>${series.map((s) => `<td>${fmtv(s.values[i])}</td>`).join("")}</tr>`).join("");
  return `${legend}<svg class="chart" viewBox="0 0 ${W} ${H}" role="img">${g}</svg>
    <details><summary>Ver tabla</summary><table><tr><th>Run</th>${series.map((s) => `<th>${esc(s.name)}</th>`).join("")}</tr>${rows}</table></details>`;
}
function hbars(items, { max, color = "var(--s1)", fmtv = (v) => fmt(v, 2), center } = {}) {
  if (!items.length) return `<p class="muted">Sin datos todavía.</p>`;
  const m = max ?? (Math.max(...items.map((i) => Math.abs(i.v))) || 1);
  return `<div class="bars" style="grid-template-columns:120px 1fr 40px">${items.map((i) => {
    if (center !== undefined) {
      const d = i.v - center, w = Math.min(Math.abs(d) / m * 50, 50);
      return `<span>${esc(i.k)}</span><div class="bar" style="position:relative"><i style="position:absolute;${d >= 0 ? "left:50%" : `left:${50 - w}%`};width:${w}%;background:${d >= 0 ? "var(--good)" : "var(--crit)"};border-radius:4px"></i></div><span>${fmtv(i.v)}</span>`;
    }
    return `<span>${esc(i.k)}</span><div class="bar"><i style="width:${Math.max(2, i.v / m * 100)}%;background:${color}"></i></div><span>${fmtv(i.v)}</span>`;
  }).join("")}</div>`;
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
  const nq = Object.keys(S.queue).length;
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
  ${nq ? `<div class="card"><div class="row"><span class="grow">${nq} ideas con valoración o nota pendientes de enviar</span><button class="primary" id="sendfb">Enviar</button></div></div>` : ""}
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
  <p class="muted">Datos actualizados: ${new Date(k.generated_at).toLocaleString()}</p>` : `<div class="card muted">Sin KPIs todavía (o falta configurar el token).</div>`}`;
}

function viewLearn() {
  const k = S.kpis; if (!k) return `<div class="card muted">Sin datos todavía.</div>`;
  const r = k.runs, col = (f) => r.map(f);
  const strat = Object.entries(k.strategies).map(([n, s]) => ({ k: STRAT_ES[n] || ("✨ " + n.replace("recipe:", "").replace(/_/g, " ").slice(0, 16)), v: s.mean_reward })).sort((a, b) => b.v - a.v);
  const alloc = Object.entries(k.budget.allocation).map(([p, v]) => ({ k: p, v }));
  const calib = Object.entries(k.calibration.commercial || {}).map(([s, v]) => ({ k: s.replace(/_/g, " "), v })).sort((a, b) => b.v - a.v);
  const fb = Object.entries(k.feedback.by_outcome).map(([o, v]) => ({ k: (OUTCOME_ES[o] || o), v })).sort((a, b) => b.v - a.v);
  return `
  <div class="card"><b>¿Mejora frente al azar? — calidad</b><p class="muted">Calidad media del portfolio adaptativo vs. una cartera aleatoria con los mismos candidatos.</p>
    ${lineChart([{ name: "Portfolio", values: col((x) => x.quality), color: "var(--s1)" }, { name: "Azar", values: col((x) => x.baseline_quality), color: "var(--ink2)", dash: 1 }], { yMax: 10 })}</div>
  <div class="card"><b>¿Sigue siendo creativo? — novedad</b><p class="muted">Si cae mientras sube la aceptación, el sistema se está volviendo conservador.</p>
    ${lineChart([{ name: "Novedad", values: col((x) => x.novelty), color: "var(--s1)" }], { yMax: 10 })}</div>
  <div class="card"><b>Diversidad del portfolio</b>
    ${lineChart([{ name: "Portfolio", values: col((x) => x.diversity), color: "var(--s1)" }, { name: "Azar", values: col((x) => x.baseline_diversity), color: "var(--ink2)", dash: 1 }], { yMax: 1 })}</div>
  <div class="card"><b>Gasto acumulado del mes</b>
    ${lineChart([{ name: "€", values: col((x) => x.month_spend), color: "var(--s1)" }], { ref: { v: k.budget.cap_eur, label: "tope" }, fmtv: (v) => fmt(v, 1) })}</div>
  <div class="card"><b>Ideas generadas por ejecución</b>
    ${lineChart([{ name: "Ideas", values: col((x) => x.ideas), color: "var(--s1)" }], { fmtv: (v) => fmt(v, 0) })}</div>
  <div class="card"><b>Qué estrategias funcionan</b><p class="muted">Recompensa = portfolio + Pareto + novedad. ✨ = estrategia inventada por Claude. Todas conservan cupo mínimo.</p>
    ${hbars(strat, { max: 1 })}</div>
  <div class="card"><b>Reparto del presupuesto de Claude</b><p class="muted">Se desplaza hacia las fases que más valor aportan (mínimo 8 % cada una).</p>
    ${hbars(alloc, { max: 1, fmtv: (v) => Math.round(v * 100) + "%" })}</div>
  <div class="card"><b>Lo que ha aprendido de ti — valor comercial por sector</b><p class="muted">1,00 = neutro. Solo lo cambian tus valoraciones de mala idea / riesgo comercial / interés.</p>
    ${calib.length ? hbars(calib, { max: 0.4, center: 1 }) : `<p class="muted">Aún no hay valoraciones.</p>`}</div>
  <div class="card"><b>Tus valoraciones</b>${hbars(fb, { fmtv: (v) => fmt(v, 0) })}</div>`;
}

function chip(c) { const [n, i] = CAT[c] || [c, 0]; return `<span class="chip" style="background:var(--c${i});${i === 3 ? "color:#0b0b0b" : ""}">${esc(n)}</span>`; }
function scoreBars(sc) {
  return `<div class="bars">${SCORE.map(([k, n]) => {
    const s = sc[k]; const est = s.basis === "observed" ? "" : " est";
    return `<span>${n}${est ? " ~" : ""}</span><div class="bar ${k === "execution_risk" ? "risk" : ""}${est}"><i style="width:${s.v * 10}%"></i></div><span>${fmt(s.v)}</span>`;
  }).join("")}</div>`;
}
function sorted(items) {
  const key = { goal: goalScore, risk: (i) => -i.scores.execution_risk.v }[S.sort] || ((i) => i.scores[S.sort]?.v ?? 0);
  return S.sort === "agent" ? items : [...items].sort((a, b) => key(b) - key(a));
}
function viewIdeas() {
  const k = S.kpis; if (!k) return `<div class="card muted">Sin datos todavía.</div>`;
  const outs = (k.outcomes || []).includes("learning_project") ? k.outcomes : [...(k.outcomes || []), "learning_project"];
  const opts = (sel) => `<option value="">Valorar…</option>` + outs.map((o) => `<option value="${o}" ${o === sel ? "selected" : ""}>${esc(OUTCOME_ES[o] || o)}</option>`).join("");
  const lessons = (k.lessons || []).map((l) => `<li>${esc(l.text)}</li>`).join("");
  return `<div class="card"><div class="row"><label for="sort" style="margin:0 10px 0 0;white-space:nowrap">Ordenar por</label>
      <select id="sort">${Object.entries(SORTS).map(([v, n]) => `<option value="${v}" ${v === S.sort ? "selected" : ""}>${n}</option>`).join("")}</select></div>
      ${S.sort === "goal" ? `<p class="muted">🎯 = 0,4·Carrera + 0,3·Crecimiento + 0,2·Comercial − 0,1·Riesgo. Ordena, no oculta: mira siempre todas las notas.</p>` : ""}
      ${S.sort === "agent" ? `<p class="muted">Orden del agente: primero lo mejor de cada categoría (frentes de Pareto), no un ranking único.</p>` : ""}</div>
    ${lessons ? `<div class="card"><b>Lo que ha aprendido de tus notas</b><ul class="muted">${lessons}</ul></div>` : ""}
    <p class="muted">"~" y barras atenuadas = estimado; sólidas = observado. Valoraciones y notas se envían juntas desde Control.</p>` +
    sorted(k.portfolio).map((i) => `
    <div class="card">
      ${S.sort === "goal" ? `<span class="chip" style="background:var(--s1)">🎯 ${fmt(goalScore(i))}</span>` : ""}
      <b>${esc(i.title)}</b>
      ${(i.refined_from || []).length ? `<div class="muted">✍️ Versión matizada con tu nota</div>` : ""}
      <div class="muted">${esc(i.sector.replace(/_/g, " "))} · Pareto ${i.pareto_rank} · MVP ${fmt(i.mvp_weeks)} sem / ${fmt(i.mvp_cost, 0)} € · aprender ${fmt(i.learning_weeks)} sem</div>
      <div>${i.categories.map(chip).join("")}</div>
      ${scoreBars(i.scores)}
      ${i.missing_skills.length ? `<p class="muted">Aprenderías: ${i.missing_skills.map(esc).join(", ")}</p>` : ""}
      ${(i.notes || []).length ? `<p class="muted">Tus notas: ${i.notes.map((n) => "«" + esc(n) + "»").join(" · ")}</p>` : ""}
      <div class="row" style="margin-top:8px">
        <select class="grow" data-fb="${esc(i.id)}">${opts(S.queue[i.id]?.o || i.feedback)}</select>
        <button data-report="${esc(i.report)}">Informe</button>
      </div>
      <textarea data-note="${esc(i.id)}" rows="2" maxlength="1000" placeholder="✍️ Nota: qué matizarías (p. ej. «buena, pero solo para creadores de contenido»)">${esc(S.queue[i.id]?.n || "")}</textarea>
      <div class="row">
        <button data-copy="${esc(i.report)}">📋 Copiar informe</button>
        ${window.IdeaAndroid?.share ? `<button data-share="${esc(i.report)}">📤 Compartir</button>` : ""}
      </div>
      <div class="report" id="r-${esc(i.id)}"></div>
    </div>`).join("");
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

// ---------------- markdown (escaped first, then minimal formatting) ----------------
function md(text) {
  const out = []; let tbl = false, lst = false;
  for (const line of text.split("\n")) {
    let e = esc(line).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>");
    if (line.startsWith("|")) {
      if (/^[|\-\s]+$/.test(line)) continue;
      if (!tbl) { out.push("<table>"); tbl = true; }
      out.push("<tr>" + e.replace(/^\||\|$/g, "").split("|").map((c) => `<td>${c.trim()}</td>`).join("") + "</tr>"); continue;
    }
    if (tbl) { out.push("</table>"); tbl = false; }
    if (/^(- |\d+\. )/.test(line)) { if (!lst) { out.push("<ul>"); lst = true; } out.push("<li>" + e.replace(/^(- |\d+\. )/, "") + "</li>"); continue; }
    if (lst) { out.push("</ul>"); lst = false; }
    if (line.startsWith("# ")) out.push(`<h1>${e.slice(2)}</h1>`);
    else if (line.startsWith("## ")) out.push(`<h2>${e.slice(3)}</h2>`);
    else if (line.startsWith("> ")) out.push(`<p class="muted">${e.slice(5)}</p>`);
    else if (line.trim()) out.push(`<p>${e}</p>`);
  }
  if (tbl) out.push("</table>"); if (lst) out.push("</ul>");
  return out.join("");
}

// ---------------- render & events ----------------
function render() {
  const v = { home: viewHome, learn: viewLearn, ideas: viewIdeas, settings: viewSettings }[S.tab]();
  $("#view").innerHTML = v;
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.tab === S.tab));
}
async function refresh() {
  if (!S.token) { S.tab = "settings"; render(); return; }
  checkNativeUpdate().then(() => S.nativeUpdate && S.tab === "home" && render());
  try { await Promise.all([loadRuns(), loadKpis().catch((e) => { if (!String(e.message).includes("404")) throw e; })]); }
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
      if (a && confirm("¿Detener la ejecución en curso? No se guardará nada de esta ejecución.")) {
        t.disabled = true; await gh(`${codeRepo()}/actions/runs/${a.id}/cancel`, { method: "POST" }); toast("Deteniendo…"); setTimeout(refresh, 3000);
      }
    }
    if (t.id === "sendfb") {
      const entries = Object.entries(S.queue).filter(([, q]) => q.o || q.n);
      const hasNotes = entries.some(([, q]) => q.n);
      if (hasNotes && !S.notesToken) { toast("Para enviar notas añade el «Token de notas» en Ajustes"); return; }
      t.disabled = true;
      if (S.notesToken) {
        await putInbox(entries.map(([id, q]) => ({ idea_id: id, outcome: q.o || "", note: q.n || "" })));
        await dispatch({ mode: "feedback", feedback: "" });
      } else {
        await dispatch({ mode: "feedback", feedback: entries.map(([i, q]) => `${i}:${q.o}`).join(",") });
      }
      S.queue = {}; localStorage.setItem("is_queue", "{}"); toast("Enviado: se aplica en ~1 min"); render();
    }
    if (t.dataset.copy) { await copyText(await getReport(t.dataset.copy)); toast("Informe copiado: pégalo donde quieras"); }
    if (t.dataset.share) { window.IdeaAndroid.share(await getReport(t.dataset.share)); }
    if (t.dataset.report) {
      const box = document.getElementById("r-" + t.closest(".card").querySelector("[data-fb]").dataset.fb);
      if (box.innerHTML) { box.innerHTML = ""; return; }
      box.innerHTML = '<p class="muted">Cargando…</p>'; box.innerHTML = md(await getReport(t.dataset.report));
    }
    if (t.id === "save") {
      const tok = $("#tok").value.trim();
      if (tok) { S.token = tok; localStorage.setItem("is_token", tok); }
      const tokn = $("#tokn").value.trim();
      if (tokn) { S.notesToken = tokn; localStorage.setItem("is_token_notes", tokn); }
      S.cfg = { owner: $("#own").value.trim(), code: $("#code").value.trim(), data: $("#data").value.trim(), workflow: "run.yml" };
      localStorage.setItem("is_cfg", JSON.stringify(S.cfg)); S.tab = "home"; await refresh(); toast("Guardado");
    }
    if (t.id === "forget") { localStorage.removeItem("is_token"); localStorage.removeItem("is_token_notes"); S.token = ""; S.notesToken = ""; toast("Token borrado de este teléfono"); render(); }
    if (t.id === "notif" && "Notification" in window) { await Notification.requestPermission(); render(); }
  } catch (e) { toast(e.message); t.disabled = false; }
});
function setQueue(id, patch) {
  const q = Object.assign({ o: "", n: "" }, S.queue[id], patch);
  if (q.o || q.n.trim()) S.queue[id] = q; else delete S.queue[id];
  localStorage.setItem("is_queue", JSON.stringify(S.queue));
}
document.addEventListener("change", (ev) => {
  if (ev.target.id === "sort") { S.sort = ev.target.value; localStorage.setItem("is_sort", S.sort); render(); return; }
  const s = ev.target.closest("select[data-fb]"); if (!s) return;
  setQueue(s.dataset.fb, { o: s.value }); toast(`${Object.keys(S.queue).length} ideas con valoración o nota pendientes`);
});
document.addEventListener("input", (ev) => {   // typing must not re-render (keeps the keyboard open)
  const a = ev.target.closest("textarea[data-note]"); if (a) setQueue(a.dataset.note, { n: a.value });
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
// Android app (live UI from Pages, or the bundled offline copy): no service worker needed.
const IN_APK = location.hostname === "appassets.androidplatform.net" || navigator.userAgent.includes("IdeaScrapperApp/");
if (!IN_APK && "serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
render(); refresh();
