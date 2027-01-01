"""Core domain objects shared by every IdeaScrapper stage.

Design rule (strategic override §10): every score carries its *basis*
(observed vs. estimated) so reports never mix measured evidence with guesses.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def stable_id(*parts: str, prefix: str = "") -> str:
    digest = hashlib.sha1("||".join(parts).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}{digest}"


class Basis(str, Enum):
    OBSERVED = "observed"    # backed by collected signals / real feedback
    ESTIMATED = "estimated"  # heuristic or LLM judgement without direct evidence


class Category(str, Enum):
    QUICK_WIN = "quick_win"
    COMMERCIAL_VENTURE = "commercial_venture"
    ENGINEERING_CHALLENGE = "engineering_challenge"
    HIGH_RISK_HIGH_UPSIDE = "high_risk_high_upside"
    EXPERIMENTAL = "experimental_concept"


class Outcome(str, Enum):
    """Learning taxonomy (§8). Only some outcomes say anything about the idea itself."""
    BAD_IDEA = "bad_idea"
    BAD_IMPLEMENTATION = "bad_implementation"
    WRONG_HYPOTHESIS = "wrong_hypothesis"
    MISSING_SKILLS = "missing_current_skills"
    MISSING_EVIDENCE = "missing_evidence"
    INACCESSIBLE_DEPENDENCY = "inaccessible_dependency"
    HIGH_TECH_COMPLEXITY = "high_technical_complexity"
    COMMERCIAL_RISK = "commercial_risk"
    ACCEPTABLE_RISK = "acceptable_risk"
    PREMATURE = "premature_opportunity"
    ACCEPTED = "accepted"
    PURSUING = "pursuing"
    LEARNING_PROJECT = "learning_project"   # "para aprender / portfolio": no commercial signal
    NOT_INTERESTED = "not_interested"       # personal taste: says nothing about the market


@dataclass
class Signal:
    """A raw observation of a possible need (post, issue, review…)."""
    source: str
    title: str
    body: str
    url: str = ""
    score: int = 0            # upvotes / reactions → demand proxy
    comments: int = 0
    created_at: str = field(default_factory=utcnow)
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = stable_id(self.source, self.url or self.title, prefix="sig_")


@dataclass
class Need:
    """A normalised problem statement extracted from one or more signals."""
    statement: str
    sector: str
    pain_markers: list[str]
    signal_ids: list[str]
    demand: float = 0.0       # aggregated engagement, observed
    willingness_markers: list[str] = field(default_factory=list)
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = stable_id(self.sector, self.statement, prefix="need_")


@dataclass
class Component:
    """An architectural component; must justify its existence (§5 convergence)."""
    name: str
    technology: str
    purpose: str


@dataclass
class Idea:
    title: str
    problem: str
    solution: str
    sector: str
    target_customer: str
    technologies: list[str]
    strategy: str                       # which generator produced it
    need_ids: list[str] = field(default_factory=list)
    parent_ids: list[str] = field(default_factory=list)  # lineage (evolution, yes-and)
    components: list[Component] = field(default_factory=list)
    monetization: str = ""
    complexity_justification: str = ""
    elaborations: list[str] = field(default_factory=list)  # "Yes, and…" chain
    tags: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=utcnow)
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = stable_id(self.title.lower(), self.sector, ",".join(sorted(self.technologies)), prefix="idea_")
        self.components = [c if isinstance(c, Component) else Component(**c) for c in self.components]

    def text(self) -> str:
        return " ".join([self.title, self.problem, self.solution, self.sector, " ".join(self.technologies), " ".join(self.elaborations)])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Idea":
        return cls(**d)


@dataclass
class Score:
    value: float           # 0..10
    basis: Basis
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"value": round(self.value, 2), "basis": self.basis.value, "rationale": self.rationale}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Score":
        return cls(value=d["value"], basis=Basis(d["basis"]), rationale=d.get("rationale", ""))


@dataclass
class SkillGap:
    required: list[str]
    current: list[str]
    missing: list[str]
    difficulty: float                     # 0..10
    resources: dict[str, list[str]]       # skill → free resources
    first_experiments: list[str]
    milestones: list[str]
    technical_risks: list[str]
    architecture_alternatives: list[str]
    learning_weeks: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Estimates:
    learning_weeks: float
    prototype_weeks: float
    mvp_weeks: float
    validation_weeks: float
    commercial_version_weeks: float
    first_experiment_cost_eur: float
    mvp_cost_eur: float
    incremental_path: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Evaluation:
    idea_id: str
    commercial: Score
    engineering_growth: Score
    career_capital: Score
    execution_risk: Score     # higher = riskier (visible, never auto-reject)
    novelty: Score
    evidence_confidence: Score
    skill_gap: SkillGap
    estimates: Estimates
    categories: list[Category]
    sub_scores: dict[str, dict[str, float]] = field(default_factory=dict)
    critic_notes: list[str] = field(default_factory=list)
    within_budget: bool = True
    pareto_rank: int = -1
    created_at: str = field(default_factory=utcnow)

    def objectives(self) -> tuple[float, ...]:
        """Objectives to MAXIMISE for Pareto selection (risk inverted)."""
        return (
            self.commercial.value,
            self.engineering_growth.value,
            self.career_capital.value,
            10.0 - self.execution_risk.value,
            self.novelty.value,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "idea_id": self.idea_id,
            "commercial": self.commercial.to_dict(),
            "engineering_growth": self.engineering_growth.to_dict(),
            "career_capital": self.career_capital.to_dict(),
            "execution_risk": self.execution_risk.to_dict(),
            "novelty": self.novelty.to_dict(),
            "evidence_confidence": self.evidence_confidence.to_dict(),
            "skill_gap": self.skill_gap.to_dict(),
            "estimates": self.estimates.to_dict(),
            "categories": [c.value for c in self.categories],
            "sub_scores": self.sub_scores,
            "critic_notes": self.critic_notes,
            "within_budget": self.within_budget,
            "pareto_rank": self.pareto_rank,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Evaluation":
        return cls(
            idea_id=d["idea_id"],
            commercial=Score.from_dict(d["commercial"]),
            engineering_growth=Score.from_dict(d["engineering_growth"]),
            career_capital=Score.from_dict(d["career_capital"]),
            execution_risk=Score.from_dict(d["execution_risk"]),
            novelty=Score.from_dict(d["novelty"]),
            evidence_confidence=Score.from_dict(d["evidence_confidence"]),
            skill_gap=SkillGap(**d["skill_gap"]),
            estimates=Estimates(**d["estimates"]),
            categories=[Category(c) for c in d["categories"]],
            sub_scores=d.get("sub_scores", {}),
            critic_notes=d.get("critic_notes", []),
            within_budget=d.get("within_budget", True),
            pareto_rank=d.get("pareto_rank", -1),
            created_at=d.get("created_at", utcnow()),
        )


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=lambda o: o.value if isinstance(o, Enum) else str(o))
