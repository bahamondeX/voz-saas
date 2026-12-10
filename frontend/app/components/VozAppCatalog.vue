<script setup lang="ts">
import {
  ArrowLeft, ArrowRight, Check, LoaderCircle, Search, X,
} from 'lucide-vue-next';
import { brandAccent } from '~/utils/integrationBrands';
import { trapDialogFocus } from '~/utils/dialogFocus';

type Tool = { id: string; name: string; description: string; type: 'read' | 'approval' };
type DeskAgent = { id: string; name: string; selected: string[] | null };
const deskScopes: Record<string, string> = { get_ticket_status: "SDPOnDemand.requests.READ", create_ticket: "SDPOnDemand.requests.CREATE" };
type Integration = {
  agents?: DeskAgent[]; availableScopes?: string[];
  id: string; name: string; category: string; resources: { id: string; label: string }[]; resourceLabel: string;
  operations: Tool[]; auth: 'oauth' | 'token'; connectUrl: string | null; connected: boolean;
  health?: string; hasGrant?: boolean; selected: string[]; scope: string; proof: boolean;
};
type AccountConnection = { id: string; available: boolean; connected: boolean; tokenExpired?: boolean };
const props = defineProps<{ connections?: AccountConnection[]; simulation?: boolean }>();
function accountConnection(id: string) {
  const provider = id === 'google-calendar' ? 'calendar' : id;
  return props.connections?.find(item => item.id === provider);
}
const deskStatus: Record<string, string> = {
  reconnect: 'Vuelve a conectar ServiceDesk Plus Cloud.',
  permissions: 'Permisos insuficientes en ServiceDesk Plus Cloud.',
  unavailable: 'ServiceDesk Plus Cloud no está disponible.',
  limited: 'ServiceDesk Plus Cloud alcanzó el límite de peticiones.',
};
function connectionStatus(app: Integration) {
  if (app.health && deskStatus[app.health]) return deskStatus[app.health]!;
  if (app.id === 'servicedesk' && app.resources.length) return 'Conectada';
  const account = accountConnection(app.id);
  if (account?.tokenExpired) return 'Autorización por renovar';
  if (app.connected || account?.connected) return props.simulation ? 'Simulación de laboratorio' : 'Conectada';
  return 'Disponible';
}
function connectionUrl(app: Integration) {
  if (app.id === 'servicedesk' && app.hasGrant && app.resources.length && app.health !== 'reconnect') return null;
  const account = accountConnection(app.id);
  return app.connectUrl || (account?.available && (!account.connected || account.tokenExpired)
    ? '/api/v1/oauth/' + account.id + '/start' : null);
}
type Catalog = {
  workspace: string; agent: { id: string; name: string };
  apps: Integration[]; upcoming: [string, string, string][];
};

const { t } = useStudioPreferences();
const searchInput = ref<HTMLInputElement>();
const emit = defineEmits<{ changed: []; disconnect: [id: string] }>();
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
const newAgentName = ref('');
function selectDeskAgent() {
  const app = selected.value;
  if (app?.id !== 'servicedesk') return;
  const saved = app.agents?.find(item => item.id === agent.value)?.selected;
  allowed.value = saved ?? app.operations.map(tool => tool.id);
}
const missingScopes = computed(() => selected.value?.id === 'servicedesk'
  ? allowed.value.map(tool => deskScopes[tool]!).filter(scope => !selected.value?.availableScopes?.includes(scope)) : []);
const allowed = ref<string[]>([]);
const route = useRoute();
const dialog = ref<HTMLDialogElement>();
const title = ref<HTMLElement>();
let opener: HTMLElement | null = null;

