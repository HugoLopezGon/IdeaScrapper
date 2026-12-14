"""Claude in the convergence phase: critical evaluation, alternative hypotheses
and coherent final proposals. Adjustments are bounded (±2) and tagged as
estimated, so a single LLM opinion can never erase an opportunity."""
from __future__ import annotations

import json
from typing import Any

from ..models import Basis, Evaluation, Idea, Score
from .evaluator import categorize
from .models import clamp

OBJ = ("commercial", "engineering_growth", "career_capital", "execution_risk")

CRITIC_SCHEMA = {
    "type": "object",
    "properties": {"reviews": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "idea_id": {"type": "string"},
            **{f"{o}_delta": {"type": "number"} for o in OBJ},
            "strongest_objection": {"type": "string"},
            "what_would_change_my_mind": {"type": "string"},
            "evidence_needed": {"type": "string"},
        },
        "required": ["idea_id", *[f"{o}_delta" for o in OBJ], "strongest_objection", "what_would_change_my_mind", "evidence_needed"],
        "additionalProperties": False}}},
    "required": ["reviews"], "additionalProperties": False,
}

ALT_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"idea_id": {"type": "string"}, "alternative_hypotheses": {"type": "array", "items": {"type": "string"}}},
        "required": ["idea_id", "alternative_hypotheses"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}

CONV_SCHEMA = {
    "type": "object",
    "properties": {"proposals": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "idea_id": {"type": "string"},
            "refined_solution": {"type": "string"},
            "conceptual_architecture": {"type": "string"},
            "first_technical_experiment": {"type": "string"},
            "why_each_component": {"type": "string"},
        },
        "required": ["idea_id", "refined_solution", "conceptual_architecture", "first_technical_experiment", "why_each_component"],
        "additionalProperties": False}}},
    "required": ["proposals"], "additionalProperties": False,
}

CRITIC_SYSTEM = """You are the critical evaluator of an opportunity engine (convergence phase).
Be rigorous and evidence-based, but do not be risk-averse: technical difficulty and missing founder skills
are NOT reasons to lower commercial value or growth; they belong in execution_risk only.
Deltas are corrections to the heuristic scores in [-2, 2]. Distinguish observed evidence from your estimate."""


def _brief(idea: Idea, e: Evaluation) -> dict[str, Any]:
    return {"idea_id": idea.id, "title": idea.title, "problem": idea.problem, "solution": idea.solution[:600],
            "customer": idea.target_customer, "technologies": idea.technologies,
            "scores": {o: round(getattr(e, o).value, 1) for o in OBJ},
            "evidence": e.evidence_confidence.rationale}


def critique(llm: Any, pairs: list[tuple[Idea, Evaluation]], founder: str = "") -> int:
    if not llm or not pairs:
        return 0
    data = llm.complete_json("critical", CRITIC_SYSTEM + founder, json.dumps([_brief(i, e) for i, e in pairs], ensure_ascii=False),
                             CRITIC_SCHEMA, purpose=f"critique x{len(pairs)}")
    if not data:
        return 0
    by_id = {e.idea_id: e for _, e in pairs}
    n = 0
    for r in data.get("reviews", []):
        e = by_id.get(r["idea_id"])
        if not e:
            continue
        for o in OBJ:
            d = max(-2.0, min(2.0, float(r.get(f"{o}_delta", 0))))
            s: Score = getattr(e, o)
            setattr(e, o, Score(clamp(s.value + d), s.basis if d == 0 else Basis.ESTIMATED,
                                s.rationale + (f" | critic {d:+.1f}" if d else "")))
        e.critic_notes += [f"Objection: {r['strongest_objection']}", f"Would change mind: {r['what_would_change_my_mind']}",
                           f"Evidence needed: {r['evidence_needed']}"]
        e.categories = categorize(e)
        n += 1
    return n


def alternatives(llm: Any, pairs: list[tuple[Idea, Evaluation]]) -> int:
    if not llm or not pairs:
        return 0
    user = ("For each idea, give 2-3 alternative hypotheses: a different customer, root cause or business model "
            "that could make it work better.\n" + json.dumps([_brief(i, e) for i, e in pairs], ensure_ascii=False))
    data = llm.complete_json("alternatives", "You explore alternative hypotheses for product ideas.", user, ALT_SCHEMA,
                             purpose=f"alternatives x{len(pairs)}", max_tokens=3000)
    if not data:
        return 0
    by_id = {e.idea_id: e for _, e in pairs}
    for it in data.get("items", []):
        if it["idea_id"] in by_id:
            by_id[it["idea_id"]].critic_notes += [f"Alternative hypothesis: {h}" for h in it["alternative_hypotheses"][:3]]
    return len(data.get("items", []))


def converge(llm: Any, pairs: list[tuple[Idea, Evaluation]], founder: str = "") -> dict[str, dict[str, str]]:
    if not llm or not pairs:
        return {}
    user = ("Turn each selected idea into a coherent proposal where every component contributes to the real need. "
            "Remove anything decorative. Keep the first experiment under 50 EUR.\n"
            + json.dumps([_brief(i, e) | {"components": [c.__dict__ for c in i.components],
                                           "elaborations": i.elaborations} for i, e in pairs], ensure_ascii=False))
    data = llm.complete_json("convergence", CRITIC_SYSTEM + founder, user, CONV_SCHEMA, purpose=f"convergence x{len(pairs)}")
    return {p["idea_id"]: p for p in (data or {}).get("proposals", [])}
