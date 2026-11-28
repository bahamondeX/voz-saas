# Emisor de aceptación en loopback

Esta copia ejecuta el SDK OB Auth de Studio con un emisor de laboratorio compatible. El registro, los grants y la base de Studio se guardan en un directorio privado local. El emisor delega la identidad en Google OIDC y vincula el sujeto de Google después de verificar firma, nonce, audiencia, caducidad y correo del propietario. La aplicación mantiene el flujo de ticket con PKCE y consulta cada sesión mediante el canal de servidor. Las sesiones del laboratorio duran como máximo quince minutos.

| Uso | URL exacta |
|---|---|
| Studio | `http://127.0.0.1:19492/acceder/` |
| Emisor privado | `http://localhost:19491` |
| Callback del cliente Studio registrado en el emisor | `http://127.0.0.1:19492/auth/callback` |
| Primera redirección autorizada en Google, para identidad | `http://localhost:19491/google/callback` |
| Segunda redirección autorizada en Google, para disponibilidad | `http://127.0.0.1:19492/api/v1/oauth/calendar/callback` |

Arrancar desde la raíz de la candidata con el Python del backend, Node 24, el build Nitro y el paquete local de OB Auth con `openid-client` instalado.

```sh
python scripts/acceptance/loopback.py --state "$LAB_STATE" --ob-auth-package "$AUTH_PACKAGE_JSON" --inventory "$LAB_INVENTORY"
```

El primer arranque crea el registro del cliente y sus credenciales locales. Usar un directorio de estado de modo 700. Mantener ahí, con modo 600, el JSON del cliente web de Google de un proyecto de pruebas independiente, con ambos redirects, bajo el nombre `google-web.json`. Reiniciar el supervisor después de incorporarlo. El acceso usa `openid email` y verifica el correo antes de vincular el sujeto. El permiso solicitado por la conexión separada de Calendar se limita a disponibilidad.

Después del primer acceso Google, completar el alta de Studio desde la sesión verificada. Al reiniciar, el supervisor vincula el workspace existente cuya identidad verificada concuerda con el emisor, el sujeto y el correo configurados. Desde el panel, conectar Calendar con la misma cuenta y seleccionar Consultar horario en modo real. Usar el ID secundario y el intervalo del inventario. La lectura real queda acreditada por el recibo de esa ejecución en Studio. Un HTTP 303 de login solo acredita el inicio del recorrido.

El supervisor inicia cuatro procesos en loopback y recibe SIGTERM para detener la copia. El registro local y las dos bases sobreviven al reinicio. Los valores privados permanecen fuera del repositorio.
