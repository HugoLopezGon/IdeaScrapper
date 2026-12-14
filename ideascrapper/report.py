"""Extended Opportunity Report (§10). Observed vs. estimated is explicit everywhere."""
from __future__ import annotations

from typing import Any

from .knowledge import TECHNOLOGIES
from .models import Evaluation, Idea, Score

CAT_LABEL = {
    "quick_win": "Quick Win", "commercial_venture": "Commercial Venture", "engineering_challenge": "Engineering Challenge",
    "high_risk_high_upside": "High-Risk High-Upside", "experimental_concept": "Experimental Concept",
}


def _s(name: str, s: Score) -> str:
    tag = "🟢 observado" if s.basis.value == "observed" else "🟡 estimado"
    return f"| {name} | **{s.value:.1f}**/10 | {tag} | {s.rationale} |"


def reuse_potential(idea: Idea) -> str:
    reusable = [TECHNOLOGIES[t].label for t in idea.technologies
                if t in ("llm_structured", "rag", "mlops", "data_platform", "mcp", "automation_scripts", "multi_agent")]
    return ("Alta — componentes reutilizables: " + ", ".join(reusable)) if reusable else "Media — componentes específicos del dominio"


def portfolio_value(e: Evaluation) -> str:
    v = e.career_capital.value
    level = "excepcional" if v >= 7.5 else "alto" if v >= 6 else "medio" if v >= 4 else "bajo"
    return f"{level} ({v:.1f}/10): demuestra ownership end-to-end y decisiones explicables con {len(e.skill_gap.architecture_alternatives)} trade-offs documentados"


def render_markdown(idea: Idea, e: Evaluation, proposal: dict[str, str] | None = None) -> str:
    g, est = e.skill_gap, e.estimates
    arch = (proposal or {}).get("conceptual_architecture") or "\n".join(f"- **{c.name}** (`{c.technology}`) → {c.purpose}" for c in idea.components)
    first_exp = (proposal or {}).get("first_technical_experiment") or (g.first_experiments[0] if g.first_experiments else "—")
    lines = [
        f"# {idea.title}",
        "",
        f"`{idea.id}` · sector **{idea.sector}** · estrategia `{idea.strategy}` · categorías: "
        + ", ".join(CAT_LABEL[c.value] for c in e.categories) + f" · Pareto front {e.pareto_rank}",
        *[f"\n> ✍️ **Matizada con tu nota** (a partir de `{', '.join(idea.parent_ids)}`): {t.split(':', 1)[1]}"
          for t in idea.tags if t.startswith("what_changed:")],
        "",
        "## Problema y propuesta",
        f"**Problema:** {idea.problem}",
        "",
        f"**Cliente:** {idea.target_customer} · **Monetización:** {idea.monetization}",
        "",
        f"**Solución:** {(proposal or {}).get('refined_solution') or idea.solution}",
    ]
    if idea.elaborations:
        lines += ["", "**Yes, and…**"] + [f"- {x}" for x in idea.elaborations]
    lines += [
        "", "## Puntuaciones (independientes, sin agregado único)",
        "| Dimensión | Valor | Base | Justificación |", "|---|---|---|---|",
        _s("Commercial Value", e.commercial), _s("Engineering Growth", e.engineering_growth),
        _s("Career Capital", e.career_capital), _s("Execution Risk (↑ = más riesgo)", e.execution_risk),
        _s("Novelty", e.novelty), _s("Evidence Confidence", e.evidence_confidence),
        "", "> 🟢 *observado* = respaldado por señales reales o feedback. 🟡 *estimado* = heurística o juicio de Claude sin evidencia directa.",
        "", "## Tecnologías y arquitectura conceptual",
        "Tecnologías: " + ", ".join(f"`{t}`" for t in idea.technologies), "", arch,
        "", f"**Justificación de la complejidad:** {idea.complexity_justification or '—'}",
        "", "## Brecha de conocimientos (Skill Gap Assessment)",
        f"- Necesarias: {', '.join(g.required) or '—'}",
        f"- Actuales: {', '.join(g.current) or '—'}",
        f"- Pendientes (= competencias que adquirirías): {', '.join(g.missing) or 'ninguna'}",
        f"- Dificultad estimada: {g.difficulty:.1f}/10 — *indicador de potencial formativo, no penalización*",
        "", "**Roadmap de aprendizaje (recursos gratuitos)**",
    ]
    lines += [f"- `{s}`: {', '.join(r)}" for s, r in g.resources.items()] or ["- —"]
    lines += ["", "**Hitos**"] + [f"- {m}" for m in g.milestones]
    lines += ["", "**Riesgos técnicos**"] + ([f"- {r}" for r in g.technical_risks] or ["- —"])
    lines += ["", "**Alternativas arquitectónicas más simples (probar primero)**"] + ([f"- {a}" for a in g.architecture_alternatives] or ["- —"])
    lines += [
        "", "## Experimento técnico inicial", first_exp,
        "", "## Desarrollo incremental", *[f"{k + 1}. {s}" for k, s in enumerate(est.incremental_path)],
        "", "## Tiempos y costes (todos 🟡 estimados)",
        "| Concepto | Estimación |", "|---|---|",
        f"| Aprendizaje | {est.learning_weeks} semanas |", f"| Prototipo | {est.prototype_weeks} semanas |",
        f"| MVP (implementación) | {est.mvp_weeks} semanas |", f"| Validación comercial | {est.validation_weeks} semanas |",
        f"| Versión comercializable | {est.commercial_version_weeks} semanas |",
        f"| Coste primer experimento | {est.first_experiment_cost_eur:.2f} € |",
        f"| Coste MVP | {est.mvp_cost_eur:.2f} € {'✅ ≤ 50 €' if e.within_budget else '⛔ > 50 € → oportunidad futura'} |",
        "", f"**Reutilización de componentes:** {reuse_potential(idea)}",
        "", f"**Valor como proyecto de portfolio:** {portfolio_value(e)}",
    ]
    if e.critic_notes:
        lines += ["", "## Notas críticas y de convergencia"] + [f"- {n}" for n in e.critic_notes]
    return "\n".join(lines) + "\n"


def report_dict(idea: Idea, e: Evaluation, proposal: dict[str, str] | None = None) -> dict[str, Any]:
    return {"idea": idea.to_dict(), "evaluation": e.to_dict(), "proposal": proposal or {},
            "reuse_potential": reuse_potential(idea), "portfolio_value": portfolio_value(e)}
