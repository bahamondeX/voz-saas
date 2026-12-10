<script setup lang="ts">
import { ApiError } from '~/composables/useApi';

type Ticket = {id: number; reference: string; subject: string; context: string};
type Candidate = Ticket & {ticket: string};
type Choice = {target: Ticket; ticket: string; revision: string; canNote: boolean};
type Review = {target: Ticket; revision: string; operationId: string; digest: string; note: {body: string; public: false}};
type State = 'confirmed' | 'cancelled' | 'expired' | 'revoked' | 'stale' | 'uncertain';
type Receipt = {operationId: string; status: State | 'pending'};

const {t} = useStudioPreferences();
const path = 'studio/fixtures/zendesk';
const query = ref('');
const matches = ref<Candidate[]>();
const chosen = ref<Choice>();
const draft = ref('');
const review = ref<Review>();
const operation = ref<string>();
const receiptId = ref<string>();
const state = ref<State>();
const busy = ref(false);
const error = ref('');
const resultsTitle = ref<HTMLElement>();
const choiceTitle = ref<HTMLElement>();
const reviewTitle = ref<HTMLElement>();
const resultTitle = ref<HTMLElement>();
const errorTitle = ref<HTMLElement>();

const labels = {
  confirmed: 'Nota interna ficticia confirmada',
  cancelled: 'Nota interna ficticia cancelada',
  expired: 'La revisión ficticia venció.',
  revoked: 'El permiso cambió. No se aplicó la nota.',
  stale: 'El ticket cambió. No se aplicó la nota.',
  uncertain: 'Resultado incierto. Consulta el recibo antes de decidir.',
} as const;

async function run(task: () => Promise<void>, focus: () => void) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { await task(); }
  catch (cause) {
    error.value = 'No se pudo consultar el laboratorio de Zendesk. Puedes reintentar.';
    if (cause instanceof ApiError && [403, 404, 409].includes(cause.status)) {
      chosen.value = undefined;
      matches.value = undefined;
      review.value = undefined;
      draft.value = '';
    }
  } finally { busy.value = false; }
  await nextTick();
  if (error.value) errorTitle.value?.focus();
  else focus();
}

function search() {
  return run(async () => {
    chosen.value = undefined;
    review.value = undefined;
    draft.value = '';
    matches.value = undefined;
    const response = await api<{results: Candidate[]}>(path + '/search', {
      body: {query: query.value.trim()}, signal: AbortSignal.timeout(8000),
    });
    matches.value = response.results;
  }, () => resultsTitle.value?.focus());
}

function choose(candidate: Candidate) {
  return run(async () => {
    chosen.value = undefined;
    review.value = undefined;
    draft.value = '';
    chosen.value = await api<Choice>(path + '/choose', {body: {ticket: candidate.ticket}, signal: AbortSignal.timeout(8000)});
  }, () => choiceTitle.value?.focus());
}

function prepare() {
  if (!chosen.value?.canNote || !draft.value.trim() || operation.value) return;
  return run(async () => {
    const target = chosen.value!;
    state.value = undefined;
    receiptId.value = undefined;
    review.value = await api<Review>(path + '/review', {
      body: {ticket: target.ticket, revision: target.revision, text: draft.value.trim()},
      signal: AbortSignal.timeout(8000),
    });
  }, () => reviewTitle.value?.focus());
}

function applyReceipt(receipt: Receipt) {
  if (receipt.operationId !== operation.value || (receipt.status !== 'pending'
      && !Object.prototype.hasOwnProperty.call(labels, receipt.status))) throw new Error('Invalid fixture receipt');
  state.value = receipt.status === 'pending' ? 'uncertain' : receipt.status;
  if (receipt.status !== 'pending' && receipt.status !== 'uncertain') operation.value = undefined;
  if (receipt.status === 'confirmed') receiptId.value = receipt.operationId;
  if (receipt.status === 'confirmed' || receipt.status === 'revoked' || receipt.status === 'stale') {
    chosen.value = undefined;
  }
  if (receipt.status === 'revoked' || receipt.status === 'stale') matches.value = undefined;
}

async function reconcile() {
  if (!operation.value) return;
  try {
    applyReceipt(await api<Receipt>(`${path}/reviews/${operation.value}`, {signal: AbortSignal.timeout(8000)}));
  } catch {
    state.value = 'uncertain';
  }
}

