<script setup lang="ts">
import { ApiError } from '~/composables/useApi';

type Calendar = {id: string; name: string; availability: boolean; create: boolean};
type Availability = {resource: string; slots: string[]; durationMinutes: number};
type Review = {
  id: string; digest: string; expires: number;
  payload: {resource: string; summary: string; start: string; end: string; timezone: string; baseVersion: number};
};
type Receipt = {fixture: true; eventId: string; chargeCents: 0};
type Status = 'pending' | 'cancelled' | 'done' | 'uncertain' | 'expired' | 'stale' | 'sent' | 'revoked' | 'rejected';

const props = defineProps<{workspace: string; timezone: string; version: number; flush: () => Promise<void>}>();
const { t, locale } = useStudioPreferences();
const path = 'studio/fixtures/calendar';
const storageKey = 'voz.studio.calendar-fixture.' + props.workspace;
const availability = ref<Availability>();
const calendars = ref<Calendar[]>([]);
const selectedId = ref('');
const selected = computed(() => calendars.value.find(item => item.id === selectedId.value));
const canReview = computed(() => !!selected.value?.create && !!selected.value.availability &&
  availability.value?.resource === selectedId.value && !!slot.value);
const slot = ref('');
const summary = ref('');
const timezone = ref(props.timezone || 'America/Lima');
const review = ref<Review>();
const operation = ref('');
const status = ref<Status>();
const receipt = ref<Receipt>();
const busy = ref(false);
const message = ref('');
const now = ref(Date.now());
const dialog = ref<HTMLDialogElement>();
const reviewButton = ref<HTMLButtonElement>();
const statusText = ref<HTMLElement>();
const reviewTitle = useId();
const canConfirm = computed(() => !!review.value && review.value.expires * 1000 > now.value &&
  review.value.payload.baseVersion === props.version && status.value === 'pending');
const statusLabels: Record<Status, string> = {
  pending: 'Pendiente de confirmación', sent: 'Enviado. Consultando el resultado…', done: 'Cita de prueba confirmada',
  uncertain: 'Resultado incierto. Pendiente de conciliación.', cancelled: 'Cita de prueba cancelada',
  expired: 'La revisión venció', stale: 'Cambió el borrador. Revisa de nuevo la cita.',
  revoked: 'La autorización de la cita cambió.', rejected: 'El adaptador rechazó la cita de prueba.',
};

function format(value: string, zone: string) {
  try {
    return new Intl.DateTimeFormat(locale.value === 'en' ? 'en' : 'es-PE', {
      timeZone: zone, dateStyle: 'medium', timeStyle: 'short',
    }).format(new Date(value));
  } catch {
    return value;
  }
}

function remember(id: string) {
  try {
    if (id) sessionStorage.setItem(storageKey, id);
    else sessionStorage.removeItem(storageKey);
  } catch { /* The operation remains accessible in this tab. */ }
}

async function loadCalendars() {
  try {
    const result = await api<{calendars: Calendar[]}>(path + '/calendars');
    calendars.value = result.calendars;
    if (!selected.value) selectedId.value = calendars.value[0]?.id || '';
    await loadSlots();
  } catch (error) {
    availability.value = undefined;
    message.value = (error as Error).message;
  }
}

async function loadSlots() {
  const resource = selectedId.value;
  if (!selected.value?.availability) {
    availability.value = undefined;
    slot.value = '';
    return;
  }
  try {
    const result = await api<Availability>(path + '/availability?' + new URLSearchParams({resource}));
    if (resource !== selectedId.value) return;
    availability.value = result;
    if (!result.slots.includes(slot.value)) slot.value = '';
  } catch (error) {
    if (resource !== selectedId.value) return;
    availability.value = undefined;
    message.value = (error as Error).message;
  }
}

function changeCalendar() {
  slot.value = '';
  availability.value = undefined;
  message.value = '';
  void loadSlots();
}

