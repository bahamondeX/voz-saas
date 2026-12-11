"""Deterministic inventory of catalog, laboratory and voice dispatch surfaces."""

from collections import Counter
from typing import get_args

from . import (
    app_catalog,
    b2b_lab,
    commerce_voice,
    crm_lab,
    google_lab,
    integration_catalog,
    preview,
    retail_lab,
    studio_calendar_fixture,
    studio_crm_note_fixture,
    studio_drive_fixture,
    studio_file_write_fixture,
    studio_gmail_draft_fixture,
    studio_notion_fixture,
    studio_notion_mutations,
    studio_slack_draft_fixture,
)

GOOGLE = dict(zip(
    ("Calendar", "Sheets", "Gmail", "Docs", "Drive", "Tasks", "Meet", "Slides"),
    ("google-calendar", "google-sheets", "gmail", "google-docs", "google-drive", "google-tasks",
     "google-meet", "google-slides"),
    strict=True,
))

LEGACY_VOICE = {
    "calendar": ("availability", "meeting"),
    "gmail": ("email",),
    "microsoft": ("availability", "meeting", "email"),
    "hubspot": ("contact",),
}
COMMERCE_TARGET = {
    "quote": "Comercio (trabajo local y documentos)", "price": "Comercio (SKU)",
    "stock": "Comercio (SKU)", "availability": "Agenda seleccionada",
    "meeting_create": "Agenda seleccionada", "meeting_update": "Cita VOZ", "meeting_cancel": "Cita VOZ",
    "mail": "Buzón y documento VOZ", "contact_find": "Contacto por correo",
    "contact_create": "Contacto por correo", "lead": "Tabla de seguimiento", "status": "Trabajo de la llamada",
}
NOTION = (
    ("search", "Conexión OAuth, título y cursor", "POST /v1/search; Read content", "Lectura existente"),
    ("read", "Página seleccionada; texto hijo directo", "GET /v1/blocks/{page}/children; Read content",
     "Lectura existente"),
    ("append-note", "Página seleccionada; párrafo de hasta 1800 caracteres",
     "PATCH /v1/blocks/{page}/children; Insert content", "Escritura existente; confirmación booleana"),
    ("create-child", "Padre seleccionado; título y párrafo", "POST /v1/pages; Insert content",
     "Revisión y confirmación en copia PostgreSQL; sin transporte proveedor"),
    ("update-title", "Página seleccionada; título", "PATCH /v1/pages/{page}; Update content", "Copia PostgreSQL; proveedor pendiente"),
    ("update-block", "Página y bloque de texto seleccionados", "PATCH /v1/blocks/{block}; Update content",
     "Copia PostgreSQL; proveedor pendiente"),
)


