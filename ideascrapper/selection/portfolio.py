"""Diversified opportunity portfolio (§7) with Pareto fronts, protected slots,
concentration control, optional MAP-Elites and a non-adaptive baseline (§9)."""
from __future__ import annotations

import random
import statistics
from collections import Counter
from typing import Any

from ..knowledge import TECHNOLOGIES
from ..models import Category, Evaluation, Idea
from ..textsim import mean_pairwise_distance, vector
from .pareto import crowding_distance, non_dominated_sort


def complexity_bin(idea: Idea, bins: int) -> int:
    depth = max((TECHNOLOGIES[t].depth for t in idea.technologies), default=3)
    return min(int(depth / 10 * bins), bins - 1)


def map_elites(ideas: dict[str, Idea], evals: dict[str, Evaluation], bins: int) -> dict[tuple[str, int], str]:
    """Archive: one elite per (sector, complexity) cell; quality = balanced mean of objectives."""
    cells: dict[tuple[str, int], str] = {}
    for iid, e in evals.items():
        cell = (ideas[iid].sector, complexity_bin(ideas[iid], bins))
        q = statistics.fmean(e.objectives())
        if cell not in cells or q > statistics.fmean(evals[cells[cell]].objectives()):
            cells[cell] = iid
    return cells


def preference_weight(idea: Idea, profile: dict[str, Any]) -> float:
    """Personal preference model — separate from selection/evaluation (§9)."""
    prefs = profile.get("preferences", {}) or {}
    w = (prefs.get("sectors", {}) or {}).get(idea.sector, 1.0)
    tw = [(prefs.get("technologies", {}) or {}).get(t, 1.0) for t in idea.technologies]
    return w * (statistics.fmean(tw) if tw else 1.0)


def diversity(ids: list[str], ideas: dict[str, Idea]) -> float:
    return mean_pairwise_distance([vector(ideas[i].text()) for i in ids])


def quality(ids: list[str], evals: dict[str, Evaluation]) -> float:
    return statistics.fmean(statistics.fmean(evals[i].objectives()) for i in ids) if ids else 0.0


