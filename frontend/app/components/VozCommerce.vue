<script setup lang="ts">
import { api } from '../composables/useApi';

type Account = { id: string; label: string; tenant_id: string; status: string; personal: boolean; capabilities: string[] };
type Item = { id: string; name: string; folder?: boolean; writable?: boolean };
type FileRef = { drive: string; item: string };
type PriceTable = FileRef & { table: string; sku: string; price: string; stock?: string; updated?: string };
type LeadTable = FileRef & { table: string; key: string; name: string; email: string; reason: string };
type Agenda = { calendar: string; weekdays: number[]; opens: number; closes: number; min_notice_hours: number; max_minutes: number; preauthorized: string[] };
type Snapshot = { updated: string; rows: { sku: string; price: string; stock: number | null }[] };
type RecipeConfig = {
  title: string; account_id: string; prices: PriceTable | null; snapshot: Snapshot | null;
  leads: LeadTable | null; template: FileRef; folder: FileRef;
  tax_bps: number; tax_mode: 'included' | 'added'; agenda: Agenda | null;
  contacts: 'off' | 'read' | 'write'; mail_subject: string; mail_body: string;
  voice_tools: string[]; max_quote_total?: string;
};
type Recipe = { id: string; status: string; created: number; config: RecipeConfig };
type Job = {
  id: string; recipe_id: string; kind: string; status: string; error?: string; duration: number; test: boolean;
  action: { email?: string; name?: string; title?: string; sku?: string; start?: string; end?: string; appointment_id?: string; notes?: string; reason?: string; subject?: string; message?: string; document_job?: string; formats?: string[] };
  meetingReviewRequired?: boolean;
  result: {
    quote?: { total: string; subtotal: string; tax: string; rows: { sku: string; quantity: number; line: string }[] };
    catalog?: { price: string; stock?: number; updated?: string; source: string };
    availability?: { available: boolean }; mail?: { status: string };
    follow_up?: { id: string }; excel?: { reference: string };
    docx?: { url?: string }; pdf?: { url?: string }; preview?: string;
    contacts?: { id: string; name: string }[]; appointment?: { status: string };
  };
  has_docx: boolean; has_pdf: boolean; reconcilable: boolean;
};
type MailReview = {
  recipient: string; subject: string; body: string; proof: string;
  attachments: {name: string; mime: string; size: number; sha256: string}[];
};
type MeetingReview = {title: string; recipient: string; start: string; end: string; calendar: string;
  bookProof: string; inviteProof: string};
const meetingReview = ref<{job: string; review: MeetingReview}>();
const mailReview = ref<{job: string; review: MailReview}>();
type State = { enabled: boolean; blocked_reason?: string; accounts: Account[]; recipes: Recipe[]; active_recipe?: string; agent_ready: boolean };

const tools = [
  ['quote', 'Cotización comercial', 'Calcula importes y prepara Word, PDF y correo para tu revisión.', 'Archivos y correo'],
  ['mail', 'Correo de Outlook con adjuntos', 'Prepara un correo con documentos de una cotización anterior.', 'Correo y documentos de la misma conexión'],
  ['price', 'Precio por SKU', 'Consulta el precio de un producto en PEN.', 'Catálogo de Excel o importación'],
  ['stock', 'Disponibilidad de stock', 'Consulta la cantidad y fecha de actualización.', 'Columnas de stock y fecha'],
  ['availability', 'Disponibilidad de agenda', 'Revisa si un intervalo está libre.', 'Lectura del calendario elegido'],
  ['meeting_create', 'Crear una cita', 'Prepara una invitación dentro del horario permitido.', 'Escritura del calendario elegido'],
  ['meeting_update', 'Modificar una cita', 'Cambia el horario de una cita creada desde VOZ.', 'Escritura del calendario elegido'],
  ['meeting_cancel', 'Cancelar una cita', 'Solicita la cancelación de una cita creada desde VOZ.', 'Escritura del calendario elegido'],
  ['contact_find', 'Buscar prospecto', 'Busca un contacto de Outlook por correo.', 'Lectura de contactos'],
  ['contact_create', 'Registrar prospecto', 'Guarda un contacto de Outlook tras la revisión.', 'Escritura de contactos'],
  ['lead', 'Registrar seguimiento', 'Añade un registro deduplicado a una tabla de Excel.', 'Tabla de seguimiento'],
] as const;
const capabilities = [
  ['files', 'Archivos y Excel'], ['mail', 'Enviar y verificar correo'],
  ['calendar_read', 'Consultar calendario'], ['calendar_write', 'Crear y gestionar citas'],
  ['contacts_read', 'Buscar contactos'], ['contacts_write', 'Registrar contactos'],
] as const;
const statusLabels: Record<string, string> = {
  queued: 'En cola', running: 'En ejecución', approval: 'Pendiente de aprobación', retry: 'En reintento',
  done: 'Completada', connection: 'Conexión pendiente', failed: 'Fallida', uncertain: 'Efecto por verificar',
  expired: 'Vencida', cancelled: 'Descartada', reviewed: 'Revisada por VOZ',
};
const errors: Record<string, string> = {
  reconectar: 'Vuelve a autorizar Microsoft y reanuda la ejecución.',
  permiso_faltante: 'Falta un permiso en la cuenta Microsoft.',
  sku_no_encontrado: 'El SKU no está en el catálogo elegido.',
  graph_429: 'Microsoft limitó temporalmente las solicitudes.',
  personal_excel: 'Excel en vivo requiere una cuenta de trabajo o escuela.',
  plantilla_modificada: 'Vuelve a probar y publicar una versión con la nueva plantilla.',
  efecto_incierto: 'Revisa el proveedor con la referencia de esta ejecución.',
  envio_pendiente_verificacion: 'La referencia aún no aparece en Elementos enviados.',
  horario_ocupado: 'El calendario ya tiene un evento en ese horario.',
};
const tabs = ['Herramientas', 'Documentos', 'Recetas', 'Ejecuciones', 'Academia'] as const;
const tab = ref<typeof tabs[number]>('Herramientas');
const state = ref<State | null>(null);
const jobs = ref<Job[]>([]);
const notice = ref('');
const failure = ref('');
const busy = ref(false);
const accountId = ref('');
const account = computed(() => state.value?.accounts.find(row => row.id === accountId.value));
const selectedScopes = ref<string[]>([]);
const selectedRecipe = ref('');
const recipe = computed(() => state.value?.recipes.find(row => row.id === selectedRecipe.value));
const availableDocuments = computed(() => jobs.value.filter(job => {
  const sourceRecipe = state.value?.recipes.find(row => row.id === job.recipe_id);
  return job.kind === 'quote' && !job.test && (job.has_pdf || job.has_docx) &&
    sourceRecipe?.config.account_id === recipe.value?.config.account_id;
}));
const availableMeetings = computed(() => jobs.value.filter(job =>
  job.kind === 'meeting_create' && job.status === 'done' && job.result.appointment &&
  !jobs.value.some(other => other.kind === 'meeting_cancel' && other.status === 'done' && other.action.appointment_id === job.id),
));

