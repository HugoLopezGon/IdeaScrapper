"""Independent evaluation models (§6, §9).

Each model is a separate object with its own calibration state, so feedback can
adjust e.g. commercial calibration without touching technical evaluation, and
none of them feeds back into generation.
"""
from __future__ import annotations

import math
import statistics
from typing import Any

from ..extraction import classify_sector
from ..knowledge import TECHNOLOGIES
from ..models import Basis, Idea, Need, Score, Signal, SkillGap
from ..textsim import cosine, vector
from ..ideation.base import hint_techs

REGULATED = {"health": 8, "legal_compliance": 6, "accounting_finance": 6, "hr_recruiting": 5, "education": 3, "public_sector_ngo": 4}
HARD_DISTRIBUTION = {"public_sector_ngo", "health", "manufacturing", "agriculture"}


def clamp(x: float, lo: float = 0.0, hi: float = 10.0) -> float:
    return max(lo, min(hi, x))


def mean(xs: list[float]) -> float:
    return statistics.fmean(xs) if xs else 0.0


class Calibrated:
    """Per-sector multiplicative calibration learned from explicit feedback."""
    key = ""

    def __init__(self, store: Any):
        self.store = store
        self.calib: dict[str, float] = store.get_state(self.key) or {}

    def factor(self, sector: str) -> float:
        return self.calib.get(sector, 1.0)

    def adjust(self, sector: str, delta: float) -> None:
        self.calib[sector] = clamp(self.factor(sector) * (1 + delta), 0.6, 1.4)
        self.store.set_state(self.key, self.calib)


class CommercialModel(Calibrated):
    key = "calib_commercial"

    def score(self, idea: Idea, needs: list[Need], signals: dict[str, Signal]) -> tuple[Score, dict[str, float]]:
        real = [signals[s] for n in needs for s in n.signal_ids if s in signals and signals[s].source != "fixture"]
        demand_raw = sum(n.demand for n in needs)
        will = len({m for n in needs for m in n.willingness_markers})
        monthly = sum(TECHNOLOGIES[t].monthly_cost_eur for t in idea.technologies)
        sub = {
            "demand": clamp(1.5 * demand_raw) if needs else 3.0,
            "willingness_to_pay": clamp(3 + 2.5 * will) if needs else 3.0,
            "accessible_market": 7.0 if idea.sector in ("smb_operations", "freelance_creators", "ecommerce", "devtools") else 5.5,
            "differentiation": clamp(4 + 1.2 * len(idea.elaborations) + (1.5 if len(idea.technologies) >= 2 else 0)),
            "distribution": 4.0 if idea.sector in HARD_DISTRIBUTION else 6.0,
            "scalability": clamp(8 - 0.5 * sum(1 for t in idea.technologies if t in ("edge", "computer_vision", "fine_tuning"))),
            "monetization": 7.0 if "subscription" in idea.monetization.lower() or "pay" in idea.monetization.lower() else 5.0,
            "operating_cost": clamp(9 - monthly / 3),
        }
        weights = {"demand": 0.22, "willingness_to_pay": 0.2, "accessible_market": 0.1, "differentiation": 0.12,
                   "distribution": 0.12, "scalability": 0.08, "monetization": 0.08, "operating_cost": 0.08}
        value = clamp(sum(sub[k] * w for k, w in weights.items()) * self.factor(idea.sector))
        basis = Basis.OBSERVED if real else Basis.ESTIMATED
        why = f"{len(real)} real signals, {will} willingness markers" if real else "no real-world signals yet (fixtures/LLM-only)"
        return Score(value, basis, why), sub


class EngineeringGrowthModel(Calibrated):
    key = "calib_engineering"

    def score(self, idea: Idea, gap: SkillGap) -> tuple[Score, dict[str, float]]:
        techs = [TECHNOLOGIES[t] for t in idea.technologies] or [TECHNOLOGIES["crud_web"]]
        justified = coherence(idea)
        layers = {"data": {"data_platform", "streaming", "scraping", "automation_scripts"},
                  "model": {"rag", "graphrag", "fine_tuning", "computer_vision", "rl", "optimization", "probabilistic",
                            "forecasting", "recsys", "llm_structured", "multimodal", "simulation", "evolutionary"},
                  "product": {"crud_web", "browser_extension", "mcp", "cloud_serverless"},
                  "ops": {"mlops", "cloud_serverless", "edge"}}
        covered = sum(1 for ts in layers.values() if set(idea.technologies) & ts)
        sub = {
            "new_competencies": clamp(1.4 * len(gap.missing)),
            "technical_depth": clamp(max(t.depth for t in techs) * 0.7 + mean([t.depth for t in techs]) * 0.3),
            "justified_complexity": 10 * justified,
            "relevant_technologies": clamp(mean([max(t.career.values()) for t in techs])),
            "transferability": clamp(4 + 1.5 * sum(1 for t in idea.technologies if t in ("llm_structured", "rag", "mlops", "data_platform", "mcp", "multi_agent", "optimization"))),
            "unknown_problem_solving": clamp(gap.difficulty + (2 if idea.need_ids == [] else 0)),
            "end_to_end": clamp(2.5 * covered),
        }
        w = {"new_competencies": 0.18, "technical_depth": 0.2, "justified_complexity": 0.14, "relevant_technologies": 0.14,
             "transferability": 0.12, "unknown_problem_solving": 0.1, "end_to_end": 0.12}
        value = clamp(sum(sub[k] * x for k, x in w.items()) * self.factor(idea.sector))
        return Score(value, Basis.ESTIMATED, f"{len(gap.missing)} new skills, {covered}/4 layers, coherence {justified:.0%}"), sub


