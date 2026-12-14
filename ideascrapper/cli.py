"""Command line: python -m ideascrapper <command>"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys

from .budget import BudgetGuard
from .config import load_config, resolve
from .dashboard import build, build_markdown
from .kpis import summary_line, write_kpis
from .learning import LearningEngine
from .models import Outcome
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
        write_kpis(store, cfg, resolve(cfg, "site") / "kpis.json")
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
        write_kpis(store, cfg, resolve(cfg, "site") / "kpis.json")
    elif a.cmd == "status":
        runs = store.runs()
        print(json.dumps({"budget": BudgetGuard(store, cfg).summary(),
                          "last_run": runs[-1]["metrics"] if runs else None}, indent=1, ensure_ascii=False, default=str))
    elif a.cmd == "feedback":
        print(json.dumps(LearningEngine(store, cfg).record(a.idea_id, Outcome(a.outcome), a.note), indent=1, ensure_ascii=False))
    elif a.cmd == "portfolio":
        ideas = {i.id: i for i in store.ideas()}
        for p in store.portfolio():
            print(f"{p['idea_id']}  [{', '.join(p['categories'])}]  {ideas[p['idea_id']].title}")
    elif a.cmd == "apply-feedback":
        engine = LearningEngine(store, cfg)
        valid = {o.value for o in Outcome}
        applied = 0
        for item in filter(None, (x.strip() for x in a.batch.split(","))):
            m_ = re.fullmatch(r"(idea_[0-9a-f]{12}):([a-z_]+)", item)
            if not m_ or m_.group(2) not in valid:
                print(f"skip malformed item #{applied + 1}")
                continue
            try:
                engine.record(m_.group(1), Outcome(m_.group(2)), source="phone")
                applied += 1
            except KeyError:
                print("skip unknown idea")
        write_kpis(store, cfg, resolve(cfg, "site") / "kpis.json")
        print(f"feedback applied: {applied}")
    elif a.cmd == "ingest-inbox":
        res = ingest_inbox(store, cfg)
        if res["files"]:
            write_kpis(store, cfg, resolve(cfg, "site") / "kpis.json")
        # Counts only: the notes themselves never reach the (public) logs.
        print(f"inbox: {res['files']} files, {res['ratings']} ratings, {res['notes']} notes, {res['skipped']} skipped")
    return 0


IDEA_ID = re.compile(r"idea_[0-9a-f]{12}")


def ingest_inbox(store: Store, cfg: dict) -> dict[str, int]:
    """inbox/*.json = {"items": [{"idea_id": ..., "outcome": optional, "note": optional}]}.

    Written by the phone app straight into the PRIVATE repo (so free text never travels through
    the public repo's workflow inputs or logs). Every field is validated; files are deleted once read.
    """
    from .preferences import clean_note
    inbox = resolve(cfg, "inbox")
    res = {"files": 0, "ratings": 0, "notes": 0, "skipped": 0}
    if not inbox.is_dir():
        return res
    engine = LearningEngine(store, cfg)
    valid = {o.value for o in Outcome}
    max_chars = cfg["notes"]["max_note_chars"]
    for path in sorted(inbox.glob("*.json")):
        res["files"] += 1
        try:
            items = json.loads(path.read_text(encoding="utf-8")).get("items", [])
            items = items if isinstance(items, list) else []
        except (ValueError, AttributeError):
            items = []
            res["skipped"] += 1
        for it in items[:200]:
            if not isinstance(it, dict) or not IDEA_ID.fullmatch(str(it.get("idea_id", ""))) or store.idea(it["idea_id"]) is None:
                res["skipped"] += 1
                continue
            outcome = it.get("outcome") or ""
            note = clean_note(it.get("note"), max_chars)
            if outcome and outcome not in valid:
                res["skipped"] += 1
                continue
            if outcome:
                engine.record(it["idea_id"], Outcome(outcome), note=note, source="phone")
                res["ratings"] += 1
            elif note:
                store.add_note(it["idea_id"], note, "phone")
            res["notes"] += bool(note)
        path.unlink()
    return res


if __name__ == "__main__":
    sys.exit(main())
