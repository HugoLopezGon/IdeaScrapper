# Evaluación multiobjetivo y portfolio

## Puntuaciones (0–10, independientes)

| Puntuación | Subcriterios | Base |
|---|---|---|
| **Commercial Value** | demanda, disposición a pagar, mercado accesible, diferenciación, distribución, escalabilidad, monetización, coste operativo | observada si hay señales reales; si no, estimada |
| **Engineering Growth** | competencias nuevas, profundidad técnica, complejidad justificada, tecnologías relevantes, transferibilidad, problemas desconocidos, end-to-end (datos/modelo/producto/ops) | estimada |
| **Career Capital** | relevancia FDE / AI Eng / Applied AI, criterio técnico (trade-offs), valor de portfolio, diferenciación (rareza de la combinación), impacto de negocio, explicabilidad de decisiones | estimada |
| **Execution Risk** (↑ = más riesgo) | incertidumbre técnica, dependencias, coste, tiempo, dificultad de aprendizaje, regulación, acceso a datos, mantenimiento | estimada |
| **Novelty** | distancia media a las 5 ideas históricas más cercanas | observada (medida sobre el archivo) |
| **Evidence Confidence** | nº de señales reales, diversidad de fuentes, engagement, disposición a pagar | observada; las *fixtures* nunca cuentan como evidencia |

Todos los subcriterios se guardan en `Evaluation.sub_scores` y se muestran en el informe JSON. **No existe una puntuación agregada única.**

## Selección

1. **Fronteras de Pareto** sobre cinco objetivos a maximizar: comercial, crecimiento, carrera, `10 − riesgo` y novedad. Una idea con un retorno formativo extraordinario y poco valor comercial sigue siendo no dominada (test `test_specialist_survives_on_front`).
2. Dentro de cada frente: primero las ideas que **destacan** (cuartil superior) en más objetivos, ajustadas por el modelo de preferencias personales; después, *crowding distance* para diversidad.
3. **Portfolio** (`selection/portfolio.py`):
   - cobertura: la mejor idea de cada categoría entra primero;
   - slots protegidos de novedad (`protected_novelty_slots`) y de Engineering Growth (`protected_growth_slots`);
   - control de concentración: ninguna categoría primaria > 40 % y ningún sector > 35 % (configurable);
   - las ideas con MVP > 50 € van a **oportunidades futuras**.
4. **MAP-Elites** (`enabled: auto`): archivo por celdas (sector × nivel de complejidad). Solo se usa si en esa ejecución mejora la diversidad del portfolio sin perder más del 5 % de calidad media frente a la selección simple. La decisión y su efecto se registran en cada run (`metrics.map_elites`).
5. **Baseline no adaptativo**: cartera aleatoria del mismo tamaño con los mismos candidatos; se compara calidad y diversidad en cada ejecución.

## Categorías (no excluyentes)

| Categoría | Regla |
|---|---|
| Quick Win | MVP ≤ 4 semanas, dentro de presupuesto, comercial ≥ 5, riesgo ≤ 5,5 |
| Commercial Venture | comercial ≥ 6 y evidencia ≥ 5 |
| Engineering Challenge | Engineering Growth ≥ 6,5 |
| High-Risk High-Upside | riesgo ≥ 5,5 y algún retorno (comercial, carrera o crecimiento) ≥ 6,5 |
| Experimental Concept | evidencia < 4 o novedad ≥ 7 |

## Crítica de Claude

En la convergencia, Claude revisa las mejores candidatas (fase *critical*), propone hipótesis alternativas para las de poca evidencia (fase *alternatives*) y transforma el portfolio en propuestas coherentes con arquitectura conceptual y primer experimento (fase *convergence*). Sus correcciones están **acotadas a ±2 puntos** por objetivo, pasan a marcarse como estimadas y quedan justificadas en las notas. Se le indica explícitamente que la dificultad técnica no reduce el valor comercial ni el crecimiento, solo el riesgo.

## Informe extendido

Generado por `report.py` para cada idea del portfolio (`reports/<run>/<idea_id>.md`) y en `portfolio.json`: las seis puntuaciones con su base y su justificación, tecnologías, competencias que adquirirías, brecha de conocimientos, roadmap de aprendizaje con recursos gratuitos, hitos, riesgos técnicos, alternativas arquitectónicas, experimento técnico inicial, arquitectura conceptual, ruta de desarrollo incremental, tiempos estimados (aprendizaje, prototipo, MVP, validación, versión comercializable), coste del primer experimento y del MVP, reutilización de componentes, valor de portfolio y justificación de la complejidad.
