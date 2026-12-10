# Slack · borrador local para un canal elegido

| Capacidad | Restricción local | Resultado |
| --- | --- | --- |
| Listar y elegir canal | Canal sintético fijado por ID exacto. Exige permiso de lectura y pertenencia declarada en el workspace. Proyecta nombre, ID, equipo, visibilidad y revisión. | Selección cifrada vinculada al actor, equipo, espacio, grant y revisión. |
| Previsualizar | Texto de hasta 800 caracteres. Se presenta literalmente y se rechazan menciones de difusión y referencias de Slack como `<@…>`, `<#…>` y `<!…>`. | Revisión de tres minutos ligada al texto y destino mostrados. |
| Guardar localmente | Segundo flag y permiso por recurso. Revalidación de pertenencia, grant, identidad, revisión, digest y expiración antes de almacenar. | Copia y recibo mínimo en un único commit PostgreSQL. |
| Publicar, habilitar DMs o cambiar canales | El fixture no ofrece rutas ni transporte para publicar, crear, invitar, enviar archivos o unirse a un canal. | Un borrador no se acepta en el ejecutor legado. |

`STUDIO_SLACK_DRAFT_FIXTURE` y `STUDIO_SLACK_DRAFT_FIXTURE_SAVE` vienen apagadas. Las rutas requieren desarrollo, PostgreSQL de loopback y `voz_platform_test`. La configuración `STUDIO_SLACK_DRAFT_FIXTURE_GRANTS` separa listas `read`, `member` y `save`, con vencimiento y revisión. El laboratorio no usa un token, Slack API ni una cuenta real.

La copia guarda el ID, el equipo, el nombre, la visibilidad, la revisión del canal y el texto ya aprobado. El recibo conserva el ID de operación, la huella y la fecha. Si se pierde el acuse, el Composer solo consulta el recibo. Una revisión revocada o modificada se cierra sin guardar. El acceso histórico al recibo requiere el actor original del workspace y no concede acceso al contenido.

La consulta futura de canales y la publicación son operaciones separadas de Slack. Cualquier integración posterior debe validar el token, visibilidad, pertenencia y reglas del equipo de prueba por operación. La revisión actual queda limitada al fixture. [Consulta del canal](https://docs.slack.dev/reference/methods/conversations.info/) · [Publicación](https://docs.slack.dev/reference/methods/chat.postMessage/)
