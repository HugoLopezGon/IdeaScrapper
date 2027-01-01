"""KPI export for the phone app (site/kpis.json, stored only in the PRIVATE data repo).

Everything the app needs to show *how the system learns*: per-run series,
strategy rewards, reasoning allocation, calibration, feedback and health.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .budget import BudgetGuard
from . import lifecycle
from .ideation import StrategyAllocator
from .learning import POSITIVE, REJECTING
from .preferences import lessons
from .models import Outcome, utcnow
from .storage import Store

OBJ = ("commercial", "engineering_growth", "career_capital", "execution_risk", "novelty", "evidence_confidence")


def build_kpis(store: Store, cfg: dict[str, Any]) -> dict[str, Any]:
    runs = store.runs()
    series = []
    for r in runs:
        m = r["metrics"]
        series.append({
            "id": r["id"], "at": r["started_at"],
            "ideas": m.get("ideas_generated"), "portfolio": m.get("portfolio_size"),
            "novelty": m.get("portfolio_mean_novelty"),
            "diversity": m.get("portfolio_diversity"), "baseline_diversity": m.get("baseline_diversity"),
            "quality": m.get("portfolio_quality"), "baseline_quality": m.get("baseline_quality"),
            "pareto_front": m.get("pareto_front_size"), "sector_coverage": m.get("sector_coverage"),
            "strategy_hhi": m.get("strategy_hhi"), "llm_calls": m.get("llm_calls"),
            "month_spend": (m.get("budget") or {}).get("spent_eur"),
            "allocation": (m.get("budget") or {}).get("allocation"),
            "map_elites_used": (m.get("map_elites") or {}).get("used"),
            "future": m.get("future_opportunities"), "alerts": (m.get("health") or {}).get("alerts", []),
            "generated_by_strategy": m.get("generated_by_strategy", {}),
        })
    fb = store.feedback()
    effective = store.effective_feedback()        # one rating per idea: repeats and reverted ones do not count
    counts = Counter(f["outcome"] for f in effective.values())
    acc = sum(counts[o.value] for o in POSITIVE)
    rej = sum(counts[o.value] for o in REJECTING)

    portfolio = store.portfolio()
    evals = store.latest_evaluations()
    ideas = {i.id: i for i in store.ideas([p["idea_id"] for p in portfolio])}
    last = runs[-1]["metrics"] if runs else {}
    states = lifecycle.states(store)
    latest_outcome = {i: f["outcome"] for i, f in effective.items()}
    notes_by_idea: dict[str, list[str]] = {}
    for n in store.notes():
        notes_by_idea.setdefault(n["idea_id"], []).append(n["note"])
    items = []
    for p in portfolio:
        i, e = ideas.get(p["idea_id"]), evals.get(p["idea_id"])
        if not i or not e or states.get(i.id, "new") not in lifecycle.ACTIVE:
            continue
        items.append({
            "id": i.id, "title": i.title, "sector": i.sector, "strategy": i.strategy,
            "categories": [c.value for c in e.categories], "pareto_rank": e.pareto_rank,
            "scores": {k: {"v": round(getattr(e, k).value, 1), "basis": getattr(e, k).basis.value} for k in OBJ},
            "mvp_weeks": e.estimates.mvp_weeks, "mvp_cost": e.estimates.mvp_cost_eur,
            "learning_weeks": e.estimates.learning_weeks, "missing_skills": e.skill_gap.missing,
            "report": f"reports/ideas/{i.id}.md", "state": states.get(i.id, "new"), "feedback": latest_outcome.get(i.id),
            "notes": notes_by_idea.get(i.id, [])[-3:], "refined_from": i.parent_ids if i.strategy == "founder_refinement" else [],
        })
    return {
        "generated_at": utcnow(),
        "budget": BudgetGuard(store, cfg).summary(),
        "runs": series,
        "strategies": StrategyAllocator(store, cfg).report(),
        "calibration": {k: store.get_state(f"calib_{k}", {}) for k in ("commercial", "engineering", "career", "risk")},
        "feedback": {"total": len(effective), "received": len(fb), "by_outcome": dict(counts),
                     "acceptance": round(acc / (acc + rej), 3) if acc + rej else None},
        "health": (store.get_state("health_history", []) or [None])[-1],
        "ops": {k: last.get(k) for k in ("sources", "data_mode", "live_sources", "market_evidence", "source_concentration",
                                         "phase_seconds", "signals_new", "signals_total", "llm_calls", "llm_skipped_for_budget",
                                         "llm_invalid_answers", "llm_enabled", "generated_by_strategy", "repeated_ideas_dropped",
                                         "reconsideration_proposed")} | {"last_success": runs[-1]["finished_at"] if runs else None},
        "learning_backlog": store.get_state("learning_backlog", []),
        "lessons": lessons(store),
        "portfolio": items,
        "outcomes": [o.value for o in Outcome],
    }


def write_kpis(store: Store, cfg: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(build_kpis(store, cfg), ensure_ascii=False, default=str), encoding="utf-8")
    return path


def summary_line(metrics: dict[str, Any]) -> str:
    """Aggregate-only text for notifications (no idea content ever leaves the private repo)."""
    b = metrics.get("budget", {})
    alerts = metrics.get("health", {}).get("alerts", [])
    return (f"{metrics.get('ideas_generated', 0)} ideas nuevas · portfolio {metrics.get('portfolio_size', 0)} · "
            f"novedad {metrics.get('portfolio_mean_novelty') or 0:.1f} · Claude {metrics.get('llm_calls', 0)} llamadas · "
            f"gasto mes {b.get('spent_eur', 0):.2f} €" + (f" · ⚠️ {len(alerts)} alertas" if alerts else ""))