const title = ref('Cotización comercial');
const drive = ref('');
const parent = ref('');
const items = ref<Item[]>([]);
const calendars = ref<Item[]>([]);
const priceTables = ref<Item[]>([]);
const leadTables = ref<Item[]>([]);
const priceColumns = ref<string[]>([]);
const leadColumns = ref<string[]>([]);
const template = ref('');
const folder = ref('');
const priceBook = ref('');
const priceMapping = reactive({ table: '', sku: '', price: '', stock: '', updated: '' });
const leadBook = ref('');
const leadMapping = reactive({ table: '', key: '', name: '', email: '', reason: '' });
const source = ref<'excel' | 'import'>('excel');
const imported = ref<Snapshot | null>(null);
const importDate = ref('');
const taxRate = ref<number | ''>('');
const taxMode = ref<'included' | 'added'>('included');
const maxQuote = ref<number | ''>('');
const voiceTools = ref(['quote']);
const voiceOptions = tools.map(([kind]) => kind);
const contacts = ref<RecipeConfig['contacts']>('off');
const agenda = reactive({ calendar: '', weekdays: [0,1,2,3,4], opens: 9, closes: 18, min_notice_hours: 2, max_minutes: 60 });
const preauthorized = ref('');
const mailSubject = ref('Cotización solicitada');
const mailBody = ref('Adjuntamos la cotización solicitada.');
const actionKind = ref<string>('quote');
const actionTest = ref(true);
const mailFormats = ref(['docx', 'pdf']);
const form = reactive({ document_job: '', mailMessage: '', name: '', email: '', sku: '', quantity: 1, start: '', end: '', title: '', notes: '', appointment_id: '' });
const lines = ref<{ sku: string; quantity: number }[]>([{ sku: '', quantity: 1 }]);

watch(accountId, () => {
  drive.value = parent.value = template.value = folder.value = priceBook.value = leadBook.value = '';
  priceMapping.table = leadMapping.table = agenda.calendar = '';
  items.value = calendars.value = priceTables.value = leadTables.value = [];
  priceColumns.value = leadColumns.value = [];
  selectedScopes.value = [];
  source.value = account.value?.personal ? 'import' : 'excel';
}, { flush: 'sync' });

async function run(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  notice.value = failure.value = '';
  try { await fn(); } catch (error) { failure.value = (error as Error).message; }
  finally { busy.value = false; }
}

async function refresh() {
  const [next, history] = await Promise.all([api<State>('commerce'), api<{jobs: Job[]}>('commerce/jobs')]);
  state.value = next; jobs.value = history.jobs;
  if (!accountId.value) accountId.value = next.accounts.find(row => row.status === 'connected')?.id || '';
  if (!selectedRecipe.value) selectedRecipe.value = next.active_recipe || next.recipes[0]?.id || '';
}

function consent(reconnect = false) {
  return run(async () => {
    const response = await api<{ url: string }>('oauth/microsoft-tools/start', {
      body: reconnect ? { account_id: accountId.value, capabilities: selectedScopes.value } : {},
    });
    location.assign(response.url);
  });
}

function revoke() {
  return run(async () => {
    if (!window.confirm('¿Desconectar esta cuenta y cancelar sus ejecuciones futuras?')) return;
    await api('commerce/accounts/' + accountId.value, { method: 'DELETE' });
    await refresh(); notice.value = 'Credenciales retiradas de VOZ.';
  });
}

function resourcePath(kind: string, data?: Record<string, string>) {
  return 'commerce/accounts/' + accountId.value + '/resources?' + new URLSearchParams({ kind, ...data });
}

async function loadItems() {
  if (!drive.value) drive.value = (await api<{ drive: string }>(resourcePath('drive'))).drive;
  const response = await api<{ items: Item[] }>(resourcePath('items', {
    drive: drive.value, ...(parent.value ? { item: parent.value } : {}),
  }));
  items.value = response.items;
}

async function loadCalendar() {
  calendars.value = (await api<{ items: Item[] }>(resourcePath('calendars'))).items;
}

async function tablesFor(kind: 'price' | 'lead') {
  const book = kind === 'price' ? priceBook.value : leadBook.value;
  const result = await api<{ items: Item[] }>(resourcePath('tables', { drive: drive.value, item: book }));
  if (kind === 'price') {
    priceTables.value = result.items; priceColumns.value = [];
    Object.assign(priceMapping, { table: '', sku: '', price: '', stock: '', updated: '' });
  } else {
    leadTables.value = result.items; leadColumns.value = [];
    Object.assign(leadMapping, { table: '', key: '', name: '', email: '', reason: '' });
  }
}

async function columnsFor(kind: 'price' | 'lead') {
  const item = kind === 'price' ? priceBook.value : leadBook.value;
  const table = kind === 'price' ? priceMapping.table : leadMapping.table;
  const result = await api<{ columns: string[] }>(resourcePath('columns', { drive: drive.value, item, table }));
  if (kind === 'price') {
    Object.assign(priceMapping, { sku: '', price: '', stock: '', updated: '' }); priceColumns.value = result.columns;
  } else {
    Object.assign(leadMapping, { key: '', name: '', email: '', reason: '' }); leadColumns.value = result.columns;
  }
}

function parseImport(event: Event) {
  return run(async () => {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file || file.size > 90_000 || !importDate.value) throw new Error('Elige fecha y CSV de hasta 90 KB.');
    const data = (await file.text()).replace(/^\ufeff/, '').trim().split(/\r?\n/);
    const header = data.shift()?.trim().toLowerCase();
    if (header !== 'sku,precio,stock' || !data.length || data.length > 500) {
      throw new Error('Usa encabezado sku,precio,stock y hasta 500 filas.');
    }
    const rows = data.map(line => {
      const [sku, price, stock, extra] = line.split(',').map(value => value.trim());
      if (!sku || extra !== undefined || !/^\d+(\.\d{1,2})?$/.test(price || '') || stock === undefined ||
          (stock && !/^\d+$/.test(stock))) {
        throw new Error('Revisa el CSV. Usa punto decimal y no incluyas comas en los SKU.');
      }
      return { sku, price: price!, stock: stock ? Number(stock) : null };
    });
    imported.value = { updated: importDate.value + 'T00:00:00-05:00', rows };
    notice.value = rows.length + ' productos importados.';
  });
}

