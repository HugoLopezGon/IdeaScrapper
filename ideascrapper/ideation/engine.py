"""Divergent phase orchestration: allocate quota, run every strategy, elaborate, dedupe."""
from __future__ import annotations

from typing import Any

from ..models import Idea
from ..textsim import cosine, vector
from .allocator import StrategyAllocator
from .base import IdeationContext, Strategy
from .llm_strategies import LLMDiscovery, LLMDivergent, RecipeStrategy, propose_recipe
from .strategies import ALL_STRATEGIES, yes_and

RECIPES_KEY = "llm_recipes"


def strategies_for(ctx: IdeationContext, store: Any) -> list[Strategy]:
    strategies: list[Strategy] = list(ALL_STRATEGIES)
    if ctx.llm is not None and getattr(ctx.llm, "enabled", False):
        strategies += [LLMDivergent(), LLMDiscovery()]
        strategies += [RecipeStrategy(r) for r in (store.get_state(RECIPES_KEY) or [])]
    return strategies


def dedupe(ideas: list[Idea], known: set[str], threshold: float = 0.92) -> list[Idea]:
    """Drop exact/near duplicates only. Similar-but-different ideas are kept (diversity is measured later)."""
    out: list[Idea] = []
    vecs: list[list[float]] = []
    for i in ideas:
        if i.id in known:
            continue
        v = vector(i.text())
        if any(cosine(v, w) >= threshold for w in vecs):
            continue
        out.append(i)
        vecs.append(v)
        known.add(i.id)
    return out


def run_divergence(ctx: IdeationContext, store: Any, allocator: StrategyAllocator) -> tuple[list[Idea], dict[str, int]]:
    strategies = strategies_for(ctx, store)
    quota = allocator.allocate([s.name for s in strategies], ctx.cfg["ideation"]["ideas_per_run"])
    ideas: list[Idea] = []
    # Pass 1: generators that start from needs. Pass 2: generators that recombine existing ideas
    # also see this run's ideas, so evolution/transfer work from the very first run (no cold start).
    second = [s for s in strategies if getattr(s, "recombines", False)]
    for s in [s for s in strategies if s not in second]:
        ideas.extend(s.generate(ctx, quota.get(s.name, 0)))
    pool_ctx = IdeationContext(**{**ctx.__dict__, "history": ctx.history + ideas})
    for s in second:
        ideas.extend(s.generate(pool_ctx, quota.get(s.name, 0)))
    # Yes, and… on non-LLM ideas (LLM ideas already carry their chain)
    depth = ctx.cfg["ideation"]["yes_and_depth"]
    yes_and(ctx, [i for i in ideas if not i.elaborations and ctx.rng.random() < 0.5], depth)
    ideas = dedupe(ideas, {i.id for i in ctx.history})
    # Strategy discovery: occasionally ask Claude for a new generation recipe.
    if ctx.llm is not None and getattr(ctx.llm, "enabled", False) and ctx.rng.random() < 0.25:
        recipe = propose_recipe(ctx, allocator.report())
        if recipe:
            recipes = store.get_state(RECIPES_KEY) or []
            if recipe["name"] not in {r["name"] for r in recipes}:
                store.set_state(RECIPES_KEY, (recipes + [recipe])[-6:])
    return ideas, quota