def rows():
    items = []
    app_ids = {entry.id for entry in app_catalog.APPLICATIONS}
    lab_ids = set(integration_catalog.ENTRIES)
    upcoming = {row[0] for row in integration_catalog.UPCOMING}
    for connector in sorted(app_ids | lab_ids | upcoming):
        if connector in app_ids:
            entry = next(app for app in app_catalog.APPLICATIONS if app.id == connector)
            items.append((connector, "Apps", "listing", entry.requirement or entry.capability,
                          "Registro de producto; no acredita operaciones"))
        if connector in lab_ids:
            entry = integration_catalog.ENTRIES[connector]
            for operation in integration_catalog.operations(entry):
                items.append((connector, "Asignación Composer", operation["id"], entry.resource,
                              f"{operation['type']}; asignación guardada como borrador"))
        elif connector in upcoming:
            items.append((connector, "Catálogo", "listing", "Sin asignación publicada", "Anunciado"))
    for operation, (provider, label, target, scope) in google_lab.TOOLS.items():
        status = "Consulta" if operation in google_lab.READS else "Revisión antes de ejecutar"
        items.append((GOOGLE[provider], "Lab Google", operation, f"{target}: {label}",
                      f"{status}; scope {scope}"))
    for provider, operations in sorted(LEGACY_VOICE.items()):
        for operation in operations:
            status = "Consulta" if operation == "availability" else "Borrador para aprobación del propietario"
            items.append((provider, "Voz /request", operation, "Conexión del workspace", status))
    for operation in commerce_voice.TOOLS:
        items.append(("commerce", "Voz comercial", operation, COMMERCE_TARGET[operation],
                      "Por política comercial y receta; mutaciones en flujo de revisión"))
    for provider in get_args(b2b_lab.Provider):
        items.extend([
            (provider.lower(), "Lab B2B", "read", "Inventario exacto del workspace", "Simulación/sandbox"),
            (provider.lower(), "Lab B2B", "prepare", "Recibo de lectura del caso", "Borrador local"),
        ])
    items.append(("slack", "Lab B2B", "approve", "Canal del borrador", "Aprobación local sin publicar"))
    for provider in get_args(crm_lab.Provider):
        connector = provider.lower().replace(" ", "-")
        items.append((connector, "Lab CRM", "read", "Referencia del caso y recurso configurado",
                      "Fixture o lectura sandbox"))
        for target, proposal in crm_lab.CHANGES[provider]:
            items.append((connector, "Lab CRM", "prepare", target, proposal.rstrip(".") + "; borrador local"))
    for provider in get_args(retail_lab.Provider):
        connector = provider.lower()
        items.append((connector, "Lab retail", "read", "Caso y cuenta de prueba",
                      "Fixture o sandbox con inventario vinculado"))
        items.append((connector, "Lab retail", "prepare", "Caso del recibo",
                      retail_lab.PROPOSALS[provider] + " Borrador local"))
    for operation, target, api, status in NOTION:
        items.append(("notion", "Notion web/fixture", operation, target, f"{api}; {status}"))
    items.extend((
        ("gmail", "Correo Ajustes", "review-legacy-mail", "Titular, conexión y mensaje exactos",
         "Comprobante con revisión y vencimiento; un destinatario y texto literal"),
        ("microsoft", "Correo Ajustes", "review-legacy-mail", "Titular, conexión y mensaje exactos",
         "Mail.Send y comprobante separado; 202 acredita aceptación, sin prueba de entrega"),
        ("microsoft", "Graph comercial", "review-mail-send", "Cuenta Entra y receta; destinatario, texto y documentos exactos",
         "Mail.Send para despacho; Mail.Read para conciliación; digest y vencimiento por ejecución"),
        ("gmail", "Verificación Ajustes", "verify-thread", "Hilo y mensaje sintético exactos con alcance vigente",
         "Solo lectura y metadata mínima; verificación ligada al permiso y al destino"),
        ("slack", "Verificación Ajustes", "verify-channel", "Canal fijado, público, no compartido y con membresía",
         "GET conversations.info con channels:read; no enumera canales ni usuarios"),
        ("google-calendar", "Calendar Ajustes", "configure-capabilities", "Conexión exacta del workspace",
         "Disponibilidad y propuesta de cita se muestran según scopes efectivos; publicación separada"),
        ("google-calendar", "Calendar Ajustes", "approve-event", "Solicitud vigente del propietario; calendario autorizado",
         "Revalida escritura; invitación con comprobante de elección explícita ligado a solicitud y revisión"),
        ("google-calendar", "Voz en Preview", preview.TOOL, "Calendario vinculado, intervalo RFC3339",
         "Solo lectura; permiso de disponibilidad"),
        ("outlook-calendar", "Graph comercial", "list-calendars", "/me/calendars; id, name, canEdit",
         "Lectura Calendars.ReadBasic; política piloto"),
        ("onedrive", "Graph comercial", "list-items", "Cuenta, drive e item exactos; hasta 250 hijos",
         "El código usa Files.ReadWrite; permiso mínimo de lectura por validar"),
        ("onedrive", "Graph comercial", "create-file", "Carpeta y nombre exactos; conflicto falla",
         "Trabajo comercial; Files.ReadWrite"),
        ("excel", "Graph comercial", "list-tables-columns", "Cuenta de trabajo, drive y libro; tabla para columnas",
         "El código usa Files.ReadWrite; libro personal excluido"),
        ("excel", "Graph comercial", "create-lead-row", "Libro, tabla y columnas de seguimiento configuradas",
         "Trabajo comercial con revisión; Files.ReadWrite"),
        ("word", "Graph comercial", "generate-docx", "Plantilla fijada y campos permitidos; carpeta OneDrive",
         "Generación local y guardado bajo piloto comercial"),
        ("servicedesk", "Voz en Preview", "get_ticket_status", "Número y solicitante en portal vinculado",
         "Consulta acotada; SDPOnDemand.requests.READ"),
        ("servicedesk", "Voz en Preview", "create_ticket", "Título, resumen y prioridad permitida",
         "Confirmación y conciliación; SDPOnDemand.requests.CREATE"),
    ))
    for connector, router in (
        ("google-calendar", studio_calendar_fixture.router),
        ("google-drive", studio_drive_fixture.router),
        ("google-drive", studio_file_write_fixture.router),
        ("notion", studio_notion_fixture.router),
        ("notion", studio_notion_mutations.router),
        ("zendesk", studio_crm_note_fixture.router),
        ("hubspot", studio_crm_note_fixture.router),
        ("woocommerce", studio_crm_note_fixture.router),
        ("shopify", studio_crm_note_fixture.router),
        ("gmail", studio_gmail_draft_fixture.router),
        ("slack", studio_slack_draft_fixture.router),
    ):
        for route in router.routes:
            suffix = route.path.removeprefix(router.prefix)
            target = connector
            if suffix.startswith("/sheets"):
                target = "google-sheets"
            elif suffix == "/diffs":
                target = "google-docs"
            path = route.path.removeprefix("/api/v1/studio/fixtures").replace("{provider}", connector)
            if connector in {"woocommerce", "shopify"}:
                scope = "Tienda y pedido concedidos, SKU exacto cuando se indica"
                phase = {
                    "/search": "read · filtro de recursos", "/choose": "read · selección",
                    "/review": "draft · revisión", "/reviews/{operation}": "read · recibo mínimo",
                    "/reviews/{operation}/cancel": "draft · cancelación",
                    "/reviews/{operation}/confirm": ("fixture-write · nota privada simulada" if connector == "woocommerce"
                                                     else "draft · persistencia local sin mutación GraphQL"),
                }[suffix]
                items.append((target, "Fixture Composer", f"{','.join(sorted(route.methods))} {path}", scope, phase))
                continue
            items.append((target, "Fixture Composer", f"{','.join(sorted(route.methods))} {path}",
                          "Recurso sintético vinculado al espacio", "Solo fixture; flags OFF por defecto"))
    items.append(("gmail", "Fixture Composer", "attach-fixture",
                  "Actor, destinatario y archivo sintético previamente autorizados",
                  "Adjunto a revisión de borrador local; nombre, MIME, tamaño y SHA-256"))
    items.append(("gmail", "Entrega Composer", "send", "Conexión y destinatario fijados por espacio y actor",
                  "gmail.send; revisión explícita, acuse persistido y sin reenvío"))
    items.append(("slack", "Entrega Composer", "publish", "Conexión, equipo y canal fijados por espacio y actor",
                  "chat:write; revisión explícita, acuse persistido y sin reenvío"))
    items.extend((
        ("google-calendar", "Contrato fixture Google", "reschedule-event", "Evento privado del caso; inicio y fin",
         "PATCH con If-Match y sendUpdates=none"),
        ("google-drive", "Contrato fixture Google", "rename-file", "Archivo elegido y permiso de renombre separado",
         "PATCH solo name; drive.file"),
        ("google-docs", "Contrato fixture Google", "replace-line", "Documento y línea elegidos",
         "batchUpdate con requiredRevisionId y offsets UTF-16; drive.file"),
        ("google-sheets", "Contrato fixture Google", "edit-range", "Libro, pestaña y celdas concedidas",
         "values.batchUpdate con RAW y celdas exactas; drive.file"),
    ))
    return sorted(items)


