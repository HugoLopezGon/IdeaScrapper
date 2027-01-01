"""Signals, provenance, budget ledger, schema validation, migration and the full catalog."""
import json
import sqlite3
import threading
import urllib.error

import pytest

from ideascrapper import storage
from ideascrapper.budget import BudgetGuard, cost_eur
from ideascrapper.catalog import build_catalog, export
from ideascrapper.evaluation.models import evidence_score
from ideascrapper.ideation.engine import split_known
from ideascrapper.llm import ClaudeClient, schema_errors
from ideascrapper.models import Idea, Need, Signal
from ideascrapper.pipeline import run
from ideascrapper.sources import base
from ideascrapper.storage import Store


def sig(score=1, url="u", source="hackernews", title="Is there a tool to reconcile invoices?", **kw):
    return Signal(source=source, title=title, body="manually, would pay", url=url, score=score, **kw)


def test_signal_engagement_is_updated_with_history(store):
    assert store.add_signals([sig(1)]) == 1
    assert store.add_signals([sig(100)]) == 0 and store.signals()[0].score == 100
    store.add_signals([sig(100)])
    assert [h["score"] for h in store.signal_history(store.signals()[0].id)] == [1, 100]     # only real changes
    row = store.conn.execute("SELECT times_seen, first_seen FROM signals").fetchone()
    assert row["times_seen"] == 3 and row["first_seen"]


def test_negative_scores_do_not_crash():
    s = sig(-5, comments=-1)
    assert evidence_score([Need("x", "general", [], [s.id])], {s.id: s}).value > 0


def test_malformed_records_are_dropped_and_reported():
    rep = base.SourceReport()
    hits = [{"objectID": "1", "title": "ok?", "points": -3, "created_at": "2999-01-01T00:00:00Z"}, {"title": "no id"}, None, {"objectID": "2"}]
    out = base.hackernews({"queries": ["q"], "hits_per_query": 4}, fetch=lambda u: {"hits": hits}, report=rep)
    assert len(out) == 1 and out[0].score == 0 and out[0].created_at == ""
    assert rep.dropped == 3 and rep.repaired == 1 and rep.status(1).startswith("degraded")


def test_partial_and_total_failures_are_visible():
    def fetch(url):
        if "/a/" in url:
            raise urllib.error.HTTPError(url, 403, "Blocked", {}, None)
        return {"data": {"children": [{"data": {"title": "t", "permalink": "/p", "score": None}}]}}
    rep = base.SourceReport()
    assert len(base.reddit({"subreddits": ["a", "b"], "limit": 1}, fetch=fetch, report=rep)) == 1
    assert "1/2" in rep.status(1) and "HTTP 403" in rep.status(1)
    rep = base.SourceReport()
    assert base.reddit({"subreddits": ["a"], "limit": 1}, fetch=fetch, report=rep) == [] and rep.status(0) == "error: HTTP 403"
    rep = base.SourceReport()
    base.github_issues({"queries": ["q"], "per_page": 1}, fetch=lambda u: {"renamed": []}, report=rep)
    assert "formato de la API cambiado" in rep.status(0)


def live(monkeypatch, signals):
    monkeypatch.setitem(base.SOURCES, "hackernews", lambda c, **k: signals)
    for n in ("reddit", "github_issues"):
        monkeypatch.setitem(base.SOURCES, n, lambda c, **k: [])


def test_synthetic_data_never_reaches_a_production_portfolio(cfg, store, monkeypatch):
    run(cfg, offline=True, store=store)                       # demo data left behind in the same database
    live(monkeypatch, [sig(50, f"u{k}", title=t) for k, t in enumerate(
        ["Is there a tool to reconcile invoices?", "How do you manage clinic appointments manually?", "Any tool for tenant lease paperwork?"])])
    res = run(cfg, store=store)
    assert res["metrics"]["data_mode"] == "real" and res["metrics"]["market_evidence"]
    cat = {i["id"]: i for i in build_catalog(store)["ideas"]}
    assert res["portfolio"] and all(cat[p["idea_id"]]["origin"] != "synthetic" for p in res["portfolio"])
    assert any(i["origin"] == "synthetic" for i in cat.values())      # still visible, clearly labelled


def test_run_without_any_source_is_not_presented_as_validation(cfg, store, monkeypatch):
    live(monkeypatch, [])
    m = run(cfg, store=store)["metrics"]
    assert m["data_mode"] == "none" and m["market_evidence"] is False
    assert any("hypotheses" in a for a in m["health"]["alerts"])


def test_catalog_has_every_idea_with_reason_and_report(cfg, store, tmp_path):
    run(cfg, offline=True, store=store)
    export(store, cfg, set(store.get_state("last_evaluated")))
    cat = json.loads((tmp_path / "site" / "catalog.json").read_text(encoding="utf-8"))
    assert cat["total"] == len(store.ideas()) == len({i["id"] for i in cat["ideas"]})
    for i in cat["ideas"]:
        assert i["decision"]["reason"] and i["decision"]["selected"] == i["in_portfolio"]
        text = (tmp_path / i["report"]).read_text(encoding="utf-8")
        assert "Selección y evidencia" in text
        assert ("SOLO datos sintéticos" in text) == (i["origin"] == "synthetic")


def idea(**kw):
    d = dict(title="Invoice matcher", problem="matching invoices", solution="match them", sector="accounting_finance",
             target_customer="bookkeepers", technologies=["rag"], strategy="s")
    return Idea(**{**d, **kw})


def test_history_duplicates_dropped_but_real_variants_kept():
    old = idea()
    same = idea(technologies=["rag", "mcp"])
    other = idea(target_customer="freelancers", technologies=["rag", "crud_web"])
    fresh, repeated = split_known([same, other], [old], 0.75)
    assert [r[0] for r in repeated] == [same] and fresh == [other] and f"variant_of:{old.id}" in other.tags


