"""Technical Skill Gap Assessment and time/cost estimates (§3, §8).

A skill gap is NEVER a penalty by itself: it feeds Engineering Growth (learning
potential) and Execution Risk (learning difficulty) as two visible, separate axes.
"""
from __future__ import annotations

from typing import Any

from .knowledge import SKILL_DIFFICULTY, TECHNOLOGIES
from .models import Estimates, Idea, SkillGap

SIMPLER_ALTERNATIVE = {
    "rag": "long-context prompt over a curated doc set (no retrieval) — try first if corpus < 200 pages",
    "graphrag": "plain RAG with metadata filters; move to a graph only if multi-hop questions fail",
    "multi_agent": "single agent with tools or a deterministic workflow with one LLM step",
    "fine_tuning": "API model + few-shot prompting + evals; fine-tune only if cost/latency demands it",
    "rl": "heuristic policy + contextual bandit before full RL",
    "computer_vision": "multimodal LLM API on sampled images before training a model",
    "streaming": "scheduled batch every few minutes before an event bus",
    "edge": "cloud inference first; move to edge when latency/privacy is proven to matter",
    "simulation": "spreadsheet what-if model before an agent-based simulation",
    "optimization": "greedy heuristic baseline, then OR-Tools when the gap is measured",
    "recsys": "popularity + rules baseline before learned ranking",
    "probabilistic": "point estimates with bootstrap intervals",
    "evolutionary": "random-search baseline with the same evaluation budget",
    "forecasting": "seasonal-naive baseline before ML forecasting",
    "mlops": "a CSV of test cases + a script, before a full eval platform",
    "data_platform": "DuckDB + SQL files before an orchestrated stack",
    "mcp": "plain REST endpoint; add MCP when assistant integration is the distribution channel",
}

RISK_NOTES = {
    "rag": "retrieval quality on messy customer docs", "graphrag": "entity extraction cost and graph quality",
    "multi_agent": "compounding errors and non-deterministic loops", "fine_tuning": "dataset quality and GPU cost",
    "rl": "reward design and sample efficiency", "computer_vision": "labelled data availability",
    "streaming": "operational complexity for a solo founder", "edge": "hardware heterogeneity",
    "simulation": "validating the model against reality", "optimization": "capturing real-world constraints",
    "probabilistic": "communicating uncertainty to non-experts", "llm_structured": "extraction accuracy on edge cases",
    "scraping": "terms of service and site changes", "multimodal": "input quality variance (photos, scans)",
}


def skill_gap(idea: Idea, profile: dict[str, Any]) -> SkillGap:
    current_levels: dict[str, int] = profile.get("current_skills", {}) or {}
    required: list[str] = []
    resources: dict[str, list[str]] = {}
    for t in idea.technologies:
        tech = TECHNOLOGIES[t]
        for s in tech.skills:
            if s not in required:
                required.append(s)
            resources.setdefault(s, [])
            for r in tech.resources:
                if r not in resources[s]:
                    resources[s].append(r)
    current = [s for s in required if current_levels.get(s, 0) >= 2]
    missing = [s for s in required if s not in current]
    difficulty = (sum(SKILL_DIFFICULTY.get(s, 5) * (1 - current_levels.get(s, 0) / 5) for s in missing) / len(missing)) if missing else 0.0
    hours = max(profile.get("weekly_hours", 10), 1)
    # ~10 h per difficulty point to working proficiency, scaled to available hours
    learning_weeks = sum(SKILL_DIFFICULTY.get(s, 5) * 10 * (1 - current_levels.get(s, 0) / 5) for s in missing) / hours
    hardest = sorted(idea.technologies, key=lambda t: -TECHNOLOGIES[t].difficulty)
    experiments = [f"Spike ({TECHNOLOGIES[t].label}): smallest end-to-end test of '{RISK_NOTES.get(t, 'core assumption')}' on 20 real examples"
                   for t in hardest[:2]]
    milestones = [
        "M0 — need validated: 5 interviews or 20 sign-ups from the signal sources",
        f"M1 — technical spike passes on the riskiest component ({TECHNOLOGIES[hardest[0]].label if hardest else 'core'})",
        "M2 — thin vertical slice used by 1 real user end-to-end",
        "M3 — evaluation set + metrics; decide build/pivot/kill",
        "M4 — first paid pilot",
    ]
    return SkillGap(
        required=required, current=current, missing=missing, difficulty=round(difficulty, 2),
        resources={s: resources[s][:3] for s in missing}, first_experiments=experiments, milestones=milestones,
        technical_risks=[RISK_NOTES[t] for t in idea.technologies if t in RISK_NOTES],
        architecture_alternatives=[f"{TECHNOLOGIES[t].label}: {SIMPLER_ALTERNATIVE[t]}" for t in idea.technologies if t in SIMPLER_ALTERNATIVE],
        learning_weeks=round(learning_weeks, 1),
    )


def estimates(idea: Idea, gap: SkillGap, evidence: float, profile: dict[str, Any]) -> Estimates:
    techs = [TECHNOLOGIES[t] for t in idea.technologies] or [TECHNOLOGIES["crud_web"]]
    hours_factor = 12 / max(profile.get("weekly_hours", 12), 1)
    depth = max(t.depth for t in techs)
    prototype = round((0.5 + 0.25 * len(techs) + 0.15 * depth) * hours_factor, 1)
    mvp = round(prototype * 2 + 0.2 * sum(t.depth for t in techs) * hours_factor, 1)
    validation = round(2 + (10 - evidence) * 0.4, 1)
    commercial = round(mvp + validation + 0.6 * mvp, 1)
    monthly = sum(t.monthly_cost_eur for t in techs)
    first_exp = round(min(5 + 0.3 * monthly, 25), 2)
    mvp_cost = round(10 + monthly * max(2, mvp / 4.3), 2)   # domain + running months until validated
    path = [
        "Validate the need with no code (landing page / interviews from the original signals)",
        f"Technical spike on {max(techs, key=lambda t: t.difficulty).label}",
        "Wizard-of-Oz / manual-backend version for 1-3 users",
        "Automate the most painful step only; measure time saved",
        "Add remaining components only when a metric demands them",
    ]
    return Estimates(learning_weeks=gap.learning_weeks, prototype_weeks=prototype, mvp_weeks=mvp,
                     validation_weeks=validation, commercial_version_weeks=commercial,
                     first_experiment_cost_eur=first_exp, mvp_cost_eur=mvp_cost, incremental_path=path)
