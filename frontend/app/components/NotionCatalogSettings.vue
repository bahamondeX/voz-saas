<script setup lang="ts">
import { ApiError } from '~/composables/useApi';
type App = {
  id: string; name: string; description: string; implementation: string;
  configured: boolean; connected: boolean; requirement: string; connectUrl: string | null;
};
type Page = { id: string; title: string };
type Block = { id: string; text: string };
const emit = defineEmits<{changed:[]}>();
const apps = ref<App[]>([]);
const loading = ref(false);
const error = ref('');
const search = ref('');
const appliedQuery = ref('');
const pages = ref<Page[]>([]);
const selected = ref<Page[]>([]);
const cursor = ref<string | null>(null);
const blocks = ref<Block[]>([]);
const blockCursor = ref<string | null>(null);
const loadedContent = ref(false);
const retry = shallowRef<() => Promise<void>>();
const errorHeading = ref<HTMLElement>();
const searchHeading = ref<HTMLElement>();
const contentHeading = ref<HTMLElement>();
const note = ref('');
const target = ref<Page>();
const confirmed = ref(false);
const requestId = ref<string>();
const route = useRoute();

const notion = computed(() => apps.value.find(app => app.id === 'notion'));

function clearContent() {
  target.value = undefined;
  blocks.value = [];
  blockCursor.value = null;
  loadedContent.value = false;
  note.value = '';
  confirmed.value = false;
}

function clearPages() {
  pages.value = [];
  selected.value = [];
  cursor.value = null;
  appliedQuery.value = '';
  clearContent();
}

function unique<T extends { id: string }>(previous: T[], incoming: T[]) {
  const results = new Map(previous.map(item => [item.id, item]));
  for (const item of incoming) if (!results.has(item.id)) results.set(item.id, item);
  return [...results.values()];
}

async function run(action: () => Promise<void>, focus?: () => void, readOnly = false) {
  if (loading.value) return;
  loading.value = true;
  error.value = '';
  retry.value = undefined;
  try { await action(); } catch (cause) {
    error.value = (cause as Error).message;
    if (cause instanceof ApiError && [401, 403, 404, 409].includes(cause.status)) {
      clearPages();
    } else if (readOnly && (!(cause instanceof ApiError) || cause.status === 429 || cause.status >= 500)) {
      retry.value = () => run(action, focus, true);
    }
  } finally { loading.value = false; }
  await nextTick();
  if (error.value) errorHeading.value?.focus();
  else focus?.();
}

async function load() {
  apps.value = (await api<{ apps: App[] }>('apps')).apps;
  if (route.query.notion === 'cancelled') error.value = 'Cancelaste el consentimiento de Notion.';
}

async function loadPages(query: string, continuation?: string) {
  const params = new URLSearchParams({ q: query });
  if (continuation) params.set('cursor', continuation);
  const result = await api<{ pages: Page[]; selected: Page[]; nextCursor: string | null }>('apps/notion/pages?' + params);
  pages.value = unique(continuation ? pages.value : [], result.pages);
  selected.value = result.selected;
  appliedQuery.value = query;
  cursor.value = result.nextCursor;
}

function browse(more = false) {
  const query = more ? appliedQuery.value : search.value;
  const continuation = more ? cursor.value ?? undefined : undefined;
  if (more && !continuation) return;
  return run(() => loadPages(query, continuation), () => searchHeading.value?.focus(), true);
}

async function pick(page: Page) {
  await api('apps/notion/pages/' + page.id, { method: 'PUT' });
  await loadPages(appliedQuery.value);
  emit('changed');
}

async function unpick(page: Page) {
  await api('apps/notion/pages/' + page.id, { method: 'DELETE' });
  selected.value = selected.value.filter(item => item.id !== page.id);
  if (target.value?.id === page.id) clearContent();
  emit('changed');
}

async function read(page: Page, continuation?: string) {
  if (!continuation) {
    clearContent();
    target.value = page;
  }
  const suffix = continuation ? '?' + new URLSearchParams({ cursor: continuation }) : '';
  const result = await api<{ blocks: Block[]; nextCursor: string | null }>(
    'apps/notion/pages/' + page.id + '/content' + suffix,
  );
  blocks.value = unique(continuation ? blocks.value : [], result.blocks);
  blockCursor.value = result.nextCursor;
  loadedContent.value = true;
}

