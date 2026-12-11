# Voz Studio · preview conversacional

La landing parte de la descripción del trabajo. `/studio-preview` lleva de tres preguntas a un borrador editable, una revisión opcional de Calendar y una primera demo. La misma estructura de borrador alimenta el chat y Studio. Guardar mantiene una copia en la pestaña. Reintentar conserva el turno y editar una respuesta no borra las instrucciones que la persona modificó.

## Comprobación local

Desde `frontend`, con el lockfile del proyecto e instalación independiente:

```sh
npm ci
npm run typecheck
npm run build
HOST=127.0.0.1 PORT=3047 node .output/server/index.mjs
```

En otra terminal, desde la raíz:

```sh
node scripts/build-worker.mjs
node --test frontend/tests/*.test.mjs tests/*.test.mjs
node frontend/tests/conversation-browser.cjs
```

El navegador reutiliza Playwright Core y un Chromium instalados. Configura `VOZ_PLAYWRIGHT_PATH`, `VOZ_CHROME_BINARY` y `VOZ_BROWSER_EVIDENCE` si no usas los valores por defecto. Para comparar con la base `f556eea`, sirve su build independiente en `127.0.0.1:3048` y ejecuta `node frontend/tests/conversation-perf.cjs`. Ambos arneses bloquean navegación a destinos externos. No hay script de lint en el paquete.

## Límites

- **Funciona en local:** landing SSR, conversación y guardado de borrador, permisos explicados, transcripción de demo, reproducción y análisis de audio local, y acceso al espacio autenticado por la ruta existente.
- **Simulado:** las propuestas se derivan de las respuestas en el navegador. El clip es una grabación generada con voz sintética del sistema para el caso del taller. El botón de micrófono comprueba el dispositivo y su nivel local, sin iniciar un diálogo. Calendar solo muestra la decisión de omitir. No se estima saldo ni se crean consumos.
- **Contratos existentes sin integrar en el preview:** Composer usa `studio/proposals` y el intake revisionado, Calendar usa `studio/onboarding/availability`, `AgentPreview` usa el transporte web, y el panel muestra saldo y tarifa desde el servidor. El traspaso a la cuenta usa el acceso existente y exige confirmar la actualización del perfil de un espacio. El editor autenticado conserva sus entradas para conexiones, voz y saldo. El recorrido nuevo se verificó con credenciales sintéticas y PostgreSQL. OAuth y la voz con un proveedor real quedan pendientes de aceptación externa.
- **Presentación:** el orbe CSS es el póster funcional, con nivel derivado de Web Audio cuando hay señal. No requiere WebGL. Las métricas de campo, INP y la aceptación con un emisor o proveedor real quedan sin verificar.


## Resultado medido en la Mac

Chromium headless, builds de producción en loopback, tres visitas en contextos nuevos por combinación. LCP, CLS, transferencia JS y p95 de los intervalos de scroll son medianas de las tres visitas. La transición se midió una vez por ancho. Son datos locales sin latencia de red pública.

| Ancho | Versión | LCP (ms) | CLS | JS transferido (KiB) | Scroll p95 (ms) | Transición p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| 1440 | Base | 72 | 0 | 343 | 16.7 | — |
| 1440 | Preview | 56 | 0 | 342 | 16.7 | 16.8 |
| 390 | Base | 56 | 0 | 334 | 16.7 | — |
| 390 | Preview | 52 | 0 | 342 | 16.8 | 16.8 |

El recorrido de navegador pasó a 1440, 768 y 390 px. Incluyó WebGL deshabilitado, movimiento reducido a 390 px, cancelar/reintentar, restaurar, editar y conservar instrucciones manuales, cerrar permisos con Esc, omitir Calendar, paleta por teclado, micrófono denegado y terminar la grabación. Las pruebas bloquearon llamadas al backend y destinos externos. Pasaron typecheck, build, empaquetado local del Worker y 16 pruebas de Node.
