import pytest

from ideascrapper.budget import BudgetGuard, ReasoningAllocator, cost_eur
from ideascrapper.config import load_config


def test_cap_cannot_exceed_10():
    with pytest.raises(ValueError):
        load_config(overrides={"budget": {"monthly_cap_eur": 12}})
    with pytest.raises(ValueError):
        load_config(overrides={"budget": {"mvp_cap_eur": 80}})


def test_allocator_keeps_floor(cfg, store):
    alloc = ReasoningAllocator(store, cfg)
    for _ in range(50):
        w = alloc.update({"creative": 100.0, "discovery": 0, "critical": 0, "convergence": 0, "alternatives": 0})
    assert abs(sum(w.values()) - 1) < 1e-9
    assert min(w.values()) >= cfg["reasoning_allocation"]["floor"] - 1e-9
    assert w["creative"] == max(w.values())


def test_guard_blocks_when_spent(cfg, store):
    g = BudgetGuard(store, cfg)
    assert g.can_spend("creative", 0.5)
    store.add_ledger(g.month, "creative", "claude-opus-5-5", 0, 0, 9.99, "test")
    assert not g.can_spend("creative", 0.5)
    assert cost_eur("claude-opus-5-5", 1_000_000, 0, 1.0) == pytest.approx(4.0)
