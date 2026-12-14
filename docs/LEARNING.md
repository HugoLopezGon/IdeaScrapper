# Continuous Learning Engine

Objetivo: aprender a **seleccionar** mejor sin **reducir** el espacio de generación.

## Taxonomía de resultados

`python -m ideascrapper feedback <idea_id> <outcome> --note "..."`

| Outcome | Efecto | ¿Marca la idea como rechazada? |
|---|---|---|
| `bad_idea` | calibración comercial del sector −5 % | sí (sigue disponible para recombinación) |
| `commercial_risk` | calibración comercial −3 % | sí |
| `inaccessible_dependency` | calibración de riesgo +5 % | sí (se reevalúa más adelante) |
| `high_technical_complexity` | calibración de riesgo +2 %; el crecimiento no se toca | no |
| `missing_current_skills` | entra en el *learning backlog* | no |
| `bad_implementation` | ninguno sobre la idea; se reevalúa | no |
| `wrong_hypothesis` | se reevalúa con hipótesis alternativas | no |
| `missing_evidence` | cola de reevaluación | no |
| `premature_opportunity` | cola de reevaluación | no |
| `acceptable_risk` | ninguno | no |
| `accepted` / `pursuing` | calibraciones comercial, técnica y de carrera al alza | no |

Las calibraciones son multiplicadores por sector acotados a [0,6, 1,4]: nada puede anular un sector entero.

## Protección de la diversidad (§9)

| Mecanismo | Implementación |
|---|---|
| Exploración mínima protegida | `ideation.min_strategy_share`: cada estrategia recibe siempre cupo |
| Exploración dirigida | `ideation.exploration_share`, repartida de forma inversa a lo probada que esté cada estrategia |
| Novelty search | el evolutivo selecciona por distancia al archivo, no por puntuaciones |
| Diversidad semántica | *crowding distance* + métrica de diversidad del portfolio |
| Cobertura sectorial | `CrossSector` apunta a sectores no cubiertos; tope por sector en el portfolio |
| Reevaluación de ideas históricas | `learning.reassess_after_days` + cola por feedback |
| Muestreo de rechazadas | `ideation.rejected_sample_rate` → `RejectedRecombination` |
| Detección de cambios de mercado | demanda por sector frente al run anterior (> 1,5×) → reevaluación del sector |
| Control de concentración | HHI de estrategias y sectores en el portfolio; alerta si HHI > 0,35 |
| Baseline no adaptativo | cartera aleatoria comparada en cada run |
| Quality-Diversity | MAP-Elites en modo `auto` (ver [DECISIONS.md](DECISIONS.md)) |

## Recompensa de la generación

`0,45 · entra en el portfolio + 0,30 · en el frente de Pareto + 0,25 · novedad`, por idea y estrategia. **La tasa de aceptación de Claude no forma parte de la recompensa.** Las familias rechazadas nunca pierden su cuota mínima.

## Detección de degradación

En cada ejecución, `LearningEngine.health` compara con las tres anteriores:

- novedad media del portfolio cae más del 15 % → alerta;
- si además la aceptación sube más de 10 puntos → **DEGRADATION**: el sistema se está volviendo conservador;
- la cartera adaptativa no supera al baseline → aviso informativo (esperable cuando actúan los slots protegidos; preocupante si persiste).

Las alertas aparecen en la CLI y en el dashboard.
