import json

from ideascrapper.dashboard import build
from ideascrapper.pipeline import run

REQUIRED = ["Commercial Value", "Engineering Growth", "Career Capital", "Execution Risk", "Novelty", "Evidence Confidence",
            "Brecha de conocimientos", "Roadmap de aprendizaje", "Experimento técnico inicial", "arquitectura conceptual",
            "Desarrollo incremental", "Aprendizaje", "MVP (implementación)", "Coste primer experimento", "Coste MVP",
            "Reutilización de componentes", "Valor como proyecto de portfolio", "Justificación de la complejidad",
            "observado", "estimado"]


def test_offline_run_produces_extended_reports(cfg, store, tmp_path):
    res = run(cfg, offline=True, store=store)
    m = res["metrics"]
    assert m["ideas_generated"] > 10 and m["portfolio_size"] > 0 and m["llm_calls"] == 0
    assert len(m["generated_by_strategy"]) >= 5          # hybrid generation, not one family
    reports = list((tmp_path / "reports").rglob("idea_*.md"))
    assert reports
    text = reports[0].read_text(encoding="utf-8")
    for field in REQUIRED:
        assert field.lower() in text.lower(), field
    data = json.loads(next((tmp_path / "reports").rglob("portfolio.json")).read_text(encoding="utf-8"))
    assert data["portfolio"][0]["evaluation"]["skill_gap"]["milestones"]
    index = build(store, cfg, tmp_path / "site")
    html = index.read_text(encoding="utf-8")
    assert "viewport" in html and "Estrategias de generación" in html


def test_fixture_signals_are_never_observed_evidence(cfg, store):
    run(cfg, offline=True, store=store)
    for e in store.latest_evaluations().values():
        assert e.evidence_confidence.basis.value == "estimated"
        assert e.commercial.basis.value == "estimated"


def test_mvp_budget_respected_or_flagged(cfg, store):
    run(cfg, offline=True, store=store)
    for e in store.latest_evaluations().values():
        assert e.within_budget == (e.estimates.mvp_cost_eur <= 50)