function loadVersion(row: Recipe) {
  const cfg = row.config;
  accountId.value = cfg.account_id;
  title.value = cfg.title; drive.value = cfg.folder.drive; folder.value = cfg.folder.item;
  template.value = cfg.template.item; source.value = cfg.prices ? 'excel' : 'import';
  priceBook.value = cfg.prices?.item || '';
  leadBook.value = cfg.leads?.item || '';
  Object.assign(priceMapping, { table: cfg.prices?.table || '', sku: cfg.prices?.sku || '', price: cfg.prices?.price || '',
    stock: cfg.prices?.stock || '', updated: cfg.prices?.updated || '' });
  Object.assign(leadMapping, { table: cfg.leads?.table || '', key: cfg.leads?.key || '', name: cfg.leads?.name || '',
    email: cfg.leads?.email || '', reason: cfg.leads?.reason || '' });
  imported.value = cfg.snapshot; importDate.value = cfg.snapshot?.updated.slice(0, 10) || '';
  taxRate.value = cfg.tax_bps / 100; taxMode.value = cfg.tax_mode; contacts.value = cfg.contacts;
  maxQuote.value = cfg.max_quote_total ? Number(cfg.max_quote_total) : '';
  voiceTools.value = [...(cfg.voice_tools || ['quote'])];
  mailSubject.value = cfg.mail_subject; mailBody.value = cfg.mail_body;
  Object.assign(agenda, cfg.agenda || { calendar: '', weekdays: [0,1,2,3,4], opens: 9, closes: 18, min_notice_hours: 2, max_minutes: 60 });
  preauthorized.value = cfg.agenda?.preauthorized.join(', ') || '';
}

async function save() {
  if (!accountId.value || !drive.value || !folder.value || !template.value || taxRate.value === '') {
    throw new Error('Selecciona cuenta, unidad, plantilla y carpeta, e indica la tasa aplicada.');
  }
  if (source.value === 'excel' && (!priceBook.value || !priceMapping.table || !priceMapping.sku || !priceMapping.price)) {
    throw new Error('Selecciona el libro y mapea SKU y precio.');
  }
  const newVersion = await api<{ id: string }>('commerce/recipes', { body: {
    title: title.value, account_id: accountId.value,
    folder: { drive: drive.value, item: folder.value },
    template: { drive: drive.value, item: template.value },
    prices: source.value === 'excel' ? {
      drive: drive.value, item: priceBook.value, table: priceMapping.table,
      sku: priceMapping.sku, price: priceMapping.price,
      stock: priceMapping.stock || null, updated: priceMapping.updated || null,
    } : null,
    snapshot: source.value === 'import' ? imported.value : null,
    leads: leadBook.value ? { drive: drive.value, item: leadBook.value, ...leadMapping } : null,
    tax_bps: Math.round(Number(taxRate.value) * 100), tax_mode: taxMode.value,
    agenda: agenda.calendar ? { ...agenda, preauthorized: preauthorized.value.split(',').map(v => v.trim()).filter(Boolean) } : null,
    contacts: contacts.value, mail_subject: mailSubject.value, mail_body: mailBody.value,
    max_quote_total: maxQuote.value === '' ? null : maxQuote.value,
    voice_tools: voiceTools.value,
  } });
  selectedRecipe.value = newVersion.id;
  await refresh(); notice.value = 'Versión guardada como borrador.';
}

function chooseAction(kind: string, test: boolean) {
  actionKind.value = kind;
  actionTest.value = test;
  tab.value = 'Ejecuciones';
}

async function createJob() {
  const kind = actionKind.value;
  let data: Record<string, unknown>;
  if (kind === 'quote') data = { name: form.name, email: form.email, notes: form.notes, lines: lines.value };
  else if (kind === 'mail') data = { email: form.email, document_job: form.document_job, subject: form.title,
    message: form.mailMessage, formats: [...mailFormats.value].sort() };
  else if (kind === 'stock' || kind === 'price') data = { sku: form.sku };
  else if (kind === 'meeting_cancel') data = { appointment_id: form.appointment_id };
  else if (kind.startsWith('meeting_') || kind === 'availability') {
    data = { start: form.start + ':00-05:00', end: form.end + ':00-05:00' };
    if (kind === 'meeting_create') Object.assign(data, { title: form.title, email: form.email });
    if (kind === 'meeting_update') Object.assign(data, { appointment_id: form.appointment_id });
  } else data = { email: form.email, ...(kind !== 'contact_find' ? { name: form.name, reason: form.notes } : {}) };
  const body = { recipe_id: selectedRecipe.value, action: { kind, ...data }, test: actionTest.value };
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(body)));
  const key = 'voz-commercial-request:' + Array.from(new Uint8Array(hash), value => value.toString(16).padStart(2, '0')).join('');
  const id = sessionStorage.getItem(key) || crypto.randomUUID();
  sessionStorage.setItem(key, id);
  await api('commerce/jobs', { body: { ...body, request_id: id } });
  await refresh(); notice.value = 'Ejecución registrada.';
}

function reviewMail(job: Job) {
  return run(async () => {
    mailReview.value = undefined;
    const review = await api<MailReview>('commerce/jobs/' + job.id + '/mail-review');
    mailReview.value = {job: job.id, review};
  });
}

function reviewMeeting(job: Job) {
  return run(async () => {
    meetingReview.value = undefined;
    const review = await api<MeetingReview>('commerce/jobs/' + job.id + '/meeting-review');
    meetingReview.value = {job: job.id, review};
  });
}

function decideMeeting(job: Job, invite: boolean) {
  return run(async () => {
    const selected = meetingReview.value;
    if (!selected || selected.job !== job.id) return;
    const meetingProof = invite ? selected.review.inviteProof : selected.review.bookProof;
    await api('commerce/jobs/' + job.id + '/decision', {body: {decision: 'approve', meetingProof}});
    meetingReview.value = undefined;
    await refresh();
  });
}

