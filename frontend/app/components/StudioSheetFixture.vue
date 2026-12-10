<script setup lang="ts">
import { ApiError } from '~/composables/useApi';

type Tab = {id: string; name: string; ranges: string[]};
type Value = {kind: 'text' | 'number' | 'formula'; value: string | number};
type Cell = Value & {address: string; canDraft: boolean};
type Preview = {sheet: string; range: string; revision: string; cells: Cell[]; ticket: string};
type Edit = {cell: string; replacement: string};
type Diff = {changes: {before: Value; after: Value; cell: string}[]; range: string; digest: string; applyAvailable: false; canSaveFixture?: boolean; operationId?: string; confirmation?: string};

const props = defineProps<{ticket: string}>();
const emit = defineEmits<{invalidated: [message: string]}>();
const {t} = useStudioPreferences();
const path = 'studio/fixtures/drive/sheets';
const tabs = ref<Tab[]>([]);
const selectedTab = ref('');
const tab = computed(() => tabs.value.find(item => item.id === selectedTab.value));
const range = ref('');
const edits = ref<Edit[]>([{cell: '', replacement: ''}]);
const sheetForm = ref<HTMLFormElement>();
const ready = computed(() => edits.value.every(edit => edit.cell && edit.replacement.trim()));
const preview = ref<Preview>();
const diff = ref<Diff>();
const editable = computed(() => preview.value?.cells.filter(item => item.canDraft) ?? []);
const busy = ref(false);
const error = ref('');
const retry = shallowRef<() => Promise<void>>();
const tabPicker = ref<HTMLSelectElement>();
const previewTitle = ref<HTMLElement>();
const diffTitle = ref<HTMLElement>();
const receiptTitle = ref<HTMLElement>();
const pending = ref<{operationId: string; digest: string}>();
const outcome = ref('');


function resetPreview() {
  preview.value = undefined;
  diff.value = undefined;
  edits.value = [{cell: '', replacement: ''}];
  retry.value = undefined;
}

watch(selectedTab, () => { range.value = ''; resetPreview(); });
watch(range, resetPreview);
watch(edits, () => { diff.value = undefined; retry.value = undefined; }, {deep: true});

async function run(action: () => Promise<void>, focus?: () => void) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  retry.value = undefined;
  try { await action(); }
  catch (cause) {
    const failure = cause as Error;
    error.value = failure.name === 'TimeoutError'
      ? 'La solicitud tardó demasiado. Puedes reintentar.' : failure.message;
    if (failure instanceof ApiError && [403, 409].includes(failure.status)) {
      resetPreview();
      tabs.value = [];
      selectedTab.value = '';
      emit('invalidated', error.value);
    }
    if (!(failure instanceof ApiError) || failure.status >= 500) retry.value = action;
  } finally { busy.value = false; }
  if (!error.value && focus) {
    await nextTick();
    focus();
  }
}

function loadTabs() {
  return run(async () => {
    const result = await api<{sheets: Tab[]}>(path, {body: {ticket: props.ticket}});
    tabs.value = result.sheets;
  }, () => tabPicker.value?.focus());
}

function openRange() {
  if (!tab.value || !range.value) return;
  resetPreview();
  return run(async () => {
    preview.value = await api<Preview>(path + '/preview', {
      body: {ticket: props.ticket, sheet: selectedTab.value, range: range.value},
      signal: AbortSignal.timeout(8000),
    });
    await nextTick();
    previewTitle.value?.focus();
  });
}

async function addEdit() {
  edits.value.push({cell: '', replacement: ''});
  await nextTick();
  sheetForm.value?.querySelectorAll('select').item(edits.value.length - 1)?.focus();
}

function propose() {
  const ticket = preview.value?.ticket;
  if (!ticket || !ready.value || pending.value) return;
  diff.value = undefined;
  const changes = edits.value.map(edit => ({...edit}));
  return run(async () => {
    diff.value = await api<Diff>(path + '/diffs', {
      body: changes.length === 1 ? {ticket, ...changes[0]} : {ticket, edits: changes},
    });
    await nextTick();
    diffTitle.value?.focus();
  });
}

function finishSave() {
  pending.value = undefined;
  outcome.value = 'Lote guardado en el laboratorio';
  resetPreview();
}

async function saveBatch() {
  const review = diff.value;
  if (!review?.canSaveFixture || !review.confirmation || !review.operationId || busy.value || pending.value) return;
  pending.value = {operationId: review.operationId, digest: review.digest};
  diff.value = undefined;
  await run(async () => {
    try {
      await api(path + '/fixture-confirm', {
        body: {confirmation: review.confirmation, digest: review.digest, confirm: true},
        signal: AbortSignal.timeout(8000),
      });
      finishSave();
    } catch (cause) {
      if (cause instanceof ApiError && [403, 404, 409].includes(cause.status)) {
        pending.value = undefined;
        throw cause;
      }
      outcome.value = 'Resultado incierto. Consulta el recibo antes de decidir.';
    }
  }, () => receiptTitle.value?.focus());
}

function checkReceipt() {
  const request = pending.value;
  if (!request) return;
  return run(async () => {
    try {
      await api(path + '/fixture-receipts/' + request.operationId + '?digest=' + request.digest, {
        signal: AbortSignal.timeout(8000),
      });
      finishSave();
    } catch (cause) {
      if (!(cause instanceof ApiError) || ![404, 409].includes(cause.status)) throw cause;
      outcome.value = 'Sin confirmación. El lote sigue pendiente de conciliación.';
    }
  }, () => receiptTitle.value?.focus());
}

