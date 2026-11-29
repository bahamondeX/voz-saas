<script setup lang="ts">
import {
  ArrowLeft, ArrowRight, CalendarDays, Check, ChevronRight, CircleHelp, FileText, Grid2X2, Headphones,
  KeyRound, Layers3, Link2, ListChecks, Mail, MessageCircle, Package, Presentation, Search, ShieldCheck,
  ShoppingBag, Table2, Users, Video, X,
} from 'lucide-vue-next';

type Tool = { id: string; name: string; description: string; type: 'read' | 'approval' };
type Integration = {
  id: string; name: string; category: string; resources: { id: string; label: string }[]; resourceLabel: string;
  operations: Tool[]; auth: 'oauth' | 'token'; connectUrl: string | null; connected: boolean;
  selected: string[]; scope: string; proof: boolean;
};
type Catalog = {
  workspace: string; agent: { id: string; name: string };
  apps: Integration[]; upcoming: [string, string, string][];
};

const emit = defineEmits<{ changed: [] }>();
const data = ref<Catalog>();
const loading = ref(true);
const busy = ref(false);
const loadError = ref('');
const error = ref('');
const confirmation = ref('');
const search = ref('');
const category = ref('Todas');
const showUpcoming = ref(false);
const selected = ref<Integration>();
const step = ref(0);
const resource = ref('');
const proof = ref('');
const token = ref('');
const verification = ref('');
const agent = ref('');
const allowed = ref<string[]>([]);
const route = useRoute();
const dialog = ref<HTMLDialogElement>();
const title = ref<HTMLElement>();
let opener: HTMLElement | null = null;

const categories = [
  'Todas', 'Google Workspace', 'CRM y Ventas', 'Soporte', 'Productividad', 'E-commerce', 'Comunicación',
];
const steps = ['Acceso', 'Recurso', 'Verificación', 'Agente'];
const icons = {
  gmail: Mail, 'google-calendar': CalendarDays, 'google-drive': Layers3, 'google-docs': FileText,
  'google-slides': Presentation, 'google-sheets': Table2, 'google-tasks': ListChecks, 'google-meet': Video,
  asana: ListChecks, airtable: Table2, notion: FileText, linear: Layers3, calendly: CalendarDays,
  zoom: Video, slack: MessageCircle, woocommerce: Package,
};
const groupIcons = {
  'CRM y Ventas': Users, Soporte: Headphones, Productividad: Layers3,
  'E-commerce': ShoppingBag, Comunicación: MessageCircle, 'Google Workspace': Grid2X2,
};
function icon(app: Pick<Integration, 'id' | 'category'>) {
  return icons[app.id as keyof typeof icons] ?? groupIcons[app.category as keyof typeof groupIcons] ?? Link2;
}
function normalize(value: string) {
  return value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('es');
}
const query = computed(() => normalize(search.value.trim()));
function matches(group: string, text: string) {
  return (category.value === 'Todas' || group === category.value)
    && query.value.split(/\s+/).every(word => normalize(text).includes(word));
}
const filtered = computed(() => (data.value?.apps ?? []).filter(app =>
  matches(app.category, [app.name, app.category, app.resourceLabel, ...app.operations.map(tool => tool.name)].join(' ')),
));
const upcoming = computed(() => (data.value?.upcoming ?? []).filter(([, name, group]) => matches(group, name)));
const displayUpcoming = computed(() => showUpcoming.value || !!query.value);
const isEmpty = computed(() => !filtered.value.length && !(displayUpcoming.value && upcoming.value.length));

