"""Learning events: every rating, note, decision or correction from the founder, processed exactly once.

One event = one database transaction. Either every effect is saved together with its record
(stages, before/after, justification), or nothing is and the failure itself is recorded and retried.
The stages below are written as they really happen; the phone shows these records, never an animation.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from . import lifecycle
from .knowledge import TECHNOLOGIES
from .learning import CALIB_MAX, CALIB_MIN, REQUEUE, UPDATES, compute_calibration, save_calibration, stored_calibration
from .models import Idea, Outcome, stable_id, utcnow
from .preferences import clean_note
from .storage import Store

IDEA_ID = re.compile(r"idea_[0-9a-f]{12}")
EVENT_ID = re.compile(r"[A-Za-z0-9_-]{8,80}")
MAX_ATTEMPTS = 3
STAGES = (("received", "Recibido por el agente"), ("validated", "Validación y deduplicación"),
          ("classified", "Clasificación"), ("scoped", "Alcance del aprendizaje"), ("updated", "Actualización de estado"),
          ("llm", "Intervención de Claude"), ("checked", "Validación de los cambios"), ("persisted", "Persistencia"))

# outcome → (type of learning, scope, why). Explicit rules: the explanation shown is the rule that ran.
RULES: dict[Outcome, tuple[str, str, str]] = {
    Outcome.BAD_IDEA: ("evaluación comercial", "sector", "Juzgas mala la oportunidad: baja ligeramente la calibración comercial del sector."),
    Outcome.COMMERCIAL_RISK: ("evaluación comercial", "sector", "Ves riesgo comercial: baja un poco la calibración comercial del sector."),
    Outcome.INACCESSIBLE_DEPENDENCY: ("restricción contextual", "idea y riesgo del sector",
                                      "No tener acceso es una restricción tuya, no un defecto del mercado: el valor comercial no cambia; sube un poco el riesgo de ejecución."),
    Outcome.HIGH_TECH_COMPLEXITY: ("riesgo de ejecución", "sector", "La complejidad se refleja solo en el riesgo; el valor comercial y el formativo no cambian."),
    Outcome.MISSING_SKILLS: ("capacidades actuales", "idea", "Lo que aún no sabes no penaliza la idea: pasa a tu lista de aprendizaje."),
    Outcome.BAD_IMPLEMENTATION: ("ejecución", "idea", "Falló la implementación, no la idea: se reevaluará sin tocar ninguna calibración."),
    Outcome.WRONG_HYPOTHESIS: ("hipótesis", "idea", "La hipótesis era errónea: se reevaluará, sin tocar ninguna calibración."),
    Outcome.MISSING_EVIDENCE: ("calidad de evidencia", "idea", "Falta evidencia: queda pendiente y se reevaluará, sin tocar ninguna calibración."),
    Outcome.PREMATURE: ("momento de mercado", "idea", "Es pronto: queda pendiente y se reevaluará, sin tocar ninguna calibración."),
    Outcome.ACCEPTABLE_RISK: ("riesgo de ejecución", "idea", "Aceptas el riesgo: no hay nada que corregir en los modelos."),
    Outcome.ACCEPTED: ("interés declarado", "sector", "Te interesa como negocio: suben un poco las calibraciones del sector."),
    Outcome.PURSUING: ("interés declarado", "sector", "Vas a construirla: suben un poco las calibraciones del sector."),
    Outcome.LEARNING_PROJECT: ("valor de aprendizaje", "sector", "Te interesa para aprender: suben crecimiento y carrera; la comercial no se toca."),
    Outcome.NOT_INTERESTED: ("preferencia personal", "idea", "Es una preferencia personal, no evidencia de mercado: ninguna puntuación cambia."),
}


def now_ms() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Rejected(ValueError):
    """The event cannot be applied. Kept, with the reason, never dropped silently."""


def data_access_options(idea: Idea) -> list[str]:
    """Deterministic alternatives when the founder cannot reach the data an idea needs."""
    out = ["Piloto con un cliente que aporte sus propios datos", "Datos públicos o abiertos del sector para la primera versión"]
    if any(TECHNOLOGIES[t].data_dependency > 0 for t in idea.technologies):
        out.append("Datos sintéticos solo para probar la técnica (no validan la demanda)")
    return out


def _when(value: Any, now: str) -> str:
    """Client clock, normalised to UTC and never in the future; server time when unusable."""
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        iso = t.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    except (ValueError, OverflowError):
        return now
    return min(iso, now)


def _diff(before: dict[str, dict[str, float]], after: dict[str, dict[str, float]]) -> list[dict[str, Any]]:
    out = []
    for m in after:
        for sector in sorted(set(before.get(m, {})) | set(after[m])):
            b, a = before.get(m, {}).get(sector, 1.0), after[m].get(sector, 1.0)
            if abs(a - b) > 1e-9:
                out.append({"param": f"{m}[{sector}]", "before": round(b, 4), "after": round(a, 4), "delta": round(a - b, 4)})
    return out


class EventProcessor:
    def __init__(self, store: Store, cfg: dict[str, Any]):
        self.store = store
        self.cfg = cfg

    # ---------------- public ----------------
    def process(self, payload: dict[str, Any], source: str = "phone") -> dict[str, Any]:
        event_id = str(payload.get("event_id") or "")
        if not EVENT_ID.fullmatch(event_id):
            event_id = stable_id(json.dumps(payload, sort_keys=True, default=str), prefix="bad_")
        row = self.store.conn.execute("SELECT * FROM learning_events WHERE event_id=?", (event_id,)).fetchone()
        if row and not (row["status"] == "failed" and row["attempts"] < MAX_ATTEMPTS):
            rec = json.loads(row["record"])
            rec["duplicates"] = rec.get("duplicates", 0) + 1
            self._save(rec, json.loads(row["payload"]), row["attempts"])
            return rec | {"duplicate": True}
        self.reconcile()          # start from a state that matches the ratings already in force
        return self._attempt(event_id, payload, source, (row["attempts"] if row else 0) + 1,
                             row["received_at"] if row else utcnow())

    def retry_failed(self) -> int:
        rows = self.store.conn.execute("SELECT payload, record FROM learning_events WHERE status='failed' AND attempts<? ORDER BY seq",
                                       (MAX_ATTEMPTS,)).fetchall()
        for r in rows:
            self.process(json.loads(r["payload"]), json.loads(r["record"])["source"])
        return len(rows)

    def reconcile(self) -> dict[str, Any] | None:
        """Stored calibration must equal what the ratings imply. Fixes (and records) any drift, e.g. data from 2.x."""
        before, after = stored_calibration(self.store), compute_calibration(self.store, self.cfg)
        changes = _diff(before, after)
        if not changes:
            return None
        now = utcnow()
        rec = self._blank("recalc_" + uuid.uuid4().hex[:12], "", {}, "system", 1, now)
        rec |= {"kind": "recalibration", "learning_type": "consistencia", "scope": "calibraciones", "changes": changes,
                "justification": "Calibraciones recalculadas a partir de una sola valoración por idea (la vigente). "
                                 "Las repeticiones acumuladas dejan de contar."}
        with self.store.transaction():
            rec["version_before"] = self._version()
            save_calibration(self.store, after)
            rec["version_after"] = self._new_version(rec["event_id"], after)
            for key, _ in STAGES:
                self._stage(rec, key, "skipped" if key == "llm" else "completed")
            rec |= {"status": "completed", "finished_at": now_ms()}
            self._save(rec, {}, 1)
        return rec

    # ---------------- internals ----------------
    def _blank(self, event_id: str, idea_id: str, payload: dict[str, Any], source: str, attempt: int, received: str) -> dict[str, Any]:
        return {"event_id": event_id, "idea_id": idea_id, "idea_title": "", "kind": "", "source": source, "client_at": None,
                "received_at": received, "finished_at": None, "status": "running", "attempts": attempt,
                "feedback": {k: payload.get(k) for k in ("outcome", "note", "state", "revert_of") if payload.get(k)},
                "learning_type": "", "scope": "", "version_before": None, "version_after": None, "changes": [],
                "transition": None, "alternatives": [], "justification": "",
                "llm": {"used": False, "model": None, "input_tokens": 0, "output_tokens": 0, "cost_eur": 0.0},
                "validations": [], "error": None,
                "stages": [{"key": k, "name": n, "status": "pending", "at": None, "detail": ""} for k, n in STAGES]}

    @staticmethod
    def _stage(rec: dict[str, Any], key: str, status: str, detail: str = "") -> None:
        s = next(x for x in rec["stages"] if x["key"] == key)
        s.update(status=status, at=now_ms(), detail=detail)

    def _save(self, rec: dict[str, Any], payload: dict[str, Any], attempts: int) -> None:
        self.store.conn.execute(
            "INSERT INTO learning_events(event_id, idea_id, status, attempts, received_at, payload, record) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(event_id) DO UPDATE SET status=excluded.status, attempts=excluded.attempts, record=excluded.record",
            (rec["event_id"], rec["idea_id"], rec["status"], attempts, rec["received_at"],
             json.dumps(payload, ensure_ascii=False, default=str), json.dumps(rec, ensure_ascii=False)))

    def _version(self) -> int:
        return int(self.store.conn.execute("SELECT COALESCE(MAX(version),0) FROM learning_versions").fetchone()[0])

    def _new_version(self, event_id: str, calib: dict[str, Any]) -> int:
        cur = self.store.conn.execute("INSERT INTO learning_versions(at, event_id, state) VALUES (?,?,?)",
                                      (utcnow(), event_id, json.dumps(calib)))
        return int(cur.lastrowid or 0)

    def _attempt(self, event_id: str, payload: dict[str, Any], source: str, attempt: int, received: str) -> dict[str, Any]:
        rec = self._blank(event_id, str(payload.get("idea_id") or "")[:40], payload, source, attempt, received)
        self._stage(rec, "received", "completed", f"origen: {source}")
        try:
            with self.store.transaction():
                self._apply(rec, payload, source)
                self._stage(rec, "persisted", "completed", "guardado en una sola transacción")
                rec["finished_at"] = now_ms()
                pending = next(s for s in rec["stages"] if s["key"] == "llm")["status"] == "pending"
                rec["status"] = "awaiting_llm" if pending else "completed"
                self._save(rec, payload, attempt)
        except Exception as exc:  # noqa: BLE001 - rolled back; the failure is kept and shown
            final = attempt >= MAX_ATTEMPTS
            reason = str(exc) if isinstance(exc, (Rejected, lifecycle.InvalidTransition)) else f"error interno: {type(exc).__name__}"
            failing = next((s for s in rec["stages"] if s["status"] == "pending"), rec["stages"][-1])
            for s in rec["stages"]:
                if s["status"] == "completed" and s["key"] in ("updated", "checked", "persisted"):
                    s.update(status="failed", detail="deshecho: la transacción se revirtió")
            self._stage(rec, failing["key"], "failed" if final else "retry", reason)
            rec |= {"status": "failed", "error": reason, "finished_at": now_ms(), "changes": [], "transition": None,
                    "version_after": rec["version_before"],
                    "justification": f"No se ha aplicado nada: {reason}." + ("" if final else " Se reintentará en la próxima sincronización.")}
            self._save(rec, payload, attempt)
        return rec

    def _apply(self, rec: dict[str, Any], p: dict[str, Any], source: str) -> None:
        store = self.store
        # --- validate
        if not IDEA_ID.fullmatch(str(p.get("idea_id") or "")):
            raise Rejected("identificador de idea no válido")
        idea = store.idea(p["idea_id"])
        if idea is None:
            raise Rejected("la idea no existe en el estado guardado")
        rec["idea_title"] = idea.title
        outcome_raw, target, revert_of = (str(p.get(k) or "") for k in ("outcome", "state", "revert_of"))
        note = clean_note(p.get("note"), self.cfg["notes"]["max_note_chars"])
        if outcome_raw and outcome_raw not in {o.value for o in Outcome}:
            raise Rejected("tipo de valoración desconocido")
        if target and target not in (*lifecycle.STATES, lifecycle.RESTORE):
            raise Rejected("estado desconocido")
        if not (outcome_raw or target or note or revert_of):
            raise Rejected("evento vacío")
        now = now_ms()
        at = rec["client_at"] = _when(p.get("created_at"), now)
        self._stage(rec, "validated", "completed", "primera vez que se recibe" if rec["attempts"] == 1 else f"intento {rec['attempts']}")

        before = stored_calibration(store)
        policy = json.dumps(store.get_state("strategy_stats"), sort_keys=True)
        rec["version_before"] = self._version()
        why: list[str] = []
        outcome = Outcome(outcome_raw) if outcome_raw else None

        # --- classify + scope
        if revert_of:
            rec |= {"kind": "revert", "learning_type": "corrección", "scope": "el evento corregido"}
        elif outcome:
            kind, scope, reason = RULES[outcome]
            rec |= {"kind": "feedback", "learning_type": kind, "scope": scope}
            why.append(reason)
        elif target:
            rec |= {"kind": "state", "learning_type": "decisión personal", "scope": "idea"}
            why.append("Es una decisión sobre tu lista, no un juicio de la idea: ninguna puntuación cambia.")
        else:
            rec |= {"kind": "note", "learning_type": "contexto cualitativo", "scope": "preferencias del fundador"}
            why.append("Nota de texto: alimenta tus preferencias, nunca la evidencia de mercado.")
        self._stage(rec, "classified", "completed", rec["learning_type"])
        self._stage(rec, "scoped", "completed", rec["scope"])

        # --- update
        if revert_of:
            self._revert(rec, revert_of, idea, why)
        if outcome:
            current = store.effective_feedback().get(idea.id)
            store.add_feedback(idea.id, outcome.value, source, note, rec["event_id"], at)
            if current and current["client_at"] > at:
                why.append("Ya había una valoración tuya más reciente para esta idea: esta queda en el historial y no cuenta.")
            elif current and current["outcome"] == outcome.value:
                why.append("Ya la habías valorado igual: cada idea cuenta una sola vez, así que no se acumula.")
            elif current:
                why.append(f"Sustituye a tu valoración anterior ({current['outcome']}).")
            self._side_effects(rec, outcome, idea, note)
        if note and not revert_of:
            store.add_note(idea.id, note, source, rec["event_id"])
        self._move(rec, idea, outcome, target, note, at, why)

        after = compute_calibration(store, self.cfg)
        rec["changes"] += _diff(before, after)
        if _diff(before, after):
            save_calibration(store, after)
            rec["version_after"] = self._new_version(rec["event_id"], after)
        else:
            rec["version_after"] = rec["version_before"]
            why.append("No se ha modificado ningún parámetro.")
        n = len(rec["changes"])
        self._stage(rec, "updated", "completed" if n or rec["transition"] else "skipped",
                    f"{n} parámetro{'' if n == 1 else 's'}" + (f" · estado {rec['transition']['from']} → {rec['transition']['to']}" if rec["transition"] else ""))

        # --- LLM: only free text needs interpretation, and only once per full run
        if note and not revert_of:
            self._stage(rec, "llm", "pending", "la nota se resumirá en la próxima ejecución completa")
        else:
            self._stage(rec, "llm", "skipped", "bastan reglas deterministas")

        # --- check invariants (any failure rolls the whole event back)
        checks = {
            "calibraciones dentro de [0,6, 1,4]": all(CALIB_MIN <= v <= CALIB_MAX for d in after.values() for v in d.values()),
            "recalcular da el mismo resultado": compute_calibration(store, self.cfg) == after,
            "la política de generación no cambia": json.dumps(store.get_state("strategy_stats"), sort_keys=True) == policy,
        }
        if outcome and not any(m == "commercial" for m, _ in UPDATES[outcome]) and not (current and current["outcome"] != outcome.value):
            checks["el valor comercial no se ha tocado"] = before["commercial"] == after["commercial"]
        rec["validations"] = [{"check": k, "ok": v} for k, v in checks.items()]
        if not all(checks.values()):
            raise RuntimeError("invariant violated")
        self._stage(rec, "checked", "completed", f"{len(checks)} comprobaciones")
        rec["justification"] = " ".join(why)

    def _side_effects(self, rec: dict[str, Any], outcome: Outcome, idea: Idea, note: str) -> None:
        store = self.store
        if outcome in REQUEUE:
            q = store.get_state("reassess_queue", [])
            if idea.id not in q:
                store.set_state("reassess_queue", q + [idea.id])
                rec["changes"].append({"param": "cola de reevaluación", "before": len(q), "after": len(q) + 1, "delta": 1})
        if outcome == Outcome.MISSING_SKILLS:
            plan = store.get_state("learning_backlog", [])
            if idea.id not in {x["idea_id"] for x in plan}:
                store.set_state("learning_backlog", plan + [{"idea_id": idea.id, "note": note}])
                rec["changes"].append({"param": "lista de aprendizaje", "before": len(plan), "after": len(plan) + 1, "delta": 1})
        if outcome == Outcome.INACCESSIBLE_DEPENDENCY:
            rec["alternatives"] = data_access_options(idea)

    def _move(self, rec: dict[str, Any], idea: Idea, outcome: Outcome | None, target: str, note: str, at: str, why: list[str]) -> None:
        current = lifecycle.state_of(self.store, idea.id)
        if not target:
            if outcome is None:
                return
            target = lifecycle.OUTCOME_STATE.get(outcome, "reviewing" if current == "new" else current)
            if current == "building" and target in ("interesting_business", "interesting_learning"):
                return                          # liking an idea you are already building is not a step back
            if target == current:
                return
        past = lifecycle.history(self.store, idea.id)
        if past and past[-1]["at"] > at and past[-1]["actor"] == "founder":
            why.append("Hay una decisión tuya posterior sobre esta idea: su estado no cambia.")
            return
        if target == current:
            why.append("La idea ya estaba en ese estado.")
            return
        reason = outcome.value if outcome else "manual"
        rec["transition"] = lifecycle.transition(self.store, idea.id, target, reason=reason, note=note, event_id=rec["event_id"], at=at)

    def _revert(self, rec: dict[str, Any], target_id: str, idea: Idea, why: list[str]) -> None:
        store = self.store
        row = store.conn.execute("SELECT * FROM learning_events WHERE event_id=? AND idea_id=?", (target_id, idea.id)).fetchone()
        if row is None:
            # Ratings from 2.x have a feedback row but no event record.
            if not store.conn.execute("SELECT 1 FROM feedback WHERE event_id=? AND idea_id=?", (target_id, idea.id)).fetchone():
                raise Rejected("el evento que quieres corregir no existe")
        elif json.loads(row["record"])["kind"] not in ("feedback", "note", "state") or row["status"] not in ("completed", "awaiting_llm"):
            raise Rejected("ese evento no se puede revertir")
        store.conn.execute("UPDATE feedback SET reverted=1 WHERE event_id=?", (target_id,))
        for n in store.conn.execute("SELECT note FROM notes WHERE event_id=? AND withdrawn=0 AND digested=1", (target_id,)).fetchall():
            store.set_state("withdrawn_notes", store.get_state("withdrawn_notes", []) + [n["note"]])
        store.conn.execute("UPDATE notes SET withdrawn=1 WHERE event_id=?", (target_id,))
        if idea.id not in store.effective_feedback():
            store.set_state("reassess_queue", [i for i in store.get_state("reassess_queue", []) if i != idea.id])
            store.set_state("learning_backlog", [x for x in store.get_state("learning_backlog", []) if x["idea_id"] != idea.id])
        past = lifecycle.history(store, idea.id)
        if past and past[-1]["event_id"] == target_id:
            rec["transition"] = lifecycle.transition(store, idea.id, past[-1]["from_state"], reason="revert",
                                                     event_id=rec["event_id"], undo=True)
        if row is not None:
            old = json.loads(row["record"]) | {"status": "reverted", "reverted_by": rec["event_id"]}
            self._save(old, json.loads(row["payload"]), row["attempts"])
        why.append("El evento corregido deja de contar: los parámetros vuelven a ser los que implican el resto de tus valoraciones.")


def finish_llm_stage(store: Store, event_ids: list[str], *, used: bool, detail: str, usage: dict[str, Any] | None,
                     lessons_before: int, lessons_after: int) -> None:
    """Called by preferences.digest once notes became lessons: closes the stage that was really pending."""
    for eid in filter(None, event_ids):
        row = store.conn.execute("SELECT record FROM learning_events WHERE event_id=? AND status='awaiting_llm'", (eid,)).fetchone()
        if not row:
            continue
        rec = json.loads(row["record"])
        EventProcessor._stage(rec, "llm", "completed" if used else "skipped", detail)
        if usage:       # one call serves several notes: the real total is stored with how many shared it
            rec["llm"] = {"used": True, **usage, "shared_by": len(event_ids)}
        rec["changes"].append({"param": "lecciones sobre ti", "before": lessons_before, "after": lessons_after,
                               "delta": lessons_after - lessons_before})
        rec |= {"status": "completed", "finished_at": now_ms()}
        store.conn.execute("UPDATE learning_events SET status='completed', record=? WHERE event_id=?",
                           (json.dumps(rec, ensure_ascii=False), eid))


def records(store: Store, limit: int | None = None) -> list[dict[str, Any]]:
    q = "SELECT record FROM learning_events ORDER BY seq DESC" + (f" LIMIT {int(limit)}" if limit else "")
    return [json.loads(r["record"]) for r in store.conn.execute(q)]


def versions(store: Store) -> list[dict[str, Any]]:
    return [{"version": r["version"], "at": r["at"], "event_id": r["event_id"], "calibration": json.loads(r["state"])}
            for r in store.conn.execute("SELECT * FROM learning_versions ORDER BY version")]