function browseContent(page: Page, more = false) {
  const continuation = more ? blockCursor.value ?? undefined : undefined;
  if (more && !continuation) return;
  return run(() => read(page, continuation), () => contentHeading.value?.focus(), true);
}
async function saveNote() {
  if (!target.value || !note.value.trim() || !confirmed.value) return;
  requestId.value ||= crypto.randomUUID();
  await api('apps/notion/pages/' + target.value.id + '/notes', {
    body: { text: note.value, confirm: true, requestId: requestId.value },
  });
  note.value = '';
  confirmed.value = false;
  await read(target.value);
}
async function disconnect() {
  await api('apps/notion/connection', { method: 'DELETE' });
  clearPages();
  emit('changed');
  await load();
}
watch([note, target], () => { requestId.value = undefined; confirmed.value = false; });
onMounted(() => run(load));
const { t } = useStudioPreferences();
</script><template>
  <section>
    <p v-if="error" ref="errorHeading" class="notice error" role="alert" tabindex="-1">{{ t(error) }}</p>
    <button v-if="retry" class="button outline small" type="button" :disabled="loading" @click="retry!()">
      {{ t('Reintentar') }}
    </button>
    <p v-if="loading" role="status">{{ t('Consultando aplicaciones…') }}</p>
    <div v-if="notion?.configured" class="notion-settings">
      <h3>Notion</h3>
      <a v-if="notion.connectUrl && !notion.connected" class="button outline" :href="notion.connectUrl">{{ t('Autorizar páginas de Notion') }}</a>
      <template v-if="notion.connected">
        <form class="inline-actions" @submit.prevent="browse()">
          <label class="field"><span>{{ t('Nombre de la página') }}</span><input v-model="search" type="search" maxlength="120"/></label>
          <button class="button outline" :disabled="loading">{{ t('Buscar páginas autorizadas') }}</button>
        </form>
        <h4 ref="searchHeading" tabindex="-1">{{ t('Páginas encontradas') }}</h4>
        <article v-for="page in pages" :key="page.id" class="number-row">
          <b>{{page.title}}</b>
          <button class="button outline small" :disabled="loading || selected.some(row=>row.id===page.id)" @click="run(()=>pick(page))">{{ t('Elegir página') }}</button>
        </article>
        <button v-if="cursor" class="button outline small" :disabled="loading" @click="browse(true)">{{ t('Cargar más páginas') }}</button>
        <h4 v-if="selected.length">{{ t('Páginas elegidas') }}</h4>
        <article v-for="page in selected" :key="page.id" class="number-row">
          <b>{{page.title}}</b><button class="button outline small" :disabled="loading" @click="browseContent(page)">{{ t('Consultar') }}</button>
          <button class="button outline small" :disabled="loading" @click="run(()=>unpick(page))">{{ t('Retirar') }}</button>
        </article>
        <div v-if="target">
          <h4 ref="contentHeading" tabindex="-1">{{ target.title }}</h4>
          <div v-if="loadedContent" class="notion-text" role="region" :aria-label="t('Contenido de la página Notion')" tabindex="0">
            <p v-for="block in blocks" :key="block.id">{{ block.text }}</p>
            <p v-if="!blocks.length">{{ t(blockCursor ? 'No hay texto visible en esta página de resultados.' : 'La página no contiene texto visible.') }}</p>
          </div>
          <button v-if="blockCursor" class="button outline small" type="button" :disabled="loading"
            @click="browseContent(target, true)">{{ t('Cargar más texto de Notion') }}</button>
          <form @submit.prevent="run(saveNote)">
            <label class="field"><span>{{ t('Nota para {page}', { page: target.title }) }}</span><textarea v-model="note" maxlength="1800" required rows="3"/></label>
            <label class="consent"><input v-model="confirmed" type="checkbox"/> {{ t('Confirmo guardar la nota en esta página.') }}</label>
            <button class="button primary small" :disabled="!confirmed || !note.trim() || loading">{{ t('Guardar nota') }}</button>
          </form>
        </div>
        <button class="button outline small" :disabled="loading" @click="run(disconnect)">{{ t('Desconectar Notion') }}</button>
      </template>
    </div>
  </section>
</template>

<style scoped>
.notion-settings{margin-top:1rem}
.notion-text{white-space:pre-wrap;max-height:18rem;overflow:auto}

</style>
