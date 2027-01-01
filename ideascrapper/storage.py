"""SQLite persistence. Rows hold JSON payloads: simple, portable, inspectable.

Schema changes go through MIGRATIONS (PRAGMA user_version). An existing database is copied to
``backups/`` before it is migrated, and each migration runs in one transaction.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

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


MIGRATIONS: dict[int, str] = {
    # v1 — IdeaScrapper 3.0: lifecycle, learning events, signal history, budget reservations.
    1: """
ALTER TABLE signals ADD COLUMN first_seen TEXT;
ALTER TABLE signals ADD COLUMN last_seen TEXT;
ALTER TABLE signals ADD COLUMN times_seen INTEGER DEFAULT 1;
UPDATE signals SET first_seen=seen_at, last_seen=seen_at;
CREATE TABLE signal_history (signal_id TEXT, observed_at TEXT, score INTEGER, comments INTEGER);
CREATE INDEX idx_signal_history ON signal_history(signal_id);
ALTER TABLE feedback ADD COLUMN event_id TEXT;
ALTER TABLE feedback ADD COLUMN client_at TEXT;
ALTER TABLE feedback ADD COLUMN reverted INTEGER DEFAULT 0;
UPDATE feedback SET client_at=created_at, event_id='legacy_' || id;
CREATE UNIQUE INDEX idx_feedback_event ON feedback(event_id);
ALTER TABLE notes ADD COLUMN event_id TEXT;
ALTER TABLE notes ADD COLUMN withdrawn INTEGER DEFAULT 0;
ALTER TABLE ledger ADD COLUMN status TEXT DEFAULT 'settled';
ALTER TABLE ledger ADD COLUMN estimated_eur REAL;
ALTER TABLE ledger ADD COLUMN pricing_version TEXT;
CREATE TABLE idea_state (idea_id TEXT PRIMARY KEY, state TEXT NOT NULL, since TEXT NOT NULL);
CREATE TABLE idea_transitions (id INTEGER PRIMARY KEY AUTOINCREMENT, idea_id TEXT, from_state TEXT, to_state TEXT,
    actor TEXT, reason TEXT, note TEXT, event_id TEXT, at TEXT, recorded_at TEXT, detail TEXT);
CREATE INDEX idx_transitions_idea ON idea_transitions(idea_id);
CREATE TABLE learning_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL, idea_id TEXT,
    status TEXT, attempts INTEGER DEFAULT 0, received_at TEXT, payload TEXT, record TEXT);
CREATE TABLE learning_versions (version INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, event_id TEXT, state TEXT);
CREATE TABLE selection_decisions (run_id TEXT, idea_id TEXT, selected INTEGER, reason TEXT, constraint_hit TEXT,
    PRIMARY KEY (run_id, idea_id));
