# Presupuesto

## Límites duros

| Límite | Valor | Dónde se aplica |
|---|---|---|
| Coste operativo mensual de IdeaScrapper | ≤ 10 € | `config.py::_validate` rechaza configuraciones superiores; `BudgetGuard` bloquea llamadas |
| Gasto máximo por ejecución | 30 % del mensual (3 €) | `budget.max_run_fraction` |
| Construcción y validación de cada MVP | ≤ 50 € | `evaluation/evaluator.py::reduce_scope`; si no cabe → oportunidad futura |

Infraestructura: GitHub Actions (cron semanal) + repo privado de datos = 0 €. Como segunda barrera, pon un límite de gasto mensual en la Claude Console para la clave de IdeaScrapper. Si añades hosting de pago, decláralo en `budget.infra_reserve_eur` y se descuenta del presupuesto de Claude.

## Coste de Claude

Precios por millón de tokens (entrada / salida; el razonamiento se factura como salida), en `budget.py::PRICING_USD`:

| Modelo | Entrada | Salida |
|---|---|---|
| `claude-opus-5-5` (por defecto en todas las fases) | 4 $ | 20 $ |
| `claude-sonnet-5-5` | 2 $ | 10 $ |
| `claude-haiku-5-5` | 0,10 $ | 0,50 $ |

Cada llamada se estima **en el peor caso** (`max_output_tokens` completo) antes de hacerse y se registra en el `ledger` con el uso real. Con la configuración por defecto, una ejecución hace ~4–7 llamadas (≈ 0,3–0,8 € en el peor caso), unos 1,5–3,5 € al mes con ejecución semanal. Para más llamadas por euro, cambia `claude.models.<fase>` a Sonnet o Haiku.

## Asignación del razonamiento (§4)

El presupuesto mensual se reparte entre cinco fases; cada fase tiene su propia asignación:

| Fase | Uso | Inicial |
|---|---|---|
| `discovery` | conexiones no evidentes entre necesidades, invención de estrategias | 20 % |
| `creative` | ideación divergente "Yes, and…" | 30 % |
| `critical` | evaluación crítica acotada | 20 % |
| `convergence` | propuestas coherentes con arquitectura y primer experimento | 20 % |
| `alternatives` | hipótesis alternativas | 10 % |

Tras cada ejecución con Claude, `ReasoningAllocator.update` desplaza la asignación hacia las fases con más valor por euro (ideas en el portfolio para las fases creativas; elementos útiles procesados para las de convergencia) con `learning_rate` 0,15, respetando un **suelo del 8 %** por fase: la divergencia creativa nunca puede quedarse sin presupuesto. Todo es configurable en `reasoning_allocation`.
