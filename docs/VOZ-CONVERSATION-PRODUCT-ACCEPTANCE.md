# Voz Studio · retorno a la cuenta y aceptación

El CTA de la conversación conserva el turno y el borrador en la pestaña durante 30 minutos. El retorno de OB Auth conserva el marcador; el panel solo reclama el borrador en el espacio autenticado y exige confirmación antes de aplicar saludo, instrucciones e idioma al perfil revisionado. Otras opciones del perfil, incluida la voz elegida en el catálogo del espacio, se preservan. La selección de Calendar se usa como recomendación; la conexión y sus permisos se gestionan en Ajustes.

La prueba web usa el transporte existente. Al cerrar una sesión iniciada se consulta su ID en el historial del servidor, sin iniciar otra sesión. La duración definitiva aparece al llegar la conciliación. El saldo, separado de esa duración, se vuelve a consultar en el servidor. El coste de la reserva interna de voz no representa por sí mismo un cargo de cartera al usuario.

## Evidencia local

- Chromium, escritorio y móvil con PostgreSQL 14 desechable: descripción del taller, regreso voluntario desde login, acceso con credenciales de fixture, borrador aplicado una vez, recarga sin un segundo guardado, elección de voz, prueba del mismo espacio con transporte interceptado, cierre de pistas, recibo tardío y saldo confirmado. El recorrido también ejercita rechazo de micrófono y pérdida de conexión en el SDK.
- Typecheck, build y empaquetado local de Sites. 18 pruebas Node. Lint de Python focalizado.
- 79 pruebas PostgreSQL de presupuesto, Calendar, inventario, Notion y ServiceDesk. Segunda tanda de 153 aprobadas y 58 omitidas en variantes de comercio y conectores. Las variantes omitidas quedan fuera de la evidencia nueva.
- En WhatsApp, la suite retail confirmó lectura de fixture, borrador local sin envío, aislamiento y reintento idempotente. No se añadieron permisos ni transporte de mensajería.

## Matriz y control de publicación

La [matriz por conector, acción y superficie](VOZ-CONNECTOR-COVERAGE.md) registra **131/136** funciones con evidencia PostgreSQL acumulada: Composer 27/29, Ajustes 83/83, Voz 21/24. Cada fila indica si la evidencia proviene de un fixture o de una ruta registrada. Las columnas Staging y Real siguen en cero.

Las cinco filas bloqueadas por despacho ausente en su superficie son enviar Gmail y publicar Slack desde Composer, y reagendar Calendar, crear subpágina Notion y añadir nota interna Zendesk desde voz. La ruta Gmail de otra superficie no acredita envío desde Composer. La evidencia WhatsApp acredita solo las operaciones de laboratorio citadas. No hay cobertura nueva de callback OAuth externo ni envío real.

La producción observada en el recibo del cambio de host parte de la API 681a2f3 y Sites v37. Esta rama deriva de f556eea e incluye los contratos backend de esa línea. El delta frente al backend activo afecta 76 archivos, por lo que un despliegue solo de Sites requiere acreditar compatibilidad con la API activa. El criterio de matriz completa y aceptación del par exacto no se ha alcanzado. La rama se entrega para revisión sin promoverla; el entorno activo permanece como punto de reversión.
