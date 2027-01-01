"use strict";
// Learning Observatory. Every line comes from a record written by the agent or from GitHub's own run status.
const STAGE_ICON = { pending: "▫️", running: "⏳", completed: "✅", skipped: "⏭", failed: "❌", retry: "🔁" };
const STAGE_ES = { pending: "Pendiente", running: "En ejecución", completed: "Completada", skipped: "Omitida", failed: "Fallida", retry: "Pendiente de reintento" };
const EVENT_ES = { completed: "Aplicado", awaiting_llm: "Aplicado · nota pendiente de resumir", failed: "No aplicado", reverted: "Corregido por ti" };
const clock = (t) => t ? new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
const dateTime = (t) => t ? new Date(t).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
function span(a, b) {
  const s = Math.round((new Date(b) - new Date(a)) / 1000);
  return !(s >= 0) ? "—" : s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${s % 60} s` : s < 172800 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} días`;
}
const stageLine = (s) => `<li><span>${STAGE_ICON[s.status] || "▫️"}</span><span class="grow"><b>${esc(s.name)}</b> <span class="muted">${STAGE_ES[s.status] || ""}${s.detail ? " · " + esc(s.detail) : ""}</span></span><span class="muted">${clock(s.at)}</span></li>`;
const ideaTitle = (id, fallback) => (S.catalog?.ideas || []).find((i) => i.id === id)?.title || fallback || id;
const STATE_ES = { new: "Nueva", reviewing: "En revisión", saved: "⭐ Guardada", interesting_business: "💼 Interesante: negocio", interesting_learning: "🎓 Interesante: aprender",
  building: "🚀 En desarrollo", awaiting_evidence: "🔍 Pendiente de evidencia", discarded: "🗑 Descartada", archived: "📦 Archivada", reconsider: "🔄 Propuesta para reconsiderar" };

