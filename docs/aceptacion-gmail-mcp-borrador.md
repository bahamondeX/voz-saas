# Gmail MCP: ensayo privado de borrador sin permiso de envío

Ruta optativa para la copia propietaria de Voz Lab. El modo normal y los recibos anteriores no se cambian. Este modo no admite `gmail.compose`, `gmail.modify`, `https://mail.google.com/`, ni envío REST o MCP. Las únicas operaciones MCP alcanzables son `create_draft` y `get_draft`, con `gmail.drafts.create` y la lectura `gmail.readonly` ya requerida para la comprobación del hilo. El proveedor permite ambas según [crear borrador](https://developers.google.com/workspace/gmail/api/reference/mcp/tools_list/create_draft#authorization-scopes) y [leer borrador](https://developers.google.com/workspace/gmail/api/reference/mcp/tools_list/get_draft#authorization-scopes). Los demás permisos de la misma autorización permanecen acotados a la copia Workspace.

## Antes de la prueba real

- Mantén el inventario Gmail sintético, exacto y privado de [aceptación del hilo](aceptacion-gmail-hilo.md). El permiso de solo lectura se aplica al buzón en Google, pero Studio solo consulta los IDs fijos de ese inventario.
- Verifica que el proyecto de laboratorio ya tenga Gmail API y que el cliente OAuth del entorno tenga la opción **Use this client for an AI-powered agent**, según [la configuración de Google](https://developers.google.com/workspace/gmail/api/guides/configure-mcp-server). No habilites otros servicios, cambies facturación ni reutilices un grant amplio. No cambies un cliente de producción.
- Arranca la copia aislada con `--workspace-acceptance --gmail-thread-acceptance --gmail-mcp-draft` y sin `--gmail-readonly`. El modo optativo conserva la lectura pero reemplaza el permiso de escritura anterior por `gmail.drafts.create`. Requiere un grant nuevo que coincida exactamente con lo solicitado; si Google no ofrece el scope o lo rechaza, queda bloqueado. No usar la conexión Gmail general de Studio.

## Ensayo en Studio

1. En la sesión autenticada del propietario fija el caso sintético y confirma su lectura. Abre **Preparar respuesta sin enviar** y revisa asunto, contenido y destino.
2. Pulsa **Guardar borrador sin enviar**. Si el proveedor solicita la [confirmación de Google por Stateless HTTP/MRTR](https://developers.google.com/workspace/guides/mcp-elicitation), Studio presenta una tarjeta de Gmail separada. Debes tomar la decisión en esa tarjeta. Solo **Permitir una vez** o **No permitir** son posibles; Studio no otorga aprobaciones persistentes, no completa automáticamente formularios y nunca usa un endpoint alternativo.
3. Solo se declara completado el guardado tras leer el mismo borrador y el mismo hilo con `get_draft` en `METADATA_ONLY`, verificar destinatario, etiqueta `DRAFT` y ausencia de `SENT`. El recibo guarda la huella del borrador, no su ID, los detalles de Google ni tokens. La entrega sigue pendiente y con `sent=false` en el caso verificado; Studio no la puede realizar.
4. Si Google devuelve una ronda adicional, cambia de esquema, vence el plazo, se pierde la respuesta o falla la verificación, detén el intento. **No crees otro borrador** para probar. Comprueba en Gmail, directamente y en modo de lectura, el hilo aprobado y sus borradores sin enviar. Un rechazo confirmado queda terminal para este caso, igual que una operación incierta.

La verificación de desarrollo usa proveedores simulados. No convierte un mock del protocolo en un recibo de Gmail real.