function decide(job: Job, decision: string) {
  return run(async () => {
    const review = mailReview.value;
    const proof = decision === 'approve' && review?.job === job.id ? review.review.proof : undefined;
    await api('commerce/jobs/' + job.id + '/decision', { body: { decision, ...(proof ? {mailProof: proof} : {}) } });
    if (review?.job === job.id) mailReview.value = undefined;
    if (meetingReview.value?.job === job.id) meetingReview.value = undefined;
    await refresh();
  });
}

function allowed(kind: string) {
  const cfg = recipe.value?.config;
  if (!state.value?.enabled || !cfg || !state.value.accounts.some(a => a.id === cfg.account_id && a.status === 'connected')) return false;
  if (kind === 'mail') return availableDocuments.value.length > 0;
  if (kind === 'stock') return Boolean(cfg.prices?.stock || cfg.snapshot?.rows.some(row => row.stock !== null));
  if (kind === 'availability' || kind.startsWith('meeting_')) return !!cfg.agenda;
  if (kind === 'contact_find') return cfg.contacts !== 'off';
  if (kind === 'contact_create') return cfg.contacts === 'write';
  if (kind === 'lead') return !!cfg.leads;
  return true;
}

function latest(kind: string) {
  return jobs.value.find(job => job.kind === kind && job.recipe_id === selectedRecipe.value);
}

function titleFor(kind: string) { return tools.find(row => row[0] === kind)?.[1] || kind; }
function errorFor(code: string) { return errors[code] || code.replaceAll('_', ' '); }
function readyTest(row: Recipe) {
  return jobs.value.some(job => job.recipe_id === row.id && job.kind === 'quote' && job.test && job.status === 'done');
}
const route = useRoute();
watch(() => route.query.vista, value => {
  if (value === 'documentos') tab.value = 'Documentos';
  if (value === 'academia') tab.value = 'Academia';
}, { immediate: true });
onMounted(() => run(async () => {
  await refresh();
  if (route.query.microsoft === 'denegado' || route.query.microsoft === 'consentimiento') {
    failure.value = 'Microsoft no concedió el permiso. Si solicita aprobación administrativa, tu organización debe aprobarlo antes de reintentar.';
  }
}));
const polling = ref<ReturnType<typeof setInterval>>();
onMounted(() => {
  polling.value = setInterval(() => {
    if (tab.value === 'Ejecuciones' && !busy.value && jobs.value.some(job => ['queued', 'running', 'retry'].includes(job.status))) {
      void api<{ jobs: Job[] }>('commerce/jobs').then(data => { jobs.value = data.jobs; }).catch(() => {});
    }
  }, 3500);
});
onBeforeUnmount(() => clearInterval(polling.value));
</script>