onMounted(loadTabs);
</script>

<template>
  <section class="sheet-fixture" :aria-label="t('Hoja de cálculo ficticia')">
    <p v-if="!busy && !error && !tabs.length">{{ t('Este libro no tiene pestañas con lectura autorizada.') }}</p>
    <form v-if="tabs.length" @submit.prevent="openRange">
      <label class="field"><span>{{ t('Pestaña autorizada') }}</span>
        <select ref="tabPicker" v-model="selectedTab" :disabled="busy" required>
          <option value="">{{ t('Elige una pestaña') }}</option>
          <option v-for="item in tabs" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <label v-if="tab" class="field"><span>{{ t('Rango autorizado') }}</span>
        <select v-model="range" :disabled="busy" required>
          <option value="">{{ t('Elige un rango') }}</option>
          <option v-for="area in tab.ranges" :key="area" :value="area">{{ area }}</option>
        </select>
      </label>
      <button class="button outline small" :disabled="busy || !range">{{ t('Abrir rango elegido') }}</button>
    </form>
    <p v-if="busy" role="status">{{ t('Consultando el laboratorio…') }}</p>
    <p v-if="error" role="alert">{{ t(error) }}</p>
    <button v-if="retry" type="button" class="button outline small" :disabled="busy" @click="run(retry!)">{{ t('Reintentar') }}</button>

    <div v-if="preview">
      <h4 ref="previewTitle" tabindex="-1">{{ t('Vista previa de celdas') }}</h4>
      <p class="micro">{{ preview.sheet }} · {{ preview.range }} · {{ preview.revision }}</p>
      <p class="micro">{{ t('Las fórmulas se muestran como texto sin evaluarlas.') }}</p>
      <dl class="sheet-cells">
        <template v-for="item in preview.cells" :key="item.address">
          <dt>{{ item.address }}</dt><dd>{{ item.value }}</dd>
        </template>
      </dl>
      <form v-if="editable.length && !pending" ref="sheetForm" @submit.prevent="propose">
        <fieldset v-for="(edit, index) in edits" :key="index" :disabled="busy" class="sheet-edit">
          <legend>{{ t('Cambio {index}', {index: index + 1}) }}</legend>
          <label class="field"><span>{{ t('Celda con permiso de borrador') }}</span>
            <select v-model="edit.cell" required>
              <option value="">{{ t('Elige una celda') }}</option>
              <option v-for="item in editable" :key="item.address" :value="item.address"
                :disabled="edits.some((other, position) => position !== index && other.cell === item.address)">
                {{ item.address }}
              </option>
            </select>
          </label>
          <label class="field"><span>{{ t('Texto literal de reemplazo') }}</span>
            <input v-model="edit.replacement" maxlength="120" required/>
          </label>
          <button v-if="edits.length > 1" type="button" class="button outline small" @click="edits.splice(index, 1)">
            {{ t('Quitar cambio {index}', {index: index + 1}) }}
          </button>
        </fieldset>
        <div class="sheet-actions">
          <button v-if="edits.length < Math.min(4, editable.length)" type="button" class="button outline small"
            :disabled="busy" @click="addEdit">{{ t('Añadir otra celda') }}</button>
          <button class="button outline small" :disabled="busy || !ready">{{ t('Revisar cambios de celdas') }}</button>
        </div>
      </form>
      <div v-if="diff" class="sheet-diff">
        <h5 ref="diffTitle" tabindex="-1">{{ t('Cambio propuesto · sin aplicar') }}</h5>
        <p>{{ preview.sheet }} · {{ diff.range }}</p>
        <div v-for="change in diff.changes" :key="change.cell">
          <h6>{{ change.cell }}</h6>
          <dl>
            <dt>{{ t('Valor actual') }}</dt><dd><del>{{ change.before.value }}</del></dd>
            <dt>{{ t('Nuevo texto literal') }}</dt><dd><ins>{{ change.after.value }}</ins></dd>
          </dl>
        </div>
        <template v-if="diff.canSaveFixture">
          <button type="button" class="button outline small" :disabled="busy" @click="saveBatch">
            {{ t('Guardar lote ficticio') }}
          </button>
          <button type="button" class="button outline small" :disabled="busy" @click="diff = undefined">{{ t('Cancelar') }}</button>
        </template>
        <p v-else class="micro">{{ t('La aplicación de cambios no está habilitada en el laboratorio.') }}</p>
        <button type="button" class="button outline small" disabled>{{ t('Aplicar cambio') }}</button>
      </div>
    </div>
    <div v-if="outcome" aria-live="polite">
      <h5 ref="receiptTitle" tabindex="-1">{{ t(outcome) }}</h5>
      <button v-if="pending" type="button" class="button outline small" :disabled="busy" @click="checkReceipt">
        {{ t('Consultar estado') }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.sheet-fixture{display:grid;gap:.65rem}
.sheet-cells{display:grid;grid-template-columns:auto minmax(0,1fr);gap:.25rem .5rem}.sheet-cells dd,.sheet-diff dd{margin:0;overflow-wrap:anywhere}
.sheet-diff{margin-top:.65rem}
.sheet-diff h6{font-size:.9rem;margin:.75rem 0 .25rem}.sheet-edit{min-width:0;border:1px solid var(--studio-line);margin:.5rem 0;padding:.5rem}
.sheet-actions{display:flex;gap:.5rem;flex-wrap:wrap}
</style>
