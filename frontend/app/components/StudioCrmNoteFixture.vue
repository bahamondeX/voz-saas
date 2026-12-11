<script setup lang="ts">
import { ApiError } from '~/composables/useApi';

type Ticket = {id: number; reference: string; subject: string; context: string; portal?: string; store?: string};
type Candidate = Ticket & {ticket: string};
type Choice = {target: Ticket; ticket: string; revision: string; canNote: boolean; noteCount?: number};
type Review = {target: Ticket; revision: string; operationId: string; digest: string; note: {body: string; public?: false; timestamp?: number; association?: {contactId: number; typeId: number}}};
type State = 'confirmed' | 'cancelled' | 'expired' | 'revoked' | 'stale' | 'uncertain';
type Receipt = {operationId: string; status: State | 'pending'};

const {t} = useStudioPreferences();
const props = defineProps<{provider: 'zendesk' | 'hubspot' | 'woocommerce' | 'shopify';voice?:boolean;voiceSession?:string;selectionLocked?:boolean}>();
const emit=defineEmits<{selection:[value:{ticket:string;revision:string}|undefined]}>();
const path = `studio/fixtures/${props.provider}`;
const hubspot = props.provider === 'hubspot';
const shopify = props.provider === 'shopify';
const commerce = shopify || props.provider === 'woocommerce';
const providerName = {zendesk: 'Zendesk', hubspot: 'HubSpot', woocommerce: 'WooCommerce', shopify: 'Shopify'}[props.provider];
const headingId = useId();
const reviewId = useId();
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
  confirmed: shopify ? 'Borrador interno de pedido guardado' : hubspot ? 'Nota CRM ficticia confirmada' : 'Nota interna ficticia confirmada',
  cancelled: hubspot ? 'Nota CRM ficticia cancelada' : 'Nota interna ficticia cancelada',
  expired: 'La revisión ficticia venció.',
  revoked: 'El permiso cambió. No se aplicó la nota.',
  stale: commerce ? 'El pedido cambió. Vuelve a elegirlo.' : hubspot ? 'El contacto cambió. No se aplicó la nota.' : 'El ticket cambió. No se aplicó la nota.',
  uncertain: 'Resultado incierto. Consulta el recibo antes de decidir.',
} as const;