<template>
  <section class="commerce" :aria-busy="busy">
    <nav class="commerce-tabs" aria-label="Herramientas comerciales">
      <button v-for="name in tabs" :key="name" :class="['button', tab === name ? 'primary' : 'outline']"
        :aria-pressed="tab === name" @click="tab = name">{{ name }}</button>
    </nav>
    <p v-if="notice" class="notice success" role="status">{{ notice }}</p>
    <p v-if="failure" class="notice error" role="alert">{{ failure }}</p>
    <VozAcademy v-if="tab === 'Academia'" @documents="tab = 'Documentos'" />
    <VozDocuments v-if="tab === 'Documentos'" />

    <template v-if="tab === 'Herramientas'">
      <section class="card form-card">
        <div class="card-heading"><h3>Prepara documentos</h3><button class="button outline" @click="tab = 'Documentos'">Abrir laboratorio</button></div>
        <p>Genera borradores de Word y PowerPoint para descargar. Vincula Microsoft para acceder a sus recursos. La activación del asistente se configura en Recetas.</p>
      </section>
      <section class="card form-card">
        <div class="card-heading">
          <h3>Cuentas Microsoft</h3>
          <button class="button outline" :disabled="busy || !state?.enabled" @click="consent()">Vincular cuenta</button>
        </div>
        <p v-if="state && !state.enabled">{{ state.blocked_reason === 'platform_configuration' ? 'Estamos preparando la conexión de Microsoft. Puedes descargar los ejemplos y revisar la Academia mientras se completa la activación.' : 'Las herramientas comerciales aún no están habilitadas para tu espacio. Puedes preparar tus archivos en la Academia.' }}</p>
        <p>Tu organización puede exigir aprobación administrativa para Excel y Outlook. La conversión a PDF, el guardado de presentaciones en OneDrive y su envío por Outlook están pendientes de validación.</p>
        <label v-if="state?.accounts.length" class="field">
          <span>Cuenta y organización</span>
          <select v-model="accountId" @change="selectedScopes = []">
            <option value="">Selecciona una cuenta</option>
            <option v-for="row in state.accounts" :key="row.id" :value="row.id">
              {{ row.label }} · {{ row.personal ? 'Personal' : row.tenant_id }} · {{ row.status === 'connected' ? 'Conectada' : 'Sin acceso' }}
            </option>
          </select>
        </label>
        <template v-if="account">
          <div class="connection-summary" role="status"><strong>{{ account.status === 'connected' ? (account.capabilities.length ? 'Cuenta vinculada · permisos autorizados' : 'Cuenta vinculada · elige los permisos que necesitas') : 'Esta cuenta necesita reconectarse' }}</strong><p>Vincular la cuenta identifica a la persona y su organización. Cada herramienta necesita su propio permiso; tu organización puede exigir aprobación de un administrador.</p><p v-if="!account.capabilities.includes('files') || !account.capabilities.includes('mail')">Para cotizar desde Excel y enviar por Outlook, autoriza Archivos y Excel y Enviar y verificar correo. Puedes preparar documentos mientras se completa la aprobación.</p><button class="button outline small" @click="tab = 'Documentos'">Preparar un documento</button></div>
          <p v-if="account.personal" class="subtle-note">Para Excel en vivo, vincula una cuenta laboral o importa precios con fecha.</p>
          <fieldset>
            <legend>Permisos que puedes autorizar</legend>
            <label v-for="[key, label] in capabilities" :key="key" class="check">
              <input v-model="selectedScopes" type="checkbox" :value="key" />
              {{ label }}{{ account.capabilities.includes(key) ? ' · Autorizado' : '' }}
            </label>
          </fieldset>
          <div class="inline-actions">
            <button class="button primary" :disabled="busy || !state?.enabled" @click="consent(true)">{{ selectedScopes.length ? 'Autorizar permisos' : 'Reconectar' }}</button>
            <button class="button outline" :disabled="busy || account.status === 'disconnected'" @click="revoke">Desconectar</button>
          </div>
        </template>
      </section>
      <label v-if="state?.recipes.length" class="field">
        <span>Versión que quieres consultar o probar</span>
        <select v-model="selectedRecipe">
          <option v-for="row in state.recipes" :key="row.id" :value="row.id">{{ row.config.title }} · {{ row.status === 'published' ? 'Publicada' : 'Borrador' }}</option>
        </select>
      </label>
      <div class="commerce-grid">
        <article v-for="[kind, label, benefit, requirement] in tools" :key="kind" class="card integration-card">
          <div class="card-heading"><h3>{{ label }}</h3><span class="status">{{ allowed(kind) ? (recipe?.config.voice_tools.includes(kind) && state?.active_recipe === selectedRecipe ? 'En el asistente' : 'Configurada') : 'Requiere configuración' }}</span></div>
          <p>{{ benefit }}</p>
          <dl>
            <dt>Requiere</dt><dd>{{ requirement }}</dd>
            <dt>Permiso</dt><dd>{{ ['price', 'stock', 'availability', 'contact_find'].includes(kind) ? 'Lectura' : 'Escritura con reglas' }}</dd>
            <dt>Cuenta</dt><dd>{{ state?.accounts.find(row => row.id === recipe?.config.account_id)?.label || 'Por elegir' }}</dd>
            <dt v-if="allowed(kind)">Recurso</dt><dd v-if="allowed(kind)">{{ kind === 'price' || kind === 'stock' ? (recipe?.config.prices ? 'Tabla de la receta' : 'Importación fechada') : kind.includes('meeting') || kind === 'availability' ? 'Calendario de la receta' : kind === 'mail' ? 'Documentos de una cotización' : kind.startsWith('contact') ? 'Contactos de Outlook' : kind === 'lead' ? 'Tabla de seguimiento' : 'Plantilla y carpeta de la receta' }}</dd>
            <dt v-if="latest(kind)">Última ejecución</dt><dd v-if="latest(kind)">{{ statusLabels[latest(kind)?.status || ''] }}</dd>
          </dl>
          <button class="button outline" :disabled="!allowed(kind)" @click="chooseAction(kind, true)">Preparar prueba</button>
        </article>
      </div>
    </template>

    <template v-if="tab === 'Recetas'">
      <section class="card form-card">
        <h3>Cotización comercial</h3>
        <ol class="recipe-blocks">
          <li>Solicitud de llamada</li><li>Consultar SKU</li><li>Calcular en PEN</li><li v-if="maxQuote !== ''">Comprobar importe máximo</li>
          <li>Generar Word y PDF</li><li>Aprobar</li><li>Enviar por Outlook</li><li>Registrar seguimiento</li>
        </ol>
        <form v-if="state?.enabled" @submit.prevent="run(save)">
          <div class="field-grid">
            <label class="field"><span>Nombre de la versión</span><input v-model="title" required maxlength="120" /></label>
            <label class="field"><span>Cuenta Microsoft</span><select v-model="accountId" required>
              <option value="">Selecciona una cuenta</option>
              <option v-for="row in state.accounts.filter(row => row.status === 'connected')" :key="row.id" :value="row.id">{{ row.label }} · {{ row.personal ? 'Personal' : row.tenant_id }}</option>
            </select></label>
          </div>
          <fieldset :disabled="busy || !accountId">
            <legend>Archivos y carpeta</legend>
            <div class="field-grid">
              <label class="field"><span>Unidad de OneDrive o SharePoint</span><input v-model="drive" placeholder="Vacío para tu OneDrive" /></label>
              <label class="field"><span>Carpeta para explorar</span><select v-model="parent"><option value="">Raíz</option><option v-if="parent && !items.some(i => i.id === parent)" :value="parent">Carpeta actual</option><option v-for="i in items.filter(row => row.folder)" :key="i.id" :value="i.id">{{i.name}}</option></select></label>
            </div>
            <button type="button" class="button outline small" @click="run(loadItems)">Cargar archivos de la carpeta</button>
            <div class="field-grid">
              <label class="field"><span>Plantilla Word</span><select v-model="template" required><option value="">Elige un DOCX</option><option v-if="template && !items.some(i => i.id === template)" :value="template">Plantilla elegida</option><option v-for="i in items.filter(row => row.name.toLowerCase().endsWith('.docx'))" :key="i.id" :value="i.id">{{i.name}}</option></select></label>
              <label class="field"><span>Carpeta de destino</span><select v-model="folder" required><option value="">Elige una carpeta</option><option v-if="folder && !items.some(i => i.id === folder)" :value="folder">Carpeta elegida</option><option v-for="i in items.filter(row => row.folder)" :key="i.id" :value="i.id">{{i.name}}</option></select></label>
            </div>
          </fieldset>
          <fieldset :disabled="busy || !accountId">
            <legend>Precios y stock</legend>
            <label class="field"><span>Fuente de datos</span><select v-model="source">
              <option value="excel" :disabled="account?.personal">Excel en vivo</option><option value="import">Importación con fecha</option>
            </select></label>
            <template v-if="source === 'excel'">
              <div class="field-grid">
                <label class="field"><span>Libro</span><select v-model="priceBook" @change="run(() => tablesFor('price'))">
                  <option value="">Elige un XLSX</option><option v-if="priceBook && !items.some(i => i.id === priceBook)" :value="priceBook">Libro elegido</option><option v-for="i in items.filter(row => row.name.toLowerCase().endsWith('.xlsx'))" :key="i.id" :value="i.id">{{i.name}}</option>
                </select></label>
                <label class="field"><span>Tabla</span><select v-model="priceMapping.table" @change="run(() => columnsFor('price'))">
                  <option value="">Elige una tabla</option><option v-if="priceMapping.table && !priceTables.some(i => i.id === priceMapping.table)" :value="priceMapping.table">Tabla elegida</option><option v-for="i in priceTables" :key="i.id" :value="i.id">{{i.name}}</option>
                </select></label>
              </div>
              <div class="field-grid">
                <label v-for="[key, label] in ([['sku', 'SKU'], ['price', 'Precio en PEN'], ['stock', 'Stock'], ['updated', 'Fecha de stock']] as const)" :key="key" class="field">
                  <span>{{ label }}</span><select v-model="priceMapping[key]"><option value="">Sin mapear</option><option v-if="priceMapping[key] && !priceColumns.includes(priceMapping[key])">{{priceMapping[key]}}</option><option v-for="column in priceColumns" :key="column">{{column}}</option></select>
                </label>
              </div>
            </template>
            <div v-else class="field-grid">
              <label class="field"><span>Fecha de actualización</span><input v-model="importDate" type="date" /></label>
              <label class="field"><span>Archivo CSV</span><input type="file" accept=".csv,text/csv" @change="parseImport" /><small>Encabezado sku,precio,stock. Precio con punto decimal.</small></label>
              <p v-if="imported">{{ imported.rows.length }} productos. Fuente actualizada el {{ imported.updated.slice(0, 10) }}.</p>
            </div>
          </fieldset>
          <fieldset :disabled="busy || !accountId || account?.personal">
            <legend>Seguimiento en Excel</legend>
            <div class="field-grid">
              <label class="field"><span>Libro opcional</span><select v-model="leadBook" @change="leadBook && run(() => tablesFor('lead'))">
                <option value="">Sólo seguimiento en VOZ</option><option v-if="leadBook && !items.some(i => i.id === leadBook)" :value="leadBook">Libro elegido</option><option v-for="i in items.filter(row => row.name.toLowerCase().endsWith('.xlsx'))" :key="i.id" :value="i.id">{{i.name}}</option>
              </select></label>
              <label v-if="leadBook" class="field"><span>Tabla</span><select v-model="leadMapping.table" @change="run(() => columnsFor('lead'))">
                <option value="">Elige una tabla</option><option v-if="leadMapping.table && !leadTables.some(i => i.id === leadMapping.table)" :value="leadMapping.table">Tabla elegida</option><option v-for="i in leadTables" :key="i.id" :value="i.id">{{i.name}}</option>
              </select></label>
            </div>
            <div v-if="leadBook" class="field-grid">
              <label v-for="[key, label] in ([['key','Referencia única'],['name','Nombre'],['email','Correo'],['reason','Motivo']] as const)" :key="key" class="field">
                <span>{{label}}</span><select v-model="leadMapping[key]"><option value="">Sin mapear</option><option v-if="leadMapping[key] && !leadColumns.includes(leadMapping[key])">{{leadMapping[key]}}</option><option v-for="column in leadColumns" :key="column">{{column}}</option></select>
              </label>
            </div>
          </fieldset>
          <fieldset>
            <legend>Reglas y correo</legend>
            <div class="field-grid">
              <label class="field"><span>Tasa aprobada por tu negocio (%)</span><input v-model.number="taxRate" type="number" min="0" max="100" step=".01" required /></label>
              <label class="field"><span>Cómo aplica el impuesto</span><select v-model="taxMode"><option value="included">Incluido en el precio</option><option value="added">Añadir al precio</option></select></label>
            </div>
            <label class="field"><span>Importe máximo de la cotización en PEN (opcional)</span><input v-model.number="maxQuote" type="number" min="0" max="10000000" step=".01" /></label>
            <label class="field"><span>Asunto del correo</span><input v-model="mailSubject" required maxlength="120" /></label>
            <label class="field"><span>Mensaje de correo</span><textarea v-model="mailBody" required rows="3" maxlength="4000" /></label>
            <label class="field"><span>Acceso a contactos</span><select v-model="contacts"><option value="off">Sin acceso</option><option value="read">Consultar</option><option value="write">Consultar y solicitar alta</option></select></label>
          </fieldset>
          <fieldset :disabled="busy || !accountId">
            <legend>Agenda de citas</legend>
            <button type="button" class="button outline small" @click="run(loadCalendar)">Cargar calendarios</button>
            <label class="field"><span>Calendario</span><select v-model="agenda.calendar"><option value="">Sin agenda</option><option v-if="agenda.calendar && !calendars.some(i => i.id === agenda.calendar)" :value="agenda.calendar">Calendario elegido</option><option v-for="i in calendars" :key="i.id" :value="i.id">{{i.name}}</option></select></label>
            <template v-if="agenda.calendar">
              <div class="commerce-week">
                <label v-for="(day, index) in ['Lu','Ma','Mi','Ju','Vi','Sá','Do']" :key="day" class="check"><input v-model="agenda.weekdays" type="checkbox" :value="index" />{{day}}</label>
              </div>
              <div class="field-grid">
                <label class="field"><span>Abre a las (Lima)</span><input v-model.number="agenda.opens" type="number" min="0" max="23" required /></label>
                <label class="field"><span>Cierra a las (Lima)</span><input v-model.number="agenda.closes" type="number" min="1" max="24" required /></label>
                <label class="field"><span>Anticipación mínima (horas)</span><input v-model.number="agenda.min_notice_hours" type="number" min="0" max="72" required /></label>
                <label class="field"><span>Duración máxima (minutos)</span><input v-model.number="agenda.max_minutes" type="number" min="15" max="240" required /></label>
              </div>
              <label class="field"><span>Correos preautorizados para nuevas citas</span><input v-model="preauthorized" placeholder="Separados por comas" /><small>Con la lista vacía, cada nueva cita requiere aprobación.</small></label>
            </template>
          </fieldset>
          <fieldset>
            <legend>Herramientas que el asistente puede usar</legend>
            <label v-for="kind in voiceOptions" :key="kind" class="check"><input v-model="voiceTools" type="checkbox" :value="kind" />{{ titleFor(kind) }}</label>
          </fieldset>
          <button type="submit" class="button primary" :disabled="busy">Guardar versión</button>
        </form>
      </section>
      <section class="card form-card">
        <div class="card-heading"><h3>Versiones</h3><button v-if="state?.active_recipe" class="button outline small" :disabled="busy" @click="run(async () => { await api('commerce/activation', {method:'DELETE'}); await refresh(); })">Desactivar en el asistente</button></div>
        <article v-for="row in state?.recipes" :key="row.id" class="approval-card">
          <div class="text-between"><b>{{row.config.title}}</b><span class="status">{{state?.active_recipe === row.id ? 'Activa' : row.status === 'published' ? 'Publicada' : 'Borrador'}}</span></div>
          <p>{{new Date(row.created * 1000).toLocaleString('es-PE', { timeZone: 'America/Lima' })}} · {{row.config.prices ? 'Excel en vivo' : 'Importación con fecha'}}</p>
          <div class="inline-actions">
            <button class="button outline small" :disabled="busy" @click="loadVersion(row)">Copiar al editor</button>
            <button class="button outline small" :disabled="busy || !state?.enabled" @click="selectedRecipe = row.id; chooseAction('quote', true)">Probar cotización</button>
            <button v-if="row.status === 'draft'" class="button primary small" :disabled="busy || !state?.enabled || !readyTest(row)" @click="run(async () => { await api('commerce/recipes/' + row.id + '/publish', {body:{}}); await refresh(); })">Publicar</button>
            <button v-else class="button primary small" :disabled="busy || !state?.agent_ready || !state.enabled || state.active_recipe === row.id" @click="run(async () => { await api('commerce/recipes/' + row.id + '/activate', {body:{}}); await refresh(); })">Activar para el asistente</button>
          </div>
        </article>
      </section>
    </template>

    <template v-if="tab === 'Ejecuciones'">
      <section class="card form-card">
        <h3>Ejecutar una herramienta</h3>
        <form @submit.prevent="run(createJob)">
          <div class="field-grid">
            <label class="field"><span>Versión</span><select v-model="selectedRecipe" required>
              <option value="">Elige una versión</option><option v-for="row in state?.recipes" :key="row.id" :value="row.id">{{row.config.title}} · {{row.status === 'published' ? 'Publicada' : 'Borrador'}}</option>
            </select></label>
            <label class="field"><span>Herramienta</span><select v-model="actionKind">
              <option v-for="[kind, label] in tools" :key="kind" :value="kind" :disabled="!allowed(kind)">{{label}}</option>
            </select></label>
          </div>
          <label class="check"><input v-model="actionTest" type="checkbox" /> Modo de prueba, sin escrituras externas</label>
          <div v-if="actionKind === 'quote'" class="subtle-note">En modo de prueba puedes revisar precios y descargar el DOCX. El PDF requiere un archivo guardado en Microsoft.</div>
          <div v-if="actionKind.startsWith('meeting_') || actionKind === 'availability'" class="field-grid">
            <template v-if="actionKind !== 'meeting_cancel'">
              <label class="field"><span>Inicio (Lima)</span><input v-model="form.start" type="datetime-local" required /></label>
              <label class="field"><span>Fin (Lima)</span><input v-model="form.end" type="datetime-local" required /></label>
            </template>
            <label v-if="actionKind === 'meeting_create'" class="field"><span>Asunto</span><input v-model="form.title" required maxlength="120" /></label>
            <label v-if="['meeting_update','meeting_cancel'].includes(actionKind)" class="field"><span>Cita de VOZ</span><select v-model="form.appointment_id" required>
              <option value="">Elige una cita</option><option v-for="item in availableMeetings" :key="item.id" :value="item.id">{{item.action.title}} · {{item.action.start}}</option>
            </select></label>
          </div>
          <label v-if="actionKind === 'price' || actionKind === 'stock'" class="field"><span>SKU</span><input v-model="form.sku" required maxlength="80" /></label>
          <div v-if="['quote','lead','contact_create','contact_find','meeting_create','mail'].includes(actionKind)" class="field-grid">
            <label v-if="['quote','lead','contact_create'].includes(actionKind)" class="field"><span>Nombre</span><input v-model="form.name" required maxlength="120" /></label>
            <label class="field"><span>Correo</span><input v-model="form.email" type="email" required /></label>
          </div>
          <label v-if="['quote','lead','contact_create'].includes(actionKind)" class="field"><span>Motivo</span><input v-model="form.notes" maxlength="500" /></label>
          <fieldset v-if="actionKind === 'mail'">
            <legend>Correo y adjuntos</legend>
            <label class="field"><span>Asunto</span><input v-model="form.title" required maxlength="120" /></label>
            <label class="field"><span>Mensaje de seguimiento</span><textarea v-model="form.mailMessage" required rows="4" maxlength="4000" /></label>
            <label class="field"><span>Cotización adjunta</span><select v-model="form.document_job" required>
              <option value="">Elige una cotización</option>
              <option v-for="entry in availableDocuments" :key="entry.id" :value="entry.id">{{ entry.action.name }} · {{ entry.id }}</option>
            </select></label>
            <label v-for="ext in ['docx','pdf']" :key="ext" class="check"><input v-model="mailFormats" type="checkbox" :value="ext" />{{ ext.toUpperCase() }}</label>
          </fieldset>
          <template v-if="actionKind === 'quote'">
            <div v-for="(line, index) in lines" :key="index" class="field-grid quote-line">
              <label class="field"><span>SKU</span><input v-model="line.sku" required maxlength="80" /></label>
              <label class="field"><span>Cantidad</span><input v-model.number="line.quantity" type="number" required min="1" max="1000" /></label>
              <button v-if="lines.length > 1" type="button" class="button outline small" @click="lines.splice(index, 1)">Quitar</button>
            </div>
            <button type="button" class="button outline small" :disabled="lines.length >= 12" @click="lines.push({sku:'',quantity:1})">Añadir producto</button>
          </template>
          <div class="inline-actions">
            <button type="submit" class="button primary" :disabled="busy || !allowed(actionKind) || (!actionTest && recipe?.status !== 'published')">{{ actionTest ? 'Ejecutar prueba' : 'Preparar solicitud' }}</button>
          </div>
        </form>
      </section>
      <section class="card form-card">
        <div class="card-heading"><h3>Historial de ejecuciones</h3><button class="button outline small" :disabled="busy" @click="run(refresh)">Actualizar</button></div>
        <p v-if="!jobs.length">Cuando prepares una solicitud, podrás revisarla aquí.</p>
        <article v-for="job in jobs" :key="job.id" class="approval-card">
          <div class="text-between"><b>{{ titleFor(job.kind) }}{{ job.test ? ' · Prueba' : '' }}</b><span class="status">{{statusLabels[job.status]}}</span></div>
          <p class="micro">Referencia {{ job.id }} · {{ job.duration }} s</p>
          <p v-if="job.action.email">Destinatario o contacto {{job.action.email}}</p>
          <p v-if="job.action.title">{{ job.action.title }}</p>
          <p v-if="job.action.start">{{job.action.start}} → {{job.action.end}}</p>
          <p v-if="job.action.notes || job.action.reason">{{ job.action.notes || job.action.reason }}</p>
          <p v-if="job.error" class="subtle-note">{{ errorFor(job.error) }}</p>
          <template v-if="job.result.quote">
            <ul><li v-for="line in job.result.quote.rows" :key="line.sku">{{line.sku}} × {{line.quantity}} · S/ {{line.line}}</li></ul>
            <p>Subtotal S/ {{job.result.quote.subtotal}} · Impuesto S/ {{job.result.quote.tax}} · <b>Total S/ {{job.result.quote.total}}</b></p>
          </template>
          <template v-if="job.kind === 'quote' && job.status === 'approval'">
            <p><b>Asunto.</b> {{state?.recipes.find(row => row.id === job.recipe_id)?.config.mail_subject}} [VOZ-{{job.id}}]</p>
            <p><b>Mensaje.</b> {{state?.recipes.find(row => row.id === job.recipe_id)?.config.mail_body}}</p>
          </template>
          <p v-if="job.result.catalog">
            Precio S/ {{job.result.catalog.price}} · {{job.result.catalog.source === 'importacion' ? 'Importación' : 'Excel en vivo'}}
            <template v-if="job.result.catalog.stock != null"> · Stock {{job.result.catalog.stock}} · Actualizado {{job.result.catalog.updated}}</template>
          </p>
          <p v-if="job.result.availability">{{job.result.availability.available ? 'Intervalo disponible' : 'Intervalo ocupado'}}</p>
          <template v-if="job.kind === 'mail' && job.status === 'approval'">
            <p><b>Asunto.</b> {{ job.action.subject }} [VOZ-{{job.id}}]</p>
            <p><b>Mensaje.</b> {{ job.action.message }}</p>
            <div class="inline-actions"><a v-for="ext in job.action.formats" :key="ext" class="button outline small" :href="'/api/v1/commerce/jobs/' + job.action.document_job + '/document?format=' + ext">Revisar {{ext.toUpperCase()}}</a></div>
          </template>
          <p v-if="job.result.mail">Envío verificado en Elementos enviados.</p>
          <p v-if="job.result.follow_up">Seguimiento registrado en VOZ.</p>
          <p v-if="job.result.excel">Registro encontrado en la tabla de seguimiento.</p>
          <p v-if="job.result.appointment">Cita: {{ { created: 'creada', updated: 'actualizada', cancelled: 'cancelada' }[job.result.appointment.status] || job.result.appointment.status }}</p>
          <p v-if="job.result.contacts">{{ job.result.contacts.map(row => row.name).join(', ') || 'Sin contactos encontrados' }}</p>
          <p v-if="job.result.preview">{{job.result.preview}}</p>
          <div class="inline-actions">
            <a v-if="job.has_docx" class="button outline small" :href="'/api/v1/commerce/jobs/' + job.id + '/document?format=docx'">Descargar DOCX</a>
            <a v-if="job.has_pdf" class="button outline small" :href="'/api/v1/commerce/jobs/' + job.id + '/document?format=pdf'">Descargar PDF</a>
            <a v-if="job.result.pdf?.url" class="button outline small" :href="job.result.pdf.url" target="_blank" rel="noopener noreferrer">Abrir en OneDrive</a>
            <button v-if="job.status === 'approval' && ['mail','quote'].includes(job.kind)"
              class="button outline small" :disabled="busy" @click="reviewMail(job)">Revisar correo</button>
            <button v-else-if="job.status === 'approval' && job.meetingReviewRequired" type="button"
              class="button outline small" :disabled="busy" @click="reviewMeeting(job)">Revisar cita</button>
            <button v-else-if="job.status === 'approval'" class="button primary small" :disabled="busy"
              @click="decide(job, 'approve')">Aprobar</button>
            <button v-if="['approval','connection','queued'].includes(job.status)" class="button outline small" :disabled="busy" @click="decide(job, 'reject')">Descartar</button>
            <button v-if="job.status === 'connection'" class="button primary small" :disabled="busy" @click="decide(job, 'resume')">Reanudar</button>
            <button v-if="job.status === 'uncertain' && job.reconcilable" class="button outline small" :disabled="busy" @click="decide(job, 'reconcile')">Verificar efecto</button>
          </div>
          <section v-if="job.status === 'approval' && meetingReview?.job === job.id" aria-label="Revisión de la cita">
            <p>{{ meetingReview.review.title }} · {{ meetingReview.review.calendar }}</p>
            <p>{{ meetingReview.review.start }} → {{ meetingReview.review.end }}</p>
            <p>Invitar solo a {{ meetingReview.review.recipient }} si eliges enviar una invitación.</p>
            <div class="inline-actions">
              <button type="button" class="button primary small" :disabled="busy" @click="decideMeeting(job, false)">Crear sin invitados</button>
              <button type="button" class="button outline small" :disabled="busy" @click="decideMeeting(job, true)">Crear e invitar al destinatario</button>
              <button type="button" class="button outline small" :disabled="busy" @click="meetingReview = undefined">Cerrar revisión</button>
            </div>
          </section>
          <section v-if="job.status === 'approval' && mailReview?.job === job.id" aria-label="Revisión del correo">
            <p><b>Para.</b> {{ mailReview.review.recipient }}</p>
            <p><b>Asunto.</b> {{ mailReview.review.subject }}</p>
            <p style="white-space:pre-wrap">{{ mailReview.review.body }}</p>
            <ul>
              <li v-for="file in mailReview.review.attachments" :key="file.name" style="overflow-wrap:anywhere">
                {{ file.name }} · {{ file.mime }} · {{ file.size }} B · SHA-256 {{ file.sha256 }}
              </li>
            </ul>
            <button type="button" class="button primary small" :disabled="busy" @click="decide(job, 'approve')">Confirmar envío revisado</button>
            <button type="button" class="button outline small" :disabled="busy" @click="mailReview = undefined">Cerrar revisión</button>
          </section>
        </article>
      </section>
    </template>
  </section>
