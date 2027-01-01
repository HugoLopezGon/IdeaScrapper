"""Free-text notes from the phone: private inbox → lessons → refined ideas; never touch generation."""
import json

from ideascrapper import preferences
from ideascrapper.cli import ingest_inbox, main
from ideascrapper.config import resolve
from ideascrapper.learning import LearningEngine
from ideascrapper.models import Outcome
from ideascrapper.pipeline import run
from ideascrapper.storage import Store


def _first_idea(cfg, store, fake_client=None):
    run(cfg, offline=True, store=store, llm_client=fake_client)
    return store.portfolio()[0]["idea_id"]


def _write_inbox(cfg, name, payload):
    d = resolve(cfg, "inbox")
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")


def test_inbox_ingest_validates_and_deletes(cfg, store, tmp_path):
    cfg["paths"]["inbox"] = str(tmp_path / "inbox")
    iid = _first_idea(cfg, store)
    _write_inbox(cfg, "a.json", {"items": [
        {"idea_id": iid, "outcome": "learning_project", "note": "Bien, pero solo\x00 para creadores de contenido"},
        {"idea_id": iid, "note": "x" * 5000},
        {"idea_id": "idea_zzz", "outcome": "accepted"},
        {"idea_id": iid, "outcome": "drop_table"},
        "garbage"]})
    _write_inbox(cfg, "b.json", "{not json")
    res = ingest_inbox(store, cfg)
    assert res == {"files": 2, "ratings": 1, "notes": 2, "decisions": 0, "skipped": 4}
    assert not list(resolve(cfg, "inbox").glob("*.json"))
    notes = store.notes()
    assert len(notes) == 2 and "\x00" not in notes[0]["note"] and len(notes[1]["note"]) == 1000
    assert ingest_inbox(store, cfg)["files"] == 0


def test_learning_project_does_not_touch_commercial(cfg, store):
    iid = _first_idea(cfg, store)
    out = LearningEngine(store, cfg).record(iid, Outcome.LEARNING_PROJECT)
    assert out["calibration_updates"] and not any(u.startswith("commercial") for u in out["calibration_updates"])
    assert out["generation_policy_changed"] is False


def test_digest_without_claude_keeps_raw_notes(cfg, store):
    iid = _first_idea(cfg, store)
    store.add_note(iid, "Me gusta pero acótala a un nicho")
    assert preferences.digest(store, None, cfg) == 1
    ls = preferences.lessons(store)
    assert ls[-1]["kind"] == "raw" and "nicho" in ls[-1]["text"]
    assert preferences.digest(store, None, cfg) == 0           # already digested
    assert "NOT evidence of market demand" in preferences.brief(store)
    assert preferences.refine(store, None, cfg) == []           # no Claude → nothing refined, notes stay pending
    assert store.notes(unrefined=True)


def test_notes_become_lessons_and_refined_ideas(cfg, store, fake_client):
    iid = _first_idea(cfg, store, fake_client)
    sector = store.idea(iid).sector
    store.add_note(iid, "Buena, pero solo para contratos de creadores de contenido")
    calib_before = store.get_state("calib_commercial", {}).get(sector)
    stats_before = json.dumps(store.get_state("strategy_stats"), sort_keys=True)
    n_calls = len(fake_client.log)
    res = run(cfg, offline=True, store=store, llm_client=fake_client)
    m = res["metrics"]
    assert m["notes_digested"] == 1 and m["refined_from_notes"] == 1
    calls = fake_client.log[n_calls:]
    digest_call = next(c for c in calls if "lessons" in c["output_config"]["format"]["schema"]["properties"])
    assert digest_call["model"] == cfg["notes"]["digest_model"]               # cheap model for bookkeeping
    assert preferences.lessons(store)[0]["kind"] == "context"
    # lessons reach critic/convergence, never divergent generation
    for c in calls:
        props = c["output_config"]["format"]["schema"]["properties"]
        if "ideas" in props and "parent_id" not in props["ideas"]["items"]["properties"]:
            assert "creadores" not in c["system"] + c["messages"][0]["content"]
        if "reviews" in props:
            assert "Tiene acceso a creadores" in c["system"]
    refined = [i for i in store.ideas() if i.strategy == preferences.REFINE_STRATEGY]
    assert refined and refined[0].parent_ids == [iid]
    assert "founder_refinement" not in (store.get_state("strategy_stats") or {})
    assert store.get_state("calib_commercial", {}).get(sector) == calib_before    # notes never move commercial
    assert stats_before != json.dumps(store.get_state("strategy_stats"), sort_keys=True)  # bandit still learns normally
    assert not store.notes(unrefined=True)
    # the report says how the note was applied
    md = next(resolve(cfg, "reports").glob(f"*/{refined[0].id}.md"), None)
    if md:
        assert "Matizada con tu nota" in md.read_text(encoding="utf-8")


def test_cli_ingest_inbox_prints_counts_only(cfg, store, tmp_path, capsys):
    c = tmp_path / "c.yaml"
    c.write_text(json.dumps({"paths": {k: cfg["paths"][k] for k in ("db", "reports", "site")} | {"inbox": str(tmp_path / "inbox")}}))
    main(["--config", str(c), "run", "--offline", "--no-llm"])
    s = Store(cfg["paths"]["db"])
    iid = s.portfolio()[0]["idea_id"]
    s.close()
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "1.json").write_text(json.dumps({"items": [{"idea_id": iid, "outcome": "accepted", "note": "SECRETO-123"}]}))
    capsys.readouterr()
    main(["--config", str(c), "ingest-inbox"])
    out = capsys.readouterr().out
    assert "1 ratings, 1 notes" in out and "SECRETO" not in out
    kp = json.loads((tmp_path / "site" / "kpis.json").read_text()) if (tmp_path / "site" / "kpis.json").exists() else \
        json.loads((resolve(cfg, "site") / "kpis.json").read_text())
    item = next(i for i in kp["portfolio"] if i["id"] == iid)
    assert item["notes"] == ["SECRETO-123"] and kp["lessons"] == []
