<script setup lang="ts">
type App = {
  id: string; name: string; description: string; implementation: string;
  configured: boolean; connected: boolean; requirement: string; connectUrl: string | null;
};
type Page = { id: string; title: string };
const emit = defineEmits<{changed:[]}>();
const apps = ref<App[]>([]);
const loading = ref(false);
const error = ref('');
const search = ref('');
const pages = ref<Page[]>([]);
const selected = ref<Page[]>([]);
const cursor = ref<string | null>(null);
const content = ref('');
const note = ref('');
const target = ref<Page>();
const confirmed = ref(false);
const requestId = ref<string>();
const route = useRoute();

const notion = computed(() => apps.value.find(app => app.id === 'notion'));

async function run(action: () => Promise<void>) {
  if (loading.value) return;
  loading.value = true;
  error.value = '';
  try { await action(); } catch (cause) { error.value = (cause as Error).message; }
  finally { loading.value = false; }
}

async function load() {
  apps.value = (await api<{ apps: App[] }>('apps')).apps;
  if (route.query.notion === 'cancelled') error.value = 'Cancelaste el consentimiento de Notion.';
}

async function loadPages(more = false) {
  const params = new URLSearchParams({ q: search.value });
  if (more && cursor.value) params.set('cursor', cursor.value);
  const result = await api<{ pages: Page[]; selected: Page[]; nextCursor: string | null }>('apps/notion/pages?' + params);
  pages.value = (more ? pages.value : []).concat(result.pages);
  selected.value = result.selected;
  cursor.value = result.nextCursor;
}

async function pick(page: Page) {
  await api('apps/notion/pages/' + page.id, { method: 'PUT' });
  await loadPages();
  emit('changed');
}

async function unpick(page: Page) {
  await api('apps/notion/pages/' + page.id, { method: 'DELETE' });
  selected.value = selected.value.filter(item => item.id !== page.id);
  if (target.value?.id === page.id) { target.value = undefined; content.value = ''; }
  emit('changed');
}

async function read(page: Page) {
  target.value = page;
  content.value = '';
  const result = await api<{ blocks: { text: string }[] }>('apps/notion/pages/' + page.id + '/content');
  content.value = result.blocks.map(block => block.text).join('\n\n') || 'La página no contiene texto visible.';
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
  pages.value = [];
  selected.value = [];
  target.value = undefined;
  emit('changed');
  await load();
}
watch([note, target], () => { requestId.value = undefined; confirmed.value = false; });
onMounted(() => run(load));
const { t } = useStudioPreferences();
</script><template>
  <section>
    <p v-if="error" class="notice error" role="alert">{{ t(error) }}</p>
    <p v-if="loading" role="status">{{ t('Consultando aplicaciones…') }}</p>
    <div v-if="notion?.configured" class="notion-settings">
      <h3>Notion</h3>
      <a v-if="notion.connectUrl && !notion.connected" class="button outline" :href="notion.connectUrl">{{ t('Autorizar páginas de Notion') }}</a>
      <template v-if="notion.connected">
        <form class="inline-actions" @submit.prevent="run(loadPages)">
          <label class="field"><span>{{ t('Nombre de la página') }}</span><input v-model="search" type="search" maxlength="120"/></label>
          <button class="button outline" :disabled="loading">{{ t('Buscar páginas autorizadas') }}</button>
        </form>
        <article v-for="page in pages" :key="page.id" class="number-row">
          <b>{{page.title}}</b>
          <button class="button outline small" :disabled="loading || selected.some(row=>row.id===page.id)" @click="run(()=>pick(page))">{{ t('Elegir página') }}</button>
        </article>
        <button v-if="cursor" class="button outline small" :disabled="loading" @click="run(()=>loadPages(true))">{{ t('Cargar más páginas') }}</button>
        <h4 v-if="selected.length">{{ t('Páginas elegidas') }}</h4>
        <article v-for="page in selected" :key="page.id" class="number-row">
          <b>{{page.title}}</b><button class="button outline small" :disabled="loading" @click="run(()=>read(page))">{{ t('Consultar') }}</button>
          <button class="button outline small" :disabled="loading" @click="run(()=>unpick(page))">{{ t('Retirar') }}</button>
        </article>
        <div v-if="target">
          <h4>{{target.title}}</h4><p class="notion-text">{{ t(content) }}</p>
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
