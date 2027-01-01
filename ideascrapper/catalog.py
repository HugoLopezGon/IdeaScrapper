"""What the phone reads (PRIVATE repo only): every idea, every report and every learning event.

site/catalog.json   all ideas ever generated, selected or not, with the reason
site/learning.json  learning events as recorded, and the versions of the calibration
reports/ideas/*.md  one full report per idea
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import events, lifecycle
from .config import resolve
from .kpis import OBJ, write_kpis
from .models import Evaluation, Idea, Need, Signal, utcnow
from .report import render_markdown
from .storage import Store

MAX_EVENTS = 500


def origin(idea: Idea, needs: dict[str, Need], signals: dict[str, Signal]) -> str:
    """real | synthetic | mixed | hypothesis (no signal behind it)."""
    kinds = {signals[s].source == "fixture" for n in idea.need_ids if n in needs for s in needs[n].signal_ids if s in signals}
    return {frozenset(): "hypothesis", frozenset({True}): "synthetic", frozenset({False}): "real"}.get(frozenset(kinds), "mixed")


def evidence_of(idea: Idea, needs: dict[str, Need], signals: dict[str, Signal]) -> list[Signal]:
    ids = dict.fromkeys(s for n in idea.need_ids if n in needs for s in needs[n].signal_ids if s in signals)
    return sorted((signals[i] for i in ids), key=lambda s: -s.score)


def selection_section(idea: Idea, decision: dict[str, Any] | None, org: str, sources: list[Signal]) -> str:
    md = lambda x: " ".join(str(x).replace("|", "/").split())       # noqa: E731 - one line, no broken tables
    label = {"real": "señales reales", "synthetic": "SOLO datos sintéticos de demostración: no valida nada",
             "mixed": "señales reales y datos sintéticos mezclados", "hypothesis": "ninguna señal: es una hipótesis"}[org]
    lines = ["", "## Selección y evidencia"]
    if decision:
        lines.append(f"- {'✅ Seleccionada' if decision['selected'] else '➖ No seleccionada'}: {decision['reason']} (ejecución `{decision['run_id']}`)")
    else:
        lines.append("- Generada antes de registrar los motivos de selección.")
    lines.append(f"- Respaldo: {label}")
    for s in sources[:10]:
        lines.append(f"- {md(s.source)} · {md(s.title)[:140]} · {s.score} votos, {s.comments} comentarios · {(s.created_at or 'sin fecha')[:10]} · {md(s.url)}")
    lines.append("- Hipótesis: cliente, monetización, costes y plazos son estimaciones. Votos y comentarios indican interés, no disposición a pagar.")
    return "\n".join(lines) + "\n"


def write_reports(store: Store, cfg: dict[str, Any], refresh: set[str] = frozenset()) -> int:  # type: ignore[assignment]
    """Write the report of every evaluated idea that has none yet, plus the ones in ``refresh``."""
    out = resolve(cfg, "reports") / "ideas"
    out.mkdir(parents=True, exist_ok=True)
    have = {p.stem for p in out.glob("*.md")}
    evals = store.latest_evaluations()
    todo = [i for i in store.ideas() if i.id in evals and (i.id in refresh or i.id not in have)]
    if not todo:
        return 0
    needs, signals = {n.id: n for n in store.needs()}, {s.id: s for s in store.signals()}
    decisions, proposals = store.latest_decisions(), store.get_state("proposals", {}) or {}
    for i in todo:
        text = render_markdown(i, evals[i.id], proposals.get(i.id))
        text += selection_section(i, decisions.get(i.id), origin(i, needs, signals), evidence_of(i, needs, signals))
        (out / f"{i.id}.md").write_text(text, encoding="utf-8")
    return len(todo)


def _item(i: Idea, e: Evaluation | None) -> dict[str, Any]:
    base: dict[str, Any] = {"id": i.id, "title": i.title, "sector": i.sector, "strategy": i.strategy, "customer": i.target_customer,
                            "problem": i.problem[:240], "technologies": i.technologies, "created_at": i.created_at, "parents": i.parent_ids}
    if e is None:
        return base | {"scores": None, "categories": [], "report": None}
    return base | {
        "categories": [c.value for c in e.categories], "pareto_rank": e.pareto_rank, "within_budget": e.within_budget,
        "scores": {k: {"v": round(getattr(e, k).value, 1), "basis": getattr(e, k).basis.value} for k in OBJ},
        "mvp_weeks": e.estimates.mvp_weeks, "mvp_cost": e.estimates.mvp_cost_eur, "learning_weeks": e.estimates.learning_weeks,
        "missing_skills": e.skill_gap.missing, "report": f"reports/ideas/{i.id}.md"}


def build_catalog(store: Store) -> dict[str, Any]:
    evals, decisions, runs = store.latest_evaluations(), store.latest_decisions(), store.idea_runs()
    needs, signals = {n.id: n for n in store.needs()}, {s.id: s for s in store.signals()}
    states, ratings = lifecycle.states(store), store.effective_feedback()
    portfolio = {p["idea_id"] for p in store.portfolio()}
    notes: dict[str, list[str]] = {}
    for n in store.notes():
        notes.setdefault(n["idea_id"], []).append(n["note"])
    trail: dict[str, list[dict[str, Any]]] = {}
    for t in lifecycle.history(store):
        d = t["detail"]
        trail.setdefault(t["idea_id"], []).append({
            "from": t["from_state"], "to": t["to_state"], "by": t["actor"], "reason": t["reason"], "note": t["note"],
            "at": t["at"], "event_id": t["event_id"], "evidence": d if t["to_state"] == lifecycle.RECONSIDER else None})
    versions = {r["idea_id"]: r["n"] for r in store.conn.execute("SELECT idea_id, COUNT(*) n FROM evaluations GROUP BY idea_id")}
    items = []
    for i in store.ideas():
        items.append(_item(i, evals.get(i.id)) | {
            "run": runs.get(i.id), "state": states.get(i.id, "new"), "history": trail.get(i.id, []),
            "origin": origin(i, needs, signals), "evidence": len(evidence_of(i, needs, signals)),
            "in_portfolio": i.id in portfolio, "decision": decisions.get(i.id), "evaluations": versions.get(i.id, 0),
            "feedback": ratings[i.id]["outcome"] if i.id in ratings else None,
            "feedback_event": ratings[i.id]["event_id"] if i.id in ratings else None, "notes": notes.get(i.id, [])})
    items.reverse()       # newest first
    return {"generated_at": utcnow(), "total": len(items), "ideas": items, "active_states": list(lifecycle.ACTIVE),
            "outcome_state": {o.value: s for o, s in lifecycle.OUTCOME_STATE.items()}}


def build_learning(store: Store) -> dict[str, Any]:
    counts = {r["status"]: r["n"] for r in store.conn.execute("SELECT status, COUNT(*) n FROM learning_events GROUP BY status")}
    return {"generated_at": utcnow(), "total": sum(counts.values()), "by_status": counts,
            "events": events.records(store, MAX_EVENTS), "versions": events.versions(store)[-200:]}


def export(store: Store, cfg: dict[str, Any], refresh: set[str] = frozenset()) -> None:  # type: ignore[assignment]
    site: Path = resolve(cfg, "site")
    site.mkdir(parents=True, exist_ok=True)
    write_reports(store, cfg, refresh)
    write_kpis(store, cfg, site / "kpis.json")
    for name, data in (("catalog.json", build_catalog(store)), ("learning.json", build_learning(store))):
        (site / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