GATES = {
    "Verificación Ajustes": "Recurso exacto del workspace; permiso local de lectura",
    "Correo Ajustes": "Titular, concesión de envío vigente y revisión explícita",
    "Calendar Ajustes": "Actor autenticado; grants efectivos y aprobación explícita",
    "Contrato fixture Google": "Laboratorio y autorización de recurso; proveedor externo pendiente",
    "Apps": "Registro del producto",
    "Catálogo": "Registro anunciado",
    "Asignación Composer": "Recurso y recibo de verificación",
    "Lab Google": "Configuración de lab, consentimiento y modo",
    "Voz /request": "Credencial de herramienta, conexión y política del agente",
    "Voz comercial": "MICROSOFT_COMMERCE_ENABLED y política de piloto",
    "Graph comercial": "MICROSOFT_COMMERCE_ENABLED y política de piloto",
    "Lab B2B": "STUDIO_B2B_LAB y aceptación",
    "Lab CRM": "STUDIO_CRM_LAB y aceptación",
    "Lab retail": "STUDIO_RETAIL_LAB y aceptación",
    "Notion web/fixture": "Conexión/configuración web o flags de fixture",
    "Voz en Preview": "Opcional por sesión y capacidad autorizada",
}


def gate(row):
    connector, surface, operation, *_ = row
    if surface == "Entrega Composer":
        return "STUDIO_COMPOSER_DELIVERY (OFF) + permiso específico, conexión y scope mínimo"
    if surface == "Notion web/fixture" and operation in {"create-child", "update-title", "update-block"}:
        return "STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso"
    if surface != "Fixture Composer":
        return GATES[surface]
    if connector == "notion":
        if "/mutations/" in operation:
            return "STUDIO_NOTION_FIXTURE + STUDIO_NOTION_FIXTURE_WRITE y permiso"
        return "STUDIO_NOTION_FIXTURE"
    if connector in {"zendesk", "hubspot", "woocommerce", "shopify"}:
        flag = f"STUDIO_{connector.upper()}_FIXTURE"
        if operation.endswith(("/review", "/confirm")):
            return f"{flag} + {flag}_NOTE y permiso"
        return f"{flag} y permiso del actor"
    if connector == "gmail":
        if operation == "attach-fixture":
            return "STUDIO_GMAIL_DRAFT_FIXTURE + STUDIO_GMAIL_DRAFT_FIXTURE_ATTACH y permiso por actor y destinatario"
        if operation == "send":
            return "Capacidad ausente"
        if operation.endswith("/confirm"):
            return "STUDIO_GMAIL_DRAFT_FIXTURE + STUDIO_GMAIL_DRAFT_FIXTURE_SAVE y permiso de destinatario"
        return "STUDIO_GMAIL_DRAFT_FIXTURE y actor autorizado"
    if connector == "slack":
        if operation == "publish":
            return "Capacidad ausente"
        if operation.endswith("/confirm"):
            return "STUDIO_SLACK_DRAFT_FIXTURE + STUDIO_SLACK_DRAFT_FIXTURE_SAVE y permiso del canal"
        return "STUDIO_SLACK_DRAFT_FIXTURE y actor autorizado"
    if connector == "google-calendar":
        return "STUDIO_CALENDAR_FIXTURE"
    if "/file-writes/" in operation:
        return "STUDIO_DRIVE_FIXTURE + STUDIO_DRIVE_FIXTURE_FILE_WRITE y permiso"
    if "fixture-confirm" in operation or "fixture-receipts" in operation:
        return "STUDIO_DRIVE_FIXTURE + STUDIO_DRIVE_FIXTURE_SHEET_CONFIRM"
    return "STUDIO_DRIVE_FIXTURE"


