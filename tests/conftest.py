import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ideascrapper.config import load_config  # noqa: E402
from ideascrapper.storage import Store  # noqa: E402


@pytest.fixture
def cfg(tmp_path):
    return load_config(overrides={"paths": {"db": str(tmp_path / "db.sqlite"), "reports": str(tmp_path / "reports"),
                                            "site": str(tmp_path / "site")}, "ideation": {"seed": 7}})


@pytest.fixture
def store(cfg):
    s = Store(cfg["paths"]["db"])
    yield s
    s.conn.close()


WORDS = ["invoice", "freight", "clinic", "harvest", "tenant", "grading", "solar", "payroll", "returns", "grants"]


class FakeMessages:
    """Mimics client.messages / client.beta.messages: returns schema-shaped JSON per purpose."""

    def __init__(self, log):
        self.log = log

    def create(self, **kw):
        self.log.append(kw)
        props = kw["output_config"]["format"]["schema"]["properties"]
        user = kw["messages"][0]["content"]
        if "ideas" in props and "parent_id" in props["ideas"]["items"]["properties"]:
            data = {"ideas": [{"parent_id": d["parent_id"], "title": f"Refined {d['title']} for creators",
                               "problem": "creator brand deals hide unfair clauses", "solution": f"narrowed: {d['founder_notes'][0]}",
                               "sector": d["sector"], "target_customer": "content creators", "technologies": ["rag"],
                               "yes_and": ["negotiation email"], "what_changed": "Nicho de creadores aplicado"}
                              for d in json.loads(user)]}
        elif "lessons" in props:
            data = {"lessons": [{"text": "Tiene acceso a creadores de contenido", "kind": "context"},
                                {"text": "Prefiere nichos concretos", "kind": "likes"}]}
        elif "ideas" in props:
            data = {"ideas": [{"title": f"LLM idea {len(self.log)}-{k}", "problem": WORDS[len(self.log) % len(WORDS)] + " reconciliation",
                               "solution": f"{WORDS[(len(self.log) + k) % len(WORDS)]} approach with {WORDS[(k * 3) % len(WORDS)]} agents",
                               "sector": "accounting_finance", "target_customer": "bookkeepers", "technologies": ["rag", "multi_agent"],
                               "yes_and": ["Yes, and it learns from corrections"], "need_index": 0, "why_surprising": "cross-sector"}
                              for k in range(3)]}
        elif "reviews" in props:
            ids = [d["idea_id"] for d in json.loads(user)]
            data = {"reviews": [{"idea_id": i, "commercial_delta": 5, "engineering_growth_delta": 0, "career_capital_delta": -1,
                                 "execution_risk_delta": 0, "strongest_objection": "x", "what_would_change_my_mind": "y",
                                 "evidence_needed": "z"} for i in ids]}
        elif "proposals" in props:
            ids = [d["idea_id"] for d in json.loads(user[user.index("["):])]
            data = {"proposals": [{"idea_id": i, "refined_solution": "refined", "conceptual_architecture": "arch",
                                   "first_technical_experiment": "spike", "why_each_component": "why"} for i in ids]}
        elif "items" in props:
            ids = [d["idea_id"] for d in json.loads(user[user.index("["):])]
            data = {"items": [{"idea_id": i, "alternative_hypotheses": ["other customer"]} for i in ids]}
        else:
            data = {"name": "inverse_personas", "instructions": "Start from the user nobody serves.", "rationale": "coverage"}
        return SimpleNamespace(stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1500, output_tokens=1200),
                               content=[SimpleNamespace(type="text", text=json.dumps(data))])


class FakeClient:
    def __init__(self):
        self.log = []
        self.messages = FakeMessages(self.log)
        self.beta = SimpleNamespace(messages=self.messages)


@pytest.fixture
def fake_client():
    return FakeClient()
