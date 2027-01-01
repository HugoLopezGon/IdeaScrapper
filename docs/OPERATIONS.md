# Operación: código público, datos privados

| Qué | Dónde vive | ¿Quién lo ve? |
|---|---|---|
| Código, configuración, docs | este repo (público) | cualquiera |
| API key de Claude | *secret* de GitHub Actions | nadie (ni tú puedes volver a leerla) |
| Ideas, informes, puntuaciones, dashboard, base de datos | repo **privado** de datos | solo tú |
| Logs de las ejecuciones | Actions de este repo (públicos) | cualquiera → por eso solo contienen cifras agregadas |

## Por qué la API key es segura en un repo público

- Los *secrets* de GitHub Actions se guardan cifrados. No aparecen en el código, no se pueden leer desde la web y GitHub los enmascara (`***`) si llegaran a imprimirse.
- **Los forks y las pull requests de desconocidos no reciben secrets.**
- `run.yml` solo se ejecuta por calendario o manualmente por ti (`workflow_dispatch`), y no corre en forks. No uses nunca `pull_request_target` en un workflow con secrets.
- Defensa extra recomendada: crea en la Claude Console una **clave dedicada** solo para IdeaScrapper y pon un **límite de gasto mensual** (≈ 10 €) en su workspace. Aunque la clave se filtrara, el daño quedaría acotado, y puedes revocarla en un clic.

## Configuración (una vez, ~5 minutos; se puede hacer desde el móvil en github.com)

1. **Crea el repo privado de datos**: *New repository* → nombre `IdeaScrapper-data` → **Private** → marca *Add a README file* (la primera ejecución necesita que no esté vacío).
2. **Crea un token con acceso solo a ese repo**: Settings (de tu cuenta) → Developer settings → Personal access tokens → *Fine-grained tokens* → *Generate new token*:
   - Repository access: *Only select repositories* → `IdeaScrapper-data`
   - Permissions → Repository → **Contents: Read and write** (nada más)
   - Caducidad: la que prefieras (al caducar, genera otro y actualiza el secret).
3. **En este repo público** → Settings → Secrets and variables → Actions:
   - *Secrets* → `ANTHROPIC_API_KEY` = tu clave de Claude
   - *Secrets* → `STATE_REPO_TOKEN` = el token del paso 2
   - *Variables* → `STATE_REPO` = `HugoLopezGon/IdeaScrapper-data`
4. Actions → *ideascrapper-run* → **Run workflow** para la primera ejecución.

Si falta el repo privado o el token, la ejecución **se detiene** antes de generar nada: nunca guarda ideas en el repo público.

## Consultar los resultados

En el repo privado (también desde la app de GitHub en el móvil):

- `reports/README.md`: el portfolio actual en una tabla, con enlaces a cada informe.
- `reports/<run>/<idea_id>.md`: el informe extendido de cada oportunidad.
- `site/index.html`: el dashboard completo. Descárgalo o clona el repo y ábrelo en el navegador (GitHub Pages en repos privados requiere un plan de pago, así que no se publica).
- `data/ideascrapper.sqlite`: el estado completo.

## Uso local

```bash
git clone https://github.com/HugoLopezGon/IdeaScrapper && cd IdeaScrapper
git clone https://github.com/HugoLopezGon/IdeaScrapper-data _state
ln -s _state/data data && ln -s _state/reports reports && ln -s _state/site site
pip install -r requirements.txt
ant auth login                                    # o: export ANTHROPIC_API_KEY=...
python -m ideascrapper run
python -m ideascrapper feedback <idea_id> accepted
cd _state && git add -A && git commit -m feedback && git push
```

`data/`, `reports/`, `site/` y `_state/` están en `.gitignore`: no se pueden subir al repo público por accidente.

## Recuperación y vuelta atrás

La base de datos lleva versión de esquema (`PRAGMA user_version`). Al abrir una base 2.x se copia a
`data/backups/ideascrapper.v0.sqlite`, se verifica la copia y se migra en una sola transacción; si algo falla, el original no cambia.

**Volver a 2.x:** revierte el merge en este repo y, en el repo privado, copia `data/backups/ideascrapper.v0.sqlite` sobre
`data/ideascrapper.sqlite`. Pierdes solo lo hecho después de migrar.

**Recuperar un día concreto:** cada ejecución es un commit del repo privado: `git checkout <commit> -- data/` y haz commit.

**Deshacer un aprendizaje:** en la app, *Aprendizaje → Deshacer este aprendizaje*, o `python -m ideascrapper revert <idea_id> <event_id>`.

**Una ejecución falló:** el feedback se guarda antes de la parte larga y el gasto de Claude también se conserva. Vuelve a lanzarla.
Los ficheros que no se pueden leer quedan en `inbox/rejected/`.

## Qué garantiza el presupuesto

Antes de cada llamada se reserva su coste máximo estimado; si cruzaría el tope, la llamada no se hace. Lo que **no** puede garantizar
el código es la factura del proveedor (cambios de precio, tokens contados de otra forma, otras aplicaciones con la misma clave).
El límite que de verdad corta el gasto es el de la Claude Console.