const categories = [
  'Todas', 'Google Workspace', 'CRM y Ventas', 'Soporte', 'Productividad', 'E-commerce', 'Comunicación',
];
const steps = ['Acceso', 'Recurso', 'Verificación', 'Agente'];
function integrationDescription(app: Integration) {
  return t(`integration.${app.id}.description`);
}
function operationDescription(tool: Tool, app: Integration) {
  return tool.type === 'read'
    ? `${t('Consulta el recurso autorizado.')} ${t(app.resourceLabel)}.`
    : t(tool.description);
}
function normalize(value: string) {
  return value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('es');
}
const query = computed(() => normalize(search.value.trim()));
const terms = computed(() => query.value ? query.value.split(/\s+/) : []);
function matches(group: string, text: string) {
  if (category.value !== 'Todas' && group !== category.value) return false;
  if (!terms.value.length) return true;
  const haystack = normalize(text);
  return terms.value.every(word => haystack.includes(word));
}
const filtered = computed(() => (data.value?.apps ?? []).filter(app =>
  matches(app.category, [app.name, app.category, app.resourceLabel, integrationDescription(app), t(app.category), t(app.resourceLabel), ...app.operations.flatMap(tool => [tool.name, t(tool.name)])].join(' ')),
));
const upcoming = computed(() => (data.value?.upcoming ?? []).filter(([id, name, group]) => matches(group, name + ' ' + t(`upcoming.${id}.description`))));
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
  newAgentName.value = '';
  allowed.value = [...app.selected];
  error.value = '';
  nextTick(() => {
    if (!dialog.value?.open) dialog.value?.showModal();
    title.value?.focus();
  });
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
  if ((next === 2 || next === 4) && !resource.value && selected.value?.resources.length === 1) {
    resource.value = selected.value.resources[0]?.id ?? '';
  }
  if (next === 4 && !agent.value) {
    agent.value = data.value?.agent.id ?? '';
    selectDeskAgent();
  }
  step.value = next;
  nextTick(() => title.value?.focus());
}
async function disconnectDesk() {
  busy.value = true;
  try {
    await api('connections/servicedesk', { method: 'DELETE' });
    await refreshSelected();
    go(1);
  } catch (cause) { error.value = (cause as Error).message; }
  finally { busy.value = false; }
}
function authorize(app: Integration) {
  const url = connectionUrl(app);
  if (!url) return;
  sessionStorage.setItem('voz:integration-oauth', app.id);
  window.location.assign(url);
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
    if (selected.value?.id === 'servicedesk') await refreshSelected();
  } catch (cause) {
    error.value = (cause as Error).message;
    if (selected.value?.id === 'servicedesk') await refreshSelected();
  }
  finally { proof.value = ''; token.value = ''; busy.value = false; }
}
async function assign() {
  if (!data.value || !selected.value || busy.value || (!verification.value && selected.value.id !== 'servicedesk')) return;
  const app = selected.value;
  busy.value = true;
  error.value = '';
  try {
    await api(`studio/integrations/${app.id}/assignment`, {
      method: 'PUT', body: {
        workspace: data.value.workspace, resource: resource.value, verification: verification.value,
        agent: agent.value === 'new' ? '' : agent.value, operations: allowed.value,
        ...(agent.value === 'new' ? { newAgentName: newAgentName.value.trim() } : {}),
      },
    });
    confirmation.value = app.name;
    dialog.value?.close();
    emit('changed');
    await load(false);
  } catch (cause) { error.value = (cause as Error).message; }
  finally { busy.value = false; }
}
function focusSearch(event: KeyboardEvent) {
  if (dialog.value?.open || (event.target instanceof HTMLElement && event.target.closest('input, textarea, select, [contenteditable]'))) return;
  if (event.key !== '/' || event.altKey || event.metaKey || event.ctrlKey) return;
  event.preventDefault();
  searchInput.value?.focus();
}
onMounted(async () => {
  window.addEventListener('keydown', focusSearch);
  await load();
  const returning = sessionStorage.getItem('voz:integration-oauth');
  if (!returning) return;
  sessionStorage.removeItem('voz:integration-oauth');
  const app = data.value?.apps.find(item => item.id === returning);
  if (app) {
    open(app);
    go(1);
    if (app.id === 'servicedesk' && typeof route.query.oauth === 'string') error.value = deskStatus[route.query.oauth] || '';
    if (app.id === 'servicedesk' && route.query.oauth === 'cancelled') error.value = 'Se canceló la autorización.';
    if (route.query.notion === 'cancelled') error.value = 'Se canceló la autorización de Notion.';
  }
});
onBeforeUnmount(() => window.removeEventListener('keydown', focusSearch));
</script>

