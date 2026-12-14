# Estrategia: ideación sin restricciones y crecimiento de ingeniería

Este documento recoge el *Strategic Override* que prevalece sobre cualquier disposición contraria de la especificación original, y cómo se materializa en el código.

## 1. Misión dual

| Objetivo | Cómo se mide | Dónde |
|---|---|---|
| Oportunidades de negocio reales | Commercial Value + Evidence Confidence | `evaluation/models.py::CommercialModel`, `evidence_score` |
| Evolución hacia FDE / AI Engineer / Applied AI | Engineering Growth + Career Capital | `EngineeringGrowthModel`, `CareerCapitalModel` |

Un proyecto comercialmente fallido puede ser una buena inversión: por eso Engineering Growth y Career Capital son objetivos de pleno derecho en la frontera de Pareto, no desempates.

## 2. Sin límites por las competencias actuales

- `config/founder_profile.yaml` es un **punto de partida**. Solo alimenta el *Skill Gap Assessment* (`skills.py`).
- Ningún generador lee el perfil del fundador. La brecha de conocimientos aumenta el **potencial formativo** (Engineering Growth) y, por separado y de forma visible, el **riesgo de ejecución**. Nunca descarta.
- El catálogo `knowledge.py::TECHNOLOGIES` abarca LLMs, RAG/GraphRAG, multiagente, MCP, RL, deep learning, visión, multimodal, fine-tuning, optimización matemática, streaming, data engineering, MLOps/LLMOps, cloud, edge, recomendadores, grafos de conocimiento, simulación, métodos probabilísticos y algoritmos evolutivos. Es el espacio de búsqueda, no un filtro, y se amplía añadiendo entradas.
- **Complejidad justificada**: en la convergencia (`evaluation/evaluator.py::converge_idea`) cada tecnología debe estar justificada por el problema o por un retorno formativo explícito; si no, se elimina. Cada informe lista alternativas más simples para probar primero (`skills.py::SIMPLER_ALTERNATIVE`).

## 3. Sin límite rígido de tiempo de desarrollo

- Ninguna regla rechaza por duración. Se estiman por separado: aprendizaje, prototipo, MVP, validación comercial y versión comercializable (`skills.py::estimates`).
- Cada informe incluye una **ruta incremental** cuyo primer paso valida la hipótesis sin código: la complejidad del producto final no es la del primer experimento.
- **Límite de 50 € por MVP**: si se supera, `reduce_scope` intenta posponer el componente más caro; si aun así no cabe, la idea pasa a *oportunidades futuras* (no se borra).

## 4. Motor de ideación híbrido

| Mecanismo | Estrategia |
|---|---|
| Generación determinista | `Deterministic` (eficiencia, no límite intelectual) |
| Razonamiento analógico / transferencia entre industrias | `Analogical`, `CrossSector` |
| Combinación de conceptos / generación estocástica | `ConceptCombination` |
| Razonamiento contrafactual | `Counterfactual` |
| Algoritmos evolutivos + novelty search | `Evolutionary` |
| Recombinación de ideas descartadas | `RejectedRecombination` |
| Generación creativa con Claude ("Yes, and…") | `LLMDivergent` |
| Descubrimiento de conexiones no evidentes | `LLMDiscovery` |
| Descubrimiento de nuevas estrategias de generación | `propose_recipe` + `RecipeStrategy` |
| Pensamiento lateral | semillas aleatorias de conceptos y patrones inyectadas en los prompts |

Claude participa en la divergencia, no solo como juez. El presupuesto de razonamiento se reparte entre descubrimiento, creación, crítica, convergencia e hipótesis alternativas, y se adapta al valor observado (ver [BUDGET.md](BUDGET.md)).

## 5. Pensamiento divergente protegido

- Durante *Develop* ninguna estrategia consulta puntuaciones comerciales, técnicas, de tiempo ni el historial de Claude.
- *Yes, and…*: las ideas crecen por adiciones sucesivas (`strategies.py::yes_and` y la cadena `yes_and` que devuelve Claude).
- La deduplicación solo elimina casi-duplicados (coseno ≥ 0,92); las ideas parecidas pero distintas sobreviven.
- Las restricciones se aplican en la convergencia, donde además se poda lo decorativo: ambición no es acumular funcionalidades.

## 6–7. Evaluación multiobjetivo y portfolio

Ver [EVALUATION.md](EVALUATION.md). Resumen: seis puntuaciones independientes, selección por frentes de Pareto (sin agregado único), slots protegidos para novedad y crecimiento, control de concentración por categoría y sector.

## 8–9. Aprender sin aversión al riesgo

Ver [LEARNING.md](LEARNING.md). El feedback distingue diez tipos de resultado; solo «mala idea» y «riesgo comercial» reducen la valoración comercial. Los fallos técnicos, la falta de conocimientos o la complejidad no penalizan la idea. El feedback nunca modifica la política de generación.

## 10. Informe extendido

Ver [EVALUATION.md](EVALUATION.md#informe-extendido) y `report.py`. Cada valor declara si es **observado** o **estimado**.

## 11. Instrucción final

El sistema muestra evidencia, riesgos y alternativas, pero **eres tú quien decide** qué dificultad asumir. `preferences.risk_tolerance` y los pesos de preferencias personales son un modelo separado que solo reordena dentro de un mismo frente de Pareto.
