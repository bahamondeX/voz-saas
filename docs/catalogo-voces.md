# Catálogo de voces

El selector consulta la biblioteca pública de ElevenLabs, además de ofrecer las voces disponibles de la cuenta como catálogo alternativo. El filtro inicial es español; se puede elegir otro idioma o todos. Las búsquedas se ejecutan en el proveedor y cada página solicita 20 resultados. El contador refleja el total indicado por el proveedor para sus filtros; se excluyen además únicamente los IDs configurados en ELEVENLABS_EXCLUDED_VOICE_IDS.

El catálogo público utiliza `GET /v1/shared-voices` con `language`, `search`, `page`, `page_size=20`, incluyendo tarifas personalizadas y moderación en vivo. El alternativo utiliza `GET /v2/voices` con cursores. Cambiar filtros reinicia la página. La selección permanece aunque la voz no esté visible en la página actual. Las muestras prefieren el idioma verificado solicitado.

Se incluyen todas las voces disponibles excepto la voz personal «Oscar Bahamonde», excluida por ID mediante ELEVENLABS_EXCLUDED_VOICE_IDS. La exclusión se aplica tanto al listado como al guardado, la prueba y la publicación; no se filtran nombres ni categorías. Una voz pública seleccionada se valida mediante búsqueda exacta de su ID; si todavía no está en la cuenta de servicio se importa al guardar/probar, nunca al navegar. La importación puede verse limitada por el plan/cupos del proveedor y se informa como error sin publicar cambios.

Las etiquetas indican idioma/acento de origen; no cambian el idioma de conversación del agente, que actualmente es español. El audio de las muestras puede servirse desde los subdominios regionales de ElevenLabs, permitidos en la política de medios del sitio.

Referencias oficiales:
- https://elevenlabs.io/docs/api-reference/voices/voice-library/get-shared
- https://elevenlabs.io/docs/api-reference/voices/voice-library/share
- https://elevenlabs.io/docs/api-reference/voices/search
