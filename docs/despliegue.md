# Puesta en marcha del piloto

## 1. AWS Lightsail

Destino elegido por Oscar: **Oscar-Bahamonde-Team Management Account**. La sesión de AWS debe estar activa en esa cuenta.

Propuesta pendiente de aprobación del gasto: Linux/Ubuntu 24.04, 1 GB de RAM, 2 vCPU, 40 GB de SSD, IPv4, plan publicado de USD 7/mes, más impuestos, consumo excedente y respaldos si se contratan. No se ha creado ni cobrado esa instancia. Es una configuración propuesta para el piloto: un proceso de API, PostgreSQL limitado a 256 MB, API a 320 MB y Caddy a 96 MB. El consumo real y la capacidad concurrente deben medirse en AWS; los límites no garantizan rendimiento. El plan de USD 5 ofrece 512 MB y deja poco margen para API, base y sistema operativo. Construir imágenes en una máquina con más memoria antes de transferirlas si la compilación supera la RAM disponible. Verificar la oferta y región en el momento de confirmar; no asumir promociones.

Para este piloto, API y PostgreSQL comparten la VM. Asignar IPv4 estática; permitir 80/443 y SSH solo desde la IP del administrador. No publicar 5432 ni 8000. Configurar A `api.voz.oscarbahamonde.com` hacia esa IP.

Ejecutar `deploy/bootstrap.sh` en la instancia Ubuntu. Copiar el proyecto a `/opt/voz` sin `.git`, caches, bases de datos locales ni archivos `.env`. Crear `/opt/voz/deploy/.env` a partir del ejemplo y completarlo **solo como administrador del servidor**:

- Contraseña PostgreSQL aleatoria sin caracteres especiales de URL (ej. hexadecimal), Fernet `ENCRYPTION_KEY` y `PROXY_SECRET` aleatorios diferentes. Guardar la clave de cifrado fuera de la VM; sin ella no pueden recuperarse los tokens.
- `APP_URL` debe ser exactamente la dirección pública del frontend (sin `/` al final). Mientras el dominio propio esté pendiente, usar la dirección publicada de Sites.
- `API_URL` y `API_HOST` deben corresponder a la API HTTPS.
- Claves de plataforma Twilio/ElevenLabs, catálogo de voces con derechos de uso y secreto del webhook.
- `REGISTRATION_ENABLED=false` durante el piloto.

Después, desde `/opt/voz`, ejecutar `sudo bash deploy/start.sh`. Comprobar HTTPS y `/health`. Los contenedores y la emisión del certificado deben verificarse en la instancia; no se probaron en este equipo porque Docker no tiene un motor activo.

## 2. Proxy de Sites

En las variables de servidor del Site existente configurar:

- `VOZ_API_ORIGIN=https://api.voz.oscarbahamonde.com`
- `VOZ_PROXY_SECRET`: el mismo valor de `PROXY_SECRET` del backend.

Nunca usar prefijos públicos de Nuxt para estos valores. El puente de Sites solo conoce la dirección de la API y su secreto de proxy. Twilio, ElevenLabs y los secretos OAuth solo están en AWS.

Construir con `npm run build`. El artefacto `dist/server/index.js` contiene la SPA y el puente. Publicar con el procedimiento de Sites que registra el commit y genera el archivo del artefacto. Conservar el identificador del Site y su audiencia actual.

No cambiar el frontend publicado hasta comprobar la API. El prototipo anterior está guardado en el historial; sus usuarios, conexiones y claves de D1 no están migrados a PostgreSQL.

## 3. Acceso de clientes

Para habilitar OB Auth y vincular cuentas existentes, seguir [la activación y migración](ob-auth.md). Los comandos de alta y activación operan sobre la cuenta VOZ y su espacio.

En el servidor:

```sh
cd /opt/voz/deploy
sudo docker compose -f compose.yml exec api /app/.venv/bin/python -m voz.admin create-user --email cliente@negocio.com --name 'Cliente piloto'
sudo docker compose -f compose.yml exec api /app/.venv/bin/python -m voz.admin activate --email cliente@negocio.com --credit-cents 1000
```

