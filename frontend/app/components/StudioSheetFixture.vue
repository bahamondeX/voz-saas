<script setup lang="ts">
import { ApiError } from '~/composables/useApi';

type Tab = {id: string; name: string; ranges: string[]};
type Value = {kind: 'text' | 'number' | 'formula'; value: string | number};
type Cell = Value & {address: string; canDraft: boolean};
type Preview = {sheet: string; range: string; revision: string; cells: Cell[]; ticket: string};
type Diff = {before: Value; after: Value; cell: string; range: string; digest: string; applyAvailable: false};

const props = defineProps<{ticket: string}>();
const emit = defineEmits<{invalidated: [message: string]}>();
const {t} = useStudioPreferences();
const path = 'studio/fixtures/drive/sheets';
const tabs = ref<Tab[]>([]);
const selectedTab = ref('');
const tab = computed(() => tabs.value.find(item => item.id === selectedTab.value));
const range = ref('');
const cell = ref('');
const replacement = ref('');
const preview = ref<Preview>();
const diff = ref<Diff>();
const editable = computed(() => preview.value?.cells.filter(item => item.canDraft) ?? []);
const busy = ref(false);
const error = ref('');
const retry = shallowRef<() => Promise<void>>();
const tabPicker = ref<HTMLSelectElement>();
const previewTitle = ref<HTMLElement>();
const diffTitle = ref<HTMLElement>();

function resetPreview() {
  preview.value = undefined;
  diff.value = undefined;
  cell.value = '';
  replacement.value = '';
  retry.value = undefined;
}

watch(selectedTab, () => { range.value = ''; resetPreview(); });
watch(range, resetPreview);
watch([cell, replacement], () => { diff.value = undefined; retry.value = undefined; });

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

function propose() {
  const ticket = preview.value?.ticket;
  if (!ticket || !cell.value || !replacement.value.trim()) return;
  diff.value = undefined;
  return run(async () => {
    diff.value = await api<Diff>(path + '/diffs', {body: {ticket, cell: cell.value, replacement: replacement.value}});
    await nextTick();
    diffTitle.value?.focus();
  });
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
      <form v-if="editable.length" @submit.prevent="propose">
        <label class="field"><span>{{ t('Celda con permiso de borrador') }}</span>
          <select v-model="cell" :disabled="busy" required>
            <option value="">{{ t('Elige una celda') }}</option>
            <option v-for="item in editable" :key="item.address" :value="item.address">{{ item.address }}</option>
          </select>
        </label>
        <label class="field"><span>{{ t('Texto literal de reemplazo') }}</span>
          <input v-model="replacement" :disabled="busy" maxlength="120" required/>
        </label>
        <button class="button outline small" :disabled="busy || !cell || !replacement.trim()">{{ t('Revisar cambio de celda') }}</button>
      </form>
      <div v-if="diff" class="sheet-diff">
        <h5 ref="diffTitle" tabindex="-1">{{ t('Cambio propuesto · sin aplicar') }}</h5>
        <p>{{ diff.range }} · {{ diff.cell }}</p>
        <dl>
          <dt>{{ t('Valor actual') }}</dt><dd><del>{{ diff.before.value }}</del></dd>
          <dt>{{ t('Nuevo texto literal') }}</dt><dd><ins>{{ diff.after.value }}</ins></dd>
        </dl>
        <p class="micro">{{ t('La aplicación de cambios no está habilitada en el laboratorio.') }}</p>
        <button type="button" class="button outline small" disabled>{{ t('Aplicar cambio') }}</button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.sheet-fixture{display:grid;gap:.65rem}
.sheet-cells{display:grid;grid-template-columns:auto minmax(0,1fr);gap:.25rem .5rem}.sheet-cells dd,.sheet-diff dd{margin:0;overflow-wrap:anywhere}
.sheet-diff{margin-top:.65rem}
</style>