class PortfolioSelector:
    def __init__(self, cfg: dict[str, Any], profile: dict[str, Any]):
        self.sc = cfg["selection"]
        self.profile = profile

    def _order(self, ids: list[str], evals: dict[str, Evaluation], ideas: dict[str, Idea],
               elites: set[str] | None = None) -> list[str]:
        pts = [evals[i].objectives() for i in ids]
        fronts = non_dominated_sort(pts)
        # Within a front: prefer ideas that EXCEL in some objective (top quartile) — rewards
        # specialists (e.g. extraordinary learning return) instead of averaging them away (§6).
        q3 = [sorted(p[m] for p in pts)[int(0.75 * (len(pts) - 1))] for m in range(len(pts[0]))] if pts else []
        excel = [sum(1 for m, v in enumerate(p) if v >= q3[m]) for p in pts]
        order: list[str] = []
        for rank, front in enumerate(fronts):
            cd = crowding_distance(pts, front)
            for k in front:
                evals[ids[k]].pareto_rank = rank
            front_sorted = sorted(front, key=lambda k: (
                0 if elites and ids[k] in elites else 1,
                -excel[k] * preference_weight(ideas[ids[k]], self.profile),
                -min(cd[k], 1e9)))
            order += [ids[k] for k in front_sorted]
        return order

    def _fill(self, order: list[str], evals: dict[str, Evaluation], ideas: dict[str, Idea],
              refused: dict[str, str] | None = None) -> list[dict[str, Any]]:
        """refused (output): for each idea left out, the constraint that stopped it in the final pass."""
        refused = {} if refused is None else refused
        size = self.sc["portfolio_size"]
        cat_cap = max(1, int(size * self.sc["max_category_share"]))
        sec_cap = max(1, int(size * self.sc["max_sector_share"]))
        chosen: list[dict[str, Any]] = []
        cat_count: Counter = Counter()
        sec_count: Counter = Counter()

        def primary(iid: str) -> Category:
            return min(evals[iid].categories, key=lambda c: cat_count[c])

        def take(iid: str, reason: str) -> bool:
            if any(c["idea_id"] == iid for c in chosen):
                return False
            p = primary(iid)
            refused[iid] = ("size" if len(chosen) >= size else "category" if cat_count[p] >= cat_cap
                            else "sector" if sec_count[ideas[iid].sector] >= sec_cap else "")
            if refused[iid]:
                return False
            del refused[iid]
            chosen.append({"idea_id": iid, "categories": [c.value for c in evals[iid].categories],
                           "primary": p.value, "reason": reason})
            cat_count[p] += 1
            sec_count[ideas[iid].sector] += 1
            return True

        # 1. coverage: best candidate of every category (no category monopolises, none is empty)
        for cat in Category:
            for iid in order:
                if cat in evals[iid].categories and take(iid, f"best Pareto-ranked {cat.value}"):
                    break
        # 2. protected exploration slots (§6, §9)
        for iid in sorted(order, key=lambda i: -evals[i].novelty.value)[: self.sc["protected_novelty_slots"] * 3]:
            if sum(1 for c in chosen if c["reason"].startswith("protected novelty")) >= self.sc["protected_novelty_slots"]:
                break
            take(iid, "protected novelty slot")
        for iid in sorted(order, key=lambda i: -evals[i].engineering_growth.value)[: self.sc["protected_growth_slots"] * 3]:
            if sum(1 for c in chosen if c["reason"].startswith("protected growth")) >= self.sc["protected_growth_slots"]:
                break
            take(iid, "protected growth slot (extraordinary learning return)")
        # 3. fill by Pareto order
        for iid in order:
            take(iid, f"Pareto front {evals[iid].pareto_rank}")
        return chosen

    def select(self, ideas: dict[str, Idea], evals: dict[str, Evaluation], seed: int = 0) -> dict[str, Any]:
        in_budget = [i for i in evals if evals[i].within_budget]
        future = [i for i in evals if not evals[i].within_budget]
        if not in_budget:
            return {"portfolio": [], "future": future, "metrics": {}, "decisions": self._decisions([], {}, evals, ideas)}
        refused: dict[str, str] = {}
        plain = self._fill(self._order(in_budget, evals, ideas), evals, ideas, refused)
        ids_plain = [c["idea_id"] for c in plain]
        metrics: dict[str, Any] = {"pareto_front_size": sum(1 for i in in_budget if evals[i].pareto_rank == 0)}
        choice = plain
        mode = self.sc["map_elites"]["enabled"]
        if mode in (True, "auto"):
            cells = map_elites(ideas, {i: evals[i] for i in in_budget}, self.sc["map_elites"]["complexity_bins"])
            refused_me: dict[str, str] = {}
            me = self._fill(self._order(in_budget, evals, ideas, elites=set(cells.values())), evals, ideas, refused_me)
            ids_me = [c["idea_id"] for c in me]
            d_plain, d_me = diversity(ids_plain, ideas), diversity(ids_me, ideas)
            q_plain, q_me = quality(ids_plain, evals), quality(ids_me, evals)
            use_me = mode is True or (d_me > d_plain and q_me >= 0.95 * q_plain)
            metrics["map_elites"] = {"cells": len(cells), "diversity_gain": round(d_me - d_plain, 4),
                                     "quality_delta": round(q_me - q_plain, 4), "used": use_me}
            if use_me:
                choice, refused = me, refused_me
        # non-adaptive baseline: random portfolio of the same size from the same candidates
        rng = random.Random(seed)
        base = rng.sample(in_budget, min(len(choice), len(in_budget)))
        ids = [c["idea_id"] for c in choice]
        metrics.update({
            "portfolio_quality": round(quality(ids, evals), 3), "baseline_quality": round(quality(base, evals), 3),
            "portfolio_diversity": round(diversity(ids, ideas), 3), "baseline_diversity": round(diversity(base, ideas), 3),
            "sector_coverage": len({ideas[i].sector for i in ids}),
            "category_mix": dict(Counter(c["primary"] for c in choice)),
        })
        return {"portfolio": choice, "future": future, "metrics": metrics,
                "decisions": self._decisions(choice, refused, evals, ideas)}

    def _decisions(self, chosen: list[dict[str, Any]], refused: dict[str, str], evals: dict[str, Evaluation],
                   ideas: dict[str, Idea]) -> dict[str, dict[str, Any]]:
        """Why every candidate is in or out. Built from what the selection actually did, for the founder to read."""
        out: dict[str, dict[str, Any]] = {}
        picked = {c["idea_id"]: c for c in chosen}
        for iid, e in evals.items():
            if iid in picked:
                out[iid] = {"selected": True, "reason": picked[iid]["reason"]}
            elif not e.within_budget:
                out[iid] = {"selected": False, "constraint": "budget",
                            "reason": f"MVP estimado en {e.estimates.mvp_cost_eur:.0f} €, por encima de tu tope por MVP: queda como oportunidad futura"}
            else:
                why = {"sector": f"el sector {ideas[iid].sector} ya ocupaba su máximo en la cartera",
                       "category": "sus categorías ya ocupaban su máximo en la cartera",
                       "size": f"la cartera de {self.sc['portfolio_size']} ya estaba completa con ideas mejor ordenadas"}
                key = refused.get(iid, "size")
                out[iid] = {"selected": False, "constraint": key, "reason": f"{why[key]} (frente de Pareto {e.pareto_rank})"}
        return out
