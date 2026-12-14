"""Continuous Learning Engine (§8, §9).

Principles enforced in code:
* Feedback updates SELECTION/EVALUATION calibration — never the generation policy.
* Only BAD_IDEA / COMMERCIAL_RISK lower an idea's commercial calibration; technical
  failures, skill gaps and complexity do NOT mark an idea as bad.
* Rejected ideas stay in an archive that generation keeps sampling.
* Health checks flag "conservative drift": acceptance rising while novelty falls.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from .evaluation.models import CareerCapitalModel, CommercialModel, EngineeringGrowthModel, ExecutionRiskModel
from .models import Idea, Outcome
from .storage import Store

# outcome → (model, delta) updates. Note what is deliberately ABSENT.
UPDATES: dict[Outcome, list[tuple[str, float]]] = {
    Outcome.BAD_IDEA: [("commercial", -0.05)],
    Outcome.COMMERCIAL_RISK: [("commercial", -0.03)],
    Outcome.INACCESSIBLE_DEPENDENCY: [("risk", +0.05)],
    Outcome.HIGH_TECH_COMPLEXITY: [("risk", +0.02)],      # visible risk; growth untouched
    Outcome.MISSING_SKILLS: [],                            # becomes a learning plan, not a penalty
    Outcome.BAD_IMPLEMENTATION: [],                        # says nothing about the idea
    Outcome.WRONG_HYPOTHESIS: [],                          # → alternative hypotheses next run
    Outcome.MISSING_EVIDENCE: [],                          # → reassessment queue
    Outcome.PREMATURE: [],                                 # → reassessment later
    Outcome.ACCEPTABLE_RISK: [],
    Outcome.ACCEPTED: [("commercial", +0.03), ("engineering", +0.02), ("career", +0.02)],
    Outcome.PURSUING: [("commercial", +0.04), ("engineering", +0.03), ("career", +0.03)],
    # Wanted for learning/portfolio, explicitly NOT for money: commercial calibration untouched.
    Outcome.LEARNING_PROJECT: [("engineering", +0.03), ("career", +0.03)],
}
POSITIVE = {Outcome.ACCEPTED, Outcome.PURSUING, Outcome.LEARNING_PROJECT}
REJECTING = {Outcome.BAD_IDEA, Outcome.COMMERCIAL_RISK, Outcome.INACCESSIBLE_DEPENDENCY}
REQUEUE = {Outcome.MISSING_EVIDENCE, Outcome.PREMATURE, Outcome.WRONG_HYPOTHESIS, Outcome.BAD_IMPLEMENTATION}


class LearningEngine:
    def __init__(self, store: Store, cfg: dict[str, Any]):
        self.store = store
        self.cfg = cfg
        self.models = {"commercial": CommercialModel(store), "engineering": EngineeringGrowthModel(store),
                       "career": CareerCapitalModel(store), "risk": ExecutionRiskModel(store)}

    # ---------------- feedback ----------------
    def record(self, idea_id: str, outcome: Outcome, note: str = "", source: str = "founder") -> dict[str, Any]:
        idea = self.store.idea(idea_id)
        if idea is None:
            raise KeyError(f"unknown idea {idea_id}")
        self.store.add_feedback(idea_id, outcome.value, source, note)
        if note:
            self.store.add_note(idea_id, note, source)
        lr = self.cfg["learning"]["selection_learning_rate"] / 0.10
        applied = []
        for model, delta in UPDATES[outcome]:
            self.models[model].adjust(idea.sector, delta * lr)
            applied.append(f"{model}[{idea.sector}] {delta * lr:+.3f}")
        if outcome in REQUEUE:
            q = self.store.get_state("reassess_queue", [])
            if idea_id not in q:
                self.store.set_state("reassess_queue", q + [idea_id])
        if outcome == Outcome.MISSING_SKILLS:
            plan = self.store.get_state("learning_backlog", [])
            self.store.set_state("learning_backlog", plan + [{"idea_id": idea_id, "note": note}])
        return {"idea": idea.title, "outcome": outcome.value, "calibration_updates": applied,
                "generation_policy_changed": False}

    def latest_outcomes(self) -> dict[str, Outcome]:
        out: dict[str, Outcome] = {}
        for f in self.store.feedback():
            out[f["idea_id"]] = Outcome(f["outcome"])
        return out

    def rejected_ideas(self) -> list[Idea]:
        ids = [i for i, o in self.latest_outcomes().items() if o in REJECTING]
        return self.store.ideas(ids)

    def sample_rejected(self, rng: Any) -> list[Idea]:
        rej = self.rejected_ideas()
        rate = self.cfg["ideation"]["rejected_sample_rate"]
        k = max(1, int(len(rej) * rate)) if rej else 0
        return rng.sample(rej, k) if k else []

    # ---------------- reassessment ----------------
    def reassessment_batch(self, market_shift_sectors: set[str]) -> list[Idea]:
        queue = set(self.store.get_state("reassess_queue", []))
        cutoff = (datetime.now(timezone.utc) - timedelta(days=self.cfg["learning"]["reassess_after_days"])).isoformat()
        outcomes = self.latest_outcomes()
        stale = [i for i in self.store.ideas() if i.created_at < cutoff and outcomes.get(i.id) in REJECTING | {None}]
        shifted = [i for i in self.store.ideas() if i.sector in market_shift_sectors]
        batch = {i.id: i for i in self.store.ideas(queue)}
        for i in (stale[:10] + shifted[:10]):
            batch.setdefault(i.id, i)
        self.store.set_state("reassess_queue", [])
        return list(batch.values())

    def detect_market_shift(self, needs_by_sector: dict[str, float]) -> set[str]:
        prev: dict[str, float] = self.store.get_state("sector_demand", {})
        self.store.set_state("sector_demand", needs_by_sector)
        if not prev:
            return set()
        return {s for s, d in needs_by_sector.items() if d > 1.5 * prev.get(s, 0.0) + 1.0}

    # ---------------- health ----------------
    def health(self, run_metrics: dict[str, Any]) -> dict[str, Any]:
        hist: list[dict[str, Any]] = self.store.get_state("health_history", [])
        fb = self.store.feedback()
        accepted = sum(1 for f in fb if f["outcome"] in {o.value for o in POSITIVE})
        rejected = sum(1 for f in fb if f["outcome"] in {o.value for o in REJECTING})
        acceptance = accepted / (accepted + rejected) if accepted + rejected else None
        point = {"novelty": run_metrics.get("portfolio_mean_novelty"), "acceptance": acceptance,
                 "diversity": run_metrics.get("portfolio_diversity"),
                 "strategy_concentration": run_metrics.get("strategy_hhi"),
                 "beats_baseline_quality": run_metrics.get("portfolio_quality", 0) >= run_metrics.get("baseline_quality", 0),
                 "beats_baseline_diversity": run_metrics.get("portfolio_diversity", 0) >= run_metrics.get("baseline_diversity", 0)}
        alerts = []
        if hist:
            window = hist[-3:]
            nov_prev = [h["novelty"] for h in window if h.get("novelty") is not None]
            acc_prev = [h["acceptance"] for h in window if h.get("acceptance") is not None]
            da = self.cfg["learning"]["degradation_alert"]
            if nov_prev and point["novelty"] is not None:
                nov_drop = 1 - point["novelty"] / (sum(nov_prev) / len(nov_prev) or 1)
                if nov_drop > da["novelty_drop"]:
                    alerts.append(f"Novelty fell {nov_drop:.0%} vs last runs")
                    if acc_prev and acceptance is not None and acceptance - sum(acc_prev) / len(acc_prev) > da["acceptance_rise"]:
                        alerts.append("DEGRADATION: acceptance up while novelty down — system is becoming conservative")
        if (point["strategy_concentration"] or 0) > 0.35:
            alerts.append("Strategy concentration high (HHI > 0.35): exploration floor is doing the work")
        if not point["beats_baseline_quality"]:
            alerts.append("Info: portfolio mean quality below random baseline this run (expected when protected exploration slots are used; alarming only if persistent)")
        point["alerts"] = alerts
        self.store.set_state("health_history", (hist + [point])[-50:])
        return point


def hhi(counter: Counter) -> float:
    tot = sum(counter.values())
    return sum((v / tot) ** 2 for v in counter.values()) if tot else 0.0