""",
}
SCHEMA_VERSION = max(MIGRATIONS)


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        existed = self.path != ":memory:" and Path(self.path).exists() and Path(self.path).stat().st_size > 0
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        # Autocommit mode: transactions are explicit (see transaction()).
        self.conn = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self._depth = 0
        self.migrated_from: int | None = None
        try:
            self._migrate(existed)
        except BaseException:
            self.conn.close()
            raise

    def close(self) -> None:
        self.conn.close()

    # ---- schema ----
    def _migrate(self, existed: bool) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"database schema v{version} is newer than this code (v{SCHEMA_VERSION}); update the code")
        if version == SCHEMA_VERSION:
            return
        if existed:
            self.backup(Path(self.path).parent / "backups" / f"{Path(self.path).stem}.v{version}.sqlite")
            self.migrated_from = version
        statements = SCHEMA if version == 0 else ""
        for v in range(version + 1, SCHEMA_VERSION + 1):
            statements += MIGRATIONS[v]
        with self.transaction():
            for stmt in filter(None, (x.strip() for x in statements.split(";"))):
                self.conn.execute(stmt)
            self.conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def backup(self, target: Path) -> Path:
        """Consistent copy (SQLite online backup), verified before anything is changed. Never overwrites a backup."""
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            return target
        copy = sqlite3.connect(target)
        try:
            self.conn.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("backup failed its integrity check; nothing was migrated")
        finally:
            copy.close()
        return target

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """All-or-nothing block. Nested blocks join the outer one."""
        if self._depth == 0:
            self.conn.execute("BEGIN IMMEDIATE")
        self._depth += 1
        try:
            yield
        except BaseException:
            self._depth -= 1
            if self._depth == 0:
                self.conn.execute("ROLLBACK")
            raise
        self._depth -= 1
        if self._depth == 0:
            self.conn.execute("COMMIT")

    # ---- generic key/value state (models, allocations, archives) ----
    def get_state(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute("SELECT payload FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row["payload"]) if row else default

    def set_state(self, key: str, value: Any) -> None:
        self.conn.execute("INSERT OR REPLACE INTO state(key, payload) VALUES (?, ?)", (key, json.dumps(value, ensure_ascii=False)))

    # ---- signals / needs ----
    def add_signals(self, signals: Iterable[Signal]) -> int:
        """Upsert. Returns how many signals are new; engagement changes are kept in signal_history."""
        now, new = utcnow(), 0
        with self.transaction():
            for s in signals:
                payload = json.dumps(s.__dict__, ensure_ascii=False)
                row = self.conn.execute("SELECT payload FROM signals WHERE id=?", (s.id,)).fetchone()
                if row is None:
                    self.conn.execute("INSERT INTO signals(id, source, payload, seen_at, first_seen, last_seen, times_seen) "
                                      "VALUES (?,?,?,?,?,?,1)", (s.id, s.source, payload, now, now, now))
                    new += 1
                    changed = True
                else:
                    old = json.loads(row["payload"])
                    changed = (old["score"], old["comments"]) != (s.score, s.comments)
                    self.conn.execute("UPDATE signals SET payload=?, last_seen=?, times_seen=times_seen+1 WHERE id=?",
                                      (payload, now, s.id))
                if changed:
                    self.conn.execute("INSERT INTO signal_history(signal_id, observed_at, score, comments) VALUES (?,?,?,?)",
                                      (s.id, now, s.score, s.comments))
        return new

    def signal_history(self, signal_id: str) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute(
            "SELECT observed_at, score, comments FROM signal_history WHERE signal_id=? ORDER BY rowid", (signal_id,))]

    def signal_first_seen(self) -> dict[str, str]:
        return {r["id"]: r["first_seen"] for r in self.conn.execute("SELECT id, first_seen FROM signals")}

    def signals(self) -> list[Signal]:
        return [Signal(**json.loads(r["payload"])) for r in self.conn.execute("SELECT payload FROM signals")]

    def add_needs(self, needs: Iterable[Need]) -> None:
        for n in needs:
            self.conn.execute(
                "INSERT OR REPLACE INTO needs(id, sector, payload, seen_at) VALUES (?,?,?,?)",
                (n.id, n.sector, json.dumps(n.__dict__, ensure_ascii=False), utcnow()),
            )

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

    def latest_evaluations(self) -> dict[str, Evaluation]:
        rows = self.conn.execute(
            "SELECT idea_id, payload FROM evaluations WHERE rowid IN (SELECT MAX(rowid) FROM evaluations GROUP BY idea_id)"
        )
        return {r["idea_id"]: Evaluation.from_dict(json.loads(r["payload"])) for r in rows}

    def idea_runs(self) -> dict[str, str]:
        return {r["id"]: r["run_id"] for r in self.conn.execute("SELECT id, run_id FROM ideas")}

    # ---- feedback (append-only; corrections add rows, reverts flag them) ----
    def add_feedback(self, idea_id: str, outcome: str, source: str, note: str = "", event_id: str | None = None,
                     client_at: str | None = None) -> None:
        now = utcnow()
        self.conn.execute(
            "INSERT INTO feedback(idea_id, outcome, source, note, created_at, event_id, client_at) VALUES (?,?,?,?,?,?,?)",
            (idea_id, outcome, source, note, now, event_id, client_at or now),
        )

    def feedback(self) -> list[dict[str, Any]]:
        """Every rating ever received, reverted ones included (audit trail)."""
        return [dict(r) for r in self.conn.execute("SELECT * FROM feedback ORDER BY id")]

    def effective_feedback(self) -> dict[str, dict[str, Any]]:
        """The one rating that counts per idea: the latest by the time it was given, not by arrival order."""
        rows = self.conn.execute("SELECT * FROM feedback WHERE reverted=0 ORDER BY client_at, id")
        return {r["idea_id"]: dict(r) for r in rows}

    # ---- free-text notes from the founder (private; digested into preference lessons) ----
    def add_note(self, idea_id: str, note: str, source: str = "founder", event_id: str | None = None) -> None:
        self.conn.execute("INSERT INTO notes(idea_id, note, source, created_at, event_id) VALUES (?,?,?,?,?)",
                          (idea_id, note, source, utcnow(), event_id))

    def notes(self, *, undigested: bool = False, unrefined: bool = False) -> list[dict[str, Any]]:
        q = ("SELECT * FROM notes WHERE withdrawn=0" + (" AND digested=0" if undigested else "")
             + (" AND refined=0" if unrefined else ""))
        return [dict(r) for r in self.conn.execute(q + " ORDER BY id")]

    def mark_notes(self, ids: Iterable[int], field: str) -> None:
        assert field in ("digested", "refined")
        self.conn.executemany(f"UPDATE notes SET {field}=1 WHERE id=?", [(i,) for i in ids])

    # ---- portfolio / runs ----
    def save_portfolio(self, run_id: str, entries: list[dict[str, Any]]) -> None:
        for e in entries:
            self.conn.execute(
                "INSERT OR REPLACE INTO portfolio(run_id, idea_id, categories, reason) VALUES (?,?,?,?)",
                (run_id, e["idea_id"], json.dumps(e["categories"]), e["reason"]),
            )

    def portfolio(self, run_id: str | None = None) -> list[dict[str, Any]]:
        if run_id is None:
            r = self.conn.execute("SELECT id FROM runs WHERE finished_at IS NOT NULL ORDER BY started_at DESC, rowid DESC LIMIT 1").fetchone()
            if not r:
                return []
            run_id = r["id"]
        rows = self.conn.execute("SELECT * FROM portfolio WHERE run_id=?", (run_id,))
        return [{"idea_id": x["idea_id"], "categories": json.loads(x["categories"]), "reason": x["reason"]} for x in rows]

    def start_run(self, run_id: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO runs(id, started_at) VALUES (?,?)", (run_id, utcnow()))

    def finish_run(self, run_id: str, metrics: dict[str, Any]) -> None:
        self.conn.execute("UPDATE runs SET finished_at=?, metrics=? WHERE id=?", (utcnow(), json.dumps(metrics), run_id))

    def runs(self) -> list[dict[str, Any]]:
        out = []
        for r in self.conn.execute("SELECT * FROM runs WHERE finished_at IS NOT NULL ORDER BY started_at, rowid"):
            d = dict(r)
            d["metrics"] = json.loads(d["metrics"] or "{}")
            out.append(d)
        return out

    # ---- why each candidate was or was not selected ----
    def save_decisions(self, run_id: str, decisions: dict[str, dict[str, Any]]) -> None:
        with self.transaction():
            self.conn.executemany(
                "INSERT OR REPLACE INTO selection_decisions(run_id, idea_id, selected, reason, constraint_hit) VALUES (?,?,?,?,?)",
                [(run_id, i, int(d["selected"]), d["reason"], d.get("constraint", "")) for i, d in decisions.items()])

    def latest_decisions(self) -> dict[str, dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM selection_decisions ORDER BY rowid")
        return {r["idea_id"]: {"run_id": r["run_id"], "selected": bool(r["selected"]), "reason": r["reason"],
                               "constraint": r["constraint_hit"]} for r in rows}

    # ---- ledger ----
    # reserved    → the call is in flight (or the process died during it): counted at its worst-case estimate
    # settled     → real usage reported by the provider
    # unconfirmed → timeout/disconnect: it may have been billed, so the estimate keeps counting
    # released    → the provider answered with an error: nothing was billed
    def add_ledger(self, month: str, phase: str, model: str, inp: int, out: int, cost: float, purpose: str,
                   status: str = "settled", estimated: float | None = None, pricing_version: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO ledger(ts, month, phase, model, input_tokens, output_tokens, cost_eur, purpose, status, estimated_eur, "
            "pricing_version) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (utcnow(), month, phase, model, inp, out, cost, purpose, status, estimated, pricing_version))
        return int(cur.lastrowid or 0)

    def update_ledger(self, entry: int, *, status: str, cost: float, inp: int = 0, out: int = 0, model: str | None = None) -> None:
        """Only an entry in flight can be closed, so settling twice is harmless."""
        self.conn.execute("UPDATE ledger SET status=?, cost_eur=?, input_tokens=?, output_tokens=?, model=COALESCE(?, model) "
                          "WHERE id=? AND status='reserved'", (status, cost, inp, out, model, entry))

    def ledger_by_status(self, month: str) -> dict[str, float]:
        rows = self.conn.execute("SELECT status, SUM(cost_eur) s FROM ledger WHERE month=? GROUP BY status", (month,))
        return {r["status"]: float(r["s"]) for r in rows}

    def spent(self, month: str, phase: str | None = None) -> float:
        if phase:
            r = self.conn.execute("SELECT COALESCE(SUM(cost_eur),0) s FROM ledger WHERE month=? AND phase=?", (month, phase)).fetchone()
        else:
            r = self.conn.execute("SELECT COALESCE(SUM(cost_eur),0) s FROM ledger WHERE month=?", (month,)).fetchone()
        return float(r["s"])

    def ledger_by_phase(self, month: str) -> dict[str, float]:
        rows = self.conn.execute("SELECT phase, SUM(cost_eur) s FROM ledger WHERE month=? GROUP BY phase", (month,))
        return {r["phase"]: float(r["s"]) for r in rows}
