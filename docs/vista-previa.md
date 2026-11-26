# Vista previa gratuita

Los pasos del panel están disponibles sin comprar una línea. Las muestras del catálogo se reproducen sin saldo. La conversación de prueba usa el SDK oficial de ElevenLabs con un token WebRTC temporal solicitado por el backend autenticado y protegido por CSRF.

`POST /api/v1/agent/preview` recibe un perfil validado y crea o actualiza un agente privado independiente por espacio. Nunca acepta identificadores de agente del navegador. No modifica `Workspace.agent_id`, el saldo ni los números. El borrador enviado no se guarda ni publica por iniciar una prueba.

Se incorporan los servicios del borrador y hasta 24.000 caracteres de documentos guardados; si se truncan, el panel lo indica. No se conectan herramientas ni conocimientos de producción. Los webhooks de estos agentes no se imputan al cliente ni generan leads de producción.

La plataforma financia las pruebas: hasta 3 solicitudes cada 24 horas por espacio, máximo 30 solicitudes en toda la plataforma cada 24 horas. El agente también limita a 3 conversaciones al día, una concurrente y 90 segundos por sesión en ElevenLabs. Los fallos después de pedir la sesión cuentan como intentos; denegar el micrófono antes de pedirla no consume un intento. La grabación de voz se desactiva; el proveedor puede procesar o conservar otros datos conforme a su configuración de retención. Usar datos ficticios.

La creación se persiste antes de llamar al proveedor. Si su respuesta es incierta, requiere conciliación y no crea otro agente automáticamente. Un agente de vista previa se reutiliza por espacio; no se elimina automáticamente.

El cliente debe aceptar el permiso de micrófono del navegador. El SDK solo se carga al iniciar una prueba. La política de contenido admite el transporte de ElevenLabs y módulos de audio; cámara y geolocalización permanecen bloqueadas.

Fuentes técnicas: https://elevenlabs.io/docs/api-reference/conversations/get-webrtc-token y https://elevenlabs.io/docs/eleven-agents/customization/authentication .
