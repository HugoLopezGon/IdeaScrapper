from ideascrapper.pipeline import run


def test_claude_invented_recipes_compete_for_quota(cfg, store, fake_client):
    store.set_state("llm_recipes", [{"name": "inverse_personas", "instructions": "x", "rationale": "y"}])
    res = run(cfg, offline=True, store=store, llm_client=fake_client)
    assert "recipe:inverse_personas" in res["metrics"]["quota"]
    assert any(i.strategy == "recipe:inverse_personas" for i in store.ideas())


def test_convergence_and_alternatives_reach_the_reports(cfg, store, fake_client, tmp_path):
    res = run(cfg, offline=True, store=store, llm_client=fake_client)
    assert res["metrics"]["converged"] > 0 and res["metrics"]["alternatives"] > 0
    assert store.get_state("proposals")
    text = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "reports").rglob("idea_*.md"))
    assert "refined" in text and "Alternative hypothesis: other customer" in text
