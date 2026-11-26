# Catálogo de voces

La candidata usa `GET /v2/voices` de la cuenta de plataforma. Lista páginas de hasta 20 con consulta del proveedor por texto y filtro de etiqueta de idioma. Presenta idiomas verificados cuando existen y la variante regional que indica el proveedor. Las muestras se reproducen desde su URL publicada, y cada selección se valida contra la cuenta antes de cambiar el borrador.

El operador configura en `ELEVENLABS_EXCLUDED_VOICE_IDS` el ID comprobado del clon personal de Oscar Bahamonde. El listado, el guardado, la conversación y la publicación aplican la misma exclusión. Cuando falta esa configuración en producción, el catálogo devuelve un estado que señala la configuración pendiente. [ElevenLabs List Voices](https://elevenlabs.io/docs/api-reference/voices/search)