# ---- budget
SCHEMA = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"], "additionalProperties": False}


class Boom:
    def __init__(self, exc):
        self.messages = self
        self.beta = self
        self.exc = exc

    def create(self, **_):
        raise self.exc


class APITimeoutError(Exception):
    pass


def test_timeout_keeps_the_estimate_and_error_releases_it(cfg, store):
    g = BudgetGuard(store, cfg)
    ClaudeClient(cfg, g, client=Boom(APITimeoutError())).complete_json("creative", "s", "u", SCHEMA, "t")
    held = g.spent()
    assert held > 0 and g.summary()["by_status"] == {"unconfirmed": pytest.approx(held, abs=1e-4)}
    ClaudeClient(cfg, g, client=Boom(ValueError())).complete_json("creative", "s", "u", SCHEMA, "t")
    assert g.spent() == pytest.approx(held)


def test_crash_during_a_call_stays_on_the_books(cfg, store):
    with pytest.raises(KeyboardInterrupt):
        ClaudeClient(cfg, BudgetGuard(store, cfg), client=Boom(KeyboardInterrupt())).complete_json("creative", "s", "u", SCHEMA, "t")
    reopened = Store(cfg["paths"]["db"])
    assert reopened.ledger_by_status(BudgetGuard(reopened, cfg).month)["reserved"] > 0
    reopened.close()


def test_concurrent_reservations_cannot_cross_the_cap(cfg, store):
    got = []

    def worker():
        s = Store(cfg["paths"]["db"])
        got.append(BudgetGuard(s, cfg).reserve("creative", "claude-opus-5-5", 1.0, "t"))
        s.close()
    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == 8 and sum(x is not None for x in got) == 3             # creative allowance = 3 €


def test_settling_twice_is_harmless_and_long_prompts_cost_more(cfg, store):
    g = BudgetGuard(store, cfg)
    e = g.reserve("creative", "claude-opus-5-5", 1.0, "t")
    g.settle(e, 1.0, "claude-opus-5-5", 1000, 1000)
    spent = g.spent()
    g.store.update_ledger(e, status="settled", cost=9.0)
    assert g.spent() == spent < 1.0
    assert cost_eur("claude-haiku-5-5", 200_000, 0, 1) == pytest.approx(0.1)


def test_llm_answers_are_validated_locally():
    assert schema_errors({"x": "ok"}, SCHEMA) == []
    for bad in ([], {}, {"x": 1}, {"x": "a", "y": 1}, {"x": "a" * 7000}):
        assert schema_errors(bad, SCHEMA)
    assert schema_errors({"n": True}, {"type": "object", "properties": {"n": {"type": "integer"}}})


# ---- migration
def legacy_db(path):
    c = sqlite3.connect(path)
    c.executescript(storage.SCHEMA)
    i = idea()
    c.execute("INSERT INTO ideas VALUES (?,?,?,?,?,?)", (i.id, "s", i.sector, json.dumps(i.to_dict()), "run_1", i.created_at))
    for _ in range(12):
        c.execute("INSERT INTO feedback(idea_id, outcome, source, note, created_at) VALUES (?,?,?,?,?)",
                  (i.id, "bad_idea", "phone", "", "2026-12-01T00:00:00+00:00"))
    c.execute("INSERT INTO state VALUES ('calib_commercial', ?)", (json.dumps({i.sector: 0.6}),))
    c.execute("INSERT INTO notes(idea_id, note, source, created_at) VALUES (?,?,?,?)", (i.id, "nota", "phone", "2026-12-01"))
    c.commit()
    c.close()
    return i


def test_migration_keeps_data_backs_up_and_repairs_calibration(cfg, tmp_path):
    from ideascrapper import lifecycle
    from ideascrapper.cli import ingest_inbox
    path = tmp_path / "old.sqlite"
    i = legacy_db(path)
    s = Store(path)
    cfg["paths"]["inbox"] = str(tmp_path / "none")
    ingest_inbox(s, cfg)
    assert len(s.ideas()) == 1 and len(s.feedback()) == 12 and len(s.notes()) == 1
    assert lifecycle.state_of(s, i.id) == "discarded"
    assert s.get_state("calib_commercial") == {i.sector: 0.95}                 # twelve repeats → one rating
    s.close()
    # the backup is a complete 2.x database that can be restored
    b = sqlite3.connect(tmp_path / "backups" / "old.v0.sqlite")
    assert b.execute("PRAGMA user_version").fetchone()[0] == 0
    assert b.execute("SELECT COUNT(*) FROM feedback").fetchone()[0] == 12
    b.close()
    Store(path).close()                                                        # opening again migrates nothing


def test_failed_migration_leaves_the_database_untouched(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite"
    legacy_db(path)
    monkeypatch.setitem(storage.MIGRATIONS, 1, storage.MIGRATIONS[1] + "; SELECT nope FROM nowhere")
    with pytest.raises(sqlite3.OperationalError):
        Store(path)
    c = sqlite3.connect(path)
    assert c.execute("PRAGMA user_version").fetchone()[0] == 0
    assert "first_seen" not in [r[1] for r in c.execute("PRAGMA table_info(signals)")]
    c.close()


def test_newer_database_is_refused(tmp_path):
    c = sqlite3.connect(tmp_path / "x.sqlite")
    c.execute("PRAGMA user_version=99")
    c.execute("CREATE TABLE t(a)")
    c.close()
    with pytest.raises(RuntimeError, match="newer"):
        Store(tmp_path / "x.sqlite")
