<script setup lang="ts">
import { ApiError } from '~/composables/useApi';

type Page = {id: string; title: string; context: string; canRead: boolean};
type Result = Page & {ticket: string};
type Results = {results: Result[]; cursor: string | null};
type Reading = {page: Page; revision: string; canDraftChild: boolean; blockPage: number; cursor: string | null; write?: {createChild: boolean; editTitle: boolean; editBlocks: string[]}; fragments: {blockId: string; text: string}[]};

const props = defineProps<{voice?:boolean; voiceSession?:string; selectionLocked?:boolean}>();
const emit = defineEmits<{selection:[value:{ticket:string;revision:string}|undefined]}>();
const heading = useId();
const {t} = useStudioPreferences();
const path = 'studio/fixtures/notion';
const query = ref('');
const searchedQuery = ref('');
const results = ref<Results>();
const chosen = ref<{page: Page; ticket: string}>();
const reading = ref<Reading>();
const children = ref<Results>();
const draftTitle = ref('');
const draftContent = ref('');
const proposal = ref<{parent: Page & {revision: string}; title: string; content: string; digest: string}>();
const proposalTitle = ref<HTMLElement>();
watch([draftTitle, draftContent], () => { proposal.value = undefined; });
const busy = ref(false);
const writeBusy = ref(false);
const pageBusy = computed(() => busy.value || writeBusy.value || props.selectionLocked);
watchEffect(() => {
  if (props.voice) emit('selection', chosen.value && reading.value?.write?.createChild
    ? {ticket:chosen.value.ticket, revision:reading.value.revision} : undefined);
});
const error = ref('');
const errorMessage = ref<HTMLElement>();
const retry = shallowRef<() => Promise<void>>();
const resultsTitle = ref<HTMLElement>();
const openButton = ref<HTMLButtonElement>();
const readingTitle = ref<HTMLElement>();
const childrenTitle = ref<HTMLElement>();

function clearReading() {
  chosen.value = undefined;
  reading.value = undefined;
  children.value = undefined;
  proposal.value = undefined;
  draftTitle.value = '';
  draftContent.value = '';
}

async function run(action: () => Promise<void>, focus?: () => void) {
  if (pageBusy.value) return;
  busy.value = true;
  error.value = '';
  retry.value = undefined;
  try { await action(); }
  catch (cause) {
    const failure = cause as Error;
    error.value = failure.name === 'TimeoutError'
      ? 'La solicitud tardó demasiado. Puedes reintentar.' : failure.message;
    if (!(failure instanceof ApiError) || failure.status >= 500) {
      retry.value = () => run(action, focus);
    } else if ([403, 409].includes(failure.status)) {
      clearReading();
      results.value = undefined;
    }
  } finally { busy.value = false; }
  await nextTick();
  if (error.value) errorMessage.value?.focus();
  else focus?.();
}

function search(cursor?: string) {
  const text = cursor ? searchedQuery.value : query.value.trim();
  if (!text || pageBusy.value) return;
  clearReading();
  results.value = undefined;
  return run(async () => {
    results.value = await api<Results>(path + '/search', {
      body: {query: text, cursor}, signal: AbortSignal.timeout(8000),
    });
    searchedQuery.value = text;
  }, () => resultsTitle.value?.focus());
}

function choose(candidate: Result) {
  clearReading();
  return run(async () => {
    chosen.value = await api(path + '/choose', {body: {ticket: candidate.ticket}});
  }, () => openButton.value?.focus());
}

function openPage(cursor?: string, moveFocus = true) {
  const ticket = chosen.value?.ticket;
  if (!ticket || pageBusy.value) return;
  reading.value = undefined;
  children.value = undefined;
  proposal.value = undefined;
  draftTitle.value = '';
  draftContent.value = '';
  return run(async () => {
    reading.value = await api<Reading>(path + '/read', {body: {ticket, cursor}, signal: AbortSignal.timeout(8000)});
    if (chosen.value) chosen.value.page = reading.value.page;
  }, moveFocus ? () => readingTitle.value?.focus() : undefined);
}

function listChildren(cursor?: string) {
  const ticket = chosen.value?.ticket;
  if (!ticket) return;
  return run(async () => {
    children.value = await api<Results>(path + '/children', {body: {ticket, cursor}});
  }, () => childrenTitle.value?.focus());
}
function proposeChild() {
  const ticket = chosen.value?.ticket;
  const title = draftTitle.value.trim(), content = draftContent.value.trim();
  if (!ticket || !reading.value?.canDraftChild || !title || !content) return;
  proposal.value = undefined;
  return run(async () => {
    proposal.value = await api(path + '/child-proposal', {body: {ticket, title, content}});
  }, () => proposalTitle.value?.focus());
}
</script>

