# VOZ — OB Auth en producción

Fecha: 25 de noviembre de 2026, America/Lima. Operaciones registradas por AWS en UTC del 26 de noviembre.

- URL: https://voz.oscarbahamonde.com
- Cliente OB Auth: `ob-voz`, aplicación `voz`.
- Callback OB Auth: `https://voz.oscarbahamonde.com/auth/callback`.
- Callback Google de vinculación añadido con autorización expresa: `https://voz.oscarbahamonde.com/api/v1/oauth/google-migration/callback`. Se conservaron los cuatro retornos anteriores.
- Sites: versión 14, commit fuente `3d54b1518f5bde0b2508d4e5be05ceeea786429c`. El repositorio de Sites recibió esta fuente; no se hizo push a GitHub.
- AWS: instancia `voz-api-pilot`, `/opt/voz`, PostgreSQL privado, API y Caddy existentes, nuevo contenedor Nitro `auth`. OB_AUTH_ENABLED=true. La expansión Microsoft comercial no se activó con este cambio.

## Aceptación real

Chrome completó el inicio de sesión Google → OB Auth → VOZ. Se vinculó la cuenta VOZ existente mediante una segunda prueba OAuth de Google, y el panel mostró al propietario y sus dos conexiones. No se creó un nuevo usuario o espacio. Se cerró la sesión de VOZ; una visita posterior a `/panel` volvió a `/acceder`. El reingreso con la sesión central SSO volvió al panel sin repetir la vinculación. No se utilizó un portal simulado para esta aceptación. No se realizó una prueba HTTP de replay manual de la cookie revocada.

Una comparación servidor a servidor con el pg_dump anterior confirmó sin cambios las filas de users (2), workspaces (2), connections (2), numbers (0), wallet_entries (0), knowledge_documents (0), calls (0) y leads (0). Se añadió una identidad OB Auth. Los números y saldos vacíos ya estaban así antes del despliegue; no se verificó un caso productivo con saldo o número existente.

Pruebas locales: typecheck y compilaciones estática/Nitro pasaron; 27 pruebas backend pasaron, 7 se omitieron por requerir PostgreSQL de prueba; las 4 pruebas del proxy pasaron. Los consentimientos y acciones reales de Microsoft/Gmail/Calendar no se volvieron a validar durante este trabajo.

## Empaquetado y operación

Se compiló Nitro fuera del servidor de 1 GB y se desplegó con `frontend/Dockerfile.prebuilt` y `deploy/ob-auth-release.compose.yml`. El artefacto debe incluir íntegra `frontend/.output`, especialmente `.output/server/node_modules`: excluir todos los directorios node_modules también elimina dependencias necesarias del servidor compilado. Se detectó y corrigió este error antes de la aceptación real. `Dockerfile.prebuilt.dockerignore` permite incluir el artefacto aun cuando el .dockerignore de desarrollo lo excluya.

Los secretos del cliente y la clave de sesión se guardan en `/opt/voz/deploy/.env.ob-auth`, modo 600. No incluir este archivo ni claves SSH en Git, artefactos de Sites o documentación. El cliente y dominio se configuran en deploy/.env. El contenedor auth tiene comprobación de salud HTTP. La API valida el grant mediante Nitro privado.

## Regreso al acceso anterior

Respaldo privado en `/opt/voz/backups/ob-auth-20261126`: código/configuración anteriores, pg_dump y `rollback-auth.sh` (modo 700). El script desactiva OB_AUTH_ENABLED y recrea API/auth sin borrar la tabla de identidades. La versión 14 del frontend admite ese modo anterior. También se conservó la imagen `voz-api:pre-obauth-20261126`; no restaurar la base indiscriminadamente sobre actividad nueva.

La clave SSH predeterminada fue descargada y guardada localmente con autorización expresa del propietario y modo 600; no se añadió una clave nueva ni se ampliaron reglas de red.
