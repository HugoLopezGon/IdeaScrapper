"""SQLite persistence. Rows hold JSON payloads: simple, portable, inspectable."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .models import Evaluation, Idea, Need, Signal, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (id TEXT PRIMARY KEY, source TEXT, payload TEXT, seen_at TEXT);
CREATE TABLE IF NOT EXISTS needs (id TEXT PRIMARY KEY, sector TEXT, payload TEXT, seen_at TEXT);
CREATE TABLE IF NOT EXISTS ideas (id TEXT PRIMARY KEY, strategy TEXT, sector TEXT, payload TEXT, run_id TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS evaluations (idea_id TEXT, run_id TEXT, payload TEXT, created_at TEXT, PRIMARY KEY (idea_id, run_id));
CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, idea_id TEXT, outcome TEXT, source TEXT, note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS portfolio (run_id TEXT, idea_id TEXT, categories TEXT, reason TEXT, PRIMARY KEY (run_id, idea_id));
CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, started_at TEXT, finished_at TEXT, metrics TEXT);
CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, month TEXT, phase TEXT, model TEXT,
    input_tokens INTEGER, output_tokens INTEGER, cost_eur REAL, purpose TEXT);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, payload TEXT);
CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, idea_id TEXT, note TEXT, source TEXT,
    created_at TEXT, digested INTEGER DEFAULT 0, refined INTEGER DEFAULT 0);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # ---- generic key/value state (models, allocations, archives) ----
    def get_state(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute("SELECT payload FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row["payload"]) if row else default

    def set_state(self, key: str, value: Any) -> None:
        self.conn.execute("INSERT OR REPLACE INTO state(key, payload) VALUES (?, ?)", (key, json.dumps(value, ensure_ascii=False)))
        self.conn.commit()

    # ---- signals / needs ----
    def add_signals(self, signals: Iterable[Signal]) -> int:
        n = 0
        for s in signals:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO signals(id, source, payload, seen_at) VALUES (?,?,?,?)",
                (s.id, s.source, json.dumps(s.__dict__, ensure_ascii=False), utcnow()),
            )
            n += cur.rowcount
        self.conn.commit()
        return n

    def signals(self) -> list[Signal]:
        return [Signal(**json.loads(r["payload"])) for r in self.conn.execute("SELECT payload FROM signals")]

    def add_needs(self, needs: Iterable[Need]) -> None:
        for n in needs:
            self.conn.execute(
                "INSERT OR REPLACE INTO needs(id, sector, payload, seen_at) VALUES (?,?,?,?)",
                (n.id, n.sector, json.dumps(n.__dict__, ensure_ascii=False), utcnow()),
            )
        self.conn.commit()

    def needs(self) -> list[Need]:
        return [Need(**json.loads(r["payload"])) for r in self.conn.execute("SELECT payload FROM needs")]

    # ---- ideas / evaluations ----
    def add_ideas(self, ideas: Iterable[Idea], run_id: str) -> None:
        for i in ideas:
            self.conn.execute(
                "INSERT INTO ideas(id, strategy, sector, payload, run_id, created_at) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                (i.id, i.strategy, i.sector, json.dumps(i.to_dict(), ensure_ascii=False), run_id, i.created_at),
            )
        self.conn.commit()

    def ideas(self, ids: Iterable[str] | None = None) -> list[Idea]:
        if ids is None:
            rows = self.conn.execute("SELECT payload FROM ideas ORDER BY created_at")
        else:
            ids = list(ids)
            if not ids:
                return []
            q = ",".join("?" * len(ids))
            rows = self.conn.execute(f"SELECT payload FROM ideas WHERE id IN ({q})", ids)
        return [Idea.from_dict(json.loads(r["payload"])) for r in rows]

    def idea(self, idea_id: str) -> Idea | None:
        r = self.conn.execute("SELECT payload FROM ideas WHERE id=?", (idea_id,)).fetchone()
        return Idea.from_dict(json.loads(r["payload"])) if r else None

    def add_evaluations(self, evals: Iterable[Evaluation], run_id: str) -> None:
        for e in evals:
            self.conn.execute(
                "INSERT OR REPLACE INTO evaluations(idea_id, run_id, payload, created_at) VALUES (?,?,?,?)",
                (e.idea_id, run_id, json.dumps(e.to_dict(), ensure_ascii=False), e.created_at),
            )
        self.conn.commit()

    def latest_evaluations(self) -> dict[str, Evaluation]:
        rows = self.conn.execute(
            "SELECT e.idea_id, e.payload FROM evaluations e JOIN (SELECT idea_id, MAX(created_at) m FROM evaluations GROUP BY idea_id) x "
            "ON e.idea_id=x.idea_id AND e.created_at=x.m"
        )
        return {r["idea_id"]: Evaluation.from_dict(json.loads(r["payload"])) for r in rows}

    # ---- feedback ----
    def add_feedback(self, idea_id: str, outcome: str, source: str, note: str = "") -> None:
        self.conn.execute(
            "INSERT INTO feedback(idea_id, outcome, source, note, created_at) VALUES (?,?,?,?,?)",
            (idea_id, outcome, source, note, utcnow()),
        )
        self.conn.commit()

    def feedback(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM feedback ORDER BY id")]

    # ---- free-text notes from the founder (private; digested into preference lessons) ----
    def add_note(self, idea_id: str, note: str, source: str = "founder") -> None:
        self.conn.execute("INSERT INTO notes(idea_id, note, source, created_at) VALUES (?,?,?,?)",
                          (idea_id, note, source, utcnow()))
        self.conn.commit()

    def notes(self, *, undigested: bool = False, unrefined: bool = False) -> list[dict[str, Any]]:
        q = "SELECT * FROM notes WHERE 1=1" + (" AND digested=0" if undigested else "") + (" AND refined=0" if unrefined else "")
        return [dict(r) for r in self.conn.execute(q + " ORDER BY id")]

    def mark_notes(self, ids: Iterable[int], field: str) -> None:
        assert field in ("digested", "refined")
        self.conn.executemany(f"UPDATE notes SET {field}=1 WHERE id=?", [(i,) for i in ids])
        self.conn.commit()

    # ---- portfolio / runs ----
    def save_portfolio(self, run_id: str, entries: list[dict[str, Any]]) -> None:
        for e in entries:
            self.conn.execute(
                "INSERT OR REPLACE INTO portfolio(run_id, idea_id, categories, reason) VALUES (?,?,?,?)",
                (run_id, e["idea_id"], json.dumps(e["categories"]), e["reason"]),
            )
        self.conn.commit()

    def portfolio(self, run_id: str | None = None) -> list[dict[str, Any]]:
        if run_id is None:
            r = self.conn.execute("SELECT id FROM runs WHERE finished_at IS NOT NULL ORDER BY started_at DESC LIMIT 1").fetchone()
            if not r:
                return []
            run_id = r["id"]
        rows = self.conn.execute("SELECT * FROM portfolio WHERE run_id=?", (run_id,))
        return [{"idea_id": x["idea_id"], "categories": json.loads(x["categories"]), "reason": x["reason"]} for x in rows]

    def start_run(self, run_id: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO runs(id, started_at) VALUES (?,?)", (run_id, utcnow()))
        self.conn.commit()

    def finish_run(self, run_id: str, metrics: dict[str, Any]) -> None:
        self.conn.execute("UPDATE runs SET finished_at=?, metrics=? WHERE id=?", (utcnow(), json.dumps(metrics), run_id))
        self.conn.commit()

    def runs(self) -> list[dict[str, Any]]:
        out = []
        for r in self.conn.execute("SELECT * FROM runs WHERE finished_at IS NOT NULL ORDER BY started_at"):
            d = dict(r)
            d["metrics"] = json.loads(d["metrics"] or "{}")
            out.append(d)
        return out

    # ---- ledger ----
    def add_ledger(self, month: str, phase: str, model: str, inp: int, out: int, cost: float, purpose: str) -> None:
        self.conn.execute(
            "INSERT INTO ledger(ts, month, phase, model, input_tokens, output_tokens, cost_eur, purpose) VALUES (?,?,?,?,?,?,?,?)",
            (utcnow(), month, phase, model, inp, out, cost, purpose),
        )
        self.conn.commit()

    def spent(self, month: str, phase: str | None = None) -> float:
        if phase:
            r = self.conn.execute("SELECT COALESCE(SUM(cost_eur),0) s FROM ledger WHERE month=? AND phase=?", (month, phase)).fetchone()
        else:
            r = self.conn.execute("SELECT COALESCE(SUM(cost_eur),0) s FROM ledger WHERE month=?", (month,)).fetchone()
        return float(r["s"])

    def ledger_by_phase(self, month: str) -> dict[str, float]:
        rows = self.conn.execute("SELECT phase, SUM(cost_eur) s FROM ledger WHERE month=? GROUP BY phase", (month,))
        return {r["phase"]: float(r["s"]) for r in rows}
