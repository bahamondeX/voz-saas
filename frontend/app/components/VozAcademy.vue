<script setup lang="ts">
defineEmits<{ documents: [] }>();
const search = ref('');
const guides = [
  { title: 'Preparar una cotización Word', requirements: 'Cuenta VOZ y precios definidos por tu negocio.',
    steps: ['Abre Documentos y elige Cotización Word.', 'Completa cliente, conceptos, cantidades, precios en PEN y la política de impuestos.', 'Elige una plantilla, genera el borrador, revisa los totales y descarga el DOCX.'],
    example: 'Prueba dos unidades de un servicio y comprueba el subtotal, impuesto y total.',
    test: 'Abre el DOCX en Word y confirma los importes y la marca de borrador.',
    fix: 'Si falta un marcador, revisa la lista de variables o usa la plantilla inicial.' },
  { title: 'Preparar una presentación PowerPoint', requirements: 'Cuenta VOZ y datos de la propuesta.',
    steps: ['Escribe el negocio, el cliente, los servicios, la propuesta y los próximos pasos.', 'Usa la plantilla inicial o un PPTX propio con los marcadores indicados.', 'Genera y descarga el borrador editable.'],
    example: 'Describe un servicio, el resultado propuesto y el siguiente contacto con el cliente.',
    test: 'Abre el PPTX y edita un cuadro de texto para comprobar la plantilla.',
    fix: 'Si PowerPoint no abre la plantilla, guarda una copia .pptx sin macros, objetos ni enlaces externos.' },
  { title: 'Conectar Microsoft', requirements: 'Acceso de propietario a VOZ y una cuenta Microsoft propia.',
    steps: ['En Herramientas, vincula la identidad Microsoft.', 'Comprueba el correo y la organización que muestra VOZ.', 'Autoriza archivos, correo, agenda o contactos según el objetivo que elegiste.'],
    example: 'Vincula tu cuenta de ventas y autoriza Archivos y Correo para cotizar.',
    test: 'Comprueba que puedes abrir tu OneDrive desde el selector de recursos.',
    fix: 'Si Microsoft pide aprobación del administrador, solicita el consentimiento en tu organización y vuelve a conectar.' },
  { title: 'Preparar la tabla de Excel', requirements: 'Un archivo .xlsx en OneDrive para empresas o una biblioteca de SharePoint autorizada.',
    steps: ['Crea una tabla con encabezados y un SKU único por fila.', 'Guarda el precio en PEN con hasta dos decimales. Para stock, agrega cantidad entera y fecha como texto AAAA-MM-DD.', 'Elige el libro y la tabla en la receta. Mapea los encabezados.'],
    example: 'SKU = SERV-01, Precio = 120.50, Stock = 8, Actualizado = 2026-11-25.',
    test: 'Prueba la consulta de SKU y comprueba precio, fuente y fecha del stock.',
    fix: 'Una cuenta personal puede importar un archivo CSV para precios. Actualízalo explícitamente cuando cambie el catálogo.' },
  { title: 'Cargar una plantilla Word', requirements: 'Un archivo .docx de tu negocio y una carpeta de destino autorizada.',
    steps: ['En Word, agrega cada variable sin cambiar su formato dentro del marcador.', 'Usa cliente, fecha, referencia, detalle, subtotal, impuesto y total, cada uno entre dobles llaves.', 'Sube la plantilla a OneDrive y selecciónala en la receta.'],
    example: 'Escribe {{cliente}} y {{total}} en el cuerpo o en celdas de una tabla simple.',
    test: 'Descarga la vista previa DOCX y ábrela en Word para revisar diseño y variables.',
    fix: 'Si falta una variable, vuelve a escribir el marcador completo con el mismo estilo y revisa que no tenga espacios.' },
  { title: 'Generar y aprobar una cotización', requirements: 'Catálogo, plantilla, carpeta, correo y política tributaria confirmados.',
    steps: ['Prueba una cotización con un SKU de ejemplo.', 'Publica la versión cuando el resultado coincida.', 'En Ejecuciones, abre la solicitud real y revisa destinatario, importes y archivos antes de aprobar.'],
    example: 'Dos unidades de SERV-01 se calculan con el precio y la política que configuraste.',
    test: 'Comprueba el estado de verificación del envío y el seguimiento en Contactos.',
    fix: 'Si el envío queda incierto, usa Verificar efecto y revisa Elementos enviados con la referencia VOZ.' },
  { title: 'Configurar la agenda', requirements: 'Permisos de Outlook Calendar y un calendario elegido.',
    steps: ['Autoriza la consulta y selecciona el calendario.', 'Configura días, horas, duración máxima y aviso mínimo en horario de Lima.', 'Para citas sin aprobación individual, indica correos preautorizados y concede escritura.'],
    example: 'Lunes a viernes de 09:00 a 18:00, hasta 60 minutos y 2 horas de aviso.',
    test: 'Consulta un intervalo ocupado y uno libre antes de usar la agenda.',
    fix: 'Si el evento ya existe en el calendario, elige otro horario. Los cambios y cancelaciones requieren aprobación.' },
  { title: 'Crear y activar una receta', requirements: 'Una cuenta Microsoft vinculada y el asistente publicado en VOZ.',
    steps: ['Elige Cotización comercial y selecciona los recursos.', 'Revisa los bloques, vincula las columnas y guarda una versión.', 'Prueba con datos de ejemplo, publica la versión y actívala para el asistente.'],
    example: 'Solicitud de llamada, búsqueda de precio, cotización, aprobación, correo y seguimiento.',
    test: 'Lee una ejecución de prueba antes de activar y comprueba qué versión está activa.',
    fix: 'Para recuperar una versión publicada, selecciónala en el historial y vuelve a activarla.' },
  { title: 'Recuperar una conexión vencida', requirements: 'Acceso a la misma cuenta y organización Microsoft.',
    steps: ['Abre la cuenta en Herramientas y selecciona Reconectar.', 'Concede los permisos requeridos.', 'Abre la ejecución en espera y selecciona Reanudar si está disponible.'],
    example: 'Después de un cambio de políticas de tu organización, renueva la conexión de la cuenta de ventas.',
    test: 'Ejecuta una lectura y comprueba que vuelve a obtener datos.',
    fix: 'Si eliges otra organización, vincúlala como cuenta adicional y crea una versión que use sus recursos.' },
  { title: 'Entender el consumo', requirements: 'Acceso a Uso y plan y al historial de ejecuciones.',
    steps: ['Consulta saldo y recargas en Uso y plan.', 'Abre Ejecuciones para revisar si un trabajo está pendiente, aprobado o finalizado.', 'Consulta al administrador de VOZ por el límite del espacio y las acciones habilitadas.'],
    example: 'Un trabajo pendiente puede mantener una reserva si tu espacio tiene un cargo por acciones.',
    test: 'Verifica que un reintento de la misma solicitud muestra la referencia original.',
    fix: 'Si se agota el saldo, el asistente puede tomar un mensaje. Recarga el espacio antes de pedir otra cotización.' },
];
const filteredGuides = computed(() => guides.filter(guide => [guide.title, guide.requirements, ...guide.steps].join(' ').toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g, '').includes(search.value.trim().toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g, ''))));
</script>

