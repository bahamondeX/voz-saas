# Inicio de sesión con OB Auth

El registro público devolvió `404` para `@oscarbahamonde/auth`. El SDK publicado es `@oscarbahamonde/ob-auth@0.1.0`. Nuxt lo instala como alias `@oscarbahamonde/auth`, con integridad y versión fijadas en `frontend/package-lock.json`.

```sh
npm --prefix frontend install --save-exact @oscarbahamonde/auth@npm:@oscarbahamonde/ob-auth@0.1.0
```

## Nuxt y FastAPI

Nuxt registra rutas Nitro explícitas en `/auth/login`, `/auth/callback`, `/auth/session` y `/auth/logout`. Usa `createServerAuth()` del SDK para iniciar PKCE, intercambiar el ticket, cifrar el grant en una cookie HttpOnly, consultar la sesión y revocar el grant. La interfaz usa `createAuthClient().login()`, `getUser()` y `logout()` desde `/core`. `AuthUser` contiene `sub`, `email`, `emailVerified`, `provider` y `mfa`. El nombre del negocio y los permisos de acceso provienen de la cuenta VOZ.

FastAPI consulta `GET /auth/session` en el **origen privado de Nitro** y le reenvía la cookie de la solicitud. Nitro valida la cookie y consulta `/api/auth/introspect` en OB Auth con las credenciales del cliente. FastAPI verifica el emisor, cliente y vencimiento de la respuesta, y resuelve el `sub` en `ob_auth_identities` antes de cargar el usuario VOZ. Cada solicitud protegida vuelve a validar el grant. Las escrituras del navegador requieren el origen exacto de VOZ y la cabecera `X-VOZ-Request: 1`.

## Vinculación de cuentas

- Tras entrar con OB Auth, el cliente confirma el correo y contraseña de su cuenta anterior o vuelve a demostrar acceso al Google que ya estaba vinculado. La prueba de Google usa `openid email` y compara el `sub` de Google guardado en VOZ. El estado de la operación también queda ligado a la identidad de OB Auth que la inició.
- La vinculación añade una fila única por emisor y `sub`, y una identidad por usuario VOZ. El correo es un dato de perfil. La vinculación exige prueba de la cuenta anterior aunque los correos coincidan.
- Se conservan el ID de usuario y el ID de espacio. El saldo, los números, agentes, herramientas y tokens de los conectores siguen asociados a ese mismo espacio.
- Una cuenta nueva con espacio propio requiere una solicitud explícita, `REGISTRATION_ENABLED=true` y un correo verificado por OB Auth. Si el correo ya existe en VOZ, la interfaz remite al flujo de vinculación. Para altas por invitación, el operador puede preparar la cuenta con `voz.admin create-user`.

## Activación en el despliegue existente

1. Registrar VOZ como cliente de OB Auth. Usar el origen público exacto y el callback `https://voz.oscarbahamonde.com/auth/callback`, sustituyendo el dominio si VOZ usa otro origen. El cierre de sesión de la aplicación revoca el grant de VOZ.
2. Configurar `OB_AUTH_CLIENT_ID` y `OB_AUTH_DOMAIN` en `deploy/.env`. En `deploy/.env.ob-auth` guardar `NUXT_OB_AUTH_CLIENT_SECRET` y `NUXT_OB_AUTH_SESSION_KEY`. Esta última es una clave aleatoria e independiente de 32 bytes en base64url. Mantener ambos archivos privados. El contenedor FastAPI recibe el ID del cliente, y el contenedor Nitro recibe el secreto y la clave.
3. Aplicar `voz.admin migrate-ob-auth` con el binario de la nueva revisión y la base de VOZ. `deploy/start.sh` también crea la tabla mediante `init-db`. Ambas operaciones son aditivas. Configurar para Google anterior el callback `https://voz.oscarbahamonde.com/api/v1/oauth/google-migration/callback` usando el cliente de Google de VOZ. Calendar/Gmail y Microsoft mantienen los callbacks y permisos de sus conectores.
4. Publicar el artefacto de Sites generado con `npm run build`, que incluye la ruta de proxy `/auth/`. Activar `OB_AUTH_ENABLED=true` y arrancar FastAPI, Caddy y la aplicación Nitro con `sudo env COMPOSE_PROFILES=ob-auth bash deploy/start.sh`. En un despliegue existente, aplicar el nuevo Caddyfile con `sudo docker compose --env-file deploy/.env -f deploy/compose.yml up -d --force-recreate --no-deps caddy`. Caddy enruta las cuatro rutas de autenticación a Nitro. FastAPI alcanza Nitro por la red interna de Compose.
5. Comprobar en el origen final el acceso, la vinculación de una cuenta piloto, los datos ya existentes en el panel, las conexiones, el cierre de sesión y el rechazo de la cookie revocada.

Para volver al modo anterior, establecer `OB_AUTH_ENABLED=false` y aplicar ese cambio a los servicios. Las vinculaciones permanecen en la base. Mantener cerrado el registro durante la transición facilita la vuelta al modo anterior, porque las cuentas creadas exclusivamente con OB Auth requieren ese modo para autenticarse.

## Desarrollo local

Mantener `APP_URL=http://localhost:3000` y usar `npm run dev`, con FastAPI en el puerto 8000. Si se cuenta con un cliente de OB Auth para ese origen, configurar `OB_AUTH_ENABLED=true`, `OB_AUTH_CLIENT_ID` y `OB_AUTH_DOMAIN` en `backend/.env`. Configurar los valores equivalentes `NUXT_OB_AUTH_ENABLED`, `NUXT_OB_AUTH_CLIENT_ID`, `NUXT_OB_AUTH_DOMAIN`, `NUXT_OB_AUTH_CLIENT_SECRET` y `NUXT_OB_AUTH_SESSION_KEY` en `frontend/.env`. La URL interna predeterminada del backend es `http://127.0.0.1:3000`.

Para probar la vista estática de Sites con OB Auth, `npm run preview` sirve la web en el puerto 3000 y pasa `/auth/` a Nitro en el puerto 3001. En ese caso, después de generar la web y conservar su artefacto, construir Nitro con `npm --prefix frontend run build`, iniciar su servidor con `PORT=3001 node frontend/.output/server/index.mjs` y proporcionar las variables privadas en el entorno de ese proceso. Cambiar `OB_AUTH_NITRO_ORIGIN` a `http://127.0.0.1:3001` en FastAPI.

## Verificación de la dependencia

El registro npm y el paquete instalado coinciden en nombre `@oscarbahamonde/ob-auth`, versión `0.1.0`, e integridad `sha512-EEbd9xbOLYkAfTi17IGNb55amzLI9LO725RCRNkWkarLJ+fAbhDz7qfCERraUSWqTt8lTGJWwEkUJKtaSq3EDA==`. La raíz exporta Nuxt. Los subpaths son `./core`, `./server`, `./nuxt`, `./vue` y `./react`. El SDK cifra la cookie local como JWE y usa un grant opaco para introspección. FastAPI consume el resultado con emisor, cliente, sujeto estable y expiración. El SDK no expone una llamada de refresh. Un nuevo canje reemplaza y revoca el grant previo. El test `node --test frontend/tests/ob-auth.test.mjs` comprueba ese recorrido contra un portal simulado.

La API separa verificación de identidad, registro abierto, existencia de una cuenta anterior, vínculo, promoción, saldo y telefonía. El campo histórico `users.email_verified` se conserva para el modo anterior. Una sesión OB Auth toma su verificación del SDK.