<template>
  <section class="integration-catalog" aria-labelledby="integration-catalog-title">
    <header class="catalog-heading">
      <div>
        <h2 id="integration-catalog-title">{{ t('Catálogo de integraciones') }}</h2>
        <p>{{ t('Encuentra herramientas para tu agente de voz y configura el acceso de tu espacio.') }}</p>
      </div>
      <div class="catalog-search">
        <Search :size="18" aria-hidden="true"/>
        <input ref="searchInput" v-model="search" type="search" :placeholder="t('Buscar una app o capacidad')" :aria-label="t('Buscar una app o capacidad')">
        <button v-if="search" type="button" :aria-label="t('Limpiar búsqueda')" @click="search = ''; searchInput?.focus()"><X :size="16"/></button>
        <kbd v-else aria-hidden="true">/</kbd>
      </div>
    </header>

    <nav class="categories" :aria-label="t('Categorías de integraciones')">
      <button v-for="group in categories" :key="group" type="button"
        :aria-pressed="category === group" @click="category = group">{{ t(group) }}</button>
    </nav>

    <p class="studio-sr-only" role="status">{{ loading ? t('Cargando integraciones') : '' }}</p>
    <div v-if="loading" class="app-grid" aria-hidden="true">
      <div v-for="index in 6" :key="index" class="skeleton" aria-hidden="true"><i/><span/><span/></div>
    </div>
    <div v-else-if="loadError" class="empty">
      <p role="alert">{{ t(loadError) }}</p>
      <button class="button outline small" type="button" @click="load()">{{ t('Volver a intentar') }}</button>
    </div>
    <div v-else-if="isEmpty" class="empty" role="status">
      <Search :size="24" aria-hidden="true"/>
      <h3>{{ t('No hay coincidencias') }}</h3>
      <button class="button outline small" type="button" @click="search = ''; category = 'Todas'">{{ t('Limpiar filtros') }}</button>
    </div>
    <template v-else>
      <p v-if="confirmation" class="confirmation" role="status"><Check :size="16"/> {{ t('Permisos de {provider} guardados en el borrador del agente.', { provider: confirmation }) }}</p>
      <TransitionGroup v-if="filtered.length || data?.apps.length" name="catalog-card" tag="div" class="app-grid">
        <button v-for="(app, index) in filtered" :style="{ '--stagger': Math.min(index, 7) * 20 + 'ms' }" :key="app.id" class="app-card" type="button" @click="open(app, $event)">
          <span class="card-top">
            <BrandLogo :id="app.id"/>
            <span class="badge" :class="{ connected: connectionStatus(app) === 'Conectada' }">{{ t(connectionStatus(app)) }}</span>
          </span>
          <span class="card-copy"><strong>{{ app.name }}</strong><span>{{ integrationDescription(app) }}</span></span>
          <span class="card-bottom">
            <small>{{ t(app.category) }} · {{ app.operations.length }} {{ app.operations.length === 1 ? t('operación') : t('operaciones') }}</small>
            <ArrowRight class="card-arrow" :size="17" aria-hidden="true"/>
          </span>
        </button>
      </TransitionGroup>
      <details v-if="upcoming.length" class="upcoming" :open="displayUpcoming" @toggle="showUpcoming = ($event.target as HTMLDetailsElement).open">
        <summary>{{ t('Próximamente') }}</summary>
        <div class="app-grid">
          <article v-for="[id, name] in upcoming" :key="id" class="app-card upcoming-card">
            <span class="card-top">
              <BrandLogo :id="id"/>
              <span class="badge">{{ t('Próximamente') }}</span>
            </span>
            <span class="card-copy"><strong>{{ name }}</strong><span>{{ t(`upcoming.${id}.description`) }}</span></span>
          </article>
        </div>
      </details>
    </template>

    <dialog ref="dialog" class="integration-dialog" aria-modal="true" aria-labelledby="integration-detail-title"
      @close="closed" @cancel="busy && $event.preventDefault()" @keydown="trapDialogFocus">
      <template v-if="selected">
        <header class="dialog-header" :style="{ '--brand': brandAccent(selected.id) }">
          <BrandLogo :id="selected.id"/>
          <div>
            <span class="badge" :class="{ connected: connectionStatus(selected) === 'Conectada' }">{{ t(connectionStatus(selected)) }}</span>
            <h2 id="integration-detail-title" ref="title" tabindex="-1">{{ selected.name }}</h2>
            <p>{{ integrationDescription(selected) }}</p>
          </div>
          <button type="button" class="close" :aria-label="t('Cerrar integración')" :disabled="busy" @click="dialog?.close()">
            <X :size="21" aria-hidden="true"/>
          </button>
        </header>
        <div class="dialog-body">
          <ol v-if="step" class="stepper" :aria-label="t('Pasos de configuración')" aria-live="polite">
            <li v-for="(label, index) in steps" :key="label" :aria-current="step === index + 1 ? 'step' : undefined">
              <Check v-if="step > index + 1" :size="13" aria-hidden="true"/><span v-else>{{ index + 1 }}</span>{{ t(label) }}
            </li>
          </ol>
          <div v-if="step" class="progress-track" aria-hidden="true"><span :style="{ transform: `scaleX(${step / 4})` }"/></div>
          <p v-if="error" class="notice error" role="alert">{{ t(error) }}</p>
          <Transition name="wizard-page" mode="out-in">
          <div :key="step">
          <template v-if="!step">
            <h3>{{ t('Operaciones') }}</h3>
            <ul class="tools">
              <li v-for="tool in selected.operations" :key="tool.id">
                <div><strong>{{ t(tool.name) }}</strong><p>{{ operationDescription(tool, selected) }}</p></div>
                <span class="badge" :class="{ approval: tool.type === 'approval' }">{{ tool.type === 'read' ? t('Lectura') : t(selected.id === 'servicedesk' ? 'Requiere confirmación por voz' : 'Borrador · Requiere aprobación') }}</span>
              </li>
            </ul>
          </template>
          <template v-else-if="step === 1">
            <h3>{{ selected.auth === 'oauth' ? t('Autoriza el acceso') : t('Credencial de la conexión') }}</h3>
            <p v-if="selected.category === 'Google Workspace'">{{ t('Studio usa el permiso de Google para esta operación. La autorización es compartida entre las herramientas habilitadas del laboratorio.') }}</p>
            <p v-else-if="selected.id === 'servicedesk'">{{ t('Autoriza a Voz Studio en el portal configurado para tu espacio.') }}</p>
            <p v-else>{{ t('Usa una credencial de solo lectura del proveedor vinculada en el laboratorio local.') }}</p>
            <p class="scope"><span>{{ t(selected.scope) }}</span></p>
            <button v-if="selected.id === 'servicedesk' && selected.hasGrant" type="button" class="button outline" :disabled="busy" @click="disconnectDesk">{{ t('Desconectar el portal del workspace') }}</button>
            <button v-if="accountConnection(selected.id)?.connected" type="button" class="button outline" @click="emit('disconnect', accountConnection(selected.id)!.id); dialog?.close()">{{ t('Desconectar') }}</button>
            <button v-if="connectionUrl(selected)" type="button" class="button outline" @click="authorize(selected)">{{ selected.id === 'servicedesk' ? t(selected.resources.length ? 'Volver a autorizar' : 'Conectar') : accountConnection(selected.id)?.tokenExpired ? t('Volver a autorizar') : t('Autorizar con {provider}', { provider: selected.category === 'Google Workspace' ? 'Google' : selected.name }) }}</button>
            <label v-if="selected.auth === 'token' && selected.resources.length" class="field"><span>{{ t('Token de solo lectura (opcional)') }}</span>
              <input v-model="token" type="password" maxlength="4096" autocomplete="off">
              <small>{{ t('Obtén el token en la configuración de API de {provider}. Si lo dejas vacío, Studio usa la credencial vinculada.', { provider: selected.name }) }}</small>
            </label>
            <label v-if="selected.proof && selected.resources.length" class="field"><span>{{ t('Código privado del caso') }}</span>
              <input v-model="proof" type="password" maxlength="200" autocomplete="off">
            </label>
            <p v-if="!selected.resources.length" class="status-note">{{ selected.id === 'servicedesk' ? t(selected.connectUrl ? 'Conecta con Zoho para seleccionar el portal autorizado.' : 'Falta configurar el portal de este espacio.') : t('Falta el acceso de laboratorio o el recurso fijado para este workspace.') }}</p>
            <details v-if="selected.id === 'notion'" class="notion">
              <summary>{{ t('Gestionar páginas autorizadas de Notion') }}</summary>
              <NotionCatalogSettings :key="data?.workspace" @changed="refreshSelected"/>
            </details>
          </template>
          <template v-else-if="step === 2">
            <h3>{{ t('Recurso autorizado') }}</h3>
            <label class="field"><span>{{ t('Recurso de {provider}', { provider: selected.name }) }}</span>
              <select v-model="resource" @change="verification = ''">
                <option value="" disabled>{{ t('Selecciona un recurso') }}</option>
                <option v-for="item in selected.resources" :key="item.id" :value="item.id">{{ t(item.label) }}</option>
              </select>
            </label>
            <p>{{ t('Studio comprueba que este recurso pertenece al workspace antes de contactar al proveedor.') }}</p>
          </template>
          <template v-else-if="step === 3">
            <h3>{{ t('Verifica la conexión en vivo') }}</h3>
            <p>{{ t('Studio verifica el recurso mediante una lectura real del proveedor.') }}</p>
            <button class="button outline" type="button" :disabled="busy" @click="verify">
              <LoaderCircle v-if="busy" class="spin" :size="17" aria-hidden="true"/>{{ busy ? t('Consultando al proveedor…') : t(selected.id === 'servicedesk' ? 'Verificar conexión' : 'Probar conexión') }}
            </button>
            <p role="status" :class="verification ? 'confirmation' : 'studio-sr-only'">
              <Check v-if="verification" :size="18" aria-hidden="true"/>
              {{ busy ? t('Consultando al proveedor…') : verification ? t('Lectura real confirmada.') : '' }}
            </p>
            <p v-if="selected.proof && !proof && !verification && !busy">{{ t('Vuelve a Acceso para introducir el código privado si deseas repetir la prueba.') }}</p>
          </template>
          <template v-else>
            <h3>{{ t('Permisos del agente') }}</h3>
            <label class="field"><span>{{ t('Agente de Voz Studio') }}</span>
              <select v-model="agent" @change="selectDeskAgent"><option value="" disabled>{{ t('Selecciona un agente') }}</option>
                <template v-if="selected.id === 'servicedesk'">
                  <option v-for="item in selected.agents" :key="item.id" :value="item.id">{{ t(item.name) }}</option>
                  <option v-if="selected.resources.length" value="new">{{ t('Nuevo agente') }}</option>
                </template>
                <option v-else-if="data?.agent" :value="data.agent.id">{{ t(data.agent.name) }}</option>
              </select>
            </label>
            <label v-if="agent === 'new'" class="field"><span>{{ t('Nombre del agente') }}</span>
              <input v-model.trim="newAgentName" maxlength="80">
            </label>
            <fieldset>
              <legend>{{ t(selected.id === 'servicedesk' ? 'Herramientas asignadas' : 'Operaciones del borrador') }}</legend>
              <label v-for="tool in selected.operations" :key="tool.id" class="permission">
                <input v-model="allowed" type="checkbox" :value="tool.id"><span>{{ t(tool.name) }}</span>
              </label>
            </fieldset>
            <p v-if="selected.id === 'servicedesk'">{{ t('Desmarca ambas herramientas para retirar el acceso de este agente.') }}</p>
            <p v-for="scope in missingScopes" :key="scope" role="status">{{ t('Falta el scope OAuth') }}: {{ scope }}</p>
            <p v-if="selected.id !== 'servicedesk'">{{ t('Los permisos se guardan en el borrador local. Las operaciones de cambio requieren aprobación.') }}</p>
          </template>
          </div>
          </Transition>
        </div>
        <footer class="dialog-footer">
          <button v-if="step" type="button" class="button outline" :disabled="busy" @click="go(step - 1)"><ArrowLeft :size="16" aria-hidden="true"/>{{ t('Atrás') }}</button>
          <button v-if="!step && selected.id === 'servicedesk' && (selected.resources.length || selected.agents?.some(item => item.selected !== null))" type="button" class="button outline" @click="go(4)">{{ t('Permisos del agente') }}</button>
          <button v-if="!step" type="button" class="button primary" @click="go(1)">
            {{ connectionStatus(selected) !== 'Disponible' ? t('Gestionar conexión') : t('Añadir integración') }} <ArrowRight :size="17" aria-hidden="true"/>
          </button>
          <button v-else-if="step < 4" type="button" class="button primary"
            :disabled="busy || (step === 1 && (!selected.resources.length || (selected.proof && !proof))) || (step === 2 && !resource) || (step === 3 && !verification && selected.id !== 'servicedesk')"
            @click="go(step + 1)">{{ t('Continuar') }}<ArrowRight :size="17" aria-hidden="true"/></button>
          <button v-else type="button" class="button primary" :disabled="busy || !agent || (agent === 'new' && !newAgentName.trim()) || !!missingScopes.length || (selected.id !== 'servicedesk' && !allowed.length)" @click="assign">
            {{ busy ? t('Guardando…') : t('Guardar permisos en el agente') }}
          </button>
        </footer>
      </template>
    </dialog>
  </section>