function complete(action: 'confirm' | 'cancel') {
  return run(async () => {
    if (!review.value) return;
    const plan = review.value;
    operation.value = plan.operationId;
    review.value = undefined;
    draft.value = '';
    state.value = 'uncertain';
    try {
      applyReceipt(await api<Receipt>(`${path}/reviews/${plan.operationId}/${action}`, {
        body: action === 'confirm' ? {confirm: true, digest: plan.digest} : {},
        signal: AbortSignal.timeout(8000),
      }));
    } catch {
      await reconcile();
    }
  }, () => resultTitle.value?.focus());
}
</script>

<template>
  <section aria-labelledby="zendesk-fixture-title" class="zendesk-fixture">
    <h3 id="zendesk-fixture-title">{{ t('Tickets Zendesk de laboratorio') }}</h3>
    <form @submit.prevent="search">
      <label class="field"><span>{{ t('Referencia o asunto del ticket') }}</span>
        <input v-model="query" :disabled="busy" maxlength="120" required/>
      </label>
      <button class="button outline small" :disabled="busy || !query.trim()">{{ t('Buscar tickets autorizados') }}</button>
    </form>
    <p v-if="busy" role="status">{{ t('Consultando el laboratorio…') }}</p>
    <p v-if="error" ref="errorTitle" tabindex="-1" role="alert">{{ t(error) }}</p>
    <div v-if="matches">
      <h4 ref="resultsTitle" tabindex="-1">{{ t('Tickets encontrados') }}</h4>
      <p v-if="!matches.length">{{ t('No hay tickets autorizados con esa referencia.') }}</p>
      <ul v-else>
        <li v-for="item in matches" :key="item.id">
          <p>{{ item.reference }} · {{ item.subject }} · {{ item.context }}</p>
          <button type="button" class="button outline small" :disabled="busy" @click="choose(item)">
            {{ t('Elegir ticket {reference}', {reference: item.reference}) }}
          </button>
        </li>
      </ul>
    </div>
    <div v-if="chosen">
      <h4 ref="choiceTitle" tabindex="-1">{{ t('Ticket elegido') }}</h4>
      <p>{{ chosen.target.reference }} · {{ chosen.target.subject }} · {{ chosen.target.context }}</p>
      <form v-if="chosen.canNote && !review && !operation" @submit.prevent="prepare">
        <label class="field"><span>{{ t('Texto de la nota interna') }}</span>
          <textarea v-model="draft" :disabled="busy" maxlength="400" rows="3" required/>
        </label>
        <button class="button outline small" :disabled="busy || !draft.trim()">{{ t('Revisar nota interna') }}</button>
      </form>
    </div>
    <section v-if="review" class="zendesk-review" aria-labelledby="zendesk-review-title">
      <h4 id="zendesk-review-title" ref="reviewTitle" tabindex="-1">{{ t('Revisión de la nota interna') }}</h4>
      <dl>
        <dt>{{ t('Destino exacto') }}</dt><dd>{{ review.target.reference }} · {{ review.target.subject }} · #{{ review.target.id }}</dd>
        <dt>{{ t('Permiso de laboratorio') }}</dt><dd>{{ t('Añadir nota interna') }}</dd>
        <dt>{{ t('Visibilidad') }}</dt><dd>{{ t('Privada para agentes autorizados') }}</dd>
        <dt>{{ t('Revisión') }}</dt><dd>{{ review.revision }}</dd>
        <dt>{{ t('Después') }}</dt><dd class="note">{{ review.note.body }}</dd>
      </dl>
      <div class="zendesk-actions">
        <button type="button" class="button primary small" :disabled="busy" @click="complete('confirm')">{{ t('Confirmar nota ficticia') }}</button>
        <button type="button" class="button outline small" :disabled="busy" @click="complete('cancel')">{{ t('Cancelar revisión ficticia') }}</button>
      </div>
    </section>
    <div v-if="state" aria-live="polite">
      <h4 ref="resultTitle" tabindex="-1">{{ t(labels[state]) }}</h4>
      <p v-if="receiptId">{{ t('Recibo de prueba') }} · {{ receiptId }}</p>
      <button v-if="operation" type="button" class="button outline small" :disabled="busy"
        @click="run(reconcile, () => resultTitle?.focus())">{{ t('Consultar recibo de Zendesk') }}</button>
    </div>
  </section>
</template>

<style scoped>
.zendesk-fixture{border-top:1px solid var(--studio-line);padding-block:.65rem;overflow-wrap:anywhere}
.zendesk-fixture ul{padding-inline-start:1.25rem}.zendesk-fixture li{margin-bottom:.65rem}
.zendesk-review{background:var(--studio-soft);padding:.8rem;border-radius:.75rem}
.zendesk-review dd{margin:0 0 .5rem}.note{white-space:pre-wrap}
.zendesk-actions{display:flex;flex-wrap:wrap;gap:.5rem}
</style>
