"use strict";
// Idea views. The portfolio is the agent's recommendation; the catalog holds every idea ever generated.
const VIEWS = {
  portfolio: ["Portfolio recomendado", (i, s) => i.in_portfolio && isActive(s), "La selección del agente. El resto sigue en el catálogo."],
  all: ["Catálogo completo", () => true, "Todas las ideas generadas, seleccionadas o no, también las descartadas."],
  favs: ["Favoritas", (i, s) => ["saved", "interesting_business", "interesting_learning"].includes(s), "Las que has guardado o marcado como interesantes."],
  building: ["En desarrollo", (i, s) => s === "building", "Las que estás construyendo."],
  validate: ["Pendientes de validación", (i, s) => s === "awaiting_evidence", "Les falta evidencia o es pronto: se reevaluarán."],
  future: ["Futuras o fuera de presupuesto", (i, s) => i.within_budget === false && isActive(s), "Su MVP estimado supera tu tope por idea."],
  reconsider: ["Para reconsiderar", (i, s) => s === "reconsider", "Las descartaste, pero su mercado ha cambiado. Decides tú."],
  discarded: ["Historial de descartadas", (i, s) => s === "discarded" || s === "archived", "Nada se borra: conservan notas, puntuaciones y motivo."],
};
const DISCARD = [["not_interested", "No me interesa (gusto personal)"], ["bad_idea", "Creo que es mala idea"], ["commercial_risk", "Demasiado riesgo comercial"], ["inaccessible_dependency", "No tengo acceso a lo que necesita"]];
const ORIGIN = { real: "🟢 Señales reales", mixed: "🟡 Señales reales y sintéticas", synthetic: "⚪ Datos de demostración", hypothesis: "🟡 Hipótesis sin señales" };
const RANGES = [["commercial", "Comercial mín.", 1], ["engineering_growth", "Crecimiento mín.", 1], ["career_capital", "Carrera mín.", 1], ["novelty", "Novedad mín.", 1],
  ["evidence_confidence", "Evidencia mín.", 1], ["execution_risk", "Riesgo máx.", -1]];
const PAGE = 20;
const emptyFilters = () => ({ q: "", sector: "", strategy: "", run: "", state: "", tech: "", origin: "", fb: "", cost: "", weeks: "", ...Object.fromEntries(RANGES.map(([k]) => [k, ""])) });
const pretty = (x) => String(x).replace("recipe:", "✨ ").replace(/_/g, " ");

function chip(c) { const [n, i] = CAT[c] || [c, 0]; return `<span class="chip" style="background:var(--c${i});${i === 3 ? "color:#0b0b0b" : ""}">${esc(n)}</span>`; }
function scoreBars(sc) {
  return `<div class="bars">${SCORE.map(([k, n]) => {
    const s = sc[k]; const est = s.basis === "observed" ? "" : " est";
    return `<span>${n}${est ? " ~" : ""}</span><div class="bar ${k === "execution_risk" ? "risk" : ""}${est}"><i style="width:${s.v * 10}%"></i></div><span>${fmt(s.v)}</span>`;
  }).join("")}</div>`;
}
function sorted(items) {
  const rank = new Map((S.kpis?.portfolio || []).map((p, n) => [p.id, n]));
  const agent = (i) => -(rank.has(i.id) ? rank.get(i.id) : 1000 + (i.pareto_rank ?? 999));
  const key = { agent, goal: (i) => i.scores ? goalScore(i) : -99, risk: (i) => i.scores ? -i.scores.execution_risk.v : -99,
    recent: (i) => new Date(i.created_at).getTime() }[S.sort] || ((i) => i.scores?.[S.sort]?.v ?? -1);
  return [...items].sort((a, b) => key(b) - key(a));
}
const plain = (t) => String(t).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
function matches(i, f) {
  if (f.q && !plain(f.q).split(/\s+/).every((w) => plain([i.title, i.problem, i.customer, i.sector, i.technologies.join(" "), (i.notes || []).join(" ")].join(" ")).includes(w))) return false;
  if ((f.sector && i.sector !== f.sector) || (f.strategy && i.strategy !== f.strategy) || (f.run && i.run !== f.run) || (f.state && stateOf(i) !== f.state)
    || (f.tech && !i.technologies.includes(f.tech)) || (f.origin && i.origin !== f.origin)) return false;
  if (f.fb && (f.fb === "yes") !== !!(i.feedback || (i.notes || []).length)) return false;
  for (const [k, , dir] of RANGES) if (f[k] !== "" && !(i.scores && dir * i.scores[k].v >= dir * Number(f[k]))) return false;
  if (f.cost !== "" && !(i.mvp_cost <= Number(f.cost))) return false;
  return f.weeks === "" || i.mvp_weeks <= Number(f.weeks);
}
function visibleIdeas() { return sorted(S.catalog.ideas.filter((i) => VIEWS[S.view][1](i, stateOf(i)) && matches(i, S.filters))); }

