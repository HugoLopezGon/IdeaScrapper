# App del teléfono

Desde la app instalable (PWA) puedes:

- **Ejecutar** IdeaScrapper y **detenerlo** mientras corre, viendo cada paso en directo.
- Ver los **KPIs de aprendizaje**:
  - calidad frente al azar;
  - novedad (alerta de deriva conservadora);
  - diversidad;
  - gasto frente al tope;
  - qué estrategias funcionan;
  - cómo se reparte el presupuesto de Claude;
  - qué ha aprendido de tus valoraciones.
- Ver **todas las ideas** en ocho vistas (portfolio, catálogo completo, favoritas, en desarrollo, pendientes, futuras, para reconsiderar y descartadas), con búsqueda y filtros.
- **Descartar y restaurar** ideas: desaparecen al momento y quedan en el historial.
- Seguir en **Aprendizaje → Observatorio** cómo se procesa cada valoración y qué cambió.
- Revisar el **portfolio**, abrir cada informe y **valorar** las ideas. Las valoraciones se envían juntas y alimentan el Continuous Learning Engine.
- Recibir **notificaciones push** al terminar, fallar o detenerse cada ejecución.

## Privacidad

| Pieza | Dónde | Qué contiene |
|---|---|---|
| App (HTML/JS) | GitHub Pages, pública | solo código, ningún dato |
| Tus datos | repo privado `IdeaScrapper-data` | los lee la app directamente desde tu teléfono |
| Token de la app | almacenamiento local de tu teléfono | nunca sale del dispositivo salvo hacia `api.github.com` |
| Notificación push | ntfy | solo cifras agregadas (nº de ideas, gasto), nunca títulos ni contenido |

La app tiene una política CSP que solo le permite conectar con `api.github.com` y no guarda en caché las respuestas de la API.

## Actualizaciones (sin reinstalar)

- **La interfaz se actualiza sola.** La app de Android carga la interfaz desde GitHub Pages cada vez que la abres:
  cualquier cambio en `app/` llega al teléfono en unos minutos, sin tocar nada. Sin conexión, muestra la copia
  incluida en el APK.
- **La parte nativa** (`android/`) cambia muy pocas veces. Cuando hay versión nueva, la pantalla **Control** muestra
  *Hay una versión nueva de la app* → **Descargar e instalar**, y se instala **encima** de la anterior.
- **Firma estable:** la clave de firma se genera una sola vez y se guarda en el repo **privado** de datos
  (`signing/`). Nunca está en el repo público ni en los logs. Por eso Android acepta cada APK nuevo como actualización.
  No borres esa carpeta: sin ella habría que desinstalar y reinstalar una vez.

## Instalación en Android (APK, la forma fácil)

1. En el teléfono, abre:
   `https://github.com/HugoLopezGon/IdeaScrapper/releases/latest/download/IdeaScrapper.apk`
2. Descarga el archivo y ábrelo. Si Android lo pide, permite **"Instalar apps desconocidas"** para Chrome. Si Play Protect avisa de que no conoce la app, pulsa **Instalar de todas formas**: es tu propia app, compilada en tu repo.
3. Abre **IdeaScrapper** y en **Ajustes** pega el token `ideascrapper-app` → **Guardar**.

El APK se recompila solo cada vez que cambia la app (workflow **android**). Al actualizar puede que Android pida desinstalar la versión anterior; en ese caso vuelve a pegar el token.

La alternativa sin APK (PWA) está explicada abajo.

## Configuración (una vez)

### 1. Publicar la app
En el repo **IdeaScrapper** ve a Settings → Pages → *Build and deployment* → Source: **GitHub Actions**. Después, en Actions → **app** → *Run workflow*. Unos segundos más tarde estará en:

```
https://hugolopezgon.github.io/IdeaScrapper/
```

### 2. Token para la app
Es distinto del de los datos, con el mínimo de permisos. Ve a Settings (cuenta) → Developer settings → Fine-grained tokens → *Generate new token*:

- **Nombre:** `ideascrapper-app`
- **Repository access:** *Only select repositories* → `IdeaScrapper` **y** `IdeaScrapper-data`
- **Permisos:**
  - **Actions: Read and write**, para ejecutar, detener y enviar valoraciones;
  - **Contents: Read-only**, para leer KPIs e informes.

  Nada más. Con este token nadie puede modificar tu código ni tus datos directamente.

**Token de notas (opcional, recomendado).** Para escribir notas en texto sobre las ideas, crea otro token:

- **Nombre:** `ideascrapper-notas`
- **Repository access:** *Only select repositories* → **solo** `IdeaScrapper-data`
- **Permisos:** **Contents: Read and write**. Nada más.

Pégalo en Ajustes → *Token de notas*. Va aparte para que el token del teléfono **nunca** pueda escribir en el repo
público de código. Las notas van directas al repo privado (`inbox/`) y nunca aparecen en los logs públicos.

En la pestaña **Ideas**:
- **Ordenar por**: orden del agente (Pareto), 🎯 Mi objetivo (0,4·Carrera + 0,3·Crecimiento + 0,2·Comercial − 0,1·Riesgo) o una sola dimensión.
- **✍️ Nota** por idea y la valoración **🎓 Para aprender / portfolio**.
- **📋 Copiar informe** y **📤 Compartir** (abre el menú de Android: p. ej. para pegarlo en la app de Claude).

### 3. Instalar en el teléfono
1. Abre la URL en Chrome (Android) o Safari (iPhone).
2. Usa el menú → **Añadir a pantalla de inicio**.
3. Abre la app, ve a **Ajustes**, pega el token y pulsa **Guardar**.

### 4. Notificaciones push (ntfy, gratis)
1. Instala la app **ntfy** (Google Play / App Store).
2. Inventa un nombre de tema largo y difícil de adivinar, por ejemplo `ideascrapper-k3v9x2m7q8`. Funciona como una contraseña.
3. En ntfy pulsa **+** y suscríbete a ese tema.
4. En el repo **IdeaScrapper** ve a Settings → Secrets and variables → Actions:
   - Secret `NTFY_TOPIC` = el nombre del tema;
   - Variable `APP_URL` = `https://hugolopezgon.github.io/IdeaScrapper/`. Al tocar la notificación se abrirá la app.

Con la app abierta también recibes una notificación local al terminar cada ejecución. Actívala en Ajustes.

## Cómo fluye todo

```
Teléfono (app) ──POST dispatch/cancel──▶ GitHub Actions (repo público)
       ▲                                     │ ejecuta con ANTHROPIC_API_KEY (secret)
       │ GET kpis.json / informes            ▼
       └──────────── repo privado ◀── guarda estado, informes y kpis.json
       │                                     ▲
       └──PUT inbox/*.json (token de notas)──┘ notas y valoraciones (se leen al empezar cada ejecución)
ntfy ◀── notificación con cifras agregadas ──┘
```

Las valoraciones viajan como entrada del workflow (`mode=feedback`). Solo contienen identificadores de idea y el tipo de resultado, que se validan antes de aplicarse. Nunca incluyen texto libre: en un repo público las entradas del workflow son visibles.
