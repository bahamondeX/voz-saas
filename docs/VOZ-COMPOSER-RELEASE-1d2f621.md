# Candidata de entrega Composer 1d2f621

El SHA de producto es `1d2f621659579e659b25401ecc576d828fb0e9bb`. Esta receta documenta una candidata local. La bandera de entrega sigue apagada y el entorno público permanece en la revisión anterior.

| Artefacto | Huella SHA-256 |
| --- | --- |
| API linux/amd64, ID de imagen local | `8e49989d29413de6cd5279c299d8a2c093a229ef6104ba244497273dca0c4c7f` |
| `api-1d2f621-amd64.tar`, archivo Docker, 390833152 bytes | `b1e7c2cc2dac1d84645be110a36ebb2fa3e67d8fa2014829687fa3501a369e25` |
| `worker.js`, bundle de Sites | `59cdb32de87cbc80f5ecc91d14fe41e38fa2cfb285bca4b98b991c2b3fda5dd0` |
| `ui-1d2f621.tar.gz` | `c0afdf0c2c443ba32f0c5afc498db6c9948eb72c872b50cf672b83776e01fa66` |
| `canonical-context.tar` | `303ffe28e6c40a5e5efa9c87c599d115218bfc2ad21292f2dc48309a1cc04504` |
| `source-overlay.tar` | `a54d62fb53e68de3e4881d2f92708678b5a2c3d56d5a9afc04a06844a2ef3a91` |

Los archivos, el manifiesto `SHA256SUMS` y los recibos están en el directorio privado `~/Desktop/voz-composer-pair.fSQdBp` del Mac. El ID identifica la configuración OCI local y la huella del TAR identifica el archivo transferible. Falta asignar y verificar un digest de registro si se publica por registro.

La compilación canónica se detuvo en `RUN useradd` con `exec format error`. Se verificó la base AMD64 local `f556eea`, ID `sha256:0e5efcb4570e4a311739cf28798b72d124c9dc2104242e5844bdff3c916f51e7`. El Dockerfile, el lock y pyproject coinciden entre ambos SHAs. El archivo `source-overlay.tar` sustituye el árbol Git `backend/voz` completo mediante COPY y no hay rutas eliminadas entre ambos SHAs. Conserva las dependencias, el usuario y el CMD de la base. La ejecución local usó el QEMU ya presente en Colima mediante un montaje de solo lectura. No se cambió la configuración de Colima. Para validar el CMD sin emulación falta un arranque aislado en un host AMD64.

## Resultado y compatibilidad

- Chromium, PostgreSQL desechable y transporte interceptado. El flujo Gmail comprobó remitente, destinatario, asunto, contenido literal, cancelación antes de enviar, confirmación y lectura del recibo. Slack comprobó equipo, canal y contenido, perdió la respuesta del navegador después de que la API persistió el acuse, recuperó el recibo por GET y volvió a consultarlo tras recargar. Cada proveedor recibió exactamente un POST interceptado. No hubo entrega real.
- El mismo Worker verificó panel, 401 anónimo y sesión sintética contra la API AMD64 emulada, con PostgreSQL 17.9 y los tres procesos en una red Docker sin egreso. La API negó disponibilidad de entrega con la bandera apagada. El fixture creó su esquema sintético antes de autenticar.
- Se compararon operaciones HTTP de OpenAPI contra el código del API activo registrado, `681a2f3`. El activo tiene 101 operaciones, la candidata 177, y se conservan las 101 anteriores. Las 76 añadidas incluyen seis rutas de entrega Composer. El frontend antiguo puede seguir usando la API nueva con la bandera apagada. El frontend nuevo requiere la API nueva para las rutas añadidas y oculta la entrega si falta `composerDelivery`. La comparación de OpenAPI acredita presencia de operaciones, no equivalencia funcional para todas las rutas. `backend/voz/db.py` y las migraciones no cambian frente al activo.

## Orden de promoción y reversión

1. Mantener `STUDIO_COMPOSER_DELIVERY=false`. Verificar `shasum -a 256 -c SHA256SUMS` en el conjunto privado, cargar el TAR en un entorno AMD64 autorizado y cotejar `docker image inspect` con el ID y la revisión de la tabla. Probar el CMD original y repetir el smoke con el Worker exacto y PostgreSQL aislado. Mantener disponibles API `681a2f3` y Sites v37 durante la revisión.
2. Solo con autorización de promoción y respaldo consistente, aplicar el overlay de la API candidata al final de la composición activa documentada en `d17b7b5`. El overlay cambia exclusivamente `services.api.image` al ID candidato y fija `STUDIO_COMPOSER_DELIVERY: "false"`. Desde `deploy/`, usar el proyecto confirmado, ejecutar la misma composición con `config --quiet` y luego `up -d --no-deps --no-build --pull never api`. Probar salud por el acceso real y autenticación antes de publicar el Worker/UI del mismo SHA. Mantener DB, Nitro Auth, Caddy y commerce-worker bajo el procedimiento activo existente.
3. Si falla, mantener la bandera apagada. Si el Worker llegó a promoverse, revertir Sites a v37 antes de retroceder la API. Quitar el overlay candidato y, con la composición activa que fija `sha256:899992273b089d9af2e0160a73830d9bf8db8f9b3ff3d59eefed8b00c67f5867`, ejecutar de nuevo `config --quiet` y `up -d --no-deps --no-build --pull never api`. Verificar panel, salud y sesión. Conservar la base vigente y sus recibos. Si en otra fase se habilitó entrega, pausar y drenar la API antes de revertir, preservar los acuses y usar la API candidata en lectura aislada para consultar recibos que el binario anterior desconoce. No restaurar un volumen antiguo sobre datos vigentes.
4. La promoción con la bandera apagada no requiere que Oscar conceda permisos. Para un canario futuro autorizado, hay una intervención de Oscar por proveedor elegido. Gmail requiere reautorizar su conexión desde Conexiones para verificar el remitente. Slack requiere aprobar la instalación administrada con `chat:write` en el espacio y canal acordados; en esta versión la incorporación del bot y la conexión cifrada son administradas. Limitar el permiso al destino pactado y habilitarlo en otra ventana.
