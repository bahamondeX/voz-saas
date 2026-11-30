![VOZ · Tu negocio, siempre en línea](docs/assets/voz-readme-cover.png)

**Español** · [English](README.en.md) · [Folleto ES](docs/brochures/VOZ-Brochure-ES.pdf) · [Brochure EN](docs/brochures/VOZ-Brochure-EN.pdf)

# Voz Studio

Voz Studio reúne asistentes de voz, documentos comerciales editables e integraciones por espacio de trabajo. Desde el panel puedes configurar un asistente, explorar y escuchar voces de muestra, probarlo en la web y revisar el historial.

[**Abrir Voz Studio**](https://voz.oscarbahamonde.com/panel/) · [Guía de inicio](https://voz.oscarbahamonde.com/guia) · [Matriz del laboratorio](docs/aceptacion/proveedor-olas/matriz-maestra-20-voz-studio.md)

## Alcance al 30 de noviembre de 2026

| Capacidad | Estado |
| --- | --- |
| Studio y documentos | Panel publicado. El laboratorio prepara cotizaciones Word y propuestas PowerPoint editables sin comprar un número. |
| Catálogo visible | 22 integraciones: 8 de Google Workspace y 14 de negocio. Otras 6 se muestran como próximas. Algunas conexiones requieren autorizar o renovar el acceso. |
| 20 integraciones de negocio | Ocho lecturas trazadas a proveedores reales en Voz Lab; las otras 12 usan datos de prueba o simulaciones. Freshdesk conserva evidencia histórica, con el permiso de API deshabilitado. |
| Google Workspace | Cinco aplicaciones con evidencia real en un hito aparte. El borrador de Gmail verificado no se envió. |
| Aprobación y aislamiento | Las propuestas de escritura o envío del catálogo quedan como borradores locales, con `sent=false` y `executed=false`. Las pruebas de un segundo espacio autenticado devuelven `409` sin llamadas al proveedor. |
| Telefonía con IA | Piloto gestionado mediante Twilio y ElevenLabs. Cada cliente requiere validar número, agente, permisos y condiciones antes de operar. |

La evidencia de laboratorio no habilita integraciones para todas las cuentas. Stripe y Telegram permanecen simulados; no se capturan datos de tarjeta por voz. Microsoft no forma parte de este catálogo ni del alcance comercial actual.

## Desarrollo y documentación

```sh
npm run install:ci
npm run typecheck
npm run test:worker
npm run build
```

- [Voz Studio y criterios de aceptación](docs/voz-studio.md)
- [Recuperación y operación](docs/recuperacion-voz.md)
- [Catálogo y pruebas de aceptación](docs/catalogo-20-aceptacion.md)
- [Ficha técnica histórica, noviembre de 2026 (PDF)](VOZ-Technical-Datasheet-ES.pdf): referencia de arquitectura previa, no describe la oferta vigente.
