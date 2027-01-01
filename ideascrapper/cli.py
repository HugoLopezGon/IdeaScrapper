"""Command line: python -m ideascrapper <command>"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import uuid

from .budget import BudgetGuard
from .config import load_config, resolve
from .dashboard import build, build_markdown
from .catalog import export
from .events import EventProcessor
from .kpis import summary_line
from .learning import LearningEngine
from .lifecycle import ACTIVE, CLOSED, RESTORE, migrate_legacy
from .models import Outcome, stable_id
from .storage import Store


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ideascrapper", description="Hybrid opportunity discovery engine")
    ap.add_argument("--config", help="YAML overriding config/default.yaml")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="full Double Diamond cycle")
    r.add_argument("--offline", action="store_true", help="fixtures only, no network sources")
    r.add_argument("--no-llm", action="store_true", help="disable Claude for this run")
    r.add_argument("--seed", type=int)
    sub.add_parser("dashboard", help="rebuild the static dashboard")
    sub.add_parser("status", help="budget, last run and health")
    f = sub.add_parser("feedback", help="record an outcome for an idea")
    f.add_argument("idea_id")
    f.add_argument("outcome", choices=[o.value for o in Outcome])
    f.add_argument("--note", default="")
    sub.add_parser("portfolio", help="list current portfolio")
    fb = sub.add_parser("apply-feedback", help="batch feedback 'idea_id:outcome,idea_id:outcome' (sent from the phone app)")
    fb.add_argument("batch")
    sub.add_parser("ingest-inbox", help="apply notes/ratings the phone app left in the private repo's inbox/")
    st = sub.add_parser("set-state", help="move an idea in your list (discarded, archived, saved, restore…)")
    st.add_argument("idea_id")
    st.add_argument("state", choices=[*ACTIVE[1:], *CLOSED, RESTORE])
    st.add_argument("--note", default="")
    rv = sub.add_parser("revert", help="undo a learning event (see site/learning.json)")
    rv.add_argument("idea_id")
    rv.add_argument("event_id")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    overrides: dict = {}
    if getattr(a, "no_llm", False):
        overrides["claude"] = {"enabled": False}
    if getattr(a, "seed", None) is not None:
        overrides["ideation"] = {"seed": a.seed}
    cfg = load_config(a.config, overrides)
    store = Store(resolve(cfg, "db"))
    try:
        return _dispatch(a, cfg, store)
    finally:
        store.close()


def _dispatch(a: argparse.Namespace, cfg: dict, store: Store) -> int:
    if a.cmd == "run":
        from .pipeline import run
        res = run(cfg, offline=a.offline, store=store)
        build(store, cfg, resolve(cfg, "site"))
        build_markdown(store, cfg, resolve(cfg, "reports") / "README.md")
        export(store, cfg, set(store.get_state("last_evaluated", [])))
        m = res["metrics"]
        if os.environ.get("IDEASCRAPPER_SUMMARY_FILE"):
            with open(os.environ["IDEASCRAPPER_SUMMARY_FILE"], "w", encoding="utf-8") as fh:
                fh.write(summary_line(m))
        print(f"{res['run_id']}: {m['ideas_generated']} ideas, portfolio {m['portfolio_size']}, "
              f"Claude calls {m['llm_calls']}, month spend {m['budget']['spent_eur']:.3f} €")
        for alert in m["health"]["alerts"]:
            print("ALERT:", alert)
        # Only aggregate numbers here: in a public repo, CI logs are public. Idea content stays in reports/.
    elif a.cmd == "dashboard":
        print(build(store, cfg, resolve(cfg, "site")))
        export(store, cfg)
    elif a.cmd == "status":
        runs = store.runs()
        print(json.dumps({"budget": BudgetGuard(store, cfg).summary(),
                          "last_run": runs[-1]["metrics"] if runs else None}, indent=1, ensure_ascii=False, default=str))
    elif a.cmd == "feedback":
        print(json.dumps(LearningEngine(store, cfg).record(a.idea_id, Outcome(a.outcome), a.note), indent=1, ensure_ascii=False))
    elif a.cmd in ("set-state", "revert"):
        what = {"state": a.state, "note": a.note} if a.cmd == "set-state" else {"revert_of": a.event_id}
        rec = EventProcessor(store, cfg).process({"event_id": "cli_" + uuid.uuid4().hex, "idea_id": a.idea_id, **what}, source="founder")
        print(json.dumps({k: rec[k] for k in ("status", "transition", "changes", "justification")}, indent=1, ensure_ascii=False))
        return int(rec["status"] == "failed")
    elif a.cmd == "portfolio":
        ideas = {i.id: i for i in store.ideas()}
        for p in store.portfolio():
            print(f"{p['idea_id']}  [{', '.join(p['categories'])}]  {ideas[p['idea_id']].title}")
    elif a.cmd == "apply-feedback":
        processor = EventProcessor(store, cfg)
        migrate_legacy(store)
        valid = {o.value for o in Outcome}
        applied = 0
        delivery = os.environ.get("GITHUB_RUN_ID") or uuid.uuid4().hex     # re-running the same workflow run adds nothing
        for item in filter(None, (x.strip() for x in a.batch.split(","))):
            m_ = re.fullmatch(r"(idea_[0-9a-f]{12}):([a-z_]+)", item)
            if not m_ or m_.group(2) not in valid:
                print(f"skip malformed item #{applied + 1}")
                continue
            rec = processor.process({"event_id": stable_id(delivery, item, prefix="batch_"), "idea_id": m_.group(1),
                                     "outcome": m_.group(2)}, source="phone")
            applied += rec["status"] != "failed" and not rec.get("duplicate")
        export(store, cfg)
        print(f"feedback applied: {applied}")
    elif a.cmd == "ingest-inbox":
        res = ingest_inbox(store, cfg)
        export(store, cfg)
        if os.environ.get("IDEASCRAPPER_SUMMARY_FILE"):
            with open(os.environ["IDEASCRAPPER_SUMMARY_FILE"], "w", encoding="utf-8") as fh:
                fh.write(f"{res['ratings']} valoraciones, {res['notes']} notas y {res['decisions']} decisiones aplicadas"
                         + (f" · {res['skipped']} sin aplicar: míralas en Aprendizaje" if res["skipped"] else ""))
        # Counts only: the notes themselves never reach the (public) logs.
        print(f"inbox: {res['files']} files, {res['ratings']} ratings, {res['notes']} notes, {res['decisions']} decisions, {res['skipped']} skipped")
    return 0


MAX_ITEMS = 500


def ingest_inbox(store: Store, cfg: dict) -> dict[str, int]:
    """inbox/*.json = {"items": [{"event_id", "idea_id", "outcome"?, "state"?, "note"?, "revert_of"?, "created_at"}]}.

    Written by the phone app straight into the PRIVATE repo (free text never travels through the public repo's
    workflow inputs or logs). Each item becomes one learning event. A file is removed only after its events are
    saved; files that cannot be read are kept in inbox/rejected/. Files from older apps have no event_id: one is
    derived from the file name, so reading the same file twice still counts once.
    """
    inbox = resolve(cfg, "inbox")
    res = {"files": 0, "ratings": 0, "notes": 0, "decisions": 0, "skipped": 0}
    migrate_legacy(store)
    processor = EventProcessor(store, cfg)
    processor.reconcile()
    processor.retry_failed()
    if not inbox.is_dir():
        return res
    for path in sorted(inbox.glob("*.json")):
        res["files"] += 1
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            items = data["items"]
            if not isinstance(items, list) or len(items) > MAX_ITEMS:
                raise ValueError("items")
        except (ValueError, KeyError, TypeError):
            res["skipped"] += 1
            (inbox / "rejected").mkdir(exist_ok=True)
            path.replace(inbox / "rejected" / path.name)
            continue
        for n, it in enumerate(items):
            if not isinstance(it, dict):
                it = {"unreadable_item": str(it)[:200]}
            event = {"event_id": stable_id(path.name, str(n), prefix="file_"), "created_at": data.get("created_at")} | it
            rec = processor.process(event)
            if rec["status"] == "failed" or rec.get("duplicate"):
                res["skipped"] += 1
                continue
            res["ratings"] += bool(rec["feedback"].get("outcome"))
            res["notes"] += bool(rec["feedback"].get("note"))
            res["decisions"] += bool(rec["feedback"].get("state") or rec["feedback"].get("revert_of"))
        path.unlink()
    return res


if __name__ == "__main__":
    sys.exit(main())
