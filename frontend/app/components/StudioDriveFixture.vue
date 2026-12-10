<script setup lang="ts">
import { ApiError } from '~/composables/useApi';
type FileMetadata = {id: string; title: string; folder: string; type: 'doc' | 'sheet'; canRead: boolean};
type Candidate = FileMetadata & {ticket: string};
type Selection = {connected: boolean; revision: string; files: string[]};
type Picker = Selection & {options: FileMetadata[]};
type Preview = {file: FileMetadata; revision: string; canDraft: boolean; canWriteFixture?: boolean; canRenameFixture?: boolean; fragments: {line: number; text: string}[]};
const { t } = useStudioPreferences();
const path = 'studio/fixtures/drive';
const selection = ref<Selection>();
const options = ref<FileMetadata[]>([]);
const checked = ref<string[]>([]);
const query = ref('');
const searchedQuery = ref('');
const candidates = ref<Candidate[]>([]);
const cursor = ref<string | null>(null);
const searched = ref(false);
const chosen = ref<{file: FileMetadata; ticket: string}>();
const preview = ref<Preview>();
const line = ref(1);
const replacement = ref('');
const newName = ref('');
type Diff = {line?: number; file?: FileMetadata; before: string; after: string; digest: string; confirmation?: string};
const diff = ref<Diff>();
const fileOperation = ref<{id: string; fileId: string; rename: boolean}>();
const fileOutcome = ref('');
const fileOutcomeHeading = ref<HTMLElement>();
const diffHeading = ref<HTMLElement>();
watch([line, replacement, newName], () => { diff.value = undefined; });
const busy = ref(false);
const error = ref('');
const retry = shallowRef<() => Promise<void>>();
const dialog = ref<HTMLDialogElement>();
const pickerButton = ref<HTMLButtonElement>();
const resultsHeading = ref<HTMLElement>();
const chosenButton = ref<HTMLButtonElement>();
const previewHeading = ref<HTMLElement>();
const pickerId = useId();

async function run(action: () => Promise<void>, focus?: () => void) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  retry.value = undefined;
  try { await action(); }
  catch (cause) {
    const failure = cause as Error;
    error.value = failure.name === 'TimeoutError' ? 'La solicitud tardó demasiado. Puedes reintentar.' : failure.message;
    if (!(failure instanceof ApiError) || failure.status >= 500) retry.value = action;
    if (failure instanceof ApiError && [403, 409].includes(failure.status)) {
      clearResults();
      dialog.value?.close();
      selection.value = await api<Selection>(path + '/state').catch(() => undefined);
    }
  } finally { busy.value = false; }
  if (!error.value && focus) {
    await nextTick();
    focus();
  }
}

function clearResults() {
  candidates.value = [];
  cursor.value = null;
  searched.value = false;
  chosen.value = undefined;
  preview.value = undefined;
  diff.value = undefined;
}

function invalidateSheet(message: string) {
  clearResults();
  error.value = message;
}

function connect() {
  return run(async () => {
    selection.value = await api<Selection>(path + '/connect', {body: {}});
  }, () => pickerButton.value?.focus());
}

function pickFiles() {
  return run(async () => {
    const data = await api<Picker>(path + '/picker');
    selection.value = {connected: data.connected, revision: data.revision, files: data.files};
    options.value = data.options;
    checked.value = [...data.files];
    busy.value = false;
    await nextTick();
    dialog.value?.showModal();
  });
}

function saveFiles() {
  return run(async () => {
    selection.value = await api<Selection>(path + '/selection', {
      method: 'PUT', body: {revision: selection.value?.revision, files: checked.value},
    });
    clearResults();
    dialog.value?.close();
  });
}

function search(next?: string) {
  const input = next ? searchedQuery.value : query.value.trim();
  if (!input) return;
  clearResults();
  return run(async () => {
    const result = await api<{results: Candidate[]; cursor: string | null}>(path + '/search', {
      body: {query: input, cursor: next}, signal: AbortSignal.timeout(8000),
    });
    candidates.value = result.results;
    cursor.value = result.cursor;
    searchedQuery.value = input;
    searched.value = true;
    await nextTick();
    resultsHeading.value?.focus();
  });
}

