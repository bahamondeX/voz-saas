<script setup lang="ts">
defineProps<{rehearsal?: boolean}>();
import { ApiError } from '~/composables/useApi';

type Channel = {id: string; name: string; team: string; visibility: 'private' | 'public'};
type Selection = {channel: Channel; ticket: string; canSave: boolean};
type Review = {operationId: string; digest: string; channel: Channel; text: string; canSave: boolean};
type State = 'confirmed' | 'cancelled' | 'expired' | 'revoked' | 'stale' | 'superseded' | 'uncertain';
type Receipt = {operationId: string; status: State | 'pending'};

const {t} = useStudioPreferences();
const path = 'studio/fixtures/slack';
const channels = ref<Channel[]>();
const channelId = ref('');
const channelQuery = ref('');
const chosen = ref<Selection>();
const text = ref('');
const review = ref<Review>();
const operation = ref<string>();
const receiptId = ref<string>();
const state = ref<State>();
const busy = ref(false);
const error = ref('');
const errorTitle = ref<HTMLElement>();
const choiceTitle = ref<HTMLElement>();
const reviewTitle = ref<HTMLElement>();
const resultTitle = ref<HTMLElement>();
const textInput = ref<HTMLTextAreaElement>();
const labels = {
  confirmed: 'Borrador Slack guardado localmente',
  cancelled: 'Revisión de borrador cancelada',
  expired: 'La revisión ficticia venció.',
  revoked: 'El permiso cambió. No se guardó el borrador.',
  stale: 'El canal cambió. No se guardó el borrador.',
  superseded: 'Otra revisión sustituyó este borrador.',
  uncertain: 'Resultado incierto. Consulta el recibo antes de decidir.',
} as const;

async function run(task: () => Promise<void>, focus?: () => void) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { await task(); }
  catch (cause) {
    error.value = (cause as Error).message;
    if (cause instanceof ApiError && [403, 404, 409].includes(cause.status)) {
      channels.value = undefined;
      channelId.value = '';
      chosen.value = undefined;
      review.value = undefined;
    }
  } finally { busy.value = false; }
  await nextTick();
  if (error.value) errorTitle.value?.focus();
  else focus?.();
}

function loadChannels() {
  return run(async () => {
    const data = await api<{channels: Channel[]}>(path + '/channels?q=' + encodeURIComponent(channelQuery.value.trim()), {signal: AbortSignal.timeout(8000)});
    channels.value = data.channels;
    channelId.value = '';
  });
}

onMounted(loadChannels);

function choose() {
  if (!channelId.value || chosen.value || operation.value) return;
  return run(async () => {
    chosen.value = await api<Selection>(path + '/channels/choose', {
      body: {channelId: channelId.value}, signal: AbortSignal.timeout(8000),
    });
  }, () => choiceTitle.value?.focus());
}

function prepare() {
  const selection = chosen.value;
  if (!selection || !text.value.trim() || operation.value || review.value) return;
  return run(async () => {
    state.value = undefined;
    receiptId.value = undefined;
    review.value = await api<Review>(path + '/reviews', {
      body: {ticket: selection.ticket, text: text.value}, signal: AbortSignal.timeout(8000),
    });
  }, () => reviewTitle.value?.focus());
}

function applyReceipt(receipt: Receipt) {
  if (receipt.operationId !== operation.value || (receipt.status !== 'pending'
      && !Object.prototype.hasOwnProperty.call(labels, receipt.status))) throw new Error('Invalid fixture receipt');
  state.value = receipt.status === 'pending' ? 'uncertain' : receipt.status;
  if (state.value !== 'uncertain') operation.value = undefined;
  if (state.value === 'confirmed') {
    receiptId.value = receipt.operationId;
    text.value = '';
  }
  if (state.value === 'revoked' || state.value === 'stale') {
    chosen.value = undefined;
    channelId.value = '';
    channels.value = undefined;
  }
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
    if (!review.value || (action === 'confirm' && !review.value.canSave)) return;
    const plan = review.value;
    review.value = undefined;
    operation.value = plan.operationId;
    state.value = 'uncertain';
    try {
      applyReceipt(await api<Receipt>(`${path}/reviews/${plan.operationId}/${action}`, {
        body: action === 'confirm' ? {confirm: true, digest: plan.digest} : {},
        signal: AbortSignal.timeout(8000),
      }));
    } catch {
      await reconcile();
    }
  }, () => {
    if (action === 'cancel' && state.value === 'cancelled') textInput.value?.focus();
    else resultTitle.value?.focus();
  });
}
</script>