function filterPanel() {
  const all = S.catalog.ideas, f = S.filters;
  const uniq = (get) => [...new Set(all.flatMap(get))].filter(Boolean).sort();
  const sel = (k, label, opts) => `<label>${label}<select data-filter="${k}"><option value="">Cualquiera</option>${opts.map(([v, n]) => `<option value="${esc(v)}" ${f[k] === v ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>`;
  const num = (k, label, max) => `<label>${label}<input type="number" inputmode="decimal" min="0" max="${max}" data-filter="${k}" value="${esc(f[k])}" placeholder="—"></label>`;
  const runs = uniq((i) => [i.run]).reverse().map((r) => [r, r.replace(/^run_(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d).*/, "$3/$2/$1 $4:$5")]);
  const on = Object.entries(f).filter(([k, v]) => k !== "q" && v !== "").length;
  return `<details ${S.filtersOpen ? "open" : ""} id="filters"><summary>Filtros${on ? ` · ${on} activos` : ""}</summary><div class="filters">
    ${sel("sector", "Sector", uniq((i) => [i.sector]).map((x) => [x, pretty(x)]))}${sel("strategy", "Estrategia", uniq((i) => [i.strategy]).map((x) => [x, STRAT_ES[x] || pretty(x)]))}
    ${sel("run", "Fecha y ejecución", runs)}${sel("state", "Estado", Object.entries(STATE_ES))}
    ${sel("tech", "Tecnología", uniq((i) => i.technologies).map((x) => [x, pretty(x)]))}${sel("origin", "Respaldo", Object.entries(ORIGIN))}
    ${sel("fb", "Con feedback", [["yes", "Sí"], ["no", "No"]])}
    ${RANGES.map(([k, n]) => num(k, n, 10)).join("")}${num("cost", "Coste MVP máx. (€)", 9999)}${num("weeks", "Semanas MVP máx.", 999)}
  </div>${on ? `<button data-act="clear-filters">Quitar filtros</button>` : ""}</details>`;
}
function why(i) {
  const d = i.decision;
  if (!d) return `<p class="muted">Anterior a la versión 3.0: no se guardó el motivo de selección.</p>`;
  const reason = d.reason.replace("best Pareto-ranked", "mejor de su categoría:").replace("protected novelty slot", "hueco reservado a la novedad")
    .replace("protected growth slot (extraordinary learning return)", "hueco reservado a un aprendizaje extraordinario").replace(/^Pareto front (\d+)$/, "buen equilibrio entre objetivos (frente de Pareto $1)");
  return `<p class="muted"><b>${d.selected ? "Por qué está en el portfolio" : "Por qué no está en el portfolio"}:</b> ${esc(reason)}.</p>`;
}
function closedInfo(i) {
  const t = [...(i.history || [])].reverse().find((h) => ["discarded", "archived", "reconsider"].includes(h.to));
  if (!t) return "";
  if (t.to === "reconsider" && t.evidence) {
    const e = t.evidence;
    return `<div class="note"><b>Qué ha cambiado</b><br>La demanda observada en ${esc(pretty(e.sector))} ha pasado de ${fmt(e.demand_before)} a ${fmt(e.demand_now)}, con ${e.new_signals} señales nuevas desde que la descartaste (${esc(OUTCOME_ES[e.discarded_because] || "decisión manual")}).
      <ul>${(e.examples || []).map((x) => `<li>${/^https:\/\//.test(x.url) ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a>` : esc(x.title)}</li>`).join("")}</ul></div>`;
  }
  return `<div class="note"><b>${t.to === "archived" ? "Archivada" : "Descartada"}</b> el ${new Date(t.at).toLocaleDateString()}: ${esc(OUTCOME_ES[t.reason] || "decisión manual")}${t.note ? ` · «${esc(t.note)}»` : ""}</div>`;
}
function ideaCard(i) {
  const s = stateOf(i), d = draftOf(i.id), busy = S.sent.some((e) => e.idea_id === i.id);
  const rated = Object.entries(OUTCOME_ES).filter(([o]) => (S.kpis?.outcomes || Object.keys(OUTCOME_ES)).includes(o));
  const btn = (act, label, cls = "") => `<button class="${cls}" data-act="${act}" data-idea="${esc(i.id)}">${label}</button>`;
  return `<div class="card" data-card="${esc(i.id)}">
    ${S.sort === "goal" && i.scores ? `<span class="chip" style="background:var(--s1)">🎯 ${fmt(goalScore(i))}</span>` : ""}<b>${esc(i.title)}</b>
    ${i.strategy === "founder_refinement" ? `<div class="muted">✍️ Versión matizada con tu nota</div>` : ""}
    <div><span class="pill">${STATE_ES[s] || esc(s)}</span> ${d ? `<span class="pill awaiting_llm">sin enviar</span>` : busy ? `<span class="pill awaiting_llm">procesándose</span>` : ""}</div>
    <div class="muted">${esc(pretty(i.sector))} · ${esc(STRAT_ES[i.strategy] || pretty(i.strategy))} · ${ORIGIN[i.origin] || ""}${i.scores ? `<br>MVP ${fmt(i.mvp_weeks)} sem / ${fmt(i.mvp_cost, 0)} € · aprender ${fmt(i.learning_weeks)} sem` : ""}</div>
    <div>${i.categories.map(chip).join("")}</div>
    ${closedInfo(i)}
    ${i.scores ? scoreBars(i.scores) : `<p class="muted">Sin evaluar: su ejecución no llegó a terminar.</p>`}
    ${why(i)}
    ${(i.missing_skills || []).length ? `<p class="muted">Aprenderías: ${i.missing_skills.map((x) => esc(pretty(x))).join(", ")}</p>` : ""}
    ${(i.notes || []).length ? `<p class="muted">Tus notas: ${i.notes.map((n) => "«" + esc(n) + "»").join(" · ")}</p>` : ""}
    <div class="row wrap">
      ${i.report ? `<button data-report="${esc(i.report)}">Informe</button><button data-copy="${esc(i.report)}" aria-label="Copiar informe">📋</button>` : ""}
      ${i.report && window.IdeaAndroid?.share ? `<button data-share="${esc(i.report)}" aria-label="Compartir informe">📤</button>` : ""}
      ${s === "reconsider" ? btn("restore", "✅ Reconsiderar", "primary") + btn("keep", "Mantener descartada") : isActive(s)
        ? (s === "saved" ? "" : btn("save", "⭐ Guardar")) + btn("ask-discard", "🗑 Descartar") : btn("restore", "↩ Restaurar", "primary")}
    </div>
    ${S.discarding === i.id ? `<div class="note"><label>¿Por qué la descartas?<select id="why-discard">${DISCARD.map(([v, n]) => `<option value="${v}">${n}</option>`).join("")}</select></label>
      <p class="muted">Solo «mala idea» y «riesgo comercial» ajustan el valor comercial del sector. Podrás restaurarla.</p>
      <div class="row">${btn("discard", "Descartar", "danger")}${btn("cancel-discard", "Cancelar")}</div></div>` : ""}
    <details ${d?.note || S.openCard === i.id ? "open" : ""}><summary>Valorar, anotar o cambiar de estado</summary>
      <label>Valoración<select data-fb="${esc(i.id)}"><option value="">Sin valorar</option>${rated.map(([o, n]) => `<option value="${o}" ${o === (d?.outcome || i.feedback) ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>
      <label>Estado<select data-state="${esc(i.id)}"><option value="">Mantener</option>${Object.entries(STATE_ES).filter(([k]) => !["new", "reconsider"].includes(k) && k !== s).map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select></label>
      <textarea data-note="${esc(i.id)}" rows="2" maxlength="1000" placeholder="✍️ Nota: qué matizarías">${esc(d?.note || "")}</textarea>
      ${i.feedback_event ? `<button data-act="revert" data-idea="${esc(i.id)}" data-event="${esc(i.feedback_event)}">↩ Retirar mi valoración</button>` : ""}
    </details>
    <div class="report" id="r-${esc(i.id)}"></div></div>`;
}
function ideaList() {
  const items = visibleIdeas(), shown = items.slice(0, S.shown);
  return `<p class="muted">${items.length} ${items.length === 1 ? "idea" : "ideas"}${items.length > shown.length ? ` · mostrando ${shown.length}` : ""} de ${S.catalog.total} en total</p>
    ${shown.map(ideaCard).join("") || `<div class="card muted">No hay ideas aquí${Object.values(S.filters).some((v) => v !== "") ? " con estos filtros" : ""}.</div>`}
    ${items.length > shown.length ? `<button class="big" data-act="more">Ver ${Math.min(PAGE, items.length - shown.length)} más</button>` : ""}`;
}
function viewIdeas() {
  if (!S.catalog) return S.kpis ? syncCard("El catálogo completo se crea en la primera sincronización con la versión 3.0.") : `<div class="card muted">Sin datos todavía.</div>`;
  const count = (k) => S.catalog.ideas.filter((i) => VIEWS[k][1](i, stateOf(i))).length;
  const lessons = (S.kpis?.lessons || []).map((l) => `<li>${esc(l.text)}</li>`).join("");
  return `<div class="card">
      <label for="view-sel" style="margin-top:0">Vista</label><select id="view-sel">${Object.entries(VIEWS).map(([k, v]) => `<option value="${k}" ${k === S.view ? "selected" : ""}>${v[0]} (${count(k)})</option>`).join("")}</select>
      <p class="muted">${VIEWS[S.view][2]}</p>
      <input id="search" type="search" placeholder="Buscar en título, problema, cliente, tecnología…" value="${esc(S.filters.q)}" aria-label="Buscar ideas">
      <label for="sort">Ordenar por</label><select id="sort">${Object.entries(SORTS).map(([v, n]) => `<option value="${v}" ${v === S.sort ? "selected" : ""}>${n}</option>`).join("")}</select>
      ${S.sort === "goal" ? `<p class="muted">0,4·Carrera + 0,3·Crecimiento + 0,2·Comercial − 0,1·Riesgo.</p>` : ""}
      ${filterPanel()}</div>
    ${lessons && S.view === "portfolio" ? `<details class="card"><summary>Lo que ha aprendido de tus notas</summary><ul class="muted">${lessons}</ul></details>` : ""}
    <p class="muted">"~" y barras atenuadas = estimado; sólidas = observado.</p>
    <div id="idea-list">${ideaList()}</div>`;
}
const refreshList = () => { const el = $("#idea-list"); if (el) el.innerHTML = ideaList(); };

const discarded = (id) => S.outbox.some((e) => e.idea_id === id && (e.state === "discarded" || S.catalog.outcome_state[e.outcome] === "discarded"));
function ideaAction(act, t) {
  const id = t.dataset.idea, idea = S.catalog?.ideas.find((i) => i.id === id);
  if (act === "more") { S.shown += PAGE; refreshList(); return; }
  if (act === "clear-filters") { S.filters = emptyFilters(); S.shown = PAGE; render(); return; }
  if (act === "ask-discard") { S.discarding = id; refreshList(); return; }
  if (act === "cancel-discard") { S.discarding = null; refreshList(); return; }
  if (act === "discard") { const o = $("#why-discard").value; S.discarding = null; setDraft(id, { outcome: o, state: "" }); toast("Descartada. Está en «Historial de descartadas»"); }
  if (act === "keep") { setDraft(id, { state: "discarded", outcome: "" }); toast("Sigue descartada"); }
  if (act === "save") { setDraft(id, { state: "saved" }); toast("Guardada en favoritas"); }
  if (act === "restore") {
    // Still on this phone and active for the agent: undoing the draft is enough.
    if (discarded(id) && isActive(serverState(idea))) setDraft(id, { outcome: "", state: "" }); else setDraft(id, { state: "restore", outcome: "" });
    toast("Restaurada");
  }
  render();
}
