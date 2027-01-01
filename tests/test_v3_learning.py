"""Exactly-once learning: duplicates, order, corrections, failures, reverts. Lifecycle invariants."""
import itertools
import json
import random

import pytest

from ideascrapper import events, lifecycle, preferences
from ideascrapper.catalog import build_catalog, build_learning
from ideascrapper.cli import ingest_inbox
from ideascrapper.config import resolve
from ideascrapper.events import EventProcessor
from ideascrapper.kpis import build_kpis
from ideascrapper.learning import LearningEngine, compute_calibration, stored_calibration
from ideascrapper.models import Outcome
from ideascrapper.pipeline import run


@pytest.fixture
def ready(cfg, store, tmp_path):
    cfg["paths"]["inbox"] = str(tmp_path / "inbox")
    run(cfg, offline=True, store=store)
    return EventProcessor(store, cfg), [p["idea_id"] for p in store.portfolio()]


def ev(n, idea, **kw):
    return {"event_id": f"event-{n:04d}", "idea_id": idea, "created_at": f"2026-12-01T10:{n:02d}:00Z", **kw}


def test_rating_the_same_idea_twelve_times_counts_once(ready, store):
    proc, ids = ready
    for n in range(12):
        proc.process(ev(n, ids[0], outcome="accepted"))
    sector = store.idea(ids[0]).sector
    assert stored_calibration(store)["commercial"][sector] == pytest.approx(1.03)      # was 1.4 in 2.x


def test_same_event_twice_changes_nothing(ready, store):
    proc, ids = ready
    first = proc.process(ev(1, ids[0], outcome="bad_idea", note="no"))
    snap = (stored_calibration(store), len(store.feedback()), len(store.notes()), lifecycle.history(store))
    again = proc.process(ev(1, ids[0], outcome="bad_idea", note="no"))
    assert again["duplicate"] and again["duplicates"] == 1 and first["changes"]
    assert snap == (stored_calibration(store), len(store.feedback()), len(store.notes()), lifecycle.history(store))


def test_arrival_order_does_not_matter(cfg, store, ready):
    proc, ids = ready
    evs = [ev(1, ids[0], outcome="bad_idea"), ev(2, ids[0], outcome="accepted"), ev(3, ids[1], outcome="commercial_risk")]
    results = set()
    for order in itertools.permutations(evs):
        for t in ("feedback", "learning_events", "idea_state", "idea_transitions"):
            store.conn.execute(f"DELETE FROM {t}")
        proc.reconcile()
        for e in order:
            proc.process(e)
        results.add(json.dumps([stored_calibration(store), lifecycle.states(store)], sort_keys=True))
    assert len(results) == 1
    assert lifecycle.state_of(store, ids[0]) == "interesting_business"       # the latest decision wins


def test_random_event_streams_keep_invariants(cfg, store, ready):
    """Property test: any stream with repeats and reverts ends in the state implied by the ratings in force."""
    proc, ids = ready
    for seed in range(8):
        rng, sent = random.Random(seed), []
        for n in range(40):
            if sent and rng.random() < 0.25:
                e = rng.choice(sent)
            elif sent and rng.random() < 0.15:
                t = rng.choice(sent)
                e = {"event_id": f"s{seed}-rev-{n:04d}", "idea_id": t["idea_id"], "revert_of": t["event_id"]}
            else:
                e = ev(n, rng.choice(ids), outcome=rng.choice(list(Outcome)).value) | {"event_id": f"s{seed}-ev-{n:04d}"}
            sent.append(e)
            proc.process(e)
            calib = stored_calibration(store)
            assert calib == compute_calibration(store, cfg)
            assert all(0.6 <= v <= 1.4 for d in calib.values() for v in d.values())
            assert set(lifecycle.states(store).values()) <= set(lifecycle.STATES)
        assert len(store.ideas()) >= len(ids)


def test_lack_of_data_access_does_not_lower_commercial_value(ready, store):
    proc, ids = ready
    policy = store.get_state("strategy_stats")
    rec = proc.process(ev(1, ids[0], outcome="inaccessible_dependency", note="No tengo acceso a los datos"))
    params = {c["param"].split("[")[0] for c in rec["changes"]}
    assert params == {"risk"} and rec["learning_type"] == "restricción contextual" and rec["alternatives"]
    assert store.get_state("strategy_stats") == policy and rec["version_after"] == rec["version_before"] + 1
    assert all(v["ok"] for v in rec["validations"])


def test_no_change_is_explained(ready):
    proc, ids = ready
    rec = proc.process(ev(1, ids[0], outcome="not_interested"))
    assert rec["changes"] == [] and "No se ha modificado ningún parámetro" in rec["justification"]
    assert "preferencia personal" in rec["justification"] and rec["transition"]["to"] == "discarded"


