# IdeaScrapper

Agente autónomo que descubre **necesidades reales** y genera un **portfolio diversificado de oportunidades** con dos objetivos complementarios:

1. **Valor comercial**: negocios digitales con potencial de monetización.
2. **Crecimiento como ingeniero**: proyectos que acercan al fundador a puestos de *Forward Deployed Engineer*, *AI Engineer* y *Applied AI Engineer*.

> IdeaScrapper no busca mantenerte en tu zona de confort. Tu perfil técnico es un punto de partida, no una frontera.
> La filosofía completa está en [docs/STRATEGY.md](docs/STRATEGY.md).

## Qué hace (Double Diamond)

| Fase | Qué ocurre | Módulo |
|---|---|---|
| **Discover** | Recoge señales públicas (Hacker News, Reddit, GitHub Issues; datos sintéticos solo con `--offline`) | `ideascrapper/sources` |
| **Define** | Extrae necesidades normalizadas, sector, marcadores de dolor y de disposición a pagar | `extraction.py` |
| **Develop** (divergente) | Motor híbrido **sin restricciones**: determinista, transferencia analógica, combinación de conceptos, contrafactuales, transferencia entre sectores, evolutivo con *novelty search*, recombinación de ideas rechazadas, Claude creativo ("Yes, and…"), Claude descubridor de conexiones y **estrategias inventadas por Claude** | `ideation/` |
| **Deliver** (convergente) | Convergencia coherente, evaluación multiobjetivo, crítica de Claude acotada, fronteras de Pareto, MAP-Elites opcional, portfolio por categorías, informes extendidos | `evaluation/`, `selection/`, `report.py` |
| **Learn** | Calibración por feedback **solo en selección/evaluación**, cola de reevaluación, detección de cambios de mercado y de deriva conservadora | `learning.py` |

## Inicio rápido

```bash
pip install -r requirements.txt
python -m ideascrapper run --offline --no-llm      # ciclo completo sin red ni coste
python -m ideascrapper run                         # fuentes reales + Claude (si hay credenciales)
python -m ideascrapper portfolio                   # oportunidades actuales
python -m ideascrapper feedback <idea_id> missing_current_skills --note "nunca he usado grafos"
python -m ideascrapper status                      # presupuesto, salud y métricas
open site/index.html                               # dashboard (móvil primero)
# reports/README.md                                # índice del portfolio en Markdown
```

Credenciales de Claude: en local, `ant auth login` (o la variable `ANTHROPIC_API_KEY`); en GitHub Actions, el secret `ANTHROPIC_API_KEY` (nunca en el código). Sin credenciales todo funciona igual, solo que sin las estrategias de Claude.

## App del teléfono

App instalable (PWA) para ejecutar y detener IdeaScrapper, ver cómo aprende, valorar ideas y recibir notificaciones push. Configuración en [docs/APP.md](docs/APP.md).

## Qué recibes por oportunidad

Cada informe (`reports/<run>/<idea>.md` y `portfolio.json`) incluye **puntuaciones independientes** — Commercial Value, Engineering Growth, Career Capital, Execution Risk, Novelty, Evidence Confidence — cada una marcada como 🟢 *observada* o 🟡 *estimada*, más: tecnologías, competencias que adquirirías, brecha de conocimientos, roadmap de aprendizaje con recursos gratuitos, experimento técnico inicial, arquitectura conceptual, ruta incremental, tiempos (aprendizaje, prototipo, MVP, validación, versión comercializable), coste del primer experimento y del MVP, reutilización de componentes, valor de portfolio y justificación de la complejidad.

## Portfolio

Cinco categorías no excluyentes: **Quick Wins**, **Commercial Ventures**, **Engineering Challenges**, **High-Risk High-Upside** y **Experimental Concepts**. Ninguna categoría ni sector puede monopolizar el portfolio, y hay slots protegidos para ideas de novedad extrema y de retorno formativo extraordinario. Las ideas cuyo MVP supera 50 € no se descartan: pasan a **oportunidades futuras** o reciben una reducción de alcance.

## Restricciones que se mantienen

- Presupuesto operativo **< 10 €/mes** (reserva previa por llamada; ver garantías reales en [docs/OPERATIONS.md](docs/OPERATIONS.md); GitHub Actions + repo privado de datos = 0 €).
- Presupuesto por MVP **≤ 50 €**.
- **Código público, datos privados**: la API key va como *secret* de Actions y las ideas, informes y dashboard se guardan solo en un repo privado aparte ([docs/OPERATIONS.md](docs/OPERATIONS.md)).
- Seguridad, privacidad, legalidad (solo APIs públicas, sin datos personales), autonomía (ejecución semanal programada) y accesibilidad móvil (dashboard estático responsive, claro/oscuro).

## Documentación

- [docs/STRATEGY.md](docs/STRATEGY.md) — misión dual y principios del *strategic override*.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — componentes, flujo de datos y separación de modelos.
- [docs/EVALUATION.md](docs/EVALUATION.md) — modelos de evaluación, Pareto, portfolio, categorías.
- [docs/LEARNING.md](docs/LEARNING.md) — Continuous Learning Engine y protección de la diversidad.
- [docs/BUDGET.md](docs/BUDGET.md) — presupuesto operativo y asignación del razonamiento de Claude.
- [docs/DECISIONS.md](docs/DECISIONS.md) — decisiones de diseño y alternativas descartadas.
- [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md) — supuestos sobre la especificación original.
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — ejecución autónoma, secretos y datos privados.
- [docs/UPGRADE_3.0.md](docs/UPGRADE_3.0.md) — seguimiento de la evolución a 3.0: hallazgos, cambios, riesgos y pendientes.
- [docs/APP.md](docs/APP.md) — app del teléfono: ejecutar/detener, KPIs de aprendizaje, valoraciones y notificaciones.

## Tests

```bash
pip install pytest && python -m pytest -q
```