</template>

<style scoped>
.integration-catalog {
  color: var(--studio-text);
  margin: 1.75rem 0;
  display: grid;
  gap: 1.15rem;
}
.catalog-heading { display: flex; align-items: end; justify-content: space-between; gap: 1rem; }
.catalog-heading h2 { font-size: clamp(1.55rem, 3vw, 2.25rem); letter-spacing: -.045em; margin: 0 0 .25rem; }
.catalog-heading p, .dialog-header p, .dialog-body p { color: var(--studio-muted); margin: .4rem 0; line-height: 1.5; }
.catalog-search {
  display: flex; align-items: center; gap: .65rem; border: 1px solid var(--studio-input-line); border-radius: 12px;
  padding: .56rem .75rem; min-width: min(100%, 19rem); background: var(--studio-card); color: var(--studio-muted);
}
.catalog-search:focus-within { border-color: var(--studio-focus); box-shadow: 0 0 0 3px color-mix(in srgb, var(--studio-focus) 17%, transparent); }
.catalog-search input { width: 100%; min-width: 0; border: 0; background: transparent; color: var(--studio-text); font: inherit; padding: .2rem 0; }
.catalog-search:has(input:focus-visible) { outline: 2px solid var(--studio-focus); outline-offset: 2px; }
.catalog-search input:focus { outline: none; box-shadow: none; }
.catalog-search input::-webkit-search-cancel-button { display: none; }
.catalog-search button, .catalog-search kbd { display: grid; place-items: center; width: 1.5rem; height: 1.5rem; border-radius: 6px; background: var(--studio-raised); color: var(--studio-muted); }
.categories { display: flex; flex-wrap: wrap; gap: .45rem; }
.categories button, .close {
  font: inherit; color: var(--studio-muted); background: var(--studio-card); border: 1px solid var(--studio-line);
  border-radius: 9px; padding: .46rem .72rem; cursor: pointer;
}
.categories button { font-size: .82rem; }
.categories button[aria-pressed=true] { background: var(--studio-soft); color: var(--studio-accent); font-weight: 700; }
.app-grid { position: relative; display: grid; grid-template-columns: minmax(0, 1fr); gap: 1.25rem; }
@media (min-width: 640px) { .app-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (min-width: 1024px) { .app-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (min-width: 1280px) { .app-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
.app-card, .skeleton {
  display: flex; flex-direction: column; justify-content: space-between; gap: .85rem; min-width: 0;
  min-height: 12.2rem; padding: 1.25rem; border: 1px solid var(--studio-line); border-radius: 15px;
  background: var(--studio-card); text-align: left; color: var(--studio-text); font: inherit;
}
button.app-card { cursor: pointer; transition: box-shadow .35s var(--studio-ease), border-color .35s var(--studio-ease), transform .35s var(--studio-ease); }
button.app-card:hover { transform: translateY(-2px); box-shadow: var(--studio-shadow); border-color: color-mix(in srgb, var(--studio-focus) 48%, var(--studio-line)); }
button.app-card:active { transform: translateY(-1px) scale(.985); }
button.app-card:hover :deep(.brand-logo) { box-shadow: 0 0 16px color-mix(in srgb, var(--brand) 28%, transparent); border-color: color-mix(in srgb, var(--brand) 40%, var(--studio-line)); }
.card-top, .card-bottom { display: flex; align-items: center; justify-content: space-between; gap: .6rem; }
.card-copy strong { font-size: 1rem; font-weight: 685; letter-spacing: -.025em; }
.card-copy > span { display: block; margin-top: .25rem; color: var(--studio-muted); font-size: .83rem; line-height: 1.45; }
.card-bottom { color: var(--studio-muted); border-top: 1px solid var(--studio-line); padding-top: .65rem; font-variant-numeric: tabular-nums; }
.card-arrow { color: var(--studio-accent); flex: none; transition: transform .35s var(--studio-ease); }
.app-card:hover .card-arrow { transform: translateX(4px); }
@media (prefers-reduced-motion: reduce) {
  button.app-card:is(:hover, :active), .app-card:hover .card-arrow { transform: none; }
}
.badge { display: inline-flex; gap: .35rem; align-items: center; border-radius: 1rem; padding: .22rem .5rem; background: var(--studio-raised); color: var(--studio-muted); font-size: .7rem; font-weight: 670; }
.badge.connected, .confirmation { background: var(--studio-soft); color: var(--studio-accent); }
.badge.connected::before { content: ''; width: .34rem; height: .34rem; border-radius: 50%; background: currentColor; animation: connected-pulse 2s ease-out infinite; }
.badge.approval { background: var(--studio-warning-bg); color: var(--studio-warning); }
.upcoming summary { cursor: pointer; font-weight: 650; padding: .65rem 0; }
.upcoming-card { min-height: 7rem; background: var(--studio-raised); }
.empty { padding: 2rem; text-align: center; border: 1px dashed var(--studio-line); border-radius: 14px; color: var(--studio-muted); }
.empty h3 { margin: .4rem 0 .8rem; }
.confirmation { display: flex; align-items: center; gap: .55rem; padding: .55rem .75rem; border-radius: 9px; }
.confirmation svg { animation: confirmed .35s var(--studio-ease); }
.skeleton > * { display: block; background: var(--studio-raised); border-radius: 7px; height: .7rem; width: 70%; animation: skeleton-pulse 1.4s ease-in-out infinite alternate; }
.skeleton i { height: 3.25rem; width: 3.25rem; }
.skeleton span:last-child { width: 48%; }
.catalog-card-move, .catalog-card-enter-active, .catalog-card-leave-active { transition: opacity .26s var(--studio-ease), transform .32s var(--studio-ease); }
.catalog-card-enter-active { transition-delay: var(--stagger, 0ms); }
.catalog-card-enter-from, .catalog-card-leave-to { opacity: 0; transform: translateY(5px) scale(.95); }
.catalog-card-leave-active { position: absolute; pointer-events: none; inline-size: min(100%, 15rem); }
.integration-dialog {
  position: fixed; inset: 0 0 0 auto; margin: 0; width: min(100%, 34rem); max-width: 100%; height: 100dvh;
  max-height: 100dvh; padding: 0; border: 0; border-left: 1px solid var(--studio-line); color: var(--studio-text);
  background: var(--studio-card); box-shadow: -15px 0 42px #071d1944;
}
.integration-dialog[open] { display: grid; grid-template-rows: auto minmax(0, 1fr) auto; animation: reveal .38s var(--studio-ease); }
.integration-dialog::backdrop { background: #08191385; backdrop-filter: blur(4px); }
.dialog-header { display: grid; grid-template-columns: auto 1fr auto; gap: .9rem; align-items: start; background: radial-gradient(ellipse at top left, color-mix(in srgb, var(--brand, var(--studio-accent)) 17%, transparent), transparent 70%); }
.dialog-header, .dialog-footer { padding: 1.25rem; border-bottom: 1px solid var(--studio-line); }
.dialog-header h2 { margin: .25rem 0; letter-spacing: -.035em; }
.dialog-body { padding: 1.25rem; overflow: auto; overflow-x: hidden; }
.dialog-body h3 { margin: 0 0 .8rem; }
.dialog-body .field { margin: .85rem 0; }
.dialog-body .field small { display: block; margin-top: .45rem; color: var(--studio-muted); }
.dialog-footer { display: flex; justify-content: flex-end; gap: .65rem; border: 0; border-top: 1px solid var(--studio-line); }
.close { display: grid; place-items: center; padding: .35rem; background: transparent; border-color: transparent; }
.close:hover { background: var(--studio-raised); }
.stepper, .tools { list-style: none; padding: 0; }
.stepper { display: flex; flex-wrap: wrap; gap: .45rem; margin: 0 0 .6rem; }
.stepper li { display: flex; align-items: center; gap: .3rem; color: var(--studio-muted); font-size: .78rem; padding: .3rem .44rem; border-radius: 6px; }
.stepper li[aria-current] { background: var(--studio-soft); color: var(--studio-accent); font-weight: 700; }
.progress-track { height: 3px; margin-bottom: 1.3rem; border-radius: 6px; overflow: hidden; background: var(--studio-raised); }
.progress-track span { display: block; background: var(--studio-accent); height: 100%; transform-origin: left center; transition: transform .45s var(--studio-ease); }
.wizard-page-enter-active, .wizard-page-leave-active { transition: opacity .18s var(--studio-ease), transform .23s var(--studio-ease); }
.wizard-page-enter-from, .wizard-page-leave-to { opacity: 0; }
.wizard-page-enter-from { transform: translateX(10px); }
.wizard-page-leave-to { transform: translateX(-10px); }
.tools li { display: flex; justify-content: space-between; align-items: start; gap: .65rem; padding: 1rem 0; border-bottom: 1px solid var(--studio-line); }
.tools p { font-size: .9rem; }
.status-note, .scope { padding: .65rem .75rem; background: var(--studio-raised); border-radius: 9px; overflow-wrap: anywhere; }
fieldset { border: 1px solid var(--studio-line); border-radius: 9px; margin: 1rem 0; padding: .65rem .8rem; }
.permission { display: flex; align-items: center; gap: .6rem; margin: .55rem 0; }
.notion { margin-top: 1rem; }
.notion summary { cursor: pointer; }
@keyframes reveal { from { opacity: 0; transform: translate(10px, 8px) scale(.985); } }
@keyframes connected-pulse { 0% { box-shadow: 0 0 0 0 currentColor; } 45%, 100% { box-shadow: 0 0 0 4px transparent; } }
@keyframes confirmed { from { transform: scale(.55); opacity: 0; } }
@keyframes skeleton-pulse { from { opacity: .65; } to { opacity: 1; } }
@media (max-width: 640px) {
  .catalog-heading { align-items: stretch; flex-direction: column; }
  .dialog-header, .dialog-footer, .dialog-body, .app-card { padding: 1rem; }
  .tools li { flex-wrap: wrap; }
}
@media (prefers-reduced-motion: reduce) {
  .catalog-card-leave-active { display: none; }
  .badge.connected::before { animation: none; }
  button.app-card:hover, .app-card:hover .card-arrow { transform: none; }
}
</style>