</template>

<style scoped>
.commerce { display: grid; gap: 18px; min-width: 0; }
.commerce-tabs, .inline-actions, .commerce-week { flex-wrap: wrap; }
.commerce-tabs, .commerce-week { display: flex; gap: 8px; }
.commerce-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 265px), 1fr)); gap: 14px; }
.commerce-grid .card-heading { align-items: flex-start; flex-wrap: wrap; gap: 8px; }
.commerce-grid dt { font-weight: 600; font-size: 12px; }
.commerce-grid dd { margin: 0 0 6px; font-size: 12px; overflow-wrap: anywhere; }
fieldset { padding: 14px; margin: 16px 0; border: 1px solid var(--line); border-radius: 8px; min-width: 0; }
legend { font-size: 13px; font-weight: 650; }
.check { display: flex; gap: 8px; align-items: center; font-size: 13px; margin: 8px 0; }
.commerce .inline-actions { margin-top: 12px; }
.recipe-blocks { display: flex; flex-wrap: wrap; gap: 6px; padding: 0; list-style: none; margin: 14px 0; }
.recipe-blocks li { border: 1px solid var(--line); border-radius: 6px; padding: 6px 9px; font-size: 12px; }
.approval-card li { font-size: 13px; }
.quote-line { align-items: center; }
</style>
