# Supuestos sobre la especificación original

El repositorio estaba vacío cuando se aplicó el *Strategic Override* y la especificación original de IdeaScrapper no estaba disponible. La implementación v2.0.0 se construyó desde cero tomando el override como especificación principal. De la especificación original se conservan las restricciones que el propio override menciona:

| Restricción mencionada | Cómo se ha interpretado |
|---|---|
| Presupuesto operativo ≤ 10 €/mes | límite duro validado en la configuración y aplicado antes de cada llamada |
| Presupuesto por MVP ≤ 50 € | estimación por idea, reducción de alcance u oportunidad futura |
| Horizonte preferente de 2–4 semanas | se usa para clasificar *Quick Wins*; ya no descarta nada |
| Double Diamond | Discover → Define → Develop → Deliver en `pipeline.py` |
| Claude como evaluador | ahora también genera; ver [STRATEGY.md](STRATEGY.md) |
| Motor determinista | estrategia `Deterministic` + procesamiento (extracción, deduplicación) |
| Continuous Learning Engine | `learning.py` |
| Dashboard | `site/` estático, móvil primero |
| Seguridad | sin secretos en el repo; la clave de Claude solo como secret de Actions o perfil local; el workflow no corre en forks ni en PRs |
| Privacidad | ideas e informes solo en un repo privado; logs con cifras agregadas; solo fuentes públicas; no se almacenan datos personales más allá del texto público y la URL de cada señal |
| Legalidad | APIs públicas oficiales (Algolia HN, Reddit JSON, GitHub Search) con User-Agent identificable; sin scraping de sitios que lo prohíban |
| Autonomía | ejecución semanal programada en GitHub Actions |
| Accesibilidad móvil | dashboard responsive, modo claro/oscuro, tabla equivalente a cada gráfico; índice Markdown legible en la app de GitHub |

**Si tienes la especificación original**, añádela como `docs/ORIGINAL_SPEC.md`: cualquier requisito que no esté reflejado aquí puede incorporarse sin cambiar la arquitectura.