async function prepare() {
  if (busy.value || !canReview.value || !availability.value || !slot.value || !summary.value.trim() || operation.value) return;
  busy.value = true;
  message.value = '';
  try {
    await props.flush();
    await nextTick();
    review.value = await api<Review>(path + '/proposals', {body: {
      resource: availability.value.resource, start: slot.value, summary: summary.value,
      timezone: timezone.value, baseVersion: props.version,
    }});
    status.value = 'pending';
    now.value = Date.now();
    busy.value = false;
    await nextTick();
    dialog.value?.showModal();
  } catch (error) {
    message.value = (error as Error).message;
  } finally { busy.value = false; }
}

async function readStatus(rejected = false) {
  try {
    const result = await api<{status: Status; receipt: Receipt | null}>(path + '/proposals/' + operation.value);
    // A pending row does not disprove a timed-out request unless the server explicitly rejected it.
    status.value = result.status === 'pending' ? (rejected ? 'stale' : 'uncertain') : result.status;
    receipt.value = result.receipt ?? undefined;
    if (result.status === 'done') await loadSlots();
  } catch (error) {
    status.value = error instanceof ApiError && error.status === 404 ? 'revoked' : 'uncertain';
  }
}

async function queryStatus() {
  if (!operation.value || busy.value) return;
  busy.value = true;
  message.value = '';
  try { await readStatus(); }
  finally { busy.value = false; }
}

async function confirm() {
  if (!canConfirm.value || !review.value || busy.value) return;
  if (review.value.expires * 1000 <= Date.now()) { now.value = Date.now(); return; }
  busy.value = true;
  const {id, digest} = review.value;
  operation.value = id;
  remember(id);
  status.value = 'sent';
  dialog.value?.close();
  await nextTick();
  statusText.value?.focus();
  try {
    const result = await api<Receipt>(path + '/proposals/' + id + '/confirm', {
      body: {digest}, signal: AbortSignal.timeout(10000),
    });
    if (result?.fixture !== true || !result.eventId || result.chargeCents !== 0) throw new Error();
    receipt.value = result;
    status.value = 'done';
    await loadSlots();
  } catch (error) {
    status.value = error instanceof ApiError && error.status === 404 ? 'revoked' : 'uncertain';
    if (error instanceof ApiError && [403, 409, 429].includes(error.status)) {
      message.value = error.message;
      await readStatus(true);
    }
  } finally { busy.value = false; }
}

async function cancel() {
  if (!review.value || busy.value) return;
  busy.value = true;
  message.value = '';
  try {
    await api(path + '/proposals/' + review.value.id + '/cancel', {body: {}});
    status.value = 'cancelled';
    dialog.value?.close();
    review.value = undefined;
  } catch (error) {
    message.value = (error as Error).message;
  } finally { busy.value = false; }
}

function startAnother() {
  if (busy.value || status.value === 'uncertain' || status.value === 'sent') return;
  remember('');
  operation.value = '';
  review.value = undefined;
  status.value = undefined;
  receipt.value = undefined;
  message.value = '';
  void loadCalendars();
  nextTick(() => reviewButton.value?.focus());
}

watch(review, (value, _, cleanup) => {
  if (!value) return;
  const timer = setTimeout(() => { now.value = Date.now(); }, Math.max(0, value.expires * 1000 - Date.now()));
  cleanup(() => clearTimeout(timer));
});

onMounted(() => {
  void loadCalendars();
  try { operation.value = sessionStorage.getItem(storageKey) || ''; } catch { /* Storage may be disabled. */ }
  if (operation.value) void queryStatus();
});
</script>

