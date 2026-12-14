# Operación

## Ejecución autónoma (GitHub Actions)

`.github/workflows/run.yml` se ejecuta cada lunes a las 05:17 UTC (o manualmente con *Run workflow*):

1. Restaura `data/` y `reports/` desde la rama `state`.
2. Ejecuta `python -m ideascrapper run`.
3. Guarda el nuevo estado en la rama `state`.
4. Publica el dashboard en GitHub Pages **solo si** la variable de repositorio `PUBLISH_DASHBOARD` vale `true`.

### Activar Claude
Settings → Secrets and variables → Actions → *New repository secret* → `ANTHROPIC_API_KEY`. Sin el secret, el sistema funciona sin las estrategias de Claude y con coste 0 €.

### Privacidad
El repositorio es **público**: la rama `state` (ideas, informes, puntuaciones) y el dashboard publicado también lo serán. Si quieres mantener privadas tus oportunidades, haz el repositorio privado (GitHub Pages en repos privados requiere un plan de pago; en ese caso descarga el artefacto o consulta los informes en la rama `state`).

## Uso local

```bash
python -m ideascrapper run                       # ciclo completo
python -m ideascrapper run --offline --no-llm    # sin red ni coste
python -m ideascrapper status
python -m ideascrapper portfolio
python -m ideascrapper feedback <idea_id> accepted
python -m ideascrapper dashboard                 # regenera site/
```

Configuración propia: crea un YAML con solo las claves que cambian y pásalo con `--config mi.yaml`.