async function load(showSkeletons = true) {
  if (showSkeletons) loading.value = true;
  loadError.value = '';
  try { data.value = await api<Catalog>('studio/integrations'); }
  catch (cause) { loadError.value = (cause as Error).message; }
  finally { loading.value = false; }
}
function open(app: Integration, event?: MouseEvent) {
  opener = event?.currentTarget instanceof HTMLElement ? event.currentTarget : null;
  selected.value = app;
  step.value = 0;
  resource.value = '';
  proof.value = '';
  token.value = '';
  verification.value = '';
  agent.value = '';
  allowed.value = [...app.selected];
  error.value = '';
  dialog.value?.showModal();
  nextTick(() => title.value?.focus());
}
function closed() {
  selected.value = undefined;
  proof.value = '';
  token.value = '';
  verification.value = '';
  opener?.focus();
  opener = null;
}
function go(next: number) {
  error.value = '';
  if (next === 2 && !resource.value && selected.value?.resources.length === 1) {
    resource.value = selected.value.resources[0]?.id ?? '';
  }
  if (next === 4 && !agent.value) agent.value = data.value?.agent.id ?? '';
  step.value = next;
  nextTick(() => title.value?.focus());
}
function authorize(app: Integration) {
  if (!app.connectUrl) return;
  sessionStorage.setItem('voz:integration-oauth', app.id);
  window.location.assign(app.connectUrl);
}
async function refreshSelected() {
  const id = selected.value?.id;
  await load(false);
  if (selected.value?.id === id && id) selected.value = data.value?.apps.find(item => item.id === id);
  emit('changed');
}
async function verify() {
  if (!data.value || !selected.value || busy.value || !resource.value) return;
  busy.value = true;
  verification.value = '';
  error.value = '';
  try {
    const receipt = await api<{ id: string }>(`studio/integrations/${selected.value.id}/verify`, {
      body: { workspace: data.value.workspace, resource: resource.value, ...(proof.value ? { proof: proof.value } : {}), ...(token.value ? { token: token.value } : {}) },
    });
    verification.value = receipt.id;
  } catch (cause) { error.value = (cause as Error).message; }
  finally { proof.value = ''; token.value = ''; busy.value = false; }
}
async function assign() {
  if (!data.value || !selected.value || busy.value || !verification.value) return;
  const app = selected.value;
  busy.value = true;
  error.value = '';
  try {
    await api(`studio/integrations/${app.id}/assignment`, {
      method: 'PUT', body: {
        workspace: data.value.workspace, resource: resource.value, verification: verification.value,
        agent: agent.value, operations: allowed.value,
      },
    });
    confirmation.value = `Permisos de ${app.name} guardados en el borrador del agente.`;
    dialog.value?.close();
    emit('changed');
    await load(false);
  } catch (cause) { error.value = (cause as Error).message; }
  finally { busy.value = false; }
}
onMounted(async () => {
  await load();
  const returning = sessionStorage.getItem('voz:integration-oauth');
  if (!returning) return;
  sessionStorage.removeItem('voz:integration-oauth');
  const app = data.value?.apps.find(item => item.id === returning);
  if (app) {
    open(app);
    go(1);
    if (route.query.notion === 'cancelled') error.value = 'Se canceló la autorización de Notion.';
  }
});
</script>

