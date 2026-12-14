from ideascrapper.pipeline import run


def test_claude_participates_in_divergence_and_is_budgeted(cfg, store, fake_client):
    res = run(cfg, offline=True, store=store, llm_client=fake_client)
    m = res["metrics"]
    assert m["llm_calls"] >= 3
    assert any(i.strategy in ("llm_divergent", "llm_discovery") for i in store.ideas())
    assert 0 < m["budget"]["spent_eur"] <= cfg["budget"]["monthly_cap_eur"] * cfg["budget"]["max_run_fraction"]
    # fallbacks enabled on Opus requests; structured output requested
    call = fake_client.log[0]
    assert call["fallbacks"] == "default" and call["output_config"]["format"]["type"] == "json_schema"


def test_critic_adjustments_are_bounded(cfg, store, fake_client):
    run(cfg, offline=True, store=store, llm_client=fake_client)
    criticised = [e for e in store.latest_evaluations().values() if "critic" in e.commercial.rationale]
    assert criticised
    for e in criticised:
        assert "+2.0" in e.commercial.rationale          # fake asked for +5, clamped to +2
        assert e.commercial.basis.value == "estimated"


def test_budget_exhaustion_degrades_gracefully(cfg, store, fake_client):
    from ideascrapper.budget import month_key
    store.add_ledger(month_key(), "creative", "claude-opus-5-5", 0, 0, 10.0, "spent")
    res = run(cfg, offline=True, store=store, llm_client=fake_client)
    assert res["metrics"]["llm_calls"] == 0 and res["metrics"]["llm_skipped_for_budget"] > 0
    assert res["metrics"]["portfolio_size"] > 0
