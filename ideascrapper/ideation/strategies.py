"""Non-LLM generators: deterministic, analogical, combinatorial, counterfactual,
evolutionary (novelty-driven) and recombination of rejected ideas."""
from __future__ import annotations

from ..knowledge import CONCEPTS, COUNTERFACTUALS, SECTORS, SOLUTION_PATTERNS, TECHNOLOGIES
from ..models import Idea, Need
from ..textsim import cosine, vector
from .base import CUSTOMERS, IdeationContext, Strategy, hint_techs, make_idea, short


def _pick_needs(ctx: IdeationContext, n: int) -> list[Need]:
    """Demand-weighted sampling WITH a uniform component so weak signals still get explored."""
    if not ctx.needs:
        return []
    weights = [0.5 + n_.demand for n_ in ctx.needs]
    return [ctx.rng.choices(ctx.needs, weights=weights)[0] if ctx.rng.random() < 0.7 else ctx.rng.choice(ctx.needs)
            for _ in range(n)]


class Deterministic(Strategy):
    """Need × keyword-hinted technologies. Efficient baseline, not an intellectual limit."""
    name = "deterministic"

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        needs = sorted(ctx.needs, key=lambda x: -x.demand)[:n]
        out = []
        for need in needs:
            techs = hint_techs(need.statement + " " + " ".join(need.pain_markers))[:3]
            labels = ", ".join(TECHNOLOGIES[t].label.lower() for t in techs)
            out.append(make_idea(
                title=f"{short(need.statement, 70)} — solved with {TECHNOLOGIES[techs[0]].label}",
                need=need, techs=techs, strategy=self.name,
                solution=f"A focused tool for {CUSTOMERS.get(need.sector, 'users')} that removes the pain "
                         f"('{', '.join(need.pain_markers[:3]) or 'manual work'}') using {labels}."))
        return out


class Analogical(Strategy):
    """Transfer a proven solution pattern from another industry (§4)."""
    name = "analogical_transfer"

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        out = []
        for need in _pick_needs(ctx, n):
            p = ctx.rng.choice(SOLUTION_PATTERNS)
            techs = p["techs"].split(",") + hint_techs(need.statement)[:1]
            out.append(make_idea(
                title=f"{p['pattern'].capitalize()} for {need.sector.replace('_', ' ')}",
                need=need, techs=techs, strategy=self.name, tags=[f"from:{p['origin']}"],
                solution=f"Borrow from {p['origin']}: {p['pattern']}. Applied to '{need.statement}'."))
        return out


class ConceptCombination(Strategy):
    """Random concept × need × wildcard technology: deliberately improbable pairings."""
    name = "concept_combination"

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        out = []
        tech_keys = list(TECHNOLOGIES)
        for need in _pick_needs(ctx, n):
            concept = ctx.rng.choice(CONCEPTS)
            wild = ctx.rng.choice(tech_keys)
            techs = [wild] + hint_techs(need.statement)[:1]
            out.append(make_idea(
                title=f"{concept.capitalize()} for: {short(need.statement, 60)}",
                need=need, techs=techs, strategy=self.name, tags=[f"concept:{concept}"],
                solution=f"Frame the problem as a {concept}, powered by {TECHNOLOGIES[wild].label.lower()}."))
        return out


class Counterfactual(Strategy):
    name = "counterfactual"

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        out = []
        for need in _pick_needs(ctx, n):
            q = ctx.rng.choice(COUNTERFACTUALS)
            techs = hint_techs(need.statement + " " + q)[:2]
            if "simulated" in q:
                techs.append("simulation")
            if "phone" in q:
                techs.append("cloud_serverless")
            out.append(make_idea(
                title=f"{short(need.statement, 60)} — {short(q.rstrip('?')[8:], 55)}",
                need=need, techs=techs, strategy=self.name, tags=["counterfactual"],
                solution=f"Counterfactual: {q} Build the product that makes this true for {CUSTOMERS.get(need.sector)}."))
        return out


class CrossSector(Strategy):
    """Take an idea that exists for one sector and move it to an under-covered sector (coverage)."""
    name = "cross_sector"
    recombines = True

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        if not ctx.history:
            return []
        covered = {i.sector for i in ctx.history}
        targets = [s for s in SECTORS if s not in covered] or list(SECTORS)
        out = []
        for _ in range(n):
            src = ctx.rng.choice(ctx.history)
            sector = ctx.rng.choice(targets)
            out.append(make_idea(
                title=f"{short(src.title, 60)} → for {sector.replace('_', ' ')}", need=None, sector=sector,
                problem=f"Analogue of '{src.problem}' in {sector.replace('_', ' ')} (hypothesis: needs validation).",
                techs=src.technologies, strategy=self.name, parents=[src.id],
                solution=src.solution, tags=["sector_transfer"]))
        return out