<template>
  <div class="academy-guides">
    <section class="card form-card">
      <h3>Prepara tus archivos</h3>
      <p>Descarga plantillas Word y PowerPoint, un catálogo con precios y stock, y un libro de seguimiento. Los XLSX incluyen tablas mapeables. El kit también incluye CSV para importación.</p>
      <div class="inline-actions">
        <button class="button primary" @click="$emit('documents')">Abrir laboratorio</button>
        <a href="/api/v1/commerce/starter-kit" class="button outline" download>Descargar kit de ejemplo</a>
      </div>
      <p>Reemplaza los datos ilustrativos con información de tu negocio.</p>
    </section>
    <label class="field"><span>Buscar una guía</span><input v-model="search" type="search" placeholder="Word, Excel, permisos, aprobación…" /></label>
    <p v-if="!filteredGuides.length" role="status">No encontramos una guía con ese término. Prueba con documento, conexión o calendario.</p>
    <details v-for="guide in filteredGuides" :key="guide.title" class="card form-card">
      <summary><strong>{{ guide.title }}</strong><small> 3–5 min</small></summary>
      <p><b>Requisitos.</b> {{ guide.requirements }}</p>
      <ol><li v-for="step in guide.steps" :key="step">{{ step }}</li></ol>
      <p><b>Ejemplo.</b> {{ guide.example }}</p>
      <p><b>Prueba.</b> {{ guide.test }}</p>
      <p><b>Si algo falla.</b> {{ guide.fix }}</p>
    </details>
  </div>
</template>

<style scoped>
.academy-guides { display: grid; gap: 12px; }
summary { cursor: pointer; }
summary small { color: var(--muted); }
details p, details li { font-size: 16px; line-height: 1.6; }
details p { margin-top: 11px; }
details ol { padding-left: 23px; }
</style>