<template>
  <section class="notion-fixture" :aria-labelledby="heading">
    <h3 :id="heading">{{ t('Páginas Notion de laboratorio') }}</h3>
    <p class="micro">{{ t('Busca por título entre las páginas ficticias autorizadas para este espacio.') }}</p>
    <form @submit.prevent="search()">
      <label class="field"><span>{{ t('Título de la página Notion') }}</span>
        <input v-model="query" :disabled="pageBusy" maxlength="160" required/>
      </label>
      <button class="button primary small" :disabled="pageBusy || !query.trim()">{{ t('Buscar páginas autorizadas') }}</button>
    </form>
    <p v-if="busy" role="status">{{ t('Consultando el laboratorio…') }}</p>
    <p v-if="error" ref="errorMessage" role="alert" tabindex="-1">{{ t(error) }}</p>
    <button v-if="retry" type="button" class="button outline small" :disabled="pageBusy" @click="retry!()">{{ t('Reintentar') }}</button>

    <div v-if="results">
      <h4 ref="resultsTitle" tabindex="-1">{{ t('Páginas encontradas') }}</h4>
      <p v-if="!results.results.length">{{ t('No hay páginas autorizadas con ese título.') }}</p>
      <ul v-else>
        <li v-for="page in results.results" :key="page.id">
          <p><strong>{{ page.title }}</strong> · {{ page.context }}</p>
          <p v-if="!page.canRead" class="micro">{{ t('Solo metadatos') }}</p>
          <button class="button outline small" type="button" :disabled="pageBusy || !page.canRead" @click="choose(page)">
            {{ t('Elegir página de {context}', {context: page.context}) }}
          </button>
        </li>
      </ul>
      <button v-if="results.cursor" class="button outline small" type="button" :disabled="pageBusy"
        @click="search(results.cursor!)">{{ t('Ver más páginas autorizadas') }}</button>
    </div>

    <div v-if="chosen">
      <p>{{ t('Página elegida') }} · {{ chosen.page.title }} · {{ chosen.page.context }}</p>
      <button ref="openButton" class="button primary small" type="button" :disabled="pageBusy" @click="openPage()">
        {{ t('Abrir página elegida') }}
      </button>
    </div>
    <div v-if="reading" class="notion-reading">
      <h4 ref="readingTitle" tabindex="-1">{{ t('Bloques de la página elegida') }} · {{ t('Página de bloques {page}', {page: reading.blockPage}) }}</h4>
      <p>{{ reading.page.title }} · {{ reading.revision }}</p>
      <blockquote v-for="fragment in reading.fragments" :key="fragment.blockId">
        <cite>{{ t('Bloque {id}', {id: fragment.blockId}) }}</cite>
        <p>{{ fragment.text }}</p>
      </blockquote>
      <p v-if="!reading.fragments.length">{{ t('Esta página no tiene bloques de texto autorizados.') }}</p>
      <button v-if="reading.cursor" class="button outline small" type="button" :disabled="pageBusy"
        @click="openPage(reading.cursor!)">{{ t('Siguiente página de bloques') }}</button>
      <form v-if="!voice && reading.canDraftChild && !reading.write?.createChild" @submit.prevent="proposeChild">
        <label class="field"><span>{{ t('Título de la subpágina propuesta') }}</span>
          <input v-model="draftTitle" :disabled="pageBusy" maxlength="80" required/>
        </label>
        <label class="field"><span>{{ t('Contenido inicial ficticio') }}</span>
          <textarea v-model="draftContent" :disabled="pageBusy" maxlength="400" rows="2" required/>
        </label>
        <button class="button outline small" :disabled="pageBusy || !draftTitle.trim() || !draftContent.trim()">
          {{ t('Revisar propuesta de subpágina') }}
        </button>
      </form>
      <div v-if="proposal" class="notion-proposal">
        <h5 ref="proposalTitle" tabindex="-1">{{ t('Subpágina propuesta · sin crear') }}</h5>
        <dl>
          <dt>{{ t('Página padre exacta') }}</dt>
          <dd>{{ proposal.parent.title }} · {{ proposal.parent.context }} · {{ proposal.parent.revision }}</dd>
          <dt>{{ t('Título de la subpágina propuesta') }}</dt><dd>{{ proposal.title }}</dd>
          <dt>{{ t('Contenido inicial ficticio') }}</dt><dd>{{ proposal.content }}</dd>
        </dl>
        <button type="button" class="button outline small" disabled>{{ t('Crear subpágina') }}</button>
      </div>
      <button type="button" class="button outline small" :disabled="pageBusy" @click="listChildren()">
        {{ t('Ver subpáginas autorizadas') }}
      </button>
      <div v-if="children">
        <h5 ref="childrenTitle" tabindex="-1">{{ t('Subpáginas autorizadas') }}</h5>
        <p v-if="!children.results.length">{{ t('No hay subpáginas autorizadas.') }}</p>
        <ul v-else>
          <li v-for="page in children.results" :key="page.id">
            {{ page.title }} · {{ page.context }}
            <button type="button" class="button outline small" :disabled="pageBusy || !page.canRead" @click="choose(page)">
              {{ t('Elegir subpágina {title}', {title: page.title}) }}
            </button>
          </li>
        </ul>
        <button v-if="children.cursor" type="button" class="button outline small" :disabled="pageBusy"
          @click="listChildren(children.cursor!)">{{ t('Ver más subpáginas') }}</button>
      </div>
    </div>
    <StudioNotionWrite v-if="voice" voice :voice-session="voiceSession" :disabled="busy" @busy="writeBusy = $event"/>
    <StudioNotionWrite v-else :ticket="chosen?.ticket" :revision="reading?.revision" :permission="reading?.write"
      :disabled="busy" @busy="writeBusy = $event" @applied="openPage(undefined, false)" @invalidate="clearReading"/>
  </section>
</template>

<style scoped>
.notion-fixture{border-top:1px solid var(--studio-line);margin-top:1rem;padding-top:1rem;display:grid;gap:.65rem}
.notion-fixture :is(h3,h4,h5,p){margin-block:.25rem}.notion-fixture ul{padding-inline-start:1.25rem}.notion-fixture li{margin-bottom:.75rem}
.notion-reading{background:var(--studio-soft);padding:.8rem;border-radius:.75rem;overflow-wrap:anywhere}
.notion-proposal dd{margin:0 0 .45rem}.notion-reading blockquote{margin:.6rem 0;padding-inline-start:.75rem;border-inline-start:2px solid var(--studio-accent)}
</style>