class CareerCapitalModel(Calibrated):
    key = "calib_career"

    def score(self, idea: Idea, gap: SkillGap, targets: list[str], rarity: float) -> tuple[Score, dict[str, float]]:
        techs = [TECHNOLOGIES[t] for t in idea.technologies] or [TECHNOLOGIES["crud_web"]]
        targets = targets or ["forward_deployed_engineer", "ai_engineer", "applied_ai_engineer"]
        rel = {r: clamp(max(t.career.get(r, 0) for t in techs)) for r in targets}
        has_customer = bool(idea.target_customer) and bool(idea.need_ids)
        sub = {
            **{f"relevance_{r}": v for r, v in rel.items()},
            "technical_judgement": clamp(3 + 1.5 * len(gap.architecture_alternatives)),
            "portfolio_value": clamp(4 + 0.5 * max(t.depth for t in techs) + (1.5 if has_customer else 0)),
            "differentiation": clamp(10 * rarity),
            "business_impact": 7.5 if has_customer else 4.5,
            "explainable_tradeoffs": clamp(2 + 2 * len(gap.architecture_alternatives)),
        }
        value = clamp(0.45 * mean(list(rel.values())) + 0.55 * mean([sub[k] for k in sub if not k.startswith("relevance_")]))
        return Score(value * self.factor(idea.sector), Basis.ESTIMATED, "role relevance: " + ", ".join(f"{k.split('_')[0]}={v:.0f}" for k, v in rel.items())), sub


class ExecutionRiskModel(Calibrated):
    """Higher = riskier. Visible, never an automatic rejection (§6)."""
    key = "calib_risk"

    def score(self, idea: Idea, gap: SkillGap, mvp_cost: float, mvp_weeks: float, cap: float) -> tuple[Score, dict[str, float]]:
        techs = [TECHNOLOGIES[t] for t in idea.technologies] or [TECHNOLOGIES["crud_web"]]
        sub = {
            "technical_uncertainty": clamp(mean([t.difficulty for t in techs]) * 0.6 + max(t.difficulty for t in techs) * 0.4),
            "dependencies": clamp(1.5 * len(techs)),
            "cost": clamp(10 * mvp_cost / cap * 0.8),
            "time": clamp(mvp_weeks / 2),
            "learning_difficulty": gap.difficulty,
            "regulatory": float(REGULATED.get(idea.sector, 2)),
            "data_access": clamp(max(t.data_dependency for t in techs) + 0.0),
            "maintenance": clamp(1 + 0.8 * len(techs) + (2 if "streaming" in idea.technologies or "edge" in idea.technologies else 0)),
        }
        value = clamp(mean(list(sub.values())) * self.factor(idea.sector))
        return Score(value, Basis.ESTIMATED, "drivers: " + ", ".join(k for k, v in sorted(sub.items(), key=lambda x: -x[1])[:3])), sub


def novelty_score(idea: Idea, archive: list[list[float]]) -> Score:
    v = vector(idea.text())
    if not archive:
        return Score(7.0, Basis.ESTIMATED, "empty archive")
    sims = sorted((cosine(v, a) for a in archive), reverse=True)[:5]
    nov = 1 - mean(sims)
    return Score(clamp(nov * 12), Basis.OBSERVED, f"mean distance to 5 nearest historical ideas = {nov:.2f}")


def evidence_score(needs: list[Need], signals: dict[str, Signal]) -> Score:
    real = [signals[s] for n in needs for s in n.signal_ids if s in signals and signals[s].source != "fixture"]
    if not real:
        return Score(1.5 if needs else 0.5, Basis.ESTIMATED, "no real signals: hypothesis only")
    sources = {s.source.split("/")[0] for s in real}
    engagement = sum(math.log1p(s.score) + 0.5 * math.log1p(s.comments) for s in real)
    will = any(n.willingness_markers for n in needs)
    value = clamp(2 + 1.2 * len(real) + 1.5 * len(sources) + 0.3 * engagement + (1.5 if will else 0))
    return Score(value, Basis.OBSERVED, f"{len(real)} signals from {len(sources)} source types")


def coherence(idea: Idea) -> float:
    """Fraction of technologies justified by the problem OR by an explicit learning return (§2, §5)."""
    if not idea.technologies:
        return 0.0
    problem_techs = set(hint_techs(f"{idea.problem} {idea.solution}"))
    ok = sum(1 for t in idea.technologies if t in problem_techs or t in idea.solution.lower() or TECHNOLOGIES[t].label.lower() in idea.solution.lower())
    return ok / len(idea.technologies)


def justify_complexity(idea: Idea) -> str:
    problem_techs = set(hint_techs(f"{idea.problem} {idea.solution}"))
    parts = []
    for t in idea.technologies:
        tech = TECHNOLOGIES[t]
        if t in problem_techs:
            parts.append(f"{tech.label}: required by the problem")
        elif tech.depth >= 6:
            parts.append(f"{tech.label}: justified by explicit learning return (depth {tech.depth:.0f}/10) — verify a simpler option first")
        else:
            parts.append(f"{tech.label}: weakly justified — candidate for removal")
    return "; ".join(parts)


__all__ = ["CommercialModel", "EngineeringGrowthModel", "CareerCapitalModel", "ExecutionRiskModel",
           "novelty_score", "evidence_score", "coherence", "justify_complexity", "classify_sector", "clamp"]
