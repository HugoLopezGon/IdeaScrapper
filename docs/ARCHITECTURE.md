# Arquitectura

```
          ┌──────────── Discover ────────────┐   ┌─ Define ─┐
sources/  HN · Reddit · GitHub · fixtures ──▶ Signals ──▶ extraction ──▶ Needs
                                                                         │
          ┌───────────────────── Develop (divergente, sin restricciones) ▼─────────────┐
ideation/ StrategyAllocator (cuotas, suelo protegido, exploración)                     │
          ├─ pasada 1: deterministic · analogical · combination · counterfactual       │
          │            rejected_recombination · llm_divergent · llm_discovery · recipes│
          ├─ pasada 2: evolutionary (novelty search) · cross_sector                     │
          └─ yes_and · dedupe (solo casi-duplicados) · propose_recipe (meta)           │
                                                                         │ Ideas
          ┌──────────────────── Deliver (convergente) ───────────────────▼─────────────┐
evaluation/ converge_idea (poda lo injustificado) · reduce_scope (≤ 50 €)               │
          │ CommercialModel │ EngineeringGrowthModel │ CareerCapitalModel │            │
          │ ExecutionRiskModel │ novelty │ evidence │ skill gap │ estimates            │
          │ critic (Claude, ±2 acotado) · alternatives (Claude) · converge (Claude)    │
selection/ Pareto (non-dominated sort + crowding) · MAP-Elites (auto) · baseline       │
          └─ PortfolioSelector: cobertura de categorías, slots protegidos, concentración┘
                                                                         │
report.py  informes .md/.json   dashboard.py  site/ (móvil)   learning.py  calibración + salud
```

## Separación de modelos (§9)

| Modelo | Estado persistido | Lo actualiza | No lo toca |
|---|---|---|---|
| Generación | `strategy_stats`, `llm_recipes` | recompensa propia (portfolio, Pareto, novedad) | feedback del fundador, aceptación de Claude |
| Selección | — (Pareto + reglas de portfolio en config) | config | generación |
| Evaluación comercial | `calib_commercial` (por sector) | feedback `bad_idea`, `commercial_risk`, `accepted` | generación |
| Evaluación técnica | `calib_engineering`, `calib_risk` | feedback `high_technical_complexity`, `inaccessible_dependency`, `accepted` | generación |
| Career capital | `calib_career` | feedback `accepted`/`pursuing` | generación |
| Preferencias personales | `founder_profile.yaml` | el fundador | evaluación, generación |
| Exploración | `min_strategy_share`, `exploration_share`, slots protegidos | config | aprendizaje |
| Razonamiento de Claude | `reasoning_allocation` | valor observado por € y fase | suelos mínimos |

## Persistencia

SQLite (`data/ideascrapper.sqlite`) con payloads JSON: `signals`, `needs`, `ideas`, `evaluations` (histórico por run), `feedback`, `portfolio`, `runs` (métricas), `ledger` (cada llamada a Claude con su coste) y `state` (modelos y calibraciones).

## Claude

`llm.py::ClaudeClient` usa el SDK oficial `anthropic` con salidas estructuradas (`output_config.format` con JSON Schema), `effort` por fase y *fallback* de rechazos en servidor. Cada llamada pasa antes por `BudgetGuard.can_spend` con una estimación de peor caso; si no cabe, se omite y el motor sigue sin ella. Los modelos por fase son configurables (`config/default.yaml → claude.models`).

## Extender

- **Nueva fuente**: función `(cfg) -> list[Signal]` en `sources/base.py::SOURCES` + bloque en `config/default.yaml`.
- **Nueva estrategia**: subclase de `Strategy` añadida a `ALL_STRATEGIES`; recibe automáticamente su cuota mínima protegida.
- **Nueva tecnología**: entrada en `knowledge.py::TECHNOLOGIES` (habilidades, dificultad, profundidad, relevancia por rol, coste, recursos gratuitos).
