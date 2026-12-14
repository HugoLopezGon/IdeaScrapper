"""Convergence-phase evaluation: commercial, technical, career, risk, novelty, evidence."""
from __future__ import annotations

from typing import Any

from ..knowledge import TECHNOLOGIES
from ..models import Category, Evaluation, Idea, Need, Signal
from ..skills import estimates, skill_gap
from ..textsim import vector
from .models import (CareerCapitalModel, CommercialModel, EngineeringGrowthModel, ExecutionRiskModel, coherence,
                     evidence_score, justify_complexity, novelty_score)


def converge_idea(idea: Idea, max_techs: int = 4) -> list[str]:
    """Make the proposal coherent: drop technologies that neither the problem nor an
    explicit learning return justifies, so ambition never becomes a feature pile (§5)."""
    notes = []
    justification = justify_complexity(idea)
    if len(idea.technologies) > 2:
        weak = [t for t in idea.technologies if f"{TECHNOLOGIES[t].label}: weakly justified" in justification]
        for t in weak:
            if len(idea.technologies) <= 2:
                break
            idea.technologies.remove(t)
            notes.append(f"Convergence: removed {TECHNOLOGIES[t].label} (no link to the problem nor learning return)")
    while len(idea.technologies) > max_techs:
        t = min(idea.technologies, key=lambda x: TECHNOLOGIES[x].depth)
        idea.technologies.remove(t)
        notes.append(f"Convergence: removed {TECHNOLOGIES[t].label} to keep scope focused")
    idea.components = [c for c in idea.components if c.technology in idea.technologies]
    idea.complexity_justification = justify_complexity(idea)
    return notes


def reduce_scope(idea: Idea, mvp_cap: float, est_fn) -> tuple[bool, list[str]]:
    """§3: if the MVP exceeds 50 €, try an economically viable scope reduction."""
    notes = []
    est = est_fn()
    while est.mvp_cost_eur > mvp_cap and len(idea.technologies) > 1:
        t = max(idea.technologies, key=lambda x: TECHNOLOGIES[x].monthly_cost_eur)
        if TECHNOLOGIES[t].monthly_cost_eur == 0:
            break
        idea.technologies.remove(t)
        notes.append(f"Scope reduction: defer {TECHNOLOGIES[t].label} to post-validation to fit the {mvp_cap:.0f} € MVP budget")
        est = est_fn()
    return est.mvp_cost_eur <= mvp_cap, notes


def categorize(e: Evaluation) -> list[Category]:
    c, g, k, r, n, ev = (e.commercial.value, e.engineering_growth.value, e.career_capital.value,
                         e.execution_risk.value, e.novelty.value, e.evidence_confidence.value)
    cats = []
    if e.estimates.mvp_weeks <= 4 and e.within_budget and c >= 5.0 and r <= 5.5:
        cats.append(Category.QUICK_WIN)
    if c >= 6.0 and ev >= 5:
        cats.append(Category.COMMERCIAL_VENTURE)
    if g >= 6.5:
        cats.append(Category.ENGINEERING_CHALLENGE)
    if r >= 5.5 and max(c, k, g) >= 6.5:
        cats.append(Category.HIGH_RISK_HIGH_UPSIDE)
    if ev < 4 or n >= 7:
        cats.append(Category.EXPERIMENTAL)
    return cats or [Category.EXPERIMENTAL]


class Evaluator:
    def __init__(self, store: Any, cfg: dict[str, Any], profile: dict[str, Any]):
        self.cfg = cfg
        self.profile = profile
        self.commercial = CommercialModel(store)
        self.engineering = EngineeringGrowthModel(store)
        self.career = CareerCapitalModel(store)
        self.risk = ExecutionRiskModel(store)

    def evaluate(self, ideas: list[Idea], needs: dict[str, Need], signals: dict[str, Signal],
                 history: list[Idea]) -> list[Evaluation]:
        archive = [vector(h.text()) for h in history]
        combo_counts: dict[frozenset, int] = {}
        for h in history:
            combo_counts[frozenset(h.technologies)] = combo_counts.get(frozenset(h.technologies), 0) + 1
        mvp_cap = self.cfg["budget"]["mvp_cap_eur"]
        out = []
        for idea in ideas:
            notes = converge_idea(idea)
            idea_needs = [needs[n] for n in idea.need_ids if n in needs]
            evidence = evidence_score(idea_needs, signals)
            gap = skill_gap(idea, self.profile)
            within, scope_notes = reduce_scope(idea, mvp_cap, lambda: estimates(idea, skill_gap(idea, self.profile), evidence.value, self.profile))
            if scope_notes:
                idea.components = [c for c in idea.components if c.technology in idea.technologies]
                idea.complexity_justification = justify_complexity(idea)
                gap = skill_gap(idea, self.profile)
            est = estimates(idea, gap, evidence.value, self.profile)
            rarity = 1.0 / (1.0 + combo_counts.get(frozenset(idea.technologies), 0))
            com, com_sub = self.commercial.score(idea, idea_needs, signals)
            eng, eng_sub = self.engineering.score(idea, gap)
            car, car_sub = self.career.score(idea, gap, self.profile.get("career_targets", []), rarity)
            risk, risk_sub = self.risk.score(idea, gap, est.mvp_cost_eur, est.mvp_weeks, mvp_cap)
            nov = novelty_score(idea, archive)
            e = Evaluation(idea_id=idea.id, commercial=com, engineering_growth=eng, career_capital=car,
                           execution_risk=risk, novelty=nov, evidence_confidence=evidence, skill_gap=gap,
                           estimates=est, categories=[],
                           sub_scores={"commercial": com_sub, "engineering_growth": eng_sub,
                                       "career_capital": car_sub, "execution_risk": risk_sub,
                                       "coherence": {"justified_fraction": coherence(idea)}},
                           critic_notes=notes + scope_notes, within_budget=within)
            e.categories = categorize(e)
            out.append(e)
            archive.append(vector(idea.text()))
        return out