function selectCandidate(candidate: Candidate) {
  preview.value = undefined;
  diff.value = undefined;
  newName.value = '';
  replacement.value = '';
  line.value = 1;
  chosen.value = undefined;
  return run(async () => {
    chosen.value = await api(path + '/choose', {body: {ticket: candidate.ticket}});
  }, () => chosenButton.value?.focus());
}

function readSelected() {
  const ticket = chosen.value?.ticket;
  if (!ticket) return;
  preview.value = undefined;
  diff.value = undefined;
  return run(async () => {
    preview.value = await api<Preview>(path + '/read', {body: {ticket}, signal: AbortSignal.timeout(8000)});
    await nextTick();
    previewHeading.value?.focus();
  });
}

function prepareDiff() {
  const ticket = chosen.value?.ticket;
  if (!ticket || !preview.value?.canDraft || !replacement.value.trim() || fileOperation.value) return;
  diff.value = undefined;
  return run(async () => {
    fileOutcome.value = '';
    const body = {ticket, line: line.value, replacement: replacement.value};
    if (preview.value?.canWriteFixture) {
      const result = await api<{change: Diff; digest: string; confirmation: string}>(path + '/file-writes/reviews', {
        body: {...body, operation: 'replace-line'},
      });
      diff.value = {...result.change, digest: result.digest, confirmation: result.confirmation};
    } else {
      diff.value = await api(path + '/diffs', {body});
    }
  }, () => diffHeading.value?.focus());
}

function prepareRename() {
  const ticket = chosen.value?.ticket;
  const name = newName.value.trim();
  if (!ticket || !preview.value?.canRenameFixture || !name || fileOperation.value) return;
  diff.value = undefined;
  return run(async () => {
    fileOutcome.value = '';
    const result = await api<{change: Diff; digest: string; confirmation: string}>(path + '/file-writes/reviews', {
      body: {ticket, operation: 'rename', name}, signal: AbortSignal.timeout(8000),
    });
    if (name === newName.value.trim() && ticket === chosen.value?.ticket) {
      diff.value = {...result.change, digest: result.digest, confirmation: result.confirmation};
    }
  }, () => diffHeading.value?.focus());
}

async function refreshFileReceipt(receipt: {status: string}) {
  if (receipt.status === 'confirmed') {
    const completed = fileOperation.value;
    fileOperation.value = undefined;
    fileOutcome.value = completed?.rename ? 'Nombre guardado en el laboratorio' : 'Cambio Docs guardado en el laboratorio';
    if (chosen.value && chosen.value.file.id === completed?.fileId) {
      const ticket = chosen.value.ticket;
      preview.value = await api<Preview>(path + '/read', {body: {ticket}, signal: AbortSignal.timeout(8000)}).catch(() => undefined);
      if (preview.value) chosen.value = {file: preview.value.file, ticket};
    }
  } else {
    fileOutcome.value = 'Resultado incierto. Consulta el recibo antes de decidir.';
  }
}

function checkFileReceipt() {
  return run(async () => {
    const id = fileOperation.value?.id;
    if (!id) return;
    await refreshFileReceipt(await api(path + '/file-writes/reviews/' + id, {signal: AbortSignal.timeout(8000)}));
  }, () => fileOutcomeHeading.value?.focus());
}

function applyFileDiff() {
  const review = diff.value;
  const fileId = chosen.value?.file.id;
  if (!review?.confirmation || !fileId || review.file?.id !== fileId || busy.value || fileOperation.value) return;
  fileOperation.value = {id: review.confirmation, fileId, rename: review.line === undefined};
  diff.value = undefined;
  return run(async () => {
    try {
      const receipt = await api<{status: string}>(path + '/file-writes/confirm', {
        body: {confirmation: review.confirmation, digest: review.digest, confirm: true},
        signal: AbortSignal.timeout(8000),
      });
      await refreshFileReceipt(receipt);
    } catch (cause) {
      if (cause instanceof ApiError && [403, 404, 409].includes(cause.status)) {
        fileOperation.value = undefined;
        throw cause;
      }
      fileOutcome.value = 'Resultado incierto. Consulta el recibo antes de decidir.';
    }
  }, () => fileOutcomeHeading.value?.focus());
}

onMounted(() => run(async () => { selection.value = await api<Selection>(path + '/state'); }));
</script>

