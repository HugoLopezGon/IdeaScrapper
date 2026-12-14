"""Claude as an active participant in divergence (§4), not only as judge.

* LLMDivergent   — creative phase: "Yes, and…" chains from random seeds.
* LLMDiscovery   — discovery phase: non-obvious connections between needs across sectors.
* RecipeStrategy — runs a generation recipe Claude itself proposed (strategy discovery).
* propose_recipe — discovery phase: asks Claude to invent a new generation strategy.

All calls are budget-guarded; with no budget/credentials they return [] and the
deterministic engine carries on.
"""
from __future__ import annotations

import json
from typing import Any

from ..knowledge import CONCEPTS, SOLUTION_PATTERNS, TECHNOLOGIES
from ..models import Idea
from .base import IdeationContext, Strategy, make_idea

TECH_KEYS = sorted(TECHNOLOGIES)

IDEA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "problem": {"type": "string"},
                    "solution": {"type": "string"},
                    "sector": {"type": "string"},
                    "target_customer": {"type": "string"},
                    "technologies": {"type": "array", "items": {"type": "string", "enum": TECH_KEYS}},
                    "yes_and": {"type": "array", "items": {"type": "string"}},
                    "need_index": {"type": "integer"},
                    "why_surprising": {"type": "string"},
                },
                "required": ["title", "problem", "solution", "sector", "target_customer", "technologies",
                             "yes_and", "need_index", "why_surprising"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["ideas"],
    "additionalProperties": False,
}

DIVERGENT_SYSTEM = """You are the divergent half of an opportunity-discovery engine (Double Diamond, divergent phase).
Rules for this phase:
- Do NOT filter for feasibility, cost, the founder's current skills or development time. That happens later.
- Apply "Yes, and…": each idea grows through 2-3 successive additions, associations or cross-industry transfers.
- Prefer improbable, cross-sector combinations and unconventional hypotheses over obvious SaaS clones.
- Every idea must still address a real need from the list (cite it by index) — ambition, not feature piles.
- Technologies only where they serve the problem. Choose from the allowed list."""


def _needs_digest(ctx: IdeationContext, k: int = 25) -> tuple[list[Any], str]:
    needs = sorted(ctx.needs, key=lambda n: -n.demand)[:k]
    # add a few random low-demand needs so weak signals reach Claude too
    rest = [n for n in ctx.needs if n not in needs]
    needs += ctx.rng.sample(rest, min(5, len(rest)))
    lines = [f"[{i}] ({n.sector}) {n.statement} | pains: {', '.join(n.pain_markers[:4])}" for i, n in enumerate(needs)]
    return needs, "\n".join(lines)


def _to_ideas(ctx: IdeationContext, data: dict[str, Any] | None, needs: list[Any], strategy: str) -> list[Idea]:
    if not data:
        return []
    out = []
    for d in data.get("ideas", []):
        idx = d.get("need_index", -1)
        need = needs[idx] if 0 <= idx < len(needs) else None
        idea = make_idea(title=d["title"], need=need, problem=d["problem"], solution=d["solution"],
                         sector=d.get("sector") or (need.sector if need else "general"),
                         techs=d.get("technologies", []), strategy=strategy, customer=d.get("target_customer"),
                         tags=["llm", "surprise:" + d.get("why_surprising", "")[:80]])
        idea.elaborations = list(d.get("yes_and", []))[:4]
        out.append(idea)
    return out


class LLMDivergent(Strategy):
    name = "llm_divergent"
    uses_llm = True

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        if not ctx.llm or not ctx.needs or n <= 0:
            return []
        needs, digest = _needs_digest(ctx)
        seeds = ctx.rng.sample(CONCEPTS, 4) + [p["pattern"] + f" (from {p['origin']})" for p in ctx.rng.sample(SOLUTION_PATTERNS, 4)]
        user = (f"Observed needs:\n{digest}\n\nRandom seeds to provoke lateral thinking (use some, ignore others):\n- "
                + "\n- ".join(seeds) + f"\n\nGenerate {min(n, 10)} ideas. At least a third must be ones the founder "
                "would not have conceived from a standard web/Python background.")
        data = ctx.llm.complete_json("creative", DIVERGENT_SYSTEM, user, IDEA_SCHEMA, purpose="divergent ideation")
        return _to_ideas(ctx, data, needs, self.name)


class LLMDiscovery(Strategy):
    """Find hidden structure: needs from different sectors sharing one root cause."""
    name = "llm_discovery"
    uses_llm = True

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        if not ctx.llm or len(ctx.needs) < 3 or n <= 0:
            return []
        needs, digest = _needs_digest(ctx, k=35)
        user = (f"Observed needs:\n{digest}\n\nFind non-obvious connections: needs in DIFFERENT sectors that share a root "
                f"cause, a data structure or a missing primitive. For each connection propose one product idea that serves "
                f"them with a single core. Return {min(n, 6)} ideas; put the connection in why_surprising.")
        data = ctx.llm.complete_json("discovery", DIVERGENT_SYSTEM, user, IDEA_SCHEMA, purpose="connection discovery")
        return _to_ideas(ctx, data, needs, self.name)


RECIPE_SCHEMA = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "instructions": {"type": "string"}, "rationale": {"type": "string"}},
    "required": ["name", "instructions", "rationale"],
    "additionalProperties": False,
}


def propose_recipe(ctx: IdeationContext, strategy_stats: dict[str, Any]) -> dict[str, str] | None:
    """Strategy discovery: Claude invents a new generation recipe given what has worked."""
    if not ctx.llm:
        return None
    user = ("These are the idea-generation strategies of the system and their observed value "
            "(portfolio inclusion, Pareto membership, novelty):\n" + json.dumps(strategy_stats, indent=1)[:4000]
            + "\n\nPropose ONE new generation strategy (a reusable prompt recipe) that explores a region of the idea "
              "space the current ones under-cover. Use a short snake_case name.")
    return ctx.llm.complete_json("discovery", "You design idea-generation strategies for an opportunity engine.", user,
                                 RECIPE_SCHEMA, purpose="strategy discovery", max_tokens=2500)


class RecipeStrategy(Strategy):
    uses_llm = True

    def __init__(self, recipe: dict[str, str]):
        self.recipe = recipe
        self.name = "recipe:" + recipe["name"][:40]

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        if not ctx.llm or not ctx.needs or n <= 0:
            return []
        needs, digest = _needs_digest(ctx)
        user = f"Observed needs:\n{digest}\n\nGeneration recipe:\n{self.recipe['instructions']}\n\nGenerate {min(n, 8)} ideas."
        data = ctx.llm.complete_json("creative", DIVERGENT_SYSTEM, user, IDEA_SCHEMA, purpose=self.name)
        return _to_ideas(ctx, data, needs, self.name)
