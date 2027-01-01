# Decisiones de diseño

Cada decisión indica la alternativa más simple considerada, siguiendo el principio de no añadir complejidad solo por sofisticación.

### D1. Similitud semántica con *hashing* de palabras y bigramas, no embeddings
- **Por qué**: coste 0 €, sin dependencias, determinista; suficiente para novedad y diversidad relativas.
- **Cuándo cambiar**: si la revisión manual muestra casi-duplicados que no se detectan o diversidad mal medida. Los embeddings exigirían un proveedor extra o un modelo local; hoy no hay evidencia de que mejoren la selección.

### D2. Pareto + reglas de portfolio en lugar de una puntuación ponderada
- **Por qué**: §6 prohíbe que un agregado oculte retornos formativos extraordinarios. Con cinco objetivos el frente es grande, así que dentro de él se ordena primero por número de objetivos en los que una idea destaca y después por *crowding*.
- **Alternativa simple**: suma ponderada. Se descartó porque aplana a los especialistas.

### D3. MAP-Elites en modo `auto`
- **Por qué**: §9 pide usarlo solo si aporta. Cada ejecución construye ambas carteras (con y sin élites) y usa MAP-Elites solo si gana diversidad sin perder más del 5 % de calidad. El resultado se registra en `metrics.map_elites` como evidencia acumulada.
- **Coste**: despreciable (sin llamadas a Claude).

### D4. Bandit con suelo y exploración para la política de generación
- **Por qué**: más sencillo que un algoritmo evolutivo de estrategias y suficiente para repartir cuotas. El suelo garantiza la exploración mínima protegida.
- **Recompensa**: portfolio + Pareto + novedad, nunca la aceptación de Claude.

### D5. Claude como generador, con salidas estructuradas
- **Por qué**: §4 exige que participe en la divergencia. Las salidas con JSON Schema eliminan el parsing frágil; el *fallback* en servidor evita perder una ejecución por un rechazo.
- **Seguridad de presupuesto**: estimación de peor caso antes de cada llamada.

### D6. Estrategias inventadas por Claude (*recipes*)
- **Por qué**: «descubrimiento de nuevas estrategias de generación» sin escribir código nuevo. Se guardan las seis más recientes y compiten por cuota con la misma recompensa que las demás.

### D7. SQLite en un repo privado de datos, separado del código público
- **Por qué**: 0 €, portable, inspeccionable, y el código puede seguir siendo público como portfolio. El workflow restaura y guarda el estado en el repo privado con un token limitado a ese repo; nada se escribe en el repo público ni en artefactos (que en un repo público también son públicos). Si no hay repo privado configurado, la ejecución se detiene.

### D8. Fixtures nunca cuentan como evidencia
- **Por qué**: §10 exige separar lo observado de lo estimado. Desde 3.0 solo se usan con `--offline`. Además, su `source="fixture"` las excluye de Evidence Confidence y de la base «observada».

### D9. Sin heurísticas de pre-filtro en la divergencia
- **Por qué**: §5. La única poda en *Develop* es la de casi-duplicados exactos. Todo lo demás ocurre en la convergencia y queda registrado en las notas del informe.

### D10. Calibración como función pura de las valoraciones vigentes
- **Por qué**: elimina de raíz duplicados, orden y correcciones. Alternativa descartada: deduplicar y seguir multiplicando (no resuelve las correcciones).
- **Coste**: recalcular todo en cada evento; con cientos de valoraciones son milisegundos.

### D11. Seguir con SQLite y un monolito modular
- **Por qué**: 3.000 ideas se exportan al catálogo en 0,2 s. No hay un requisito que pida otra base de datos.
- **Cuándo cambiar**: el catálogo ocupa unos 1,2 KB por idea; cerca de 10.000 ideas convendrá partirlo en páginas.

### D12. Casi-duplicados del histórico: mismo sector y mismo cliente
- **Por qué**: el mismo texto para otro cliente es otra oportunidad; se conserva con la etiqueta `variant_of:`.
