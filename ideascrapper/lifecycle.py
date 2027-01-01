"""Idea lifecycle: where each idea stands for the FOUNDER. Independent of how good it is.

Evaluations score an idea; this state machine records personal decisions about it. Discarding never
deletes anything and never lowers a score by itself. Transitions are append-only (idea_transitions).
"""
from __future__ import annotations

import json
from typing import Any

from .models import Outcome, utcnow
from .storage import Store

ACTIVE = ("new", "reviewing", "saved", "interesting_business", "interesting_learning", "building", "awaiting_evidence")
CLOSED = ("discarded", "archived")
RECONSIDER = "reconsider"            # proposed by the agent, decided by the founder; not active until accepted
STATES = (*ACTIVE, *CLOSED, RECONSIDER)
RESTORE = "restore"                  # command, not a state: go back to where the idea was before closing it

OUTCOME_STATE: dict[Outcome, str] = {
    Outcome.ACCEPTED: "interesting_business",
    Outcome.LEARNING_PROJECT: "interesting_learning",
    Outcome.PURSUING: "building",
    Outcome.MISSING_EVIDENCE: "awaiting_evidence",
    Outcome.PREMATURE: "awaiting_evidence",
    Outcome.BAD_IDEA: "discarded",
    Outcome.COMMERCIAL_RISK: "discarded",
    Outcome.INACCESSIBLE_DEPENDENCY: "discarded",
    Outcome.NOT_INTERESTED: "discarded",
}


class InvalidTransition(ValueError):
    pass


def allowed(actor: str, current: str, target: str) -> bool:
    if target not in STATES or target == current:
        return False
    if actor == "agent":                       # the agent can only suggest a second look
        return current == "discarded" and target == RECONSIDER
    return target not in ("new", RECONSIDER)   # the founder decides everything else


def state_of(store: Store, idea_id: str) -> str:
    r = store.conn.execute("SELECT state FROM idea_state WHERE idea_id=?", (idea_id,)).fetchone()
    return r["state"] if r else "new"


def states(store: Store) -> dict[str, str]:
    """Only ideas that left 'new' have a row."""
    return {r["idea_id"]: r["state"] for r in store.conn.execute("SELECT idea_id, state FROM idea_state")}


def closed_ids(store: Store) -> set[str]:
    return {i for i, s in states(store).items() if s not in ACTIVE}


def history(store: Store, idea_id: str | None = None) -> list[dict[str, Any]]:
    where, args = ("WHERE idea_id=? ", (idea_id,)) if idea_id else ("", ())
    out = []
    for r in store.conn.execute(f"SELECT * FROM idea_transitions {where}ORDER BY id", args):
        d = dict(r)
        d["detail"] = json.loads(d["detail"] or "{}")
        out.append(d)
    return out


def restore_target(store: Store, idea_id: str) -> str:
    for t in reversed(history(store, idea_id)):
        if t["from_state"] in ACTIVE:
            return "reviewing" if t["from_state"] == "new" else t["from_state"]
    return "reviewing"


def transition(store: Store, idea_id: str, target: str, *, actor: str = "founder", reason: str = "", note: str = "",
               event_id: str | None = None, at: str | None = None, detail: dict[str, Any] | None = None,
               undo: bool = False) -> dict[str, str]:
    current = state_of(store, idea_id)
    if target == RESTORE:
        if current in ACTIVE:
            raise InvalidTransition(f"la idea ya está activa ({current})")
        target = restore_target(store, idea_id)
    if not undo and not allowed(actor, current, target):
        raise InvalidTransition(f"{actor}: {current} → {target} no es una transición válida")
    now = utcnow()
    if target in CLOSED:
        # Snapshot of demand when the idea was closed: what a later "market changed" claim is compared with.
        detail = {"sector_demand": store.get_state("sector_demand", {})} | (detail or {})
    with store.transaction():
        store.conn.execute("INSERT INTO idea_state(idea_id, state, since) VALUES (?,?,?) "
                           "ON CONFLICT(idea_id) DO UPDATE SET state=excluded.state, since=excluded.since", (idea_id, target, at or now))
        store.conn.execute(
            "INSERT INTO idea_transitions(idea_id, from_state, to_state, actor, reason, note, event_id, at, recorded_at, detail) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (idea_id, current, target, actor, reason, note, event_id, at or now, now, json.dumps(detail or {}, ensure_ascii=False)))
    return {"from": current, "to": target}


def migrate_legacy(store: Store) -> int:
    """Ideas rated before the lifecycle existed get the state their latest rating implies. Runs once."""
    if store.get_state("lifecycle_migrated"):
        return 0
    n = 0
    with store.transaction():
        for iid, f in store.effective_feedback().items():
            target = OUTCOME_STATE.get(Outcome(f["outcome"]), "reviewing")
            if state_of(store, iid) == "new":
                transition(store, iid, target, actor="migration", reason=f["outcome"], note=f["note"] or "",
                           event_id=f["event_id"], at=f["client_at"])
                n += 1
        store.set_state("lifecycle_migrated", True)
    return n


def propose_reconsiderations(store: Store, demand: dict[str, float], new_evidence: dict[str, list[dict[str, str]]],
                             min_signals: int = 3) -> list[str]:
    """Discarded ideas whose market moved: sector demand well above the level at discard time AND several new
    real signals since then. ``new_evidence[idea_id]`` lists those signals. The evidence is stored with the proposal."""
    out = []
    for iid, st in states(store).items():
        if st != "discarded":
            continue
        idea = store.idea(iid)
        last = history(store, iid)[-1]
        if idea is None:
            continue
        before = last["detail"].get("sector_demand", {}).get(idea.sector)
        now = demand.get(idea.sector, 0.0)
        fresh = new_evidence.get(iid, [])
        if before is None or len(fresh) < min_signals or now <= 1.5 * before + 1.0:
            continue
        transition(store, iid, RECONSIDER, actor="agent", reason="market_shift", detail={
            "sector": idea.sector, "demand_before": round(before, 2), "demand_now": round(now, 2),
            "new_signals": len(fresh), "examples": fresh[:5], "discarded_because": last["reason"]})
        out.append(iid)
    return out
