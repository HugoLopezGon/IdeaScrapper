"use strict";
// Outbox: what you decided on this phone and the agent has not confirmed yet. Two lists, both on this device:
//   S.outbox  not sent          S.sent  saved in your private repo, waiting for the agent's record
// Each event has an id. Resending the same event is harmless: the agent applies each id once.
const store = (k, v) => localStorage.setItem(k, JSON.stringify(v));
const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch (e) { return d; } };
const newId = () => "app-" + (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 14));

function loadOutbox() {
  const box = load("is_outbox", []);
  // Drafts written by app 2.x: idea_id → "outcome" or {o, n}
  for (const [id, q] of Object.entries(load("is_queue", {}))) {
    const o = typeof q === "string" ? q : q.o, n = typeof q === "string" ? "" : q.n;
    if (o || n) box.push({ event_id: newId(), idea_id: id, outcome: o || "", note: n || "", state: "", created_at: new Date().toISOString() });
  }
  store("is_outbox", box); localStorage.removeItem("is_queue");
  return box;
}
function saveOutbox() { store("is_outbox", S.outbox); store("is_sent", S.sent); }
const draftOf = (id) => S.outbox.find((e) => e.idea_id === id && !e.revert_of);

// Any change gets a new id: an id always means exactly one content.
function setDraft(id, patch) {
  const d = Object.assign({ idea_id: id, outcome: "", note: "", state: "" }, draftOf(id), patch, { event_id: newId(), created_at: new Date().toISOString() });
  S.outbox = S.outbox.filter((e) => e !== draftOf(id));
  if (d.outcome || d.state || d.note.trim()) S.outbox.push(d);
  saveOutbox();
}
function queueRevert(id, eventId) {
  if (S.outbox.concat(S.sent).some((e) => e.revert_of === eventId)) return;
  S.outbox.push({ event_id: newId(), idea_id: id, revert_of: eventId, created_at: new Date().toISOString() }); saveOutbox();
}

const serverState = (i) => i.state || "new";
// State after applying what is still on its way, so a discarded idea leaves the active views at once.
function stateOf(i) {
  let s = serverState(i);
  for (const e of S.sent.concat(S.outbox)) {
    if (e.idea_id !== i.id || e.revert_of) continue;
    const mapped = S.catalog?.outcome_state?.[e.outcome];
    if (e.state === "restore") s = "reviewing"; else s = e.state || mapped || s;
  }
  return s;
}
const isActive = (s) => (S.catalog?.active_states || ["new"]).includes(s);

async function ensurePrivate() {
  if (S.privateOk === S.cfg.data) return;
  const r = await gh(dataRepo());
  if (r.private !== true) throw new Error("Tu repo de datos NO es privado: no se envía nada");
  S.privateOk = S.cfg.data;
}
async function sendOutbox() {
  const now = new Date().toISOString();
  if (S.notesToken) {
    await ensurePrivate();
    const batch = [...S.outbox];
    if (batch.length) {
      await putInbox(batch);
      S.outbox = S.outbox.filter((e) => !batch.includes(e));
      S.sent.push(...batch.map((e) => ({ ...e, sent_at: now }))); saveOutbox();
    }
    await dispatch({ mode: "feedback", feedback: "" });   // if this fails the events are already safe in the inbox
    return "Guardado en tu repo privado: míralo en Aprendizaje";
  }
  // Without the notes token only plain ratings can travel (ids and outcome, no text).
  const plain = S.outbox.filter((e) => e.outcome && !e.note && !e.state);
  if (!plain.length) throw new Error("Para enviar notas y decisiones añade el «Token de notas» en Ajustes");
  await dispatch({ mode: "feedback", feedback: plain.map((e) => `${e.idea_id}:${e.outcome}`).join(",") });
  S.outbox = S.outbox.filter((e) => !plain.includes(e));
  S.sent.push(...plain.map((e) => ({ ...e, sent_at: now, legacy: true }))); saveOutbox();
  return S.outbox.length ? "Valoraciones enviadas. Las notas necesitan el «Token de notas»" : "Enviado: míralo en Aprendizaje";
}
// An event is confirmed only when the agent's own record of it exists.
const confirmation = (e) => (S.learning?.events || []).find((r) => r.event_id === e.event_id
  || (e.legacy && r.idea_id === e.idea_id && r.feedback?.outcome === e.outcome && r.received_at >= e.sent_at.slice(0, 19)));
function settleSent() { S.sent = S.sent.filter((e) => !confirmation(e)); saveOutbox(); }

function pendingBar() {
  if (!S.outbox.length) return "";
  const n = S.outbox.length;
  return `<div class="card alertw"><div class="row"><span class="grow"><b>${n}</b> ${n === 1 ? "cambio" : "cambios"} sin enviar</span><button class="primary" id="sendfb">Enviar</button></div></div>`;
}
