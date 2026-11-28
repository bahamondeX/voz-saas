<script setup lang="ts">
type App = {
  id: string; name: string; description: string; implementation: string;
  configured: boolean; connected: boolean; requirement: string; connectUrl: string | null;
};
type Page = { id: string; title: string };
const emit = defineEmits<{changed:[]}>();
const apps = ref<App[]>([]);
const filter = ref('');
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

const filtered = computed(() => apps.value.filter(app =>
  [app.name, app.description].join(' ').toLocaleLowerCase('es').includes(filter.value.toLocaleLowerCase('es')),
));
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
</script>

<template>
  <section class="card form-card">
    <h2>Catálogo de aplicaciones</h2>
    <p>Conecta las aplicaciones que quieras usar. Puedes probar tu agente sin conectarlas.</p>
    <p v-if="error" class="notice error" role="alert">{{error}}</p>
    <p v-if="loading" role="status">Consultando aplicaciones…</p>
    <div v-if="notion?.configured" class="notion-settings">
      <h3>Notion</h3>
      <a v-if="notion.connectUrl && !notion.connected" class="button outline" :href="notion.connectUrl">Autorizar páginas de Notion</a>
      <template v-if="notion.connected">
        <form class="inline-actions" @submit.prevent="run(loadPages)">
          <label class="field"><span>Nombre de la página</span><input v-model="search" type="search" maxlength="120"/></label>
          <button class="button outline" :disabled="loading">Buscar páginas autorizadas</button>
        </form>
        <article v-for="page in pages" :key="page.id" class="number-row">
          <b>{{page.title}}</b>
          <button class="button outline small" :disabled="loading || selected.some(row=>row.id===page.id)" @click="run(()=>pick(page))">Elegir página</button>
        </article>
        <button v-if="cursor" class="button outline small" :disabled="loading" @click="run(()=>loadPages(true))">Cargar más páginas</button>
        <h4 v-if="selected.length">Páginas elegidas</h4>
        <article v-for="page in selected" :key="page.id" class="number-row">
          <b>{{page.title}}</b><button class="button outline small" :disabled="loading" @click="run(()=>read(page))">Consultar</button>
          <button class="button outline small" :disabled="loading" @click="run(()=>unpick(page))">Retirar</button>
        </article>
        <div v-if="target">
          <h4>{{target.title}}</h4><p class="notion-text">{{content}}</p>
          <form @submit.prevent="run(saveNote)">
            <label class="field"><span>Nota para {{target.title}}</span><textarea v-model="note" maxlength="1800" required rows="3"/></label>
            <label class="consent"><input v-model="confirmed" type="checkbox"/> Confirmo guardar la nota en esta página.</label>
            <button class="button primary small" :disabled="!confirmed || !note.trim() || loading">Guardar nota</button>
          </form>
        </div>
        <button class="button outline small" :disabled="loading" @click="run(disconnect)">Desconectar Notion</button>
      </template>
    </div>
    <label class="field catalog-search"><span>Buscar aplicación</span><input v-model="filter" type="search"/></label>
    <details :open="!!filter.trim() || undefined">
      <summary>Ver aplicaciones y disponibilidad</summary>
      <p v-if="!filtered.length && !loading">No hay aplicaciones con ese nombre.</p>
      <article v-for="app in filtered" :key="app.id" class="number-row">
        <div><b>{{app.name}}</b><small>{{app.description}}</small><small v-if="app.requirement">{{app.requirement}}</small></div>
        <span class="status" :class="{pending:!app.connected}">{{app.connected ? 'Consentimiento registrado' : app.configured ? 'Requiere conexión' : 'No disponible aquí'}}</span>
      </article>
    </details>
  </section>
</template>

<style scoped>
.catalog-search,.notion-settings{margin-top:1rem}
.notion-text{white-space:pre-wrap;max-height:18rem;overflow:auto}
summary{cursor:pointer;font-weight:600}
</style>
