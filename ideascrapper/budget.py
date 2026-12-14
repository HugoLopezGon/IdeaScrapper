"""Operational budget (< 10 €/month) and adaptive reasoning allocation (§4).

Two separate concepts live here:
* BudgetGuard — hard monthly cap + per-run cap + per-phase allowance.
* ReasoningAllocator — how that money is distributed among the reasoning
  phases (discovery, creative, critical, convergence, alternatives). It adapts
  to the observed value of each phase but every phase keeps a protected floor,
  so creative divergence can never be starved by evaluation.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .storage import Store

PHASES = ("discovery", "creative", "critical", "convergence", "alternatives")

# USD per million tokens (input, output). Thinking tokens bill as output.
PRICING_USD = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


def month_key(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


def cost_eur(model: str, input_tokens: int, output_tokens: int, usd_to_eur: float) -> float:
    pin, pout = PRICING_USD.get(model, max(PRICING_USD.values()))
    return (input_tokens * pin + output_tokens * pout) / 1_000_000 * usd_to_eur


class ReasoningAllocator:
    STATE_KEY = "reasoning_allocation"

    def __init__(self, store: Store, cfg: dict[str, Any]):
        self.store = store
        rc = cfg["reasoning_allocation"]
        self.floor = rc["floor"]
        self.lr = rc["learning_rate"]
        self.weights: dict[str, float] = store.get_state(self.STATE_KEY) or dict(rc["initial"])

    def update(self, phase_value: dict[str, float]) -> dict[str, float]:
        """phase_value: observed value per euro (any non-negative scale)."""
        total = sum(max(v, 0.0) for v in phase_value.values())
        if total <= 0:
            return self.weights
        target = {p: max(phase_value.get(p, 0.0), 0.0) / total for p in PHASES}
        new = {p: (1 - self.lr) * self.weights.get(p, 0.0) + self.lr * target[p] for p in PHASES}
        self.weights = self._apply_floor(new)
        self.store.set_state(self.STATE_KEY, self.weights)
        return self.weights

    def _apply_floor(self, w: dict[str, float]) -> dict[str, float]:
        # Raise any phase below the floor, take the excess proportionally from the others.
        w = {p: max(v, 0.0) for p, v in w.items()}
        s = sum(w.values()) or 1.0
        w = {p: v / s for p, v in w.items()}
        low = {p for p, v in w.items() if v < self.floor}
        if not low:
            return w
        deficit = sum(self.floor - w[p] for p in low)
        rich = {p: w[p] - self.floor for p in w if p not in low}
        rich_total = sum(rich.values()) or 1.0
        out = {}
        for p in w:
            out[p] = self.floor if p in low else w[p] - deficit * rich[p] / rich_total
        return out


class BudgetGuard:
    def __init__(self, store: Store, cfg: dict[str, Any], allocator: ReasoningAllocator | None = None):
        b = cfg["budget"]
        self.store = store
        self.cap = b["monthly_cap_eur"] - b.get("infra_reserve_eur", 0.0)
        self.run_cap = b["monthly_cap_eur"] * b["max_run_fraction"]
        self.usd_to_eur = b["usd_to_eur"]
        self.allocator = allocator or ReasoningAllocator(store, cfg)
        self.run_spent = 0.0

    @property
    def month(self) -> str:
        return month_key()

    def spent(self) -> float:
        return self.store.spent(self.month)

    def remaining(self) -> float:
        return max(self.cap - self.spent(), 0.0)

    def phase_allowance(self, phase: str) -> float:
        return self.cap * self.allocator.weights.get(phase, 0.0)

    def phase_remaining(self, phase: str) -> float:
        return max(self.phase_allowance(phase) - self.store.spent(self.month, phase), 0.0)

    def can_spend(self, phase: str, est_eur: float) -> bool:
        return (
            est_eur <= self.remaining()
            and est_eur <= self.phase_remaining(phase)
            and self.run_spent + est_eur <= self.run_cap
        )

    def record(self, phase: str, model: str, inp: int, out: int, purpose: str) -> float:
        c = cost_eur(model, inp, out, self.usd_to_eur)
        self.store.add_ledger(self.month, phase, model, inp, out, c, purpose)
        self.run_spent += c
        return c

    def summary(self) -> dict[str, Any]:
        by_phase = self.store.ledger_by_phase(self.month)
        return {
            "month": self.month,
            "cap_eur": round(self.cap, 2),
            "spent_eur": round(self.spent(), 4),
            "remaining_eur": round(self.remaining(), 4),
            "allocation": {p: round(self.allocator.weights.get(p, 0.0), 3) for p in PHASES},
            "spent_by_phase": {p: round(by_phase.get(p, 0.0), 4) for p in PHASES},
        }
