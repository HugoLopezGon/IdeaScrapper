# Continuous Learning Engine

Objetivo: aprender a **seleccionar** mejor sin **reducir** el espacio de generación.

## Cómo se procesa cada evento (3.0)

Cada valoración, nota, decisión o corrección es **un evento con identificador único**, aplicado en **una transacción**
(`events.py`). La calibración no se multiplica en el sitio: `compute_calibration` la recalcula desde la valoración
vigente de cada idea (la última por la hora en que la diste). Consecuencias, todas con test:

- repetir o reenviar un evento no cambia nada; el orden de llegada tampoco;
- valorar doce veces la misma idea cuenta una vez;
- una valoración se puede corregir o retirar, y los parámetros vuelven a lo que implican las demás;
- si algo falla se deshace entero, queda registrado y se reintenta hasta 3 veces.

`site/learning.json` guarda etapas, antes/después, versión, justificación, uso de Claude y coste. La app lo muestra tal cual.
Son ajustes de pesos con reglas explícitas, **no entrenamiento de un modelo**.

## Estado de la idea ≠ calidad de la idea

`lifecycle.py` guarda tu decisión (nueva, en revisión, guardada, interesante para negocio o para aprender, en desarrollo,
pendiente de evidencia, descartada, archivada, para reconsiderar). Descartar nunca borra ni cambia puntuaciones por sí mismo.
El agente solo puede proponer `descartada → para reconsiderar`, y exige dos pruebas: al menos 3 señales reales nuevas en el sector
y una demanda superior a 1,5 veces la que había al descartarla (más 1 punto).

## Taxonomía de resultados

`python -m ideascrapper feedback <idea_id> <outcome> --note "..."`

| Outcome | Efecto | ¿Marca la idea como rechazada? |
|---|---|---|
| `bad_idea` | calibración comercial del sector −5 % | sí (sigue disponible para recombinación) |
| `commercial_risk` | calibración comercial −3 % | sí |
| `inaccessible_dependency` | calibración de riesgo +5 % | sí (se reevalúa más adelante) |
| `not_interested` (gusto personal) | ninguno: no es evidencia de mercado | descartada, sin penalizar nada |
| `high_technical_complexity` | calibración de riesgo +2 %; el crecimiento no se toca | no |
| `missing_current_skills` | entra en el *learning backlog* | no |
| `bad_implementation` | ninguno sobre la idea; se reevalúa | no |
| `wrong_hypothesis` | se reevalúa con hipótesis alternativas | no |
| `missing_evidence` | cola de reevaluación | no |
| `premature_opportunity` | cola de reevaluación | no |
| `acceptable_risk` | ninguno | no |
| `accepted` / `pursuing` | calibraciones comercial, técnica y de carrera al alza | no |
| `learning_project` (🎓 *Para aprender / portfolio*) | crecimiento y carrera al alza; **la comercial no se toca** | no |

Las calibraciones son multiplicadores por sector acotados a [0,6, 1,4]: nada puede anular un sector entero.

## Notas en texto libre (modelo de preferencias)

Desde la app puedes escribir una nota en cada idea («buena, pero solo para creadores de contenido»).

- **Transporte privado:** la app escribe la nota directamente en `inbox/` del repo **privado** con un token propio
  (Contents: read/write solo sobre ese repo). El texto nunca pasa por los inputs ni los logs del repo público.
  `ingest-inbox` valida cada campo (id de idea, resultado, longitud ≤ 1000, sin caracteres de control) y borra el fichero.
- **Lecciones:** en cada ejecución, las notas nuevas se resumen en ≤ 12 lecciones (`context`, `likes`, `dislikes`,
  `constraint`) con **una** llamada a `claude-haiku-5-5` (céntimos de céntimo). Sin Claude, las notas literales
  hacen de lecciones.
- **Ideas matizadas:** hasta 3 ideas con nota por ejecución reciben una versión que aplica la nota
  (estrategia `founder_refinement`). Compite en la selección como cualquier candidata; la original no se borra.
  El informe indica «✍️ Matizada con tu nota» y qué cambió.
- **Separación (§9):** las lecciones llegan al crítico y a la convergencia (para adaptar planes y juzgar el encaje
  de aprendizaje/carrera), **nunca** a la generación divergente, y no mueven la calibración comercial: lo que te gusta
  no es evidencia de mercado. `founder_refinement` tampoco entra en el bandit de estrategias.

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