def evidence(row):
    connector, surface, operation, *_ = row
    if surface == "Entrega Composer":
        return "Ruta de entrega y HTTP interceptados en PostgreSQL; canario real pendiente"
    if connector in {"hubspot", "zendesk"} and surface == "Lab B2B" and operation in {"read", "prepare"}:
        return "PostgreSQL y HTTP interceptado; recurso exacto, rol y borrador sin escritura"
    if (connector, surface, operation) == ("hubspot", "Voz /request", "contact"):
        return "PostgreSQL y voz sintética; propuesta, permiso separado y descarte sin tráfico"
    if (connector, surface, operation) == ("commerce", "Voz comercial", "status"):
        return "PostgreSQL y voz sintética; resultado de conversación y receta publicada exactas"
    if surface == "Lab Google" and operation in {"availability", "tasks-read"}:
        return "PostgreSQL y transporte interceptado; ventana o lista fijadas, scope de lectura"
    if surface == "Correo Ajustes" or operation == "review-mail-send":
        return "PostgreSQL y fakes HTTP; revisión, acuse incierto y ningún segundo envío"
    if surface == "Verificación Ajustes":
        return "PostgreSQL y HTTP interceptado; recursos ajenos y revocación rechazados"
    if surface == "Calendar Ajustes":
        if operation == "approve-event":
            return "PostgreSQL y Chromium; compatibilidad antigua y comprobante nuevo sin egress"
        return "PostgreSQL y contrato interceptado de Calendar"
    if (surface == "Lab CRM" and connector in {"salesforce", "pipedrive", "intercom", "freshdesk"}
            and operation in {"read", "prepare"}):
        return "PostgreSQL y HTTP interceptado; recurso fijado, grant vigente, borrador local"
    if surface == "Lab CRM" and connector in {"quickbooks-online", "telegram"} and operation in {"read", "prepare"}:
        return "PostgreSQL e interceptación; objeto y permiso exactos, propuesta local sin efecto"
    if connector == "gmail" and surface == "Lab Google" and operation in {"draft", "followup", "mail_thread"}:
        return "PostgreSQL y HTTP interceptado; grant vigente y comprobante ligado al buzón o hilo exacto"
    if surface == "Lab CRM" and connector in {"calendly", "docusign", "zoom"} and operation in {"read", "prepare"}:
        return "PostgreSQL y HTTP interceptado; recurso y grant exactos, borrador local sin efecto"
    if (connector, surface, operation) == ("google-meet", "Lab Google", "meet-create"):
        return "PostgreSQL y HTTP interceptado; grant efectivo, espacio y enlace exactos sin invitados ni segundo intento"
    if (connector, surface, operation) == ("google-drive", "Lab Google", "create"):
        return "PostgreSQL y HTTP interceptado; permiso efectivo por archivo y recuperación sin reenvío"
    if connector == "google-calendar" and surface == "Lab Google" and operation in {"book", "cleanup"}:
        return "PostgreSQL y HTTP interceptado; cita privada exacta y limpieza condicional sin invitaciones"
    if surface == "Lab CRM" and connector == "woocommerce" and operation in {"read", "prepare"}:
        return "PostgreSQL y HTTP interceptado; pedido y SKU exactos, propuesta de incidencia sin cambios externos"
    if surface == "Lab CRM" and connector == "airtable" and operation in {"read", "prepare"}:
        return "PostgreSQL y HTTP interceptado; inventario y solicitud exactos, dos propuestas locales revocables"
    if (connector, surface, operation) == ("microsoft", "Voz /request", "meeting"):
        return "PostgreSQL y voz sintética; permiso de escritura, invitación explícita y acuse incierto sin duplicación"
    if surface == "Lab CRM" and connector in {"asana", "linear"} and operation in {"read", "prepare"}:
        return "PostgreSQL y HTTP interceptado; identidad exacta, scope de lectura y borrador local"
    if (connector, surface, operation) == ("notion", "Lab CRM", "prepare"):
        return "PostgreSQL y HTTP interceptado; borradores locales, página vigente, denegación al revocar"
    if (connector, surface, operation) == ("commerce", "Voz comercial", "quote"):
        return "PostgreSQL y voz sintética; documentos exactos de la conversación y descarte antes del correo"
    if (connector, surface, operation) == ("commerce", "Voz comercial", "meeting_create"):
        return "PostgreSQL y voz sintética; revisión del titular, invitación opcional, lectura exacta y no reenvío"
    if connector == "commerce" and surface == "Voz comercial" and operation in {"meeting_update", "meeting_cancel"}:
        return "PostgreSQL y voz sintética; cita de la conversación, cambio autorizado y cancelación conciliada sin repetición"
    if (connector, surface, operation) == ("commerce", "Voz comercial", "mail"):
        return "PostgreSQL y voz sintética; adjunto de la misma conversación, revisión del titular, sin envío"
    if (connector, surface, operation) == ("google-slides", "Lab Google", "slide"):
        return "PostgreSQL y HTTP interceptado; revisión y reconciliación de diapositiva y cuadro exactos sin reenvío"
    if surface == "Lab Google" and operation in {"note", "row"}:
        return "PostgreSQL y HTTP interceptado; revisión exacta y acuse ambiguo sin replay"
    if (connector, surface, operation) == ("notion", "Lab CRM", "read"):
        return "PostgreSQL; HTTP 2026-03-11 interceptado, hasta cuatro lotes directos y cita ligada al grant"
    if surface == "Graph comercial" and (connector, operation) in {("word", "generate-docx"), ("onedrive", "create-file")}:
        return "PostgreSQL y Graph interceptado; plantilla fijada, carpeta y bytes exactos, sin reenvío de archivo"
    if (connector, surface, operation) == ("excel", "Graph comercial", "create-lead-row"):
        return "PostgreSQL y Graph interceptado; cuadro exacto, texto literal y recibo con los cuatro campos"
    if surface == "Graph comercial" and operation in {"list-items", "list-tables-columns"}:
        return "PostgreSQL y Graph interceptado; colección exacta y solo cabecera para Excel"
    if (connector, surface, operation) == ("outlook-calendar", "Graph comercial", "list-calendars"):
        return "PostgreSQL; respuesta de Graph y renovación de Entra interceptadas"
    if connector == "commerce" and surface == "Voz comercial" and operation in {"contact_create", "lead"}:
        return "PostgreSQL y voz sintética; aprobación pendiente, revocación y cancelación sin tráfico"
    if connector == "commerce" and surface == "Voz comercial" and operation in {"availability", "contact_find", "price", "stock"}:
        return "PostgreSQL y voz sintética; receta publicada, lectura exacta y revocación sin tráfico"
    if (connector, surface, operation) == ("microsoft", "Voz /request", "email"):
        return "PostgreSQL y voz sintética; credencial del workspace, revisión exacta, Graph interceptado y acuse incierto sin reenvío"
    if (connector, surface, operation) == ("microsoft", "Voz /request", "availability"):
        return "PostgreSQL y voz sintética; calendario principal, permiso y proyección mínima"
    if connector == "slack" and surface == "Lab B2B" and operation in {"read", "prepare", "approve"}:
        return "PostgreSQL y transporte interceptado; caso fijado, aprobación local sin publicar"
    if connector == "shopify" and surface == "Lab retail" and operation in {"read", "prepare"}:
        return "PostgreSQL y GraphQL interceptado; pedido de prueba exacto y borrador local"
    if connector == "calendar" and surface == "Voz /request":
        return "PostgreSQL; política publicada, FreeBusy y solicitud de aprobación probados"
    if surface == "Lab Google" and operation in {"read-doc", "read-row", "find"}:
        return "PostgreSQL y transporte interceptado; recurso fijado, drive.file y recibo de lectura"
    if surface == "Contrato fixture Google":
        if connector in {"google-docs", "google-drive"}:
            return "PostgreSQL, HTTP ficticio y Composer Chromium"
        if connector == "google-sheets":
            return "PostgreSQL, HTTP ficticio RAW y Composer Chromium; control STUDIO_DRIVE_FIXTURE_SHEET_UI_SAVE"
        return "PostgreSQL y PATCH interceptado; reagendamiento simulado en Composer Chromium"
    if connector in {"woocommerce", "shopify"} and surface == "Fixture Composer":
        return "PostgreSQL, Composer Chromium y cero egress en el fixture"
    if connector in {"zendesk", "hubspot"} and surface == "Fixture Composer":
        if operation.endswith("/cancel"):
            return "API PostgreSQL desechable; cancelación sin efecto"
        return "API PostgreSQL; Composer Chromium"
    if connector == "gmail" and surface == "Fixture Composer":
        if operation == "send":
            return "POST de prueba devuelve 404; no hay transporte"
        return "API PostgreSQL y Composer Chromium"
    if connector == "slack" and surface == "Fixture Composer":
        if operation == "publish":
            return "POST de prueba devuelve 404; el ejecutor legado rechaza el borrador"
        if operation.endswith("/cancel"):
            return "API PostgreSQL; cancelación sin efecto"
        return "API PostgreSQL y Composer Chromium"
    if connector != "notion":
        return "Consultar suites y recibos del conector"
    if surface == "Fixture Composer":
        if operation.endswith("/copy/view"):
            return "API PostgreSQL desechable"
        return "API PostgreSQL y recorrido Chromium"
    if surface == "Notion web/fixture":
        if operation == "append-note":
            return "PostgreSQL y PATCH 2026-03-11 interceptado; selección y conexión revalidadas antes del claim"
        if operation in {"create-child", "update-title", "update-block"}:
            return "Copia PostgreSQL y recorrido Chromium; proveedor pendiente"
        if operation in {"search", "read"}:
            return "Contrato 2026-03-11 con HTTP ficticio y Ajustes Chromium; staging pendiente"
        return "Contrato 2026-03-11 con HTTP ficticio; proveedor real pendiente"
    return "Registro de la superficie"


def markdown():
    entries = rows()
    counts = Counter(row[1] for row in entries)
    breakdown = ", ".join(f"{surface} ({count})" for surface, count in sorted(counts.items()))
    header = (
        "# Inventario de operaciones por superficie\n\n"
        "Versión 1. Generado con `python -m voz.connector_inventory` desde `backend`. "
        "Cada fila representa un registro, un despacho o un hueco identificado. "
        "Una capacidad puede aparecer en varias superficies. Las filas cuentan entradas de inventario. "
        "La aceptación local, la aceptación con proveedor y las implementaciones únicas tienen denominadores propios.\n\n"
        f"Entradas por superficie ({len(entries)} en total): {breakdown}.\n\n"
        "## Inventario reproducible\n\n"
        "| Conector | Superficie | Operación | Destino | Estado en el código | Puerta | Evidencia |\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n"
    )
    return header + "".join("| " + " | ".join(cell.replace("|", "\\|") for cell in (*row, gate(row), evidence(row))) + " |\n" for row in entries)


if __name__ == "__main__":
    print(markdown(), end="")