<template>
  <section class="drive-fixture" aria-labelledby="drive-fixture-title">
    <h3 id="drive-fixture-title">{{ t('Documentos de laboratorio') }}</h3>
    <p class="micro">{{ t('Cuenta ficticia de Drive. La búsqueda usa títulos y carpetas de archivos seleccionados.') }}</p>
    <button v-if="selection && !selection.connected" class="button outline small" :disabled="busy" @click="connect">
      {{ t('Conectar cuenta ficticia') }}
    </button>
    <template v-if="selection?.connected">
      <div class="fixture-actions">
        <button ref="pickerButton" class="button outline small" :disabled="busy" @click="pickFiles">{{ t('Seleccionar archivos ficticios') }}</button>
        <span class="micro">{{ t('{count} archivos seleccionados', {count: selection.files.length}) }}</span>
      </div>
      <form @submit.prevent="search()">
        <label class="field"><span>{{ t('Busca un documento') }}</span>
          <input v-model="query" :disabled="busy" maxlength="160" :placeholder="t('Encuentra la guía de mantenimiento')" required/>
        </label>
        <button class="button primary small" :disabled="busy || !selection.files.length || !query.trim()">{{ t('Buscar documentos seleccionados') }}</button>
      </form>
    </template>
    <p v-if="busy" class="micro" role="status">{{ t('Consultando el laboratorio…') }}</p>
    <p v-if="error && !dialog?.open" role="alert">{{ t(error) }}</p>
    <button v-if="retry && !dialog?.open" class="button outline small" :disabled="busy" @click="run(retry!)">{{ t('Reintentar') }}</button>

    <div v-if="searched">
      <h4 ref="resultsHeading" tabindex="-1">{{ t('Resultados de documentos') }}</h4>
      <p v-if="!candidates.length">{{ t('No hay coincidencias entre los archivos seleccionados.') }}</p>
      <ul v-else>
        <li v-for="file in candidates" :key="file.id">
          <p><strong>{{ file.title }}</strong> · {{ file.folder }} · {{ file.type === 'sheet' ? 'Sheets' : 'Docs' }}</p>
          <p v-if="!file.canRead" class="micro">{{ t('Solo metadatos') }}</p>
          <button class="button outline small" :disabled="busy || !file.canRead" @click="selectCandidate(file)">
            {{ t(file.type === 'sheet' ? 'Elegir hoja de cálculo de {folder}' : 'Elegir archivo de {folder}', {folder: file.folder}) }}
          </button>
        </li>
      </ul>
      <button v-if="cursor" class="button outline small" :disabled="busy" @click="search(cursor!)">{{ t('Ver más archivos seleccionados') }}</button>
    </div>
    <div v-if="chosen" class="drive-preview">
      <p>{{ t('Archivo elegido') }} · {{ chosen.file.title }} · {{ chosen.file.folder }}</p>
      <StudioSheetFixture v-if="chosen.file.type === 'sheet'" :key="chosen.ticket" :ticket="chosen.ticket" @invalidated="invalidateSheet"/>
      <button v-else ref="chosenButton" class="button primary small" :disabled="busy" @click="readSelected">{{ t('Abrir fragmentos del archivo elegido') }}</button>
    </div>
    <div v-if="preview" class="drive-preview">
      <h4 ref="previewHeading" tabindex="-1">{{ t('Fragmentos de solo lectura') }}</h4>
      <p class="micro">{{ preview.file.title }} · {{ preview.file.folder }} · {{ preview.revision }}</p>
      <blockquote v-for="fragment in preview.fragments" :key="fragment.line">
        <cite>{{ t('Línea {line}', {line: fragment.line}) }}</cite>
        <p>{{ fragment.text }}</p>
      </blockquote>
      <form v-if="preview.canDraft && !fileOperation" @submit.prevent="prepareDiff">
        <h5>{{ t('Proponer un cambio local') }}</h5>
        <label class="field"><span>{{ t('Línea a cambiar') }}</span>
          <select v-model="line" :disabled="busy">
            <option v-for="fragment in preview.fragments" :key="fragment.line" :value="fragment.line">{{ fragment.line }}</option>
          </select>
        </label>
        <label class="field"><span>{{ t('Texto de reemplazo') }}</span>
          <input v-model="replacement" :disabled="busy" required maxlength="400"/>
        </label>
        <button class="button outline small" :disabled="busy || !replacement.trim()">{{ t('Revisar cambio local') }}</button>
      </form>
      <form v-if="preview.canRenameFixture && !fileOperation" @submit.prevent="prepareRename">
        <label class="field"><span>{{ t('Nuevo nombre del archivo') }}</span>
          <input v-model="newName" :disabled="busy" required maxlength="120"/>
        </label>
        <button class="button outline small" :disabled="busy || !newName.trim()">{{ t('Revisar renombre ficticio') }}</button>
      </form>
      <div v-if="diff" class="drive-diff">
        <h5 ref="diffHeading" tabindex="-1">{{ t('Cambio propuesto · sin aplicar') }}</h5>
        <p v-if="diff.line === undefined && diff.file">{{ t('Archivo elegido') }} · {{ diff.before }} · {{ diff.file.folder }} · {{ diff.file.id }}</p>
        <dl>
          <dt>{{ diff.line === undefined ? t('Antes') : t('Antes · línea {line}', {line: diff.line}) }}</dt><dd><del>{{ diff.before }}</del></dd>
          <dt>{{ diff.line === undefined ? t('Después') : t('Después · línea {line}', {line: diff.line}) }}</dt><dd><ins>{{ diff.after }}</ins></dd>
        </dl>
        <p v-if="!diff.confirmation" class="micro">{{ t('La aplicación de cambios no está habilitada en el laboratorio.') }}</p>
        <button type="button" class="button outline small" :disabled="busy || !diff.confirmation" @click="applyFileDiff">
          {{ t(diff.line === undefined ? 'Confirmar renombre ficticio' : 'Aplicar cambio') }}
        </button>
        <button v-if="diff.line === undefined" type="button" class="button outline small" @click="diff = undefined">{{ t('Cancelar') }}</button>
      </div>
    </div>

    <div v-if="fileOutcome" aria-live="polite">
      <h5 ref="fileOutcomeHeading" tabindex="-1">{{ t(fileOutcome) }}</h5>
      <button v-if="fileOperation" type="button" class="button outline small" :disabled="busy" @click="checkFileReceipt">
        {{ t('Consultar estado') }}
      </button>
    </div>
    <dialog ref="dialog" class="drive-dialog" :aria-labelledby="pickerId" @close="pickerButton?.focus()" @cancel="busy && $event.preventDefault()">
      <h4 :id="pickerId">{{ t('Selector ficticio de archivos') }}</h4>
      <p>{{ t('Elige qué archivos puede encontrar y abrir Studio.') }}</p>
      <fieldset :disabled="busy">
        <legend>{{ t('Archivos ficticios disponibles') }}</legend>
        <label v-for="file in options" :key="file.id">
          <input v-model="checked" type="checkbox" :value="file.id"/> {{ file.title }} · {{ file.folder }}
        </label>
      </fieldset>
      <p v-if="error" role="alert">{{ t(error) }}</p>
      <div class="fixture-actions">
        <button type="button" class="button outline small" autofocus :disabled="busy" @click="dialog?.close()">{{ t('Cancelar') }}</button>
        <button type="button" class="button primary small" :disabled="busy" @click="saveFiles">{{ t('Guardar archivos seleccionados') }}</button>
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.drive-fixture{border-top:1px solid var(--studio-line);margin-top:1rem;padding-top:1rem;display:grid;gap:.65rem}
.drive-fixture :is(h3,h4,p){margin-block:.25rem}.drive-fixture ul{padding-left:1.25rem}.drive-fixture li{margin-bottom:.75rem}
.fixture-actions{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem}
.drive-dialog{color:var(--studio-text);background:var(--studio-card);border:1px solid var(--studio-line);border-radius:1rem;max-width:min(32rem,calc(100vw - 2rem));padding:1rem}
.drive-dialog::backdrop{background:#100d12b8}.drive-dialog label{display:block;padding:.25rem}.drive-dialog fieldset{margin-block:.75rem}
.drive-preview{background:var(--studio-soft);padding:.8rem;border-radius:.75rem;overflow-wrap:anywhere}.drive-diff dd{margin:0 0 .45rem}.drive-preview blockquote{margin:.6rem 0;padding-inline-start:.75rem;border-inline-start:2px solid var(--studio-accent)}
</style>
