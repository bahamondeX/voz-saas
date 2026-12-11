<script setup lang="ts">
import { ApiError } from '~/composables/useApi';

type Action = 'create-child' | 'update-title' | 'update-block';
type Permission = {createChild: boolean; editTitle: boolean; editBlocks: string[]};
type Review = {
  operationId: string; digest: string; expiresAt: number; action: Action; blockId: string | null;
  parent: {id: string; title: string; context: string}; revision: string;
  before: string | null; after: string | {title: string; content: string};
};
type Receipt = {operationId: string; status: 'confirmed' | 'cancelled' | 'pending' | 'expired' | 'revoked' | 'stale'};

const props = defineProps<{ticket?: string; revision?: string; permission?: Permission; disabled: boolean; voice?:boolean; voiceSession?:string}>();
const emit = defineEmits<{busy: [value: boolean]; applied: []; invalidate: []}>();
const heading = useId();
const reviewHeading = useId();
const {t} = useStudioPreferences();
const path = 'studio/fixtures/notion/mutations';
const names = {'create-child': 'Crear subpágina ficticia', 'update-title': 'Editar título ficticio', 'update-block': 'Editar bloque ficticio'} as const;
const action = ref<Action | ''>('');
const block = ref('');
const value = ref('');
const content = ref('');
const review = ref<Review>();
const operation = ref<string>();
const confirmedId = ref<string>();
const phase = ref<Receipt['status'] | 'uncertain'>();
const warning = ref('');
const waiting = ref(false);
const reviewTitle = ref<HTMLElement>();
const resultTitle = ref<HTMLElement>();
const formVisible = computed(() => Boolean(!props.voice && props.permission && props.ticket && props.revision));
const isResolving = computed(() => Boolean(operation.value && phase.value === 'uncertain'));
const canPrepare = computed(() => Boolean(action.value && value.value.trim()
  && (action.value !== 'update-block' || block.value)
  && (action.value !== 'create-child' || content.value.trim())));

watch([() => props.ticket, () => props.revision], () => {
  review.value = undefined;
  action.value = '';
});
watch(action, () => {
  value.value = '';
  content.value = '';
  block.value = '';
});

function setWaiting(value: boolean) {
  waiting.value = value;
  emit('busy', value);
}

async function prepare() {
  if (waiting.value || props.disabled || !canPrepare.value || isResolving.value) return;
  setWaiting(true);
  warning.value = '';
  phase.value = undefined;
  confirmedId.value = undefined;
  try {
    review.value = await api<Review>(path + '/review', {
      body: {
        ticket: props.ticket, revision: props.revision, action: action.value, value: value.value.trim(),
        blockId: action.value === 'update-block' ? block.value : undefined,
        content: action.value === 'create-child' ? content.value.trim() : undefined,
      },
      signal: AbortSignal.timeout(8000),
    });
  } catch (error) {
    warning.value = 'No se pudo preparar la revisión. Abre la página y vuelve a intentarlo.';
    if (error instanceof ApiError && [403, 404, 409].includes(error.status)) emit('invalidate');
  } finally {
    setWaiting(false);
  }
  await nextTick();
  if (review.value) reviewTitle.value?.focus();
  else resultTitle.value?.focus();
}

watch(() => props.voiceSession, () => {
  review.value = undefined;
  operation.value = undefined;
  confirmedId.value = undefined;
  phase.value = undefined;
  warning.value = '';
});

async function loadVoiceReview() {
  const session = props.voiceSession;
  if (!session || waiting.value || operation.value) return;
  setWaiting(true);
  warning.value = '';
  try {
    const result = await api<Review | Receipt>(`agent/preview/${encodeURIComponent(session)}/notion-review`,
      {signal: AbortSignal.timeout(8000)});
    if (session !== props.voiceSession) return;
    if ('after' in result) review.value = result;
    else {
      operation.value = result.operationId;
      showReceipt(result);
    }
  } catch {
    if (session === props.voiceSession) warning.value = 'No se pudo verificar la revisión ficticia.';
  } finally {
    setWaiting(false);
  }
  await nextTick();
  (reviewTitle.value ?? resultTitle.value)?.focus();
}

function showReceipt(receipt: Receipt) {
  if (receipt.operationId !== operation.value || !Object.prototype.hasOwnProperty.call(messages, receipt.status)) {
    throw new Error('Invalid fixture receipt');
  }
  phase.value = receipt.status === 'pending' ? 'uncertain' : receipt.status;
  if (receipt.status === 'confirmed') confirmedId.value = receipt.operationId;
  if (receipt.status !== 'pending') operation.value = undefined;
}

async function reconcile() {
  if (!operation.value) return;
  try {
    showReceipt(await api<Receipt>(path + '/' + operation.value, {signal: AbortSignal.timeout(8000)}));
  } catch {
    phase.value = 'uncertain';
  }
}

async function complete(verb: 'confirm' | 'cancel') {
  if (waiting.value || props.disabled || !review.value) return;
  const plan = review.value;
  setWaiting(true);
  review.value = undefined;
  operation.value = plan.operationId;
  phase.value = 'uncertain';
  try {
    showReceipt(await api<Receipt>(`${path}/${plan.operationId}/${verb}`, {
      body: verb === 'confirm' ? {digest: plan.digest, confirm: true} : {},
      signal: AbortSignal.timeout(8000),
    }));
  } catch {
    await reconcile();
  } finally {
    setWaiting(false);
  }
  await finishInteraction();
}

async function checkReceipt() {
  if (waiting.value || props.disabled || !operation.value) return;
  setWaiting(true);
  await reconcile();
  setWaiting(false);
  await finishInteraction();
}

