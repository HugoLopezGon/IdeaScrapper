from ideascrapper.extraction import extract_needs
from ideascrapper.learning import LearningEngine
from ideascrapper.models import Signal


def test_conservative_drift_is_detected(cfg, store):
    le = LearningEngine(store, cfg)
    store.set_state("health_history", [{"novelty": 8.0, "acceptance": 0.2}] * 3)
    store.add_ideas([], "r")
    store.conn.execute("INSERT INTO ideas(id, strategy, sector, payload, run_id, created_at) VALUES ('i','s','x','{}','r','')")
    for _ in range(3):
        store.add_feedback("i", "accepted", "t")
    h = le.health({"portfolio_mean_novelty": 5.0, "strategy_hhi": 0.5, "portfolio_quality": 1, "baseline_quality": 2})
    text = " ".join(h["alerts"])
    assert "Novelty fell" in text and "DEGRADATION" in text and "concentration" in text and "baseline" in text


def test_market_shift_detection(cfg, store):
    le = LearningEngine(store, cfg)
    assert le.detect_market_shift({"health": 2.0}) == set()          # first observation: no baseline yet
    assert le.detect_market_shift({"health": 9.0, "legal_compliance": 0.5}) == {"health"}


def test_similar_signals_merge_into_one_need():
    sigs = [Signal(source="hackernews", title="Is there a tool to reconcile Stripe payouts with bank statements?",
                   body="manually, would pay", score=10, url="u1"),
            Signal(source="reddit/x", title="Tool to reconcile Stripe payouts with bank statements", body="tedious",
                   score=5, url="u2")]
    needs = extract_needs(sigs)
    assert len(needs) == 1 and len(needs[0].signal_ids) == 2 and "would pay" in needs[0].willingness_markers


def test_github_feature_requests_are_not_market_needs():
    assert extract_needs([Signal(source="github", title="Add dark mode?", body="", url="g")]) == []
