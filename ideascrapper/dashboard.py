"""Static, mobile-first dashboard (GitHub Pages, 0 €). No JS frameworks, no external requests."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from .budget import BudgetGuard
from .ideation import StrategyAllocator
from .lifecycle import closed_ids
from .models import Category, Evaluation, Idea
from .report import CAT_LABEL, render_markdown
from .storage import Store

CATS = [c.value for c in Category]
# Validated categorical palette (light / dark), fixed order by category.
CSS = """
:root{--bg:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;--grid:#e6e6e6;
--c0:#257de0;--c1:#f47230;--c2:#00b894;--c3:#f2a600;--c4:#ee7fac;--warn:#fbb315;--crit:#dc3c3d;--good:#0aac23}
@media (prefers-color-scheme:dark){:root{--bg:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#383838;
--c0:#338ced;--c1:#e76624;--c2:#00a888;--c3:#d28e05;--c4:#e24d8b}}
*{box-sizing:border-box}body{margin:0;font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:1100px;margin:auto;padding:12px}h1{font-size:1.4rem;margin:.4em 0}h2{font-size:1.1rem;margin:1.4em 0 .5em}
.card{background:var(--surface);border-radius:12px;padding:12px 14px;margin:8px 0;box-shadow:0 1px 2px rgba(0,0,0,.08)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px}
.tile .v{font-size:1.5rem;font-weight:600}.tile .k{color:var(--ink2);font-size:.85rem}
.chip{display:inline-block;padding:1px 8px;border-radius:99px;font-size:.78rem;margin:2px 4px 2px 0;color:#fff}
.chip.c3{color:#0b0b0b}.muted{color:var(--ink2);font-size:.85rem}
.bars{display:grid;grid-template-columns:118px 1fr 34px;gap:3px 8px;align-items:center;font-size:.82rem;margin-top:6px}
.bar{height:8px;background:var(--grid);border-radius:4px;overflow:hidden}.bar>i{display:block;height:100%;background:var(--ink2);border-radius:4px}
.bar.risk>i{background:var(--warn)}.est{opacity:.55}
table{width:100%;border-collapse:collapse;font-size:.85rem}th,td{text-align:left;padding:5px 6px;border-bottom:1px solid var(--grid)}
.scroll{overflow-x:auto}a{color:var(--c0)}svg{max-width:720px;display:block;margin:auto}svg text{fill:var(--ink2);font-size:11px}
.alert{border-left:4px solid var(--crit);padding-left:10px}.ok{border-left:4px solid var(--good);padding-left:10px}
details summary{cursor:pointer;font-weight:600}
.legend span{margin-right:12px;font-size:.82rem}.legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:4px}
"""


def _chip(cat: str) -> str:
    k = CATS.index(cat)
    return f'<span class="chip c{k}" style="background:var(--c{k})">{CAT_LABEL[cat]}</span>'


def _bars(e: Evaluation) -> str:
    rows = [("Commercial", e.commercial, ""), ("Eng. Growth", e.engineering_growth, ""), ("Career", e.career_capital, ""),
            ("Exec. Risk", e.execution_risk, "risk"), ("Novelty", e.novelty, ""), ("Evidence", e.evidence_confidence, "")]
    out = []
    for name, s, cls in rows:
        est = "" if s.basis.value == "observed" else " est"
        out.append(f'<span>{name}{"" if not est else " ~"}</span><div class="bar {cls}{est}" title="{html.escape(s.rationale)}">'
                   f'<i style="width:{s.value * 10:.0f}%"></i></div><span>{s.value:.1f}</span>')
    return '<div class="bars">' + "".join(out) + "</div>"


def _scatter(points: list[tuple[Idea, Evaluation, str]]) -> str:
    w, h, pad = 640, 360, 40
    els = [f'<line x1="{pad}" y1="{h - pad}" x2="{w - 10}" y2="{h - pad}" stroke="var(--grid)"/>',
           f'<line x1="{pad}" y1="10" x2="{pad}" y2="{h - pad}" stroke="var(--grid)"/>',
           f'<text x="{w / 2}" y="{h - 8}" text-anchor="middle">Commercial Value →</text>',
           f'<text x="12" y="{h / 2}" transform="rotate(-90 12 {h / 2})" text-anchor="middle">Engineering Growth →</text>']
    for t in range(0, 11, 2):
        x = pad + t / 10 * (w - pad - 10)
        y = h - pad - t / 10 * (h - pad - 10)
        els += [f'<text x="{x}" y="{h - pad + 14}" text-anchor="middle">{t}</text>', f'<text x="{pad - 6}" y="{y + 4}" text-anchor="end">{t}</text>']
    for idea, e, cat in points:
        x = pad + e.commercial.value / 10 * (w - pad - 10)
        y = h - pad - e.engineering_growth.value / 10 * (h - pad - 10)
        r = 4 + e.career_capital.value / 2.5
        k = CATS.index(cat)
        tip = html.escape(f"{idea.title}\nCommercial {e.commercial.value:.1f} · Growth {e.engineering_growth.value:.1f} · "
                          f"Career {e.career_capital.value:.1f} · Risk {e.execution_risk.value:.1f} · Pareto {e.pareto_rank}")
        els.append(f'<a href="ideas/{idea.id}.html"><circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="var(--c{k})" '
                   f'stroke="var(--surface)" stroke-width="2" opacity=".9"><title>{tip}</title></circle></a>')
    legend = "".join(f'<span><i style="background:var(--c{k})"></i>{CAT_LABEL[c]}</span>' for k, c in enumerate(CATS))
    return (f'<div class="legend">{legend}</div><svg viewBox="0 0 {w} {h}" width="100%" role="img" '
            f'aria-label="Portfolio: commercial value vs engineering growth; size = career capital">{"".join(els)}</svg>'
            '<p class="muted">Tamaño = Career Capital. Toca un punto para abrir el informe. Tabla equivalente debajo.</p>')


def md_to_html(md: str) -> str:
    out, in_table, in_list = [], False, False
    for line in md.splitlines():
        esc = html.escape(line)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
        esc = re.sub(r"`(.+?)`", r"<code>\1</code>", esc)
        if line.startswith("|"):
            if set(line.replace("|", "").strip()) <= {"-", " "}:
                continue
            cells = [c.strip() for c in esc.strip("|").split("|")]
            if not in_table:
                out.append('<div class="scroll"><table>')
                in_table = True
            out.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table></div>")
            in_table = False
        if re.match(r"^(- |\d+\. )", line):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append("<li>" + re.sub(r"^(- |\d+\. )", "", esc) + "</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("# "):
            out.append(f"<h1>{esc[2:]}</h1>")
        elif line.startswith("## "):
            out.append(f"<h2>{esc[3:]}</h2>")
        elif line.startswith("> "):
            out.append(f'<p class="muted">{esc[5:]}</p>')
        elif line.strip():
            out.append(f"<p>{esc}</p>")
    if in_table:
        out.append("</table></div>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{html.escape(title)}</title><style>{CSS}</style></head><body><main>{body}</main></body></html>')


def build(store: Store, cfg: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ideas").mkdir(exist_ok=True)
    runs = store.runs()
    closed = closed_ids(store)
    portfolio = [p for p in store.portfolio() if p["idea_id"] not in closed]
    evals = store.latest_evaluations()
    ideas = {i.id: i for i in store.ideas([p["idea_id"] for p in portfolio])}
    budget = BudgetGuard(store, cfg).summary()
    last = runs[-1]["metrics"] if runs else {}
    health = last.get("health", {})

    tiles = [("Gasto del mes", f"{budget['spent_eur']:.2f} €", f"de {budget['cap_eur']:.0f} € máx."),
             ("Oportunidades", str(len(portfolio)), f"{last.get('future_opportunities', 0)} futuras (> 50 €)"),
             ("Ideas generadas", str(last.get("ideas_generated", 0)), "última ejecución"),
             ("Diversidad", f"{last.get('portfolio_diversity', 0):.2f}", f"baseline {last.get('baseline_diversity', 0):.2f}"),
             ("Calidad media", f"{last.get('portfolio_quality', 0):.2f}", f"baseline {last.get('baseline_quality', 0):.2f}"),
             ("Llamadas Claude", str(last.get("llm_calls", 0)), f"{last.get('llm_skipped_for_budget', 0)} omitidas por presupuesto")]
    body = ['<h1>IdeaScrapper</h1><p class="muted">Oportunidades de negocio y de crecimiento como ingeniero. '
            'Puntuaciones independientes — ningún agregado oculta un retorno formativo extraordinario. '
            '"~" y barras atenuadas = valor estimado; sólidas = observado.</p>',
            '<div class="tiles">' + "".join(f'<div class="card tile"><div class="k">{k}</div><div class="v">{v}</div><div class="muted">{s}</div></div>'
                                           for k, v, s in tiles) + "</div>"]
    alerts = health.get("alerts", [])
    body.append('<div class="card ' + ("alert" if alerts else "ok") + '"><b>Salud del sistema de aprendizaje</b><br>'
                + ("<br>".join(html.escape(a) for a in alerts) if alerts else "Sin deriva conservadora detectada.") + "</div>")

    pts = [(ideas[p["idea_id"]], evals[p["idea_id"]], p.get("primary") or p["categories"][0]) for p in portfolio
           if p["idea_id"] in ideas and p["idea_id"] in evals]
    if pts:
        body.append('<h2>Frontera del portfolio</h2><div class="card">' + _scatter(pts) + "</div>")
    body.append("<h2>Portfolio</h2>")
    for cat in CATS:
        group = [(i, e) for i, e, c in pts if cat in [x.value for x in e.categories]]
        if not group:
            continue
        body.append(f"<h3>{_chip(cat)} {len(group)}</h3>")
        for i, e in group:
            body.append(f'<div class="card"><a href="ideas/{i.id}.html"><b>{html.escape(i.title)}</b></a>'
                        f'<div class="muted">{html.escape(i.sector)} · {html.escape(i.strategy)} · Pareto {e.pareto_rank} · '
                        f'MVP {e.estimates.mvp_weeks} sem / {e.estimates.mvp_cost_eur:.0f} € · aprendizaje {e.estimates.learning_weeks} sem</div>'
                        f'{"".join(_chip(c.value) for c in e.categories)}{_bars(e)}</div>')
    if pts:
        rows = "".join(f'<tr><td><a href="ideas/{i.id}.html">{html.escape(i.title[:60])}</a></td>'
                       + "".join(f"<td>{getattr(e, k).value:.1f}</td>" for k in ("commercial", "engineering_growth", "career_capital", "execution_risk", "novelty", "evidence_confidence"))
                       + f"<td>{e.pareto_rank}</td></tr>" for i, e, _ in pts)
        body.append('<details class="card"><summary>Tabla de puntuaciones</summary><div class="scroll"><table><tr><th>Idea</th><th>Com.</th>'
                    '<th>Growth</th><th>Career</th><th>Risk</th><th>Novelty</th><th>Evidence</th><th>Front</th></tr>' + rows + "</table></div></details>")

    strat = StrategyAllocator(store, cfg).report()
    body.append('<h2>Estrategias de generación</h2><div class="card scroll"><table><tr><th>Estrategia</th><th>Probadas</th>'
                '<th>Recompensa</th><th>En portfolio</th><th>En Pareto</th><th>Novedad</th><th>Cupo último run</th></tr>'
                + "".join(f"<tr><td>{html.escape(n)}</td><td>{s['tried']}</td><td>{s['mean_reward']}</td><td>{s['portfolio_hits']}</td>"
                          f"<td>{s['pareto_hits']}</td><td>{s['mean_novelty']}</td><td>{last.get('quota', {}).get(n, '—')}</td></tr>" for n, s in strat.items())
                + '</table><p class="muted">La recompensa combina portfolio, Pareto y novedad — nunca la tasa de aceptación de Claude. '
                  'Cada estrategia conserva un cupo mínimo protegido.</p></div>')

    body.append('<h2>Presupuesto de razonamiento</h2><div class="card scroll"><table><tr><th>Fase</th><th>Asignación</th><th>Gastado</th></tr>'
                + "".join(f"<tr><td>{p}</td><td>{w:.0%}</td><td>{budget['spent_by_phase'][p]:.3f} €</td></tr>" for p, w in budget["allocation"].items())
                + "</table></div>")
    if "map_elites" in last:
        me = last["map_elites"]
        body.append(f'<div class="card muted">MAP-Elites: {me["cells"]} celdas · ganancia diversidad {me["diversity_gain"]:+.3f} · '
                    f'Δ calidad {me["quality_delta"]:+.3f} · {"usado" if me["used"] else "no usado (no supera al baseline simple)"}</div>')
    body.append('<h2>Ejecuciones</h2><div class="card scroll"><table><tr><th>Run</th><th>Señales</th><th>Necesidades</th><th>Ideas</th>'
                '<th>Portfolio</th><th>Novedad</th><th>Gasto mes</th></tr>'
                + "".join(f"<tr><td>{r['id'][4:]}</td><td>{r['metrics'].get('signals_total')}</td><td>{r['metrics'].get('needs')}</td>"
                          f"<td>{r['metrics'].get('ideas_generated')}</td><td>{r['metrics'].get('portfolio_size')}</td>"
                          f"<td>{r['metrics'].get('portfolio_mean_novelty')}</td><td>{r['metrics'].get('budget', {}).get('spent_eur')}</td></tr>"
                          for r in reversed(runs[-20:])) + "</table></div>")
    (out_dir / "index.html").write_text(page("IdeaScrapper", "\n".join(body)), encoding="utf-8")

    proposals = store.get_state("proposals", {}) or {}
    for i, e, _ in pts:
        (out_dir / "ideas" / f"{i.id}.html").write_text(
            page(i.title, '<p><a href="../index.html">← Portfolio</a></p><div class="card">' + md_to_html(render_markdown(i, e, proposals.get(i.id))) + "</div>"),
            encoding="utf-8")
    (out_dir / "data.json").write_text(json.dumps({"budget": budget, "last_run": last}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return out_dir / "index.html"


def build_markdown(store: Store, cfg: dict[str, Any], path: Path) -> Path:
    """Markdown index of the portfolio: readable in the GitHub mobile app inside a PRIVATE repo."""
    runs = store.runs()
    closed = closed_ids(store)
    portfolio = [p for p in store.portfolio() if p["idea_id"] not in closed]
    evals = store.latest_evaluations()
    ideas = {i.id: i for i in store.ideas([p["idea_id"] for p in portfolio])}
    budget = BudgetGuard(store, cfg).summary()
    last: dict[str, Any] = runs[-1] if runs else {"id": "", "metrics": {}}
    m = last["metrics"]
    lines = ["# IdeaScrapper — portfolio actual", "",
             f"Run `{last['id']}` · gasto del mes **{budget['spent_eur']:.2f} €** de {budget['cap_eur']:.0f} € · "
             f"{m.get('ideas_generated', 0)} ideas generadas · {m.get('future_opportunities', 0)} oportunidades futuras", ""]
    for a in m.get("health", {}).get("alerts", []):
        lines.append(f"> ⚠️ {a}")
    lines += ["", "| Idea | Categorías | Com. | Growth | Career | Risk | Novelty | Evid. |", "|---|---|---|---|---|---|---|---|"]
    for p in portfolio:
        i, e = ideas.get(p["idea_id"]), evals.get(p["idea_id"])
        if not i or not e:
            continue
        cats = ", ".join(CAT_LABEL[c.value] for c in e.categories)
        lines.append(f"| [{i.title.replace('|', '/')}]({last['id']}/{i.id}.md) | {cats} | " + " | ".join(
            f"{getattr(e, k).value:.1f}" for k in ("commercial", "engineering_growth", "career_capital", "execution_risk",
                                                   "novelty", "evidence_confidence")) + " |")
    lines += ["", "Feedback: `python -m ideascrapper feedback <idea_id> <outcome>` (ver docs/LEARNING.md)."]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