<template>
  <section class="integration-catalog" aria-labelledby="integration-catalog-title">
    <header class="catalog-heading">
      <div>
        <h2 id="integration-catalog-title">Catálogo de integraciones</h2>
        <p>Encuentra herramientas para tu agente de voz y configura el acceso de tu espacio.</p>
      </div>
      <label class="catalog-search">
        <Search :size="18" aria-hidden="true"/>
        <input v-model="search" type="search" placeholder="Buscar una app o capacidad" aria-label="Buscar una app o capacidad">
      </label>
    </header>

    <nav class="categories" aria-label="Categorías de integraciones">
      <button v-for="group in categories" :key="group" type="button"
        :aria-pressed="category === group" @click="category = group">{{ group }}</button>
    </nav>

    <div v-if="loading" class="app-grid" aria-busy="true" aria-label="Cargando integraciones">
      <div v-for="index in 6" :key="index" class="skeleton" aria-hidden="true"><i/><span/><span/></div>
    </div>
    <div v-else-if="loadError" class="empty">
      <p role="alert">{{ loadError }}</p>
      <button class="button outline small" type="button" @click="load()">Volver a intentar</button>
    </div>
    <div v-else-if="isEmpty" class="empty" role="status">
      <Search :size="24" aria-hidden="true"/>
      <h3>No hay coincidencias</h3>
      <button class="button outline small" type="button" @click="search = ''; category = 'Todas'">Limpiar filtros</button>
    </div>
    <template v-else>
      <p v-if="confirmation" class="confirmation" role="status"><Check :size="16"/> {{ confirmation }}</p>
      <div v-if="filtered.length" class="app-grid">
        <button v-for="app in filtered" :key="app.id" class="app-card" type="button" @click="open(app, $event)">
          <span class="card-top">
            <span class="app-icon" :data-category="app.category"><component :is="icon(app)" :size="22" aria-hidden="true"/></span>
            <span class="badge" :class="{ connected: app.connected }">{{ app.connected ? 'Conectada' : 'Disponible' }}</span>
          </span>
          <strong>{{ app.name }}</strong>
          <span class="card-bottom">
            <small>{{ app.category }} · {{ app.operations.length }} {{ app.operations.length === 1 ? 'operación' : 'operaciones' }}</small>
            <ChevronRight :size="16" aria-hidden="true"/>
          </span>
        </button>
      </div>
      <details v-if="upcoming.length" class="upcoming" :open="displayUpcoming" @toggle="showUpcoming = ($event.target as HTMLDetailsElement).open">
        <summary>Próximamente</summary>
        <div class="app-grid">
          <article v-for="[id, name, group] in upcoming" :key="id" class="app-card upcoming-card">
            <span class="card-top">
              <span class="app-icon" :data-category="group"><component :is="icon({ id, category: group })" :size="22" aria-hidden="true"/></span>
              <span class="badge">Próximamente</span>
            </span>
            <strong>{{ name }}</strong><small>{{ group }}</small>
          </article>
        </div>
      </details>
    </template>

    <dialog ref="dialog" class="integration-dialog" aria-labelledby="integration-detail-title"
      @close="closed" @cancel="busy && $event.preventDefault()">
      <template v-if="selected">
        <header class="dialog-header">
          <span class="app-icon" :data-category="selected.category"><component :is="icon(selected)" :size="24" aria-hidden="true"/></span>
          <div>
            <span class="badge" :class="{ connected: selected.connected }">{{ selected.connected ? 'Conectada' : 'Disponible' }}</span>
            <h2 id="integration-detail-title" ref="title" tabindex="-1">{{ selected.name }}</h2>
            <p>{{ selected.operations[0]?.name }} · {{ selected.resourceLabel }}</p>
          </div>
          <button type="button" class="close" aria-label="Cerrar integración" :disabled="busy" @click="dialog?.close()">
            <X :size="21" aria-hidden="true"/>
          </button>
        </header>
        <div class="dialog-body">
          <ol v-if="step" class="stepper" aria-label="Pasos de configuración">
            <li v-for="(label, index) in steps" :key="label" :aria-current="step === index + 1 ? 'step' : undefined">
              <Check v-if="step > index + 1" :size="13" aria-hidden="true"/><span v-else>{{ index + 1 }}</span>{{ label }}
            </li>
          </ol>
          <p v-if="error" class="notice error" role="alert">{{ error }}</p>
          <template v-if="!step">
            <h3>Operaciones</h3>
            <ul class="tools">
              <li v-for="tool in selected.operations" :key="tool.id">
                <div><strong>{{ tool.name }}</strong><p>{{ tool.description }}</p></div>
                <span class="badge" :class="{ approval: tool.type === 'approval' }">{{ tool.type === 'read' ? 'Lectura' : 'Requiere aprobación' }}</span>
              </li>
            </ul>
          </template>
          <template v-else-if="step === 1">
            <h3>{{ selected.auth === 'oauth' ? 'Autoriza el acceso' : 'Credencial de la conexión' }}</h3>
            <p v-if="selected.category === 'Google Workspace'">Studio usa el permiso de Google para esta operación. La autorización es compartida entre las herramientas habilitadas del laboratorio.</p>
            <p v-else>Usa una credencial de solo lectura del proveedor vinculada en el laboratorio local.</p>
            <p class="scope"><ShieldCheck :size="18" aria-hidden="true"/><span>{{ selected.scope }}</span></p>
            <button v-if="selected.connectUrl" type="button" class="button outline" @click="authorize(selected)">Autorizar con {{ selected.category === 'Google Workspace' ? 'Google' : selected.name }}</button>
            <label v-if="selected.auth === 'token' && selected.resources.length" class="field"><span>Token de solo lectura (opcional)</span>
              <input v-model="token" type="password" maxlength="4096" autocomplete="off">
              <small>Obtén el token en la configuración de API de {{ selected.name }}. Si lo dejas vacío, Studio usa la credencial vinculada.</small>
            </label>
            <label v-if="selected.proof && selected.resources.length" class="field"><span>Código privado del caso</span>
              <input v-model="proof" type="password" maxlength="200" autocomplete="off">
            </label>
            <p v-if="!selected.resources.length" class="status-note"><CircleHelp :size="18" aria-hidden="true"/>Falta el acceso de laboratorio o el recurso fijado para este workspace.</p>
            <details v-if="selected.id === 'notion'" class="notion">
              <summary>Gestionar páginas autorizadas de Notion</summary>
              <NotionCatalogSettings @changed="refreshSelected"/>
            </details>
          </template>
          <template v-else-if="step === 2">
            <h3>Recurso autorizado</h3>
            <label class="field"><span>Recurso de {{ selected.name }}</span>
              <select v-model="resource" @change="verification = ''">
                <option value="" disabled>Selecciona un recurso</option>
                <option v-for="item in selected.resources" :key="item.id" :value="item.id">{{ item.label }}</option>
              </select>
            </label>
            <p>Studio comprueba que este recurso pertenece al workspace antes de contactar al proveedor.</p>
          </template>
          <template v-else-if="step === 3">
            <h3>Verifica la conexión en vivo</h3>
            <p>Studio verifica el recurso mediante una lectura real del proveedor.</p>
            <button class="button outline" type="button" :disabled="busy" @click="verify">
              <Link2 :size="17" aria-hidden="true"/>{{ busy ? 'Consultando al proveedor…' : 'Probar conexión' }}
            </button>
            <p v-if="verification" class="confirmation" role="status"><Check :size="18" aria-hidden="true"/>Lectura real confirmada.</p>
            <p v-if="selected.proof && !proof && !verification && !busy">Vuelve a Acceso para introducir el código privado si deseas repetir la prueba.</p>
          </template>
          <template v-else>
            <h3>Permisos del agente</h3>
            <label class="field"><span>Agente de Voz Studio</span>
              <select v-model="agent"><option value="" disabled>Selecciona un agente</option>
                <option v-if="data?.agent" :value="data.agent.id">{{ data.agent.name }}</option>
              </select>
            </label>
            <fieldset>
              <legend>Operaciones del borrador</legend>
              <label v-for="tool in selected.operations" :key="tool.id" class="permission">
                <input v-model="allowed" type="checkbox" :value="tool.id"><span>{{ tool.name }}</span>
              </label>
            </fieldset>
            <p>Los permisos se guardan en el borrador local. Las operaciones de cambio requieren aprobación.</p>
          </template>
        </div>
        <footer class="dialog-footer">
          <button v-if="step" type="button" class="button outline" :disabled="busy" @click="go(step - 1)"><ArrowLeft :size="16" aria-hidden="true"/> Atrás</button>
          <button v-if="!step" type="button" class="button primary" @click="go(1)">
            {{ selected.connected ? 'Gestionar conexión' : 'Añadir integración' }} <ArrowRight :size="17" aria-hidden="true"/>
          </button>
          <button v-else-if="step < 4" type="button" class="button primary"
            :disabled="busy || (step === 1 && (!selected.resources.length || (selected.proof && !proof))) || (step === 2 && !resource) || (step === 3 && !verification)"
            @click="go(step + 1)">Continuar <ArrowRight :size="17" aria-hidden="true"/></button>
          <button v-else type="button" class="button primary" :disabled="busy || !agent || !allowed.length" @click="assign">
            {{ busy ? 'Guardando…' : 'Guardar permisos en el agente' }}
          </button>
        </footer>
      </template>
    </dialog>
  </section>
