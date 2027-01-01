# IdeaScrapper 3.0 — seguimiento

Cada hallazgo se reprodujo contra el código de `main` (2252e4c) antes de tocarlo. Estado: ✅ hecho y probado · 🟡 parcial · ⬜ pendiente.

**Orden cambiado:** idempotencia e integridad (fase 2) se hicieron antes que la interfaz (fase 1). Un observatorio sobre un estado que
se podía duplicar habría mostrado datos falsos.

## Hallazgos

| # | Hallazgo y evidencia | Sev. | Decisión y cambio | Archivos | Tests | Estado |
|---|---|---|---|---|---|---|
| 1 | Una señal con 1 voto seguía en 1 al observarse con 100 (`INSERT OR IGNORE`) | Alta | UPSERT, primera/última vez vista e historial solo cuando cambia | `storage.py` | `test_signal_engagement…` | ✅ |
| 2 | Valorar 12 veces una idea llevaba el sector a 1,40 | Alta | Calibración recalculada desde la valoración vigente; ahora 1,03 | `learning.py`, `events.py` | `test_rating_the_same…`, `test_arrival_order…`, `test_random_event…` | ✅ |
| 3 | Una idea rechazada seguía en el portfolio y se reevaluaba | Alta | Máquina de estados con historial, restauración y propuesta justificada | `lifecycle.py`, `pipeline.py` | `test_discard_history…`, `test_reconsideration…` | ✅ |
| 4 | La app mostraba 13 de 117 ideas (ejecución de prueba) | Alta | Catálogo completo, motivo de selección e informe por idea | `catalog.py`, `app/ideas.js` | `test_catalog_has…`, `test_every_idea_is_reachable…` | ✅ |
| 5 | Datos sintéticos activos en ejecuciones normales | Alta | Solo con `--offline`; las ideas que solo se apoyan en ellos no entran en el portfolio real | `sources/base.py`, `pipeline.py` | `test_synthetic_data…` | ✅ |
| 6 | Puntuación negativa → `math domain error` y ejecución perdida | Alta | Validación única al leer las fuentes | `sources/base.py`, `evaluation/models.py` | `test_negative_scores…`, `test_malformed…` | ✅ |
| 7 | Una consulta con 403 descartaba toda la fuente | Media | Fallos por consulta; estado `degraded` o `error: HTTP 403` visible en la app. No se elude el bloqueo | `sources/base.py` | `test_partial_and_total…` | ✅ |
| 8 | Presupuesto comprobado pero no reservado; un corte perdía el gasto | Alta | Reserva → liquidación, precios versionados, guardado también tras fallo | `budget.py`, `llm.py`, `run.yml` | `test_timeout…`, `test_crash…`, `test_concurrent…` | ✅ |
| 9 | Nadie comprobaba que el repo de datos fuese privado | Alta | Lo comprueban el workflow (antes de leer) y la app (antes de escribir) | `run.yml`, `app/outbox.js` | `test_run_refuses…`, `test_nothing_is_written…` | ✅ |
| 10 | Respuestas de Claude sin validar en local; textos externos en prompts | Media | Validador de esquema y límites; aviso de contenido no fiable en todos los prompts. Reduce el riesgo de inyección, no lo elimina | `llm.py` | `test_llm_answers…` | ✅ |
| 11 | Sin repetidos contra el histórico | Media | Se retira el casi-idéntico del mismo sector y cliente; las variantes se conservan. En la prueba de 117 ideas no había ninguno | `ideation/engine.py` | `test_history_duplicates…` | ✅ |
| 12 | `app.js` y `pipeline.py` concentran responsabilidades | Media | App dividida en 5 ficheros; exportación fuera del pipeline | `app/`, `catalog.py` | e2e | 🟡 |
| 13 | Token de la app en `localStorage` | Media | Pasarlo a Android Keystore exige puente nativo y APK nuevo | `android/` | — | ⬜ |
| 14 | Clave de firma y contraseña juntas en el repo privado | Alta | Mover la contraseña a un *secret* de Actions. Necesita al dueño | `android.yml` | — | ⬜ |
| 15 | Diferenciación por número de tecnologías; monetización por palabras | Alta | Análisis de sensibilidad y separación por origen | `evaluation/models.py` | — | ⬜ |
| 16 | Selección voraz que podría incumplir cuotas alcanzables | Media | Sin reproducir todavía | `selection/` | — | ⬜ |
| 17 | Dependencias sin lockfile | Media | Requiere acceso a PyPI al generarlo | `requirements.txt` | — | ⬜ |

## Verificación

- 81 tests (46 previos + 35), incluidos 5 que manejan la app en Chromium contra el agente real con GitHub simulado.
- Dos tests previos cambiaron porque cambió el requisito: uno exigía datos sintéticos en ejecuciones normales; otro comparaba el recuento exacto del inbox, que ahora incluye decisiones.
- Migración desde una base creada con el código 2.x: 125 ideas, 153 evaluaciones y 13 valoraciones antes y después. El backup arranca con el código 2.x.
- Catálogo con 3.021 ideas: 0,19 s y 3,7 MB.
- `ruff` y `mypy` sin errores.

**No verificado:** el workflow real, las fuentes reales, llamadas reales a Claude, la base de datos real y el APK. La cobertura no se midió en local; la mide el CI.

## Fases

| Fase | Estado |
|---|---|
| 0 Discovery | ✅ |
| 1 Experiencia de producto | ✅ en rama, sin desplegar |
| 2 Corrección y seguridad | 🟡 faltan 13, 14 y 17 |
| 3 Inteligencia y optimización | ⬜ salvo el hallazgo 11 |
| 4 Evaluación | ⬜ salvo tests y CI |
| 5 Posicionamiento (README en inglés, demo) | ⬜ |

## Riesgos residuales

- La latencia la marca GitHub Actions (arranque del proceso); la app la muestra, no la elimina.
- GitHub solo mantiene un proceso en espera por grupo. Si se cancela uno, el feedback sigue en `inbox/` y entra en el siguiente.
- Las puntuaciones siguen siendo heurísticas sin validar contra resultados comerciales (hallazgo 15).