async function run(task: () => Promise<void>, focus: () => void) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { await task(); }
  catch (cause) {
    error.value = commerce ? 'No se pudo consultar el laboratorio de pedidos. Puedes reintentar.' : hubspot ? 'No se pudo consultar el laboratorio de HubSpot. Puedes reintentar.' : 'No se pudo consultar el laboratorio de Zendesk. Puedes reintentar.';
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

watch(chosen, (choice) => {
  if (props.voice) emit('selection', choice?.canNote ? {ticket:choice.ticket, revision:choice.revision} : undefined);
});
watch(() => props.voiceSession, () => {
  review.value = undefined;
  operation.value = undefined;
  state.value = undefined;
  receiptId.value = undefined;
});

function loadVoiceReview() {
  const session = props.voiceSession;
  if (!session || operation.value) return;
  return run(async () => {
    const response = await api<Review | Receipt>(`agent/preview/${encodeURIComponent(session)}/zendesk-review`,
      {signal: AbortSignal.timeout(8000)});
    if (session !== props.voiceSession) return;
    if ('note' in response) review.value = response;
    else {
      operation.value = response.operationId;
      applyReceipt(response);
    }
  }, () => (reviewTitle.value ?? resultTitle.value)?.focus());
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
  <section :aria-labelledby="headingId" class="crm-fixture">
    <h3 :id="headingId">{{ t(commerce ? 'Pedidos {provider} de laboratorio' : hubspot ? 'Contactos HubSpot de laboratorio' : 'Tickets Zendesk de laboratorio', {provider: providerName}) }}</h3>
    <form @submit.prevent="search">
      <label class="field"><span>{{ t(commerce ? 'Referencia del pedido o SKU' : hubspot ? 'Referencia o alias del contacto' : 'Referencia o asunto del ticket') }}</span>
        <input v-model="query" :disabled="busy || selectionLocked" maxlength="120" required/>
      </label>
      <button class="button outline small" :disabled="busy || selectionLocked || !query.trim()">{{ t(commerce ? 'Buscar pedidos autorizados' : hubspot ? 'Buscar contactos autorizados' : 'Buscar tickets autorizados') }}</button>
    </form>
    <p v-if="busy" role="status">{{ t('Consultando el laboratorio…') }}</p>
    <p v-if="error" ref="errorTitle" tabindex="-1" role="alert">{{ t(error) }}</p>
    <div v-if="matches">
      <h4 ref="resultsTitle" tabindex="-1">{{ t(commerce ? 'Pedidos encontrados' : hubspot ? 'Contactos encontrados' : 'Tickets encontrados') }}</h4>
      <p v-if="!matches.length">{{ t(commerce ? 'No hay pedidos autorizados con esa referencia.' : hubspot ? 'No hay contactos autorizados con esa referencia.' : 'No hay tickets autorizados con esa referencia.') }}</p>
      <ul v-else>
        <li v-for="item in matches" :key="item.id">
          <p>{{ item.reference }} · {{ item.subject }} · {{ item.context }}<template v-if="item.store"> · {{ item.store }}</template></p>
          <button type="button" class="button outline small" :disabled="busy || selectionLocked" @click="choose(item)">
            {{ t(commerce ? 'Elegir pedido {reference}' : hubspot ? 'Elegir contacto {reference}' : 'Elegir ticket {reference}', {reference: item.reference}) }}
          </button>
        </li>
      </ul>
    </div>
    <div v-if="chosen">
      <h4 ref="choiceTitle" tabindex="-1">{{ t(commerce ? 'Pedido elegido' : hubspot ? 'Contacto elegido' : 'Ticket elegido') }}</h4>
      <p>{{ chosen.target.reference }} · {{ chosen.target.subject }} · {{ chosen.target.context }}</p>
      <p v-if="hubspot">{{ t('Permiso de laboratorio: consultar este contacto') }} · {{ chosen.target.portal }}</p>
      <p v-if="chosen.noteCount !== undefined">{{ t('Notas ficticias en este contacto: {count}', {count: chosen.noteCount}) }}</p>
      <form v-if="!voice && chosen.canNote && !review && !operation" @submit.prevent="prepare">
        <label class="field"><span>{{ t(hubspot ? 'Texto de la nota CRM' : 'Texto de la nota interna') }}</span>
          <textarea v-model="draft" :disabled="busy" maxlength="400" rows="3" required/>
        </label>
        <button class="button outline small" :disabled="busy || !draft.trim()">{{ t(hubspot ? 'Revisar nota CRM' : 'Revisar nota interna') }}</button>
      </form>
    </div>
    <button v-if="voiceSession && !review && !operation && !state" type="button" class="button outline small"
      :disabled="busy" @click="loadVoiceReview">{{ t('Revisar nota interna') }}</button>
    <section v-if="review" class="crm-review" :aria-labelledby="reviewId">
      <h4 :id="reviewId" ref="reviewTitle" tabindex="-1">{{ t(hubspot ? 'Revisión de la nota CRM' : 'Revisión de la nota interna') }}</h4>
      <dl>
        <dt>{{ t('Destino exacto') }}</dt><dd>{{ review.target.reference }} · {{ review.target.subject }} · #{{ review.target.id }}</dd>
        <template v-if="commerce">
          <dt>{{ t('Tienda y SKU de laboratorio') }}</dt><dd>{{ review.target.store }} · {{ review.target.context }}</dd>
          <dt>{{ t('Antes') }}</dt><dd>{{ t('Sin esta nota') }}</dd>
        </template>
        <dt>{{ t('Permiso de laboratorio') }}</dt><dd>{{ t(shopify ? 'Guardar borrador interno' : hubspot ? 'Crear nota para este contacto' : 'Añadir nota interna') }}</dd>
        <template v-if="hubspot && review.note.association && review.note.timestamp">
          <dt>{{ t('Portal de laboratorio') }}</dt><dd>{{ review.target.portal }}</dd>
          <dt>{{ t('Asociación') }}</dt><dd>{{ t('Solo este contacto') }} · #{{ review.note.association.contactId }}</dd>
          <dt>{{ t('Fecha UTC de la nota') }}</dt>
          <dd>{{ new Date(review.note.timestamp * 1000).toISOString() }}</dd>
        </template>
        <template v-else>
          <dt>{{ t('Visibilidad') }}</dt><dd>{{ t(shopify ? 'Borrador local para agentes autorizados' : 'Privada para agentes autorizados') }}</dd>
        </template>
        <dt>{{ t('Revisión') }}</dt><dd>{{ review.revision }}</dd>
        <dt>{{ t('Después') }}</dt><dd class="note">{{ review.note.body }}</dd>
      </dl>
      <div class="crm-actions">
        <button type="button" class="button primary small" :disabled="busy" @click="complete('confirm')">{{ t(shopify ? 'Guardar borrador interno' : 'Confirmar nota ficticia') }}</button>
        <button type="button" class="button outline small" :disabled="busy" @click="complete('cancel')">{{ t('Cancelar revisión ficticia') }}</button>
      </div>
    </section>
    <div v-if="state" aria-live="polite">
      <h4 ref="resultTitle" tabindex="-1">{{ t(labels[state]) }}</h4>
      <p v-if="receiptId">{{ t('Recibo de prueba') }} · {{ receiptId }}</p>
      <button v-if="operation" type="button" class="button outline small" :disabled="busy"
        @click="run(reconcile, () => resultTitle?.focus())">{{ t(commerce ? 'Consultar recibo del pedido' : hubspot ? 'Consultar recibo de HubSpot' : 'Consultar recibo de Zendesk') }}</button>
    </div>
  </section>
</template>

<style scoped>
.crm-fixture{border-top:1px solid var(--studio-line);padding-block:.65rem;overflow-wrap:anywhere}
.crm-fixture ul{padding-inline-start:1.25rem}.crm-fixture li{margin-bottom:.65rem}
.crm-review{background:var(--studio-soft);padding:.8rem;border-radius:.75rem}
.crm-review dd{margin:0 0 .5rem}.note{white-space:pre-wrap}
.crm-actions{display:flex;flex-wrap:wrap;gap:.5rem}
</style>