async function finishInteraction() {
  if (phase.value === 'confirmed') emit('applied');
  if (phase.value === 'revoked' || phase.value === 'stale') emit('invalidate');
  await nextTick();
  resultTitle.value?.focus();
}

const messages = {
  confirmed: 'Cambio ficticio confirmado',
  cancelled: 'Cambio ficticio cancelado',
  uncertain: 'Resultado incierto. Consulta el recibo antes de decidir.',
  expired: 'La revisión ficticia venció.',
  revoked: 'El permiso cambió. No se aplicó el cambio.',
  stale: 'La página cambió. No se aplicó el cambio.',
  pending: 'Revisión ficticia pendiente',
} as const;
</script>

<template>
  <section v-if="formVisible || voiceSession || phase || warning" class="notion-write" :aria-labelledby="heading">
    <h4 :id="heading">{{ t('Cambios en la copia de laboratorio') }}</h4>
    <button v-if="voiceSession && !review && !phase" type="button" class="button outline small"
      :disabled="waiting || disabled" @click="loadVoiceReview">{{ t('Consultar revisión o recibo') }}</button>
    <form v-if="formVisible && !review && !isResolving" @submit.prevent="prepare">
      <label class="field"><span>{{ t('Acción de Notion autorizada') }}</span>
        <select v-model="action" :disabled="disabled || waiting">
          <option value="" disabled>{{ t('Elige una acción') }}</option>
          <option v-if="permission?.createChild" value="create-child">{{ t(names['create-child']) }}</option>
          <option v-if="permission?.editTitle" value="update-title">{{ t(names['update-title']) }}</option>
          <option v-if="permission?.editBlocks.length" value="update-block">{{ t(names['update-block']) }}</option>
        </select>
      </label>
      <label v-if="action === 'update-block'" class="field"><span>{{ t('Bloque autorizado') }}</span>
        <select v-model="block" required :disabled="disabled || waiting">
          <option value="" disabled>{{ t('Elige un bloque') }}</option>
          <option v-for="id in permission?.editBlocks" :key="id" :value="id">{{ id }}</option>
        </select>
      </label>
      <label v-if="action" class="field"><span>{{ t(action === 'update-block' ? 'Texto nuevo' : 'Título nuevo') }}</span>
        <textarea v-if="action === 'update-block'" v-model="value" required maxlength="400" rows="2" :disabled="disabled || waiting"/>
        <input v-else v-model="value" required maxlength="80" :disabled="disabled || waiting"/>
      </label>
      <label v-if="action === 'create-child'" class="field"><span>{{ t('Contenido inicial ficticio') }}</span>
        <textarea v-model="content" required maxlength="400" rows="2" :disabled="disabled || waiting"/>
      </label>
      <button class="button outline small" :disabled="disabled || waiting || !canPrepare">{{ t('Revisar cambio ficticio') }}</button>
    </form>

    <section v-if="review" :aria-labelledby="reviewHeading" class="notion-review">
      <h5 :id="reviewHeading" ref="reviewTitle" tabindex="-1">{{ t('Revisión del cambio ficticio') }}</h5>
      <dl>
        <dt>{{ t('Destino exacto') }}</dt>
        <dd>{{ review.parent.title }} · {{ review.parent.context }} · {{ review.parent.id }}</dd>
        <dt>{{ t('Permiso de laboratorio') }}</dt><dd>{{ t(names[review.action]) }}</dd>
        <template v-if="review.blockId"><dt>{{ t('Bloque autorizado') }}</dt><dd>{{ review.blockId }}</dd></template>
        <dt>{{ t('Revisión') }}</dt><dd>{{ review.revision }}</dd>
        <dt>{{ t('Vence a las') }}</dt>
        <dd><time :datetime="new Date(review.expiresAt * 1000).toISOString()">{{ new Date(review.expiresAt * 1000).toLocaleTimeString() }}</time></dd>
        <dt>{{ t('Antes') }}</dt><dd>{{ review.before ?? t('Sin subpágina') }}</dd>
        <dt>{{ t('Después') }}</dt>
        <dd v-if="typeof review.after === 'string'">{{ review.after }}</dd>
        <dd v-else><strong>{{ review.after.title }}</strong><p>{{ review.after.content }}</p></dd>
      </dl>
      <div class="notion-actions">
        <button type="button" class="button primary small" :disabled="disabled || waiting" @click="complete('confirm')">
          {{ t('Confirmar cambio ficticio') }}
        </button>
        <button type="button" class="button outline small" :disabled="disabled || waiting" @click="complete('cancel')">
          {{ t('Cancelar revisión ficticia') }}
        </button>
      </div>
    </section>

    <p v-if="waiting" role="status">{{ t('Consultando el laboratorio…') }}</p>
    <div v-if="phase || warning" aria-live="polite">
      <h5 ref="resultTitle" tabindex="-1">{{ warning ? t(warning) : phase ? t(messages[phase]) : '' }}</h5>
      <p v-if="confirmedId">{{ t('Recibo de prueba') }} · {{ confirmedId }}</p>
      <button v-if="isResolving" type="button" class="button outline small" :disabled="disabled || waiting" @click="checkReceipt">
        {{ t('Consultar recibo de Notion') }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.notion-write{border-top:1px solid var(--studio-line);padding-block:.65rem;overflow-wrap:anywhere}
.notion-review{background:var(--studio-soft);padding:.8rem;border-radius:.75rem}
.notion-review dd{margin:0 0 .5rem;white-space:pre-wrap}
.notion-actions{display:flex;flex-wrap:wrap;gap:.5rem}
</style>