function whatWasSaid(f) {
  const out = [];
  if (f.outcome) out.push(OUTCOME_ES[f.outcome] || f.outcome);
  if (f.state) out.push("Estado: " + (f.state === "restore" ? "↩ Restaurar" : STATE_ES[f.state] || f.state));
  if (f.revert_of) out.push("↩ Corregir un evento anterior");
  if (f.note) out.push("«" + f.note + "»");
  return esc(out.join(" · "));
}
// The GitHub run that will (or did) read this event: the first one created after it was saved.
function runFor(e) {
  const t = new Date(e.sent_at) - 5000;
  return [...S.runs].reverse().find((r) => new Date(r.created_at) >= t && (r.status !== "completed" || r.conclusion === "success"))
    || S.runs.find((r) => new Date(r.created_at) >= t);
}
function waitingCard(e) {
  const r = runFor(e), names = ["Validación y deduplicación", "Clasificación", "Actualización", "Persistencia"];
  let st = "pending", detail = "GitHub todavía no ha creado el proceso", retry = Date.now() - new Date(e.sent_at) > 120000;
  if (r) {
    retry = false;
    if (r.status === "completed") {
      if (r.conclusion === "success") { st = "completed"; detail = "terminado; falta descargar el resultado"; }
      else { st = "retry"; detail = r.conclusion === "cancelled" ? "cancelado: tu feedback sigue guardado" : "falló: tu feedback sigue guardado"; retry = true; }
    } else if (r.status === "in_progress") {
      const step = (S.jobs || []).flatMap((j) => j.steps || []).find((x) => x.status === "in_progress");
      st = "running"; detail = step ? step.name : "en marcha";
    } else detail = "en cola de GitHub";
  }
  return `<div class="card"><b>${esc(ideaTitle(e.idea_id))}</b><div class="muted">${whatWasSaid(e)}</div>
    <ul class="stages">${stageLine({ name: e.legacy ? "Enviado a GitHub" : "Registrado en tu repo privado", status: "completed", at: e.sent_at })}
    ${stageLine({ name: "Proceso en GitHub", status: st, detail })}${names.map((n) => stageLine({ name: n, status: "pending" })).join("")}</ul>
    <p class="muted">Esperando desde hace ${span(e.sent_at, new Date())}. Suele tardar alrededor de un minuto: el agente arranca en GitHub, no en tu teléfono.</p>
    ${retry ? `<button data-act="sync">🔁 Reintentar</button>` : ""}</div>`;
}
function changeRows(ev) {
  const name = (p) => p.replace("commercial[", "Comercial · ").replace("engineering[", "Crecimiento · ").replace("career[", "Carrera · ").replace("risk[", "Riesgo · ").replace("]", "").replace(/_/g, " ");
  return ev.changes.length ? `<table><tr><th>Parámetro</th><th>Antes</th><th>Después</th><th>Cambio</th></tr>${ev.changes.map((c) =>
    `<tr><td>${esc(name(c.param))}</td><td>${esc(c.before)}</td><td>${esc(c.after)}</td><td>${c.delta > 0 ? "+" : ""}${esc(c.delta)}</td></tr>`).join("")}</table>`
    : `<p><b>Ningún parámetro ha cambiado.</b></p>`;
}
function eventCard(ev) {
  const l = ev.llm || {}, canRevert = ["feedback", "note", "state"].includes(ev.kind) && ["completed", "awaiting_llm"].includes(ev.status)
    && !S.outbox.concat(S.sent).some((x) => x.revert_of === ev.event_id);
  return `<div class="card"><div class="row"><b class="grow">${esc(ev.idea_title || ev.idea_id || "Ajuste del sistema")}</b><span class="pill ${ev.status}">${EVENT_ES[ev.status] || esc(ev.status)}</span></div>
    <div class="muted">${whatWasSaid(ev.feedback || {})}</div>
    <p>${esc(ev.justification)}</p>
    ${changeRows(ev)}
    ${ev.transition ? `<p class="muted">Estado: ${STATE_ES[ev.transition.from] || ev.transition.from} → ${STATE_ES[ev.transition.to] || ev.transition.to}</p>` : ""}
    ${(ev.alternatives || []).length ? `<p class="muted">Alternativas de acceso a datos:</p><ul class="muted">${ev.alternatives.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : ""}
    <details><summary>Ver cómo se procesó</summary>
      <ul class="stages">${ev.client_at ? stageLine({ name: "Feedback registrado", status: "completed", at: ev.client_at }) : ""}${ev.stages.map(stageLine).join("")}</ul>
      <table>
        <tr><td>Tipo de aprendizaje</td><td>${esc(ev.learning_type || "—")}</td></tr><tr><td>Alcance</td><td>${esc(ev.scope || "—")}</td></tr>
        <tr><td>Versión del aprendizaje</td><td>v${ev.version_before ?? "—"} → v${ev.version_after ?? "—"}</td></tr>
        <tr><td>De tu teléfono al resultado</td><td>${ev.client_at ? span(ev.client_at, ev.finished_at) : "—"}</td></tr>
        <tr><td>Claude</td><td>${l.used ? `${esc(l.model)} · ${l.input_tokens + l.output_tokens} tokens · ${fmt(l.cost_eur, 5)} €${l.shared_by > 1 ? ` (una llamada para ${l.shared_by} notas)` : ""}` : "no se ha usado"}</td></tr>
        <tr><td>Comprobaciones</td><td>${(ev.validations || []).map((v) => `${v.ok ? "✅" : "❌"} ${esc(v.check)}`).join("<br>") || "—"}</td></tr>
        ${ev.duplicates ? `<tr><td>Repeticiones ignoradas</td><td>${ev.duplicates}</td></tr>` : ""}${ev.attempts > 1 ? `<tr><td>Intentos</td><td>${ev.attempts}</td></tr>` : ""}
        <tr><td>Identificador</td><td><code>${esc(ev.event_id)}</code></td></tr>
      </table></details>
    ${canRevert ? `<button data-act="revert" data-idea="${esc(ev.idea_id)}" data-event="${esc(ev.event_id)}">↩ Deshacer este aprendizaje</button>` : ""}</div>`;
}
function viewObservatory() {
  const L = S.learning;
  const waiting = S.sent.map(waitingCard).join("");
  if (!L) return waiting + syncCard("El registro de aprendizaje se crea en la primera sincronización con la versión 3.0.");
  const n = L.by_status || {}, v = L.versions[L.versions.length - 1];
  return `<div class="tiles">
      <div class="card tile"><div class="k">Eventos procesados</div><div class="v">${(n.completed || 0) + (n.awaiting_llm || 0) + (n.reverted || 0)}</div><div class="d">${S.sent.length} en camino</div></div>
      <div class="card tile"><div class="k">No aplicados</div><div class="v">${n.failed || 0}</div><div class="d">${n.awaiting_llm || 0} notas por resumir</div></div></div>
    <p class="muted">Versión del aprendizaje: <b>v${v ? v.version : 0}</b>. Son ajustes de pesos con reglas explícitas, no entrenamiento de un modelo.</p>
    ${waiting}${L.events.slice(0, S.eventsShown).map(eventCard).join("") || `<div class="card muted">Valora una idea y aquí verás qué aprende el agente, paso a paso.</div>`}
    ${L.events.length > S.eventsShown ? `<button class="big" data-act="more-events">Ver más (${L.events.length - S.eventsShown})</button>` : ""}
    ${L.total > L.events.length && S.eventsShown >= L.events.length ? `<p class="muted">Se muestran los ${L.events.length} más recientes de ${L.total}; todos siguen en tu base de datos.</p>` : ""}`;
}
function syncCard(text) { return `<div class="card"><p>${text}</p><button class="primary big" data-act="sync">🔄 Sincronizar ahora</button><p class="muted">No genera ideas ni gasta presupuesto. Tarda alrededor de un minuto.</p></div>`; }
function viewLearn() {
  const seg = (k, n) => `<button data-learn="${k}" class="${S.learnTab === k ? "primary" : ""} grow">${n}</button>`;
  return `<div class="row" style="margin-top:10px">${seg("events", "Observatorio")}${seg("metrics", "Métricas")}</div>` + (S.learnTab === "events" ? viewObservatory() : viewMetrics());
}
function calibrationHistory() {
  const vs = S.learning?.versions || [];
  if (vs.length < 2) return "";
  const keys = new Set(vs.flatMap((v) => Object.keys(v.calibration.commercial || {})));
  const last = vs[vs.length - 1].calibration.commercial || {};
  const top = [...keys].sort((a, b) => Math.abs((last[b] ?? 1) - 1) - Math.abs((last[a] ?? 1) - 1)).slice(0, 3);
  if (!top.length) return "";
  const colors = ["var(--c0)", "var(--c1)", "var(--c2)"];
  return `<div class="card"><b>Evolución de la calibración comercial</b><p class="muted">Un punto por versión del aprendizaje. 1,00 = neutro. Los 3 sectores que más se han movido.</p>
    ${lineChart(top.map((s, n) => ({ name: s.replace(/_/g, " "), color: colors[n], values: vs.map((v) => v.calibration.commercial?.[s] ?? 1) })), { yMin: 0.6, yMax: 1.4, unit: "v" })}</div>`;
}
function viewMetrics() {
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
  ${calibrationHistory()}
  <div class="card"><b>Tus valoraciones</b>${hbars(fb, { fmtv: (v) => fmt(v, 0) })}</div>`;
}