def _mutate(ctx: IdeationContext, idea: Idea, strategy: str) -> Idea:
    rng = ctx.rng
    techs = list(idea.technologies)
    sector, customer, extra = idea.sector, idea.target_customer, ""
    op = rng.choice(["swap_tech", "add_tech", "change_sector", "add_concept", "drop_tech"])
    if op == "swap_tech" and techs:
        techs[rng.randrange(len(techs))] = rng.choice(list(TECHNOLOGIES))
    elif op == "add_tech":
        techs.append(rng.choice(list(TECHNOLOGIES)))
    elif op == "drop_tech" and len(techs) > 1:
        techs.pop(rng.randrange(len(techs)))
    elif op == "change_sector":
        sector = rng.choice(list(SECTORS))
        customer = CUSTOMERS.get(sector, customer)
    else:
        extra = f" Twist: add a {rng.choice(CONCEPTS)}."
    label = {"swap_tech": "re-engineered", "add_tech": "extended", "drop_tech": "simplified",
             "change_sector": f"for {sector.replace('_', ' ')}", "add_concept": "with a twist"}[op]
    return make_idea(title=f"{short(idea.title.split(' — ')[0], 80)} ({label})", need=None, sector=sector, customer=customer,
                     problem=idea.problem, solution=idea.solution + extra, techs=techs, strategy=strategy,
                     parents=[idea.id], tags=[f"mutation:{op}"])


def _crossover(ctx: IdeationContext, a: Idea, b: Idea, strategy: str) -> Idea:
    techs = list(dict.fromkeys(a.technologies[:2] + b.technologies[:2]))
    return make_idea(title=f"{short(a.title.split(' — ')[0], 55)} × {short(b.title.split(' — ')[0], 45)}", need=None, sector=a.sector, problem=a.problem,
                     solution=f"{a.solution} Combined with: {b.solution}", techs=techs, strategy=strategy,
                     parents=[a.id, b.id], tags=["crossover"])


class Evolutionary(Strategy):
    """Novelty search: fitness = distance to the archive, NOT to past Claude ratings (§9)."""
    name = "evolutionary"
    recombines = True

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        pool = ctx.history + ctx.rejected
        if len(pool) < 2:
            return []
        ec = ctx.cfg["ideation"]["evolutionary"]
        pop = ctx.rng.sample(pool, min(ec["population"], len(pool)))
        archive = list(ctx.archive_vectors)
        for _ in range(ec["generations"]):
            children = []
            for _ in range(len(pop)):
                if ctx.rng.random() < ec["mutation_rate"]:
                    children.append(_mutate(ctx, ctx.rng.choice(pop), self.name))
                else:
                    a, b = ctx.rng.sample(pop, 2)
                    children.append(_crossover(ctx, a, b, self.name))
            scored = sorted(children, key=lambda c: -novelty(vector(c.text()), archive))
            pop = scored[: len(pop)]
            archive.extend(vector(c.text()) for c in pop[:3])
        return pop[:n]


class RejectedRecombination(Strategy):
    """Previously rejected ideas get recombined with fresh needs (§4, §9)."""
    name = "rejected_recombination"

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:
        if not ctx.rejected or not ctx.needs:
            return []
        out = []
        for _ in range(n):
            old = ctx.rng.choice(ctx.rejected)
            need = ctx.rng.choice(ctx.needs)
            out.append(make_idea(
                title=f"Revived: {short(old.title, 60)} meets '{short(need.statement, 40)}'", need=need,
                techs=old.technologies + hint_techs(need.statement)[:1], strategy=self.name, parents=[old.id],
                solution=f"Reuse the core of a previously rejected idea ({old.solution[:160]}) for a fresh need.",
                tags=["revived"]))
        return out


def novelty(vec: list[float], archive: list[list[float]], k: int = 5) -> float:
    """Mean distance to k nearest neighbours in the archive (0..1)."""
    if not archive:
        return 1.0
    sims = sorted((cosine(vec, a) for a in archive), reverse=True)[:k]
    return 1.0 - sum(sims) / len(sims)


def yes_and(ctx: IdeationContext, ideas: list[Idea], depth: int) -> list[Idea]:
    """Deterministic 'Yes, and…' elaboration: grow ideas by successive additions (§5)."""
    for idea in ideas:
        for _ in range(depth):
            if ctx.rng.random() < 0.5:
                p = ctx.rng.choice(SOLUTION_PATTERNS)
                idea.elaborations.append(f"Yes, and borrow from {p['origin']}: {p['pattern']}.")
            else:
                idea.elaborations.append(f"Yes, and package it as a {ctx.rng.choice(CONCEPTS)}.")
    return ideas


ALL_STRATEGIES: list[Strategy] = [Deterministic(), Analogical(), ConceptCombination(), Counterfactual(),
                                  CrossSector(), Evolutionary(), RejectedRecombination()]
