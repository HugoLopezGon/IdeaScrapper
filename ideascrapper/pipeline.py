"""Double Diamond orchestration.

Discover (signals) → Define (needs) → Develop (unconstrained divergence)
→ Deliver (multi-objective convergence, portfolio, reports, learning).
"""
from __future__ import annotations

import json
import logging
import random
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from .budget import BudgetGuard, ReasoningAllocator
from .config import load_profile, resolve
from .evaluation import Evaluator
from .evaluation.critic import alternatives, converge, critique
from .extraction import extract_needs
from .ideation import IdeationContext, StrategyAllocator, run_divergence
from .ideation.engine import dedupe
from .learning import LearningEngine, hhi
from .llm import ClaudeClient
from . import preferences
from .report import render_markdown, report_dict
from .selection import PortfolioSelector
from .sources import collect_all
from .storage import Store
from .textsim import vector

log = logging.getLogger(__name__)
LLM_PHASE_OF_STRATEGY = {"llm_divergent": "creative", "llm_discovery": "discovery"}


def run(cfg: dict[str, Any], *, offline: bool = False, llm_client: Any = None, store: Store | None = None) -> dict[str, Any]:
    store = store or Store(resolve(cfg, "db"))
    profile = load_profile(cfg)
    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%S") + "_" + uuid.uuid4().hex[:4]
    store.start_run(run_id)
    seed = cfg["ideation"].get("seed")
    rng = random.Random(seed)

    allocator_r = ReasoningAllocator(store, cfg)
    guard = BudgetGuard(store, cfg, allocator_r)
    llm = ClaudeClient(cfg, guard, client=llm_client)
    learning = LearningEngine(store, cfg)
    strat_alloc = StrategyAllocator(store, cfg)
    # Founder notes → preference lessons (separate model; cheap call, or raw notes without Claude).
    notes_digested = preferences.digest(store, llm, cfg)
    founder = preferences.brief(store)

    # ---- Discover ----
    signals, source_status = collect_all(cfg, offline=offline)
    new_signals = store.add_signals(signals)
    all_signals = {s.id: s for s in store.signals()}

    # ---- Define ----
    needs = extract_needs(list(all_signals.values()))
    store.add_needs(needs)
    demand_by_sector: dict[str, float] = defaultdict(float)
    for n in needs:
        demand_by_sector[n.sector] += n.demand
    shifted = learning.detect_market_shift(dict(demand_by_sector))

    # ---- Develop (divergent, unconstrained) ----
    history = store.ideas()
    ctx = IdeationContext(needs=needs, history=history, rejected=learning.sample_rejected(rng), rng=rng, cfg=cfg,
                          llm=llm if llm.enabled else None, archive_vectors=[vector(h.text()) for h in history])
    new_ideas, quota = run_divergence(ctx, store, strat_alloc)
    # Ideas the founder annotated get a "matizada" version; it competes like any other candidate.
    refined = dedupe(preferences.refine(store, llm if llm.enabled else None, cfg), {i.id for i in history + new_ideas})
    new_ideas += refined
    store.add_ideas(new_ideas, run_id)

    # ---- Deliver (convergent) ----
    reassess = learning.reassessment_batch(shifted)
    prev_portfolio = store.ideas([p["idea_id"] for p in store.portfolio()])
    candidates = {i.id: i for i in new_ideas + reassess + prev_portfolio}
    hist_for_eval = [h for h in history if h.id not in candidates]
    evaluator = Evaluator(store, cfg, profile)
    evals = {e.idea_id: e for e in evaluator.evaluate(list(candidates.values()), {n.id: n for n in needs}, all_signals, hist_for_eval)}

    selector = PortfolioSelector(cfg, profile)
    prelim = selector.select(candidates, evals, seed=seed or 0)
    top = [(candidates[p["idea_id"]], evals[p["idea_id"]]) for p in prelim["portfolio"]][:8]
    n_crit = critique(llm, top, founder)
    n_alt = alternatives(llm, [(i, e) for i, e in top if e.evidence_confidence.value < 5][:6])
    result = selector.select(candidates, evals, seed=seed or 0) if n_crit else prelim
    portfolio = result["portfolio"]
    proposals = converge(llm, [(candidates[p["idea_id"]], evals[p["idea_id"]]) for p in portfolio][:6], founder)

    if proposals:
        store.set_state("proposals", (store.get_state("proposals", {}) or {}) | proposals)
    store.add_ideas(candidates.values(), run_id)  # persist convergence edits (pruned techs, justification)
    store.add_evaluations(evals.values(), run_id)
    store.save_portfolio(run_id, portfolio)
    reports_dir = resolve(cfg, "reports") / run_id
    reports_dir.mkdir(parents=True, exist_ok=True)
    for p in portfolio:
        iid = p["idea_id"]
        (reports_dir / f"{iid}.md").write_text(render_markdown(candidates[iid], evals[iid], proposals.get(iid)), encoding="utf-8")
    (reports_dir / "portfolio.json").write_text(json.dumps(
        {"portfolio": [report_dict(candidates[p["idea_id"]], evals[p["idea_id"]], proposals.get(p["idea_id"])) | {"selection": p}
                       for p in portfolio],
         "future_opportunities": [report_dict(candidates[i], evals[i]) for i in result["future"]]},
        ensure_ascii=False, indent=1), encoding="utf-8")

    # ---- Learn: generation policy (own reward) and reasoning allocation ----
    in_portfolio = {p["idea_id"] for p in portfolio}
    per_strategy: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for i in new_ideas:
        d = per_strategy[i.strategy]
        d["count"] += 1
        d["portfolio"] += i.id in in_portfolio
        d["pareto"] += evals[i.id].pareto_rank == 0
        d["novelty_sum"] += evals[i.id].novelty.value / 10
    # founder_refinement is driven by the founder's notes, not a learned generator: kept out of the bandit.
    strat_alloc.update({k: dict(v) for k, v in per_strategy.items() if k != preferences.REFINE_STRATEGY})

    spent = guard.store.ledger_by_phase(guard.month)
    value = {
        "creative": sum(per_strategy[s]["portfolio"] for s in per_strategy if s == "llm_divergent" or s.startswith("recipe:")),
        "discovery": per_strategy["llm_discovery"]["portfolio"] if "llm_discovery" in per_strategy else 0.0,
        "critical": float(n_crit), "alternatives": float(n_alt), "convergence": float(len(proposals)),
    }
    if llm.calls:
        allocator_r.update({p: v / (spent.get(p, 0.0) + 0.05) for p, v in value.items()})

    port_evals = [evals[i] for i in in_portfolio]
    metrics = {
        "signals_new": new_signals, "signals_total": len(all_signals), "sources": source_status,
        "needs": len(needs), "ideas_generated": len(new_ideas), "candidates_evaluated": len(evals),
        "reassessed": len(reassess), "market_shift_sectors": sorted(shifted), "quota": quota,
        "generated_by_strategy": {k: int(v["count"]) for k, v in per_strategy.items()},
        "portfolio_size": len(portfolio), "future_opportunities": len(result["future"]),
        "portfolio_mean_novelty": round(statistics.fmean(e.novelty.value for e in port_evals), 3) if port_evals else None,
        "strategy_hhi": round(hhi(Counter(candidates[i].strategy for i in in_portfolio)), 3),
        "sector_hhi": round(hhi(Counter(candidates[i].sector for i in in_portfolio)), 3),
        "llm_calls": llm.calls, "llm_skipped_for_budget": llm.skipped_for_budget, "llm_enabled": llm.enabled,
        "notes_digested": notes_digested, "refined_from_notes": len(refined),
        "critiqued": n_crit, "alternatives": n_alt, "converged": len(proposals),
        **result["metrics"],
    }
    metrics["health"] = learning.health(metrics)
    metrics["budget"] = guard.summary()
    store.finish_run(run_id, metrics)
    return {"run_id": run_id, "metrics": metrics, "portfolio": portfolio, "reports_dir": str(reports_dir)}