</template>

<style scoped>
.integration-catalog{--line:#dfe5dd;--muted:#52605a;--accent:#225a46;--white:#fff;color:#182720;margin:1.5rem 0;display:grid;gap:1.15rem}
.catalog-heading{display:flex;align-items:end;justify-content:space-between;gap:1rem}
.catalog-heading h2{font-size:clamp(1.5rem,3vw,2.1rem);letter-spacing:-.04em;margin:0 0 .25rem}
.catalog-heading p,.dialog-header p,.dialog-body p{color:var(--muted);margin:.4rem 0;line-height:1.5}
.catalog-search{display:flex;align-items:center;gap:.65rem;border:1px solid var(--line);border-radius:10px;padding:.57rem .75rem;min-width:min(100%,17rem);background:var(--white);color:var(--muted)}
.catalog-search input{width:100%;min-width:0;border:0;background:transparent;color:inherit;font:inherit;padding:.15rem 0}
.categories{display:flex;flex-wrap:wrap;gap:.4rem}
.categories button,.close{font:inherit;color:var(--muted);background:transparent;border:1px solid var(--line);border-radius:8px;cursor:pointer;padding:.45rem .75rem}
.categories button[aria-pressed=true]{background:#e1eee6;border-color:#bcd4c4;color:#224b39;font-weight:650}
.app-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,13rem),1fr));gap:.75rem}
.app-card,.skeleton{display:grid;gap:.75rem;min-width:0;min-height:7.35rem;padding:1rem;border:1px solid var(--line);border-radius:13px;text-align:left;color:inherit;background:var(--white);font:inherit}
button.app-card{cursor:pointer;transition:box-shadow .16s,border-color .16s,transform .16s}
button.app-card:hover{border-color:#8ab19d;box-shadow:0 6px 19px #193e2920;transform:translateY(-2px)}
.card-top,.card-bottom{display:flex;justify-content:space-between;align-items:center;gap:.35rem}
.card-bottom,small{color:var(--muted)}
.app-icon{display:inline-grid;place-items:center;flex:none;width:2.55rem;height:2.55rem;border-radius:10px;background:#e8f2eb;color:#27614b}
.app-icon[data-category="Google Workspace"]{background:#e7effc;color:#2457a5}.app-icon[data-category="Soporte"]{background:#e7f1f4;color:#185a72}
.app-icon[data-category="Productividad"]{background:#eeeafa;color:#603c93}.app-icon[data-category="Comunicación"]{background:#f1eafb;color:#724295}
.app-icon[data-category="E-commerce"]{background:#fbefdf;color:#87501c}.app-icon[data-category="CRM y Ventas"]{background:#f8e9e2;color:#8b4936}
.badge{display:inline-flex;white-space:nowrap;width:max-content;align-items:center;padding:.22rem .5rem;border-radius:20px;background:#edf0ec;color:#47534b;font-size:.71rem;font-weight:650}
.badge.connected,.confirmation{background:#e4f3e9;color:#205e41}.badge.approval{background:#f7efe0;color:#794b19}
.upcoming summary{cursor:pointer;font-weight:650;padding:.65rem 0}.upcoming-card{background:#f7f8f5}
.empty{padding:2rem;text-align:center;border:1px dashed var(--line);border-radius:12px;color:var(--muted)}
.empty h3{margin:.4rem 0 .8rem}.confirmation{display:flex;align-items:center;gap:.5rem;padding:.55rem .75rem;border-radius:8px}
.skeleton > *{display:block;background:#edf0ec;border-radius:7px;height:.7rem;width:70%}.skeleton i{height:2.3rem;width:2.3rem}.skeleton span:last-child{width:48%}
.integration-dialog{position:fixed;inset:0 0 0 auto;margin:0;width:min(100%,34rem);max-width:100%;height:100dvh;max-height:100dvh;padding:0;border:0;border-left:1px solid var(--line);color:#182720;background:#fdfdfb;box-shadow:-16px 0 40px #14271d24}
.integration-dialog[open]{display:grid;grid-template-rows:auto minmax(0,1fr) auto}.integration-dialog::backdrop{background:#13281d60}
.dialog-header{display:grid;grid-template-columns:auto 1fr auto;align-items:start;gap:.85rem}
.dialog-header,.dialog-footer{padding:1.25rem;border-bottom:1px solid var(--line)}.dialog-header h2{margin:.25rem 0;letter-spacing:-.025em}
.dialog-body{padding:1.25rem;overflow:auto}.dialog-body h3{margin:0 0 .8rem}.dialog-body .field{margin:.85rem 0}
.dialog-footer{display:flex;justify-content:flex-end;gap:.65rem;border:0;border-top:1px solid var(--line)}
.close{display:grid;place-items:center;padding:.3rem;border-color:transparent}.close:hover{background:#edf0ec}
.stepper,.tools{list-style:none;padding:0}.stepper{display:flex;flex-wrap:wrap;gap:.48rem;margin:0 0 1.35rem}
.stepper li{display:flex;align-items:center;gap:.3rem;color:var(--muted);font-size:.78rem;padding:.3rem .44rem;border-radius:6px}
.stepper li[aria-current]{background:#e4f0e8;color:var(--accent);font-weight:700}
.tools li{display:flex;justify-content:space-between;gap:.65rem;padding:1rem 0;border-bottom:1px solid var(--line)}.tools p{font-size:.9rem}
.status-note,.scope{display:flex;gap:.55rem;align-items:center;padding:.7rem;background:#eef2ec;border-radius:8px;overflow-wrap:anywhere}
fieldset{border:1px solid var(--line);border-radius:8px;margin:1rem 0;padding:.65rem .8rem}.permission{display:flex;align-items:center;gap:.6rem;margin:.5rem 0}
.notion{margin-top:1rem}.notion summary{cursor:pointer}.integration-catalog :focus-visible{outline:2px solid #287456;outline-offset:3px}
@media(max-width:640px){.catalog-heading{align-items:stretch;flex-direction:column}.dialog-header,.dialog-footer,.dialog-body{padding:1rem}.tools li{flex-wrap:wrap}}
@media(prefers-reduced-motion:reduce){button.app-card{transition:none}button.app-card:hover{transform:none}}
</style>