La contraseña se solicita sin mostrarse. El crédito de ejemplo es manual, en centavos de USD; este comando no cobra al cliente ni conecta una pasarela. Confirmar previamente el servicio y los límites acordados con el cliente. El saldo solo reserva el primer alquiler; no cobra renovaciones ni controla los minutos de conversación.

No reutilizar cuentas o contraseñas de pruebas locales en producción. Añadir recuperación de contraseña y verificación de email antes de abrir el registro.

## 4. OAuth de la plataforma

Registrar las aplicaciones de VOZ y guardar sus credenciales en el servidor. En Google añadir estas URLs exactas (sustituir el origen si todavía se usa el dominio Sites):

```
https://voz.oscarbahamonde.com/api/v1/oauth/google/callback
https://voz.oscarbahamonde.com/api/v1/oauth/google-link/callback
https://voz.oscarbahamonde.com/api/v1/oauth/calendar/callback
https://voz.oscarbahamonde.com/api/v1/oauth/gmail/callback
```

Microsoft usa `/api/v1/oauth/microsoft/callback`, HubSpot `/api/v1/oauth/hubspot/callback`.

Los callbacks `google` y `google-link` corresponden al modo de acceso anterior. Con OB Auth, usar el callback de vinculación `google-migration` indicado en [la guía de migración](ob-auth.md).

Calendar solicita eventos y disponibilidad. Gmail solicita envío. Microsoft solicita identidad, acceso sin conexión, envío y calendario. HubSpot solicita contactos. Estos permisos se conceden desde la cuenta VOZ autenticada. Usar cuentas de prueba para validar el consentimiento del proveedor.

## 5. ElevenLabs y prueba telefónica

Registrar un webhook post-call hacia `https://api.voz.oscarbahamonde.com/api/v1/hooks/elevenlabs` con su secreto de firma, y configurar los campos de análisis `name`, `contact`, `reason` para leads.

Publicar el asistente desde el panel crea una herramienta exclusiva del espacio y guarda su credencial en el almacén de secretos de ElevenLabs. La herramienta ofrece consultas y solicita aprobación para escrituras. Probar en una llamada real que no anuncie una cita o correo como completados antes de la aprobación.

Comprar solo un número de prueba tras ver precio y confirmación. Llamar desde Perú con el prefijo internacional que permita el operador; la llamada internacional no está incluida en VOZ. Verificar audio, idioma, nombre/motivo/contacto, webhook, listado de llamadas, solicitud y aprobación de cita/correo. Las pruebas automatizadas usan mocks y no compraron números reales.

Si una compra o escritura queda pendiente por un error de red, revisar la operación y el proveedor. No borrar el bloqueo ni reintentar hasta confirmar si el recurso existe. Documentar su identificador antes de reconciliar saldo y estado. Aún no hay consola automática de reconciliación.

## 6. Dominio y ChatGPT App

El dominio frontend `voz.oscarbahamonde.com` sigue condicionado a la validación DNS/MFA en NamesLink. Usar los registros exactos que muestra Sites, evitando duplicados de CNAME. Comprobar HTTPS después de que el proveedor valide los registros.

La ChatGPT App es una integración adicional: configurar emisor OAuth 2.1 con PKCE, audiencia y JWKS en AWS; vincular el `sub` verificado con el usuario vía `voz.admin link-mcp`; probar el punto `/mcp` autenticado y tramitar la publicación correspondiente. No está publicada por alojar la web en Sites.

## 7. Antes de ventas abiertas

Suscripción y cobros, saldo de minutos y cortes reales, renovaciones, baja/liberación de números, conciliación de facturas, políticas de datos y retención, consentimiento de grabación/clonación si se habilitan, verificación de correo y recuperación de contraseña, respaldo externo y restauración, pruebas de aislamiento sobre PostgreSQL, monitoreo y alarmas de gasto. El piloto no debe anunciarse como una plataforma con facturación automática ya terminada.
