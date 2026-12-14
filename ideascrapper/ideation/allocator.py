"""Generation policy: how the per-run idea quota is split among strategies.

Separate from the selection model (§9). Reward is NOT Claude's acceptance rate;
it is a blend of: making it into the portfolio, being on the Pareto front, and
novelty. Each strategy keeps a protected minimum share and an exploration share
is spread toward the least-tried strategies, so no family is ever starved.
"""
from __future__ import annotations

import math
from typing import Any

from ..storage import Store

STATE_KEY = "strategy_stats"


class StrategyAllocator:
    def __init__(self, store: Store, cfg: dict[str, Any]):
        self.store = store
        ic = cfg["ideation"]
        self.min_share = ic["min_strategy_share"]
        self.explore_share = ic["exploration_share"]
        self.stats: dict[str, dict[str, float]] = store.get_state(STATE_KEY) or {}

    def _stat(self, name: str) -> dict[str, float]:
        return self.stats.setdefault(name, {"n": 0.0, "reward": 0.0, "portfolio": 0.0, "pareto": 0.0, "novelty": 0.0})

    def mean_reward(self, name: str) -> float:
        s = self._stat(name)
        return s["reward"] / s["n"] if s["n"] else 0.5  # optimistic prior for untried strategies

    def allocate(self, names: list[str], total: int) -> dict[str, int]:
        k = len(names)
        if k == 0:
            return {}
        floor = max(1, int(round(total * self.min_share)))
        quota = {n: floor for n in names}
        remaining = max(total - floor * k, 0)
        explore = int(remaining * self.explore_share)
        exploit = remaining - explore
        # exploration: inverse to how often each strategy was tried
        inv = {n: 1.0 / (1.0 + self._stat(n)["n"]) for n in names}
        s_inv = sum(inv.values())
        # exploitation: softmax over mean reward
        ex = {n: math.exp(3.0 * self.mean_reward(n)) for n in names}
        s_ex = sum(ex.values())
        for n in names:
            quota[n] += int(round(explore * inv[n] / s_inv)) + int(round(exploit * ex[n] / s_ex))
        return quota

    def update(self, per_strategy: dict[str, dict[str, float]]) -> None:
        """per_strategy[name] = {count, portfolio, pareto, novelty_sum}."""
        for name, d in per_strategy.items():
            c = d.get("count", 0)
            if not c:
                continue
            s = self._stat(name)
            reward = (0.45 * d.get("portfolio", 0) + 0.30 * d.get("pareto", 0) + 0.25 * d.get("novelty_sum", 0)) / c
            s["n"] += c
            s["reward"] += reward * c
            s["portfolio"] += d.get("portfolio", 0)
            s["pareto"] += d.get("pareto", 0)
            s["novelty"] += d.get("novelty_sum", 0)
        self.store.set_state(STATE_KEY, self.stats)

    def report(self) -> dict[str, Any]:
        return {n: {"tried": int(s["n"]), "mean_reward": round(self.mean_reward(n), 3),
                    "portfolio_hits": int(s["portfolio"]), "pareto_hits": int(s["pareto"]),
                    "mean_novelty": round(s["novelty"] / s["n"], 3) if s["n"] else None}
                for n, s in sorted(self.stats.items())}
