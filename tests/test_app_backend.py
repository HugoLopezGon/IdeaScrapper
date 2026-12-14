import json

from ideascrapper.cli import main
from ideascrapper.kpis import build_kpis, summary_line
from ideascrapper.pipeline import run


def test_kpis_expose_learning_series(cfg, store):
    run(cfg, offline=True, store=store)
    res = run(cfg, offline=True, store=store)
    k = build_kpis(store, cfg)
    assert len(k["runs"]) == 2 and k["portfolio"] and k["strategies"]
    assert {"quality", "baseline_quality", "novelty", "month_spend"} <= set(k["runs"][0])
    json.dumps(k)  # serialisable
    line = summary_line(res["metrics"])
    titles = {i["title"] for i in k["portfolio"]}
    assert not any(t in line for t in titles)       # notifications never carry idea content


def test_phone_feedback_batch_is_validated(cfg, store, tmp_path):
    run(cfg, offline=True, store=store)
    good = store.portfolio()[0]["idea_id"]
    conf = tmp_path / "c.yaml"
    conf.write_text(json.dumps({"paths": cfg["paths"]}))
    main(["--config", str(conf), "apply-feedback", f"{good}:accepted,rm -rf:bad_idea,{good}:not_an_outcome"])
    fb = store.feedback()
    assert [(f["idea_id"], f["outcome"], f["source"]) for f in fb] == [(good, "accepted", "phone")]