<template>
  <section class="card form-card calendar-fixture" aria-labelledby="calendar-fixture-heading">
    <h2 id="calendar-fixture-heading">{{ t('Citas de laboratorio') }}</h2>
    <p>{{ t('Calendario de prueba. Los eventos son ficticios y no generan cargos.') }}</p>
    <form v-if="!operation" @submit.prevent="prepare">
      <fieldset :disabled="busy">
        <label class="field"><span>{{ t('Calendario del agente') }}</span>
          <select v-model="selectedId" required @change="changeCalendar">
            <option value="">{{ t('Selecciona un calendario') }}</option>
            <option v-for="calendar in calendars" :key="calendar.id" :value="calendar.id">{{ t(calendar.name) }}</option>
          </select>
        </label>
        <p v-if="!calendars.length" class="micro">{{ t('Este agente no tiene calendarios autorizados en el laboratorio.') }}</p>
        <p v-else-if="selected && (!selected.create || !selected.availability)" class="micro">
          {{ t('La revisión requiere acceso a disponibilidad y permiso de creación para este calendario.') }}
        </p>
        <label class="field"><span>{{ t('Zona horaria IANA') }}</span><input v-model.trim="timezone" required maxlength="80"/></label>
        <label class="field"><span>{{ t('Inicio disponible') }}</span>
          <select v-model="slot" required>
            <option value="">{{ t('Selecciona un horario') }}</option>
            <option v-for="start in availability?.slots" :key="start" :value="start">{{ format(start, timezone) }}</option>
          </select>
        </label>
        <label class="field"><span>{{ t('Resumen de la cita de prueba') }}</span><input v-model.trim="summary" required maxlength="120"/></label>
        <button ref="reviewButton" class="button primary small" :disabled="!canReview">{{ t('Revisar cita de prueba') }}</button>
      </fieldset>
    </form>

    <p v-if="status && status !== 'pending'" ref="statusText" tabindex="-1" role="status">{{ t(statusLabels[status]) }}</p>
    <p v-if="receipt">{{ t('Recibo de prueba {id}', {id: receipt.eventId}) }}</p>
    <div v-if="operation" class="fixture-actions">
      <button class="button outline small" type="button" :disabled="busy" @click="queryStatus">{{ t('Consultar estado') }}</button>
      <button v-if="status && !['uncertain','sent'].includes(status)" class="button outline small" type="button" :disabled="busy" @click="startAnother">{{ t('Preparar otra cita') }}</button>
    </div>
    <p v-if="message && !dialog?.open" role="alert">{{ t(message) }}</p>

    <dialog ref="dialog" class="fixture-dialog" :aria-labelledby="reviewTitle" @cancel.prevent="cancel"
      @close="status !== 'sent' && nextTick(() => reviewButton?.focus())">
      <template v-if="review">
        <h3 :id="reviewTitle">{{ t('Revisión de la cita de prueba') }}</h3>
        <dl>
          <div><dt>{{ t('Calendario') }}</dt><dd>{{ t(calendars.find(calendar => calendar.id === review?.payload.resource)?.name || review.payload.resource) }}</dd></div>
          <div><dt>{{ t('Zona horaria IANA') }}</dt><dd>{{ review.payload.timezone }}</dd></div>
          <div><dt>{{ t('Inicio') }}</dt><dd>{{ format(review.payload.start, review.payload.timezone) }}</dd></div>
          <div><dt>{{ t('Fin') }}</dt><dd>{{ format(review.payload.end, review.payload.timezone) }}</dd></div>
          <div><dt>{{ t('Resumen de la cita de prueba') }}</dt><dd>{{ review.payload.summary }}</dd></div>
        </dl>
        <p v-if="!canConfirm" role="alert">{{ t(review.payload.baseVersion !== version ? statusLabels.stale : statusLabels.expired) }}</p>
        <p v-if="message" role="alert">{{ t(message) }}</p>
        <div class="fixture-actions">
          <button autofocus type="button" class="button outline small" :disabled="busy" @click="cancel">{{ t('Cancelar revisión y corregir') }}</button>
          <button type="button" class="button primary small" :disabled="busy || !canConfirm" @click="confirm">{{ t('Confirmar cita de prueba') }}</button>
        </div>
      </template>
    </dialog>
  </section>
</template>

<style scoped>
.calendar-fixture{margin-block:1rem}.calendar-fixture fieldset{border:0;padding:0;margin:0;min-width:0}.fixture-actions{display:flex;gap:.5rem;flex-wrap:wrap}
.fixture-dialog{max-width:min(35rem,calc(100vw - 2rem));padding:1.25rem;border:1px solid var(--studio-line);border-radius:1rem;background:var(--studio-card);color:var(--studio-text)}
.fixture-dialog::backdrop{background:#100d12b8}.fixture-dialog dl{display:grid;gap:.5rem}.fixture-dialog dt{font-weight:700}.fixture-dialog dd{margin:0;overflow-wrap:anywhere}
</style>
