"""Shared ideation context and helpers.

Generation is deliberately *unconstrained* (§4/§5): no generator here looks at
commercial scores, founder skills, Claude's historical ratings or time limits.
Those enter only in the convergence stage.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from ..knowledge import TECHNOLOGIES
from ..models import Component, Idea, Need

CUSTOMERS = {
    "smb_operations": "small business owners", "accounting_finance": "bookkeepers and finance teams of SMBs",
    "legal_compliance": "compliance officers / small legal teams", "health": "small clinics and practitioners",
    "education": "teachers and training providers", "devtools": "software teams",
    "data_engineering": "data teams in mid-size companies", "ecommerce": "independent online sellers",
    "logistics": "small fleets and 3PLs", "real_estate": "small landlords and property managers",
    "manufacturing": "small manufacturers", "agriculture": "small and mid-size farms", "energy": "SMBs and facility managers",
    "hr_recruiting": "recruiters and hiring managers", "marketing_sales": "B2B sales and marketing teams",
    "customer_support": "support teams", "freelance_creators": "freelancers and creators",
    "public_sector_ngo": "nonprofits and public bodies", "general": "knowledge workers",
}

# Keyword → technology hints used by the deterministic generator (a starting point only).
TECH_HINTS: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (("search", "docs", "knowledge", "slack", "notion", "onboarding"), ("rag", "mcp")),
    (("contract", "clause", "legal", "gdpr", "compliance"), ("rag", "llm_structured")),
    (("route", "schedul", "fleet", "planning", "slots"), ("optimization", "crud_web")),
    (("predict", "forecast", "no-show", "demand", "irrigat", "bills"), ("forecasting", "probabilistic")),
    (("photo", "image", "visual", "damaged", "camera"), ("multimodal", "computer_vision")),
    (("ticket", "triage", "helpdesk", "support"), ("llm_structured", "multi_agent")),
    (("spreadsheet", "copy-paste", "copy paste", "manually", "inventory"), ("automation_scripts", "crud_web")),
    (("api", "legacy", "erp", "integrat"), ("mcp", "automation_scripts")),
    (("eval", "regress", "llm app", "prompt"), ("mlops", "llm_structured")),
    (("data quality", "dbt", "dashboard", "pipeline"), ("data_platform", "probabilistic")),
    (("sensor", "machine", "maintenance", "cnc"), ("edge", "forecasting")),
    (("cv", "candidate", "grading", "essay", "proposal", "grant"), ("llm_structured", "rag")),
    (("bank", "reconcil", "payout", "stripe"), ("automation_scripts", "llm_structured")),
]

TECH_PURPOSE = {
    "crud_web": "user-facing app to review results and act on them",
    "automation_scripts": "connectors that pull/push data from the user's existing tools",
    "llm_structured": "turn unstructured inputs into validated structured records",
    "rag": "ground answers in the customer's own documents with citations",
    "graphrag": "link entities across sources to answer multi-hop questions",
    "multi_agent": "decompose the workflow into specialised agents with approval gates",
    "mcp": "expose the capability as tools usable from any MCP-compatible assistant",
    "fine_tuning": "specialise a small model where API cost or latency demands it",
    "computer_vision": "detect/measure visual properties automatically",
    "multimodal": "process documents, photos or audio in one pipeline",
    "rl": "learn a policy where decisions have delayed, measurable outcomes",
    "optimization": "compute optimal plans under hard business constraints",
    "probabilistic": "quantify uncertainty so the user sees confidence, not just a number",
    "forecasting": "anticipate future demand/failures from historical series",
    "recsys": "rank options for each user from behaviour",
    "streaming": "react to events in near real time",
    "data_platform": "reliable ingestion, modelling and quality checks",
    "mlops": "evaluate, monitor and safely ship model changes",
    "cloud_serverless": "cheap, scalable hosting",
    "edge": "run inference where connectivity or privacy requires it",
    "simulation": "test decisions in a safe virtual copy before applying them",
    "evolutionary": "search large design spaces for diverse good solutions",
    "browser_extension": "meet the user inside the web tools they already use",
    "scraping": "collect public data respecting robots.txt and terms",
}


@dataclass
class IdeationContext:
    needs: list[Need]
    history: list[Idea]
    rejected: list[Idea]
    rng: random.Random
    cfg: dict[str, Any]
    llm: Any = None
    archive_vectors: list[list[float]] = field(default_factory=list)
    repeated: int = 0                 # near-identical to an idea from an earlier run: not proposed again


def short(text: str, n: int) -> str:
    """Cut at a word boundary (titles must stay readable on a phone)."""
    text = text.strip()
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(",.;:—-") + "…"


def hint_techs(text: str) -> list[str]:
    t = text.lower()
    out: list[str] = []
    for kws, techs in TECH_HINTS:
        if any(k in t for k in kws):
            out.extend(x for x in techs if x not in out)
    return out or ["llm_structured", "crud_web"]


def build_components(techs: list[str]) -> list[Component]:
    return [Component(name=TECHNOLOGIES[t].label if t in TECHNOLOGIES else t, technology=t,
                      purpose=TECH_PURPOSE.get(t, "supports the core workflow")) for t in techs]


def make_idea(*, title: str, need: Need | None, solution: str, techs: list[str], strategy: str,
              sector: str | None = None, problem: str | None = None, parents: list[str] | None = None,
              monetization: str = "", tags: list[str] | None = None, customer: str | None = None) -> Idea:
    techs = [t for t in dict.fromkeys(techs) if t in TECHNOLOGIES]
    sector = sector or (need.sector if need else "general")
    return Idea(
        title=title[:120],
        problem=problem or (need.statement if need else ""),
        solution=solution,
        sector=sector,
        target_customer=customer or CUSTOMERS.get(sector, "knowledge workers"),
        technologies=techs,
        strategy=strategy,
        need_ids=[need.id] if need else [],
        parent_ids=parents or [],
        components=build_components(techs),
        monetization=monetization or default_monetization(sector),
        tags=tags or [],
    )


def default_monetization(sector: str) -> str:
    if sector in ("devtools", "data_engineering", "customer_support", "marketing_sales"):
        return "B2B SaaS subscription per seat/usage"
    if sector in ("freelance_creators", "education"):
        return "Freemium + low monthly plan"
    if sector in ("manufacturing", "logistics", "energy", "agriculture"):
        return "Per-site subscription + setup fee"
    return "Monthly subscription for SMBs; pay-per-outcome option"


class Strategy:
    name = "base"
    uses_llm = False

    def generate(self, ctx: IdeationContext, n: int) -> list[Idea]:  # pragma: no cover - interface
        raise NotImplementedError