<template>
  <section class="slack-fixture" aria-labelledby="slack-fixture-title">
    <h3 id="slack-fixture-title">{{ t('Borrador Slack de laboratorio') }}</h3>
    <p>{{ t('El borrador se guarda solo en el laboratorio.') }}</p>
    <p v-if="busy" role="status">{{ t('Consultando el laboratorio…') }}</p>
    <p v-if="error" ref="errorTitle" tabindex="-1" role="alert">{{ t(error) }}</p>
    <form v-if="!chosen && !operation" @submit.prevent="loadChannels">
      <label class="field"><span>{{ t('Nombre o ID del canal') }}</span>
        <input v-model="channelQuery" maxlength="64" :disabled="busy"/>
      </label>
      <button class="button outline small" :disabled="busy">{{ t('Consultar canales autorizados') }}</button>
    </form>
    <p v-if="channels && !channels.length">{{ t('No hay canales de laboratorio autorizados.') }}</p>
    <form v-if="channels?.length && !chosen && !operation" @submit.prevent="choose">
      <label class="field"><span>{{ t('Canal Slack autorizado') }}</span>
        <select v-model="channelId" required :disabled="busy">
          <option value="" disabled>{{ t('Elige un canal de laboratorio') }}</option>
          <option v-for="channel in channels" :key="channel.id" :value="channel.id">{{ channel.name }} · {{ channel.id }}</option>
        </select>
      </label>
      <button class="button outline small" :disabled="busy || !channelId">{{ t('Elegir canal exacto') }}</button>
    </form>

    <div v-if="chosen">
      <h4 ref="choiceTitle" tabindex="-1">{{ t('Canal de laboratorio elegido') }}</h4>
      <p>{{ chosen.channel.name }} · {{ chosen.channel.id }} · {{ chosen.channel.team }}</p>
      <form v-if="!review && !operation" @submit.prevent="prepare">
        <label class="field"><span>{{ t('Texto del borrador Slack') }}</span>
          <textarea ref="textInput" v-model="text" maxlength="800" rows="3" required :disabled="busy"/>
        </label>
        <button class="button outline small" :disabled="busy || !text.trim()">{{ t('Revisar borrador local') }}</button>
        <button type="button" class="button outline small" :disabled="busy" @click="chosen = undefined; channelId = ''">
          {{ t('Cambiar canal elegido') }}
        </button>
      </form>
    </div>

    <section v-if="review" class="slack-review" aria-labelledby="slack-review-title">
      <h4 ref="reviewTitle" id="slack-review-title" tabindex="-1">{{ t('Revisión del borrador Slack') }}</h4>
      <dl>
        <dt>{{ t('Destino exacto') }}</dt><dd>{{ review.channel.name }} · {{ review.channel.id }} · {{ review.channel.team }}</dd>
        <dt>{{ t('Visibilidad') }}</dt><dd>{{ t(review.channel.visibility === 'private' ? 'Canal privado' : 'Canal público') }}</dd>
        <dt>{{ t('Texto del borrador Slack') }}</dt><dd>{{ review.text }}</dd>
      </dl>
      <p v-if="!review.canSave">{{ t('Permiso limitado a vista previa') }}</p>
      <div class="slack-actions">
        <button v-if="review.canSave" type="button" class="button primary small" :disabled="busy" @click="complete('confirm')">
          {{ t('Confirmar guardado local') }}
        </button>
        <button type="button" class="button outline small" :disabled="busy" @click="complete('cancel')">
          {{ t('Cancelar revisión y editar') }}
        </button>
      </div>
    </section>

    <div v-if="state" aria-live="polite">
      <h4 ref="resultTitle" tabindex="-1">{{ t(labels[state]) }}</h4>
      <p v-if="receiptId">{{ t('Recibo de prueba') }} · {{ receiptId }}</p>
      <StudioDeliveryRehearsal v-if="rehearsal && receiptId" :key="receiptId" provider="slack" :draft-id="receiptId"/>
      <button v-if="operation" type="button" class="button outline small" :disabled="busy"
        @click="run(reconcile, () => resultTitle?.focus())">{{ t('Consultar recibo del borrador') }}</button>
    </div>
  </section>
</template>

<style scoped>
.slack-fixture{border-top:1px solid var(--studio-line);padding-block:.65rem;overflow-wrap:anywhere}
.slack-review{background:var(--studio-soft);padding:.8rem;border-radius:.75rem}
.slack-review dd{margin:0 0 .5rem;white-space:pre-wrap}
.slack-actions{display:flex;flex-wrap:wrap;gap:.5rem}
</style>