def test_discard_history_restore(cfg, store, ready):
    proc, ids = ready
    score_before = store.latest_evaluations()[ids[0]].to_dict()
    proc.process(ev(1, ids[0], state="saved"))
    proc.process(ev(2, ids[0], outcome="not_interested", note="no me atrae"))
    assert ids[0] not in [x["id"] for x in build_kpis(store, cfg)["portfolio"]]
    item = next(x for x in build_catalog(store)["ideas"] if x["id"] == ids[0])
    assert item["state"] == "discarded" and item["feedback"] == "not_interested" and item["notes"] == ["no me atrae"]
    assert item["history"][-1]["reason"] == "not_interested" and item["scores"]
    res = run(cfg, offline=True, store=store)
    assert ids[0] not in [p["idea_id"] for p in res["portfolio"]]
    assert ids[0] not in {r["idea_id"] for r in store.conn.execute("SELECT idea_id FROM evaluations WHERE run_id=?", (res["run_id"],))}
    assert store.latest_evaluations()[ids[0]].to_dict() == score_before          # discarding never rewrites scores
    assert ids[0] in [i.id for i in LearningEngine(store, cfg).rejected_ideas()]   # still inspires recombination
    proc.process(ev(3, ids[0], state="restore"))
    assert lifecycle.state_of(store, ids[0]) == "saved"


def test_transition_rules():
    for s in lifecycle.STATES:
        assert lifecycle.allowed("agent", s, "reconsider") == (s == "discarded")
        for t in lifecycle.STATES:
            if t != "reconsider":
                assert not lifecycle.allowed("agent", s, t)          # the agent never decides for the founder
        assert not lifecycle.allowed("founder", s, "new")


def test_revert_restores_parameters_state_and_lessons(cfg, store, ready):
    proc, ids = ready
    before = stored_calibration(store)
    proc.process(ev(1, ids[0], outcome="bad_idea", note="nota equivocada"))
    preferences.digest(store, None, cfg)
    assert preferences.lessons(store)
    rec = proc.process({"event_id": "revert-0001", "idea_id": ids[0], "revert_of": "event-0001"})
    assert rec["status"] == "completed" and rec["changes"] and stored_calibration(store) == before
    assert lifecycle.state_of(store, ids[0]) == "new" and store.notes() == []
    preferences.digest(store, None, cfg)
    assert preferences.lessons(store) == []
    assert len(store.feedback()) == 1                                 # the audit trail keeps the mistake
    assert proc.process({"event_id": "revert-0002", "idea_id": ids[0], "revert_of": "event-0001"})["status"] == "failed"


def test_failure_rolls_back_is_visible_and_is_retried(cfg, store, ready, monkeypatch):
    proc, ids = ready
    before = stored_calibration(store)

    def boom(*a, **k):
        raise OSError("disk")
    with monkeypatch.context() as m:
        m.setattr(lifecycle, "transition", boom)
        rec = proc.process(ev(1, ids[0], outcome="bad_idea"))
    assert rec["status"] == "failed" and "OSError" in rec["error"] and rec["changes"] == []
    assert any(s["status"] == "retry" for s in rec["stages"])
    assert stored_calibration(store) == before and store.feedback() == []
    assert proc.retry_failed() == 1
    done = build_learning(store)["events"][0]
    assert done["status"] == "completed" and done["attempts"] == 2 and len(store.feedback()) == 1


def test_inbox_files_are_idempotent_and_never_lost(cfg, store, ready):
    _, ids = ready
    box = resolve(cfg, "inbox")
    box.mkdir(exist_ok=True)
    old_app = json.dumps({"items": [{"idea_id": ids[0], "outcome": "accepted"}]})       # 2.x format: no event_id
    for _ in range(2):                                     # second pass = the push failed and the file came back
        (box / "a.json").write_text(old_app)
        ingest_inbox(store, cfg)
    assert len(store.feedback()) == 1
    (box / "b.json").write_text("{broken")
    ingest_inbox(store, cfg)
    assert (box / "rejected" / "b.json").read_text() == "{broken"


def test_note_stage_stays_pending_until_it_is_really_digested(cfg, store, ready, fake_client):
    proc, ids = ready
    rec = proc.process(ev(1, ids[0], note="solo para creadores"))
    assert rec["status"] == "awaiting_llm"
    run(cfg, offline=True, store=store, llm_client=fake_client)
    done = next(r for r in events.records(store) if r["event_id"] == "event-0001")
    assert done["status"] == "completed" and done["llm"]["used"] and done["llm"]["model"] == cfg["notes"]["digest_model"]
    assert done["llm"]["cost_eur"] > 0 and done["llm"]["input_tokens"] == 1500


def test_reconsideration_needs_new_evidence(cfg, store, ready):
    proc, ids = ready
    sector = store.idea(ids[0]).sector
    store.set_state("sector_demand", {sector: 2.0})
    proc.process(ev(1, ids[0], outcome="bad_idea"))
    sig = [{"title": f"s{k}", "url": f"u{k}"} for k in range(4)]
    assert lifecycle.propose_reconsiderations(store, {sector: 2.5}, {ids[0]: sig}) == []     # demand barely moved
    assert lifecycle.propose_reconsiderations(store, {sector: 9.0}, {ids[0]: sig[:1]}) == []  # one post is not a trend
    assert lifecycle.propose_reconsiderations(store, {sector: 9.0}, {ids[0]: sig}) == [ids[0]]
    d = lifecycle.history(store, ids[0])[-1]["detail"]
    assert (d["demand_before"], d["demand_now"], d["new_signals"]) == (2.0, 9.0, 4) and d["examples"]
    assert ids[0] not in [x["id"] for x in build_kpis(store, cfg)["portfolio"]]               # a proposal is not a comeback
