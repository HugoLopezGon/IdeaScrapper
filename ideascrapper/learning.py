"""Continuous Learning Engine (§8, §9).

Calibration is a pure function of the ratings in force (one per idea, the latest): see
``compute_calibration``. Nothing is ever multiplied in place, so repeated, late or corrected
ratings cannot accumulate. These are bounded heuristic weights, not a trained model.

Principles enforced in code:
* Feedback updates SELECTION/EVALUATION calibration — never the generation policy.
* Only BAD_IDEA / COMMERCIAL_RISK lower an idea's commercial calibration; technical
  failures, skill gaps and complexity do NOT mark an idea as bad.
* Rejected ideas stay in an archive that generation keeps sampling.
* Health checks flag "conservative drift": acceptance rising while novelty falls.
"""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from . import lifecycle
from .evaluation.models import CareerCapitalModel, CommercialModel, EngineeringGrowthModel, ExecutionRiskModel, clamp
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
    Outcome.NOT_INTERESTED: [],                            # personal taste is not market evidence
}
POSITIVE = {Outcome.ACCEPTED, Outcome.PURSUING, Outcome.LEARNING_PROJECT}
REJECTING = {Outcome.BAD_IDEA, Outcome.COMMERCIAL_RISK, Outcome.INACCESSIBLE_DEPENDENCY}
REQUEUE = {Outcome.MISSING_EVIDENCE, Outcome.PREMATURE, Outcome.WRONG_HYPOTHESIS, Outcome.BAD_IMPLEMENTATION}


CALIBRATIONS = ("commercial", "engineering", "career", "risk")
CALIB_MIN, CALIB_MAX = 0.6, 1.4


def compute_calibration(store: Store, cfg: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Sector multipliers implied by the ratings in force. Order-independent and reproducible."""
    lr = cfg["learning"]["selection_learning_rate"] / 0.10
    ratings = store.effective_feedback()
    sectors = {i.id: i.sector for i in store.ideas(ratings)}
    raw: dict[str, dict[str, float]] = {m: {} for m in CALIBRATIONS}
    for iid in sorted(ratings):
        if iid not in sectors:
            continue
        for model, delta in UPDATES[Outcome(ratings[iid]["outcome"])]:
            raw[model][sectors[iid]] = raw[model].get(sectors[iid], 1.0) * (1 + delta * lr)
    return {m: {s: round(clamp(v, CALIB_MIN, CALIB_MAX), 6) for s, v in sorted(d.items())} for m, d in raw.items()}


def stored_calibration(store: Store) -> dict[str, dict[str, float]]:
    return {m: store.get_state(f"calib_{m}", {}) or {} for m in CALIBRATIONS}


def save_calibration(store: Store, calib: dict[str, dict[str, float]]) -> None:
    for m, d in calib.items():
        store.set_state(f"calib_{m}", d)


class LearningEngine:
    def __init__(self, store: Store, cfg: dict[str, Any]):
        self.store = store
        self.cfg = cfg
        self._load_models()

    def _load_models(self) -> None:
        self.models = {"commercial": CommercialModel(self.store), "engineering": EngineeringGrowthModel(self.store),
                       "career": CareerCapitalModel(self.store), "risk": ExecutionRiskModel(self.store)}

    # ---------------- feedback ----------------
    def record(self, idea_id: str, outcome: Outcome, note: str = "", source: str = "founder",
               event_id: str | None = None) -> dict[str, Any]:
        """Rate an idea now. Same path as the phone: one learning event."""
        from .events import EventProcessor
        idea = self.store.idea(idea_id)
        if idea is None:
            raise KeyError(f"unknown idea {idea_id}")
        rec = EventProcessor(self.store, self.cfg).process(
            {"event_id": event_id or "cli_" + uuid.uuid4().hex, "idea_id": idea_id, "outcome": outcome.value, "note": note},
            source=source)
        if rec["status"] == "failed":
            raise RuntimeError(rec["error"])
        self._load_models()
        return {"idea": idea.title, "outcome": outcome.value, "event_id": rec["event_id"],
                "calibration_updates": [f"{c['param']} {c['before']} → {c['after']}" for c in rec["changes"]
                                        if c["param"].split("[")[0] in CALIBRATIONS],
                "explanation": rec["justification"], "generation_policy_changed": False}

    def latest_outcomes(self) -> dict[str, Outcome]:
        return {i: Outcome(f["outcome"]) for i, f in self.store.effective_feedback().items()}

    def rejected_ideas(self) -> list[Idea]:
        """Discarded ideas keep feeding recombination (the original never comes back unchanged)."""
        ids = {i for i, o in self.latest_outcomes().items() if o in REJECTING}
        ids |= {i for i, s in lifecycle.states(self.store).items() if s == "discarded"}
        return self.store.ideas(sorted(ids))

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
        closed_now = lifecycle.closed_ids(self.store)
        ideas = [i for i in self.store.ideas() if i.id not in closed_now]
        stale = [i for i in ideas if i.created_at < cutoff and outcomes.get(i.id) in REJECTING | {None}]
        shifted = [i for i in ideas if i.sector in market_shift_sectors]
        batch = {i.id: i for i in self.store.ideas(queue)}
        for i in (stale[:10] + shifted[:10]):
            batch.setdefault(i.id, i)
        self.store.set_state("reassess_queue", [])
        return [i for i in batch.values() if i.id not in closed_now]   # closed ideas only return through the founder

    def detect_market_shift(self, needs_by_sector: dict[str, float]) -> set[str]:
        prev: dict[str, float] = self.store.get_state("sector_demand", {})
        self.store.set_state("sector_demand", needs_by_sector)
        if not prev:
            return set()
        return {s for s, d in needs_by_sector.items() if d > 1.5 * prev.get(s, 0.0) + 1.0}

    # ---------------- health ----------------
    def health(self, run_metrics: dict[str, Any]) -> dict[str, Any]:
        hist: list[dict[str, Any]] = self.store.get_state("health_history", [])
        fb = self.store.effective_feedback().values()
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
        extreme = [f"{m}/{s}" for m, d in stored_calibration(self.store).items() for s, v in d.items() if v <= 0.65 or v >= 1.35]
        if extreme:
            alerts.append("Calibration near its limit (possible overfitting to few ratings): " + ", ".join(extreme))
        if run_metrics.get("data_mode") == "none":
            alerts.append("No market signals available: these ideas are hypotheses, not validated opportunities")
        elif run_metrics.get("data_mode") == "real" and not run_metrics.get("live_sources"):
            alerts.append("No source answered in this run: evidence comes only from earlier runs")
        if (run_metrics.get("source_concentration") or 0) > 0.8 and run_metrics.get("data_mode") == "real":
            alerts.append("More than 80% of the signals come from a single source")
        if not point["beats_baseline_quality"]:
            alerts.append("Info: portfolio mean quality below random baseline this run (expected when protected exploration slots are used; alarming only if persistent)")
        point["alerts"] = alerts
        self.store.set_state("health_history", (hist + [point])[-50:])
        return point


def hhi(counter: Counter) -> float:
    tot = sum(counter.values())
    return sum((v / tot) ** 2 for v in counter.values()) if tot else 0.0
