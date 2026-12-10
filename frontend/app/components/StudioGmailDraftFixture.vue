<script setup lang="ts">
defineProps<{rehearsal?: boolean}>();
type Attachment = {id: string; name: string; mime: string; size: number; sha256: string};
type Recipient = {address: string; canSave: boolean; attachments?: Attachment[]};
type Draft = {to: string; subject: string; body: string};
type Review = {operationId: string; digest: string; expiresAt: number; draft: Draft & {attachment?: Attachment}; canSave: boolean};
type State = 'confirmed' | 'cancelled' | 'expired' | 'superseded' | 'revoked' | 'uncertain';
type Receipt = {operationId: string; status: State | 'pending'};

const {t} = useStudioPreferences();
const path = 'studio/fixtures/gmail';
const recipients = ref<Recipient[]>();
const draft = reactive<Draft>({to: '', subject: '', body: ''});
const attachmentId = ref('');
const attachments = computed(() => recipients.value?.find(item => item.address === draft.to)?.attachments ?? []);
watch(() => draft.to, () => { attachmentId.value = ''; });
const review = ref<Review>();
const operation = ref<string>();
const receiptId = ref<string>();
const state = ref<State>();
const busy = ref(false);
const error = ref('');
const errorTitle = ref<HTMLElement>();
const reviewTitle = ref<HTMLElement>();
const resultTitle = ref<HTMLElement>();
const subjectInput = ref<HTMLInputElement>();

const messages = {
  confirmed: 'Borrador Gmail guardado localmente',
  cancelled: 'Revisión de borrador cancelada',
  expired: 'La revisión ficticia venció.',
  superseded: 'Otra revisión sustituyó este borrador.',
  revoked: 'El permiso cambió. No se guardó el borrador.',
  uncertain: 'Resultado incierto. Consulta el recibo antes de decidir.',
} as const;

async function run(task: () => Promise<void>, focus?: () => void) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { await task(); }
  catch (cause) { error.value = (cause as Error).message; }
  finally { busy.value = false; }
  await nextTick();
  if (error.value) errorTitle.value?.focus();
  else focus?.();
}

function loadRecipients() {
  return run(async () => {
    const response = await api<{recipients: Recipient[]}>(path + '/recipients', {signal: AbortSignal.timeout(8000)});
    recipients.value = response.recipients;
    if (!recipients.value?.some(item => item.address === draft.to)) draft.to = '';
  });
}

onMounted(loadRecipients);

function prepare() {
  if (!draft.to || !draft.subject.trim() || !draft.body.trim() || operation.value || review.value) return;
  return run(async () => {
    state.value = undefined;
    receiptId.value = undefined;
    review.value = await api<Review>(path + '/reviews', {body: {...draft, ...(attachmentId.value ? {attachmentId: attachmentId.value} : {})}, signal: AbortSignal.timeout(8000)});
  }, () => reviewTitle.value?.focus());
}

function applyReceipt(receipt: Receipt) {
  if (receipt.operationId !== operation.value || (receipt.status !== 'pending'
      && !Object.prototype.hasOwnProperty.call(messages, receipt.status))) throw new Error('Invalid fixture receipt');
  state.value = receipt.status === 'pending' ? 'uncertain' : receipt.status;
  if (state.value !== 'uncertain') operation.value = undefined;
  if (state.value === 'confirmed' || state.value === 'revoked') {
    Object.assign(draft, {to: '', subject: '', body: ''});
  }
  if (state.value === 'confirmed') receiptId.value = receipt.operationId;
  if (state.value === 'revoked') recipients.value = undefined;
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
    operation.value = plan.operationId;
    review.value = undefined;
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
    if (action === 'cancel' && state.value === 'cancelled') subjectInput.value?.focus();
    else resultTitle.value?.focus();
  });
}
</script>

<template>
  <section class="gmail-fixture" aria-labelledby="gmail-fixture-title">
    <h3 id="gmail-fixture-title">{{ t('Borrador Gmail de laboratorio') }}</h3>
    <p>{{ t('El borrador se guarda solo en el laboratorio.') }}</p>
    <p v-if="busy" role="status">{{ t('Consultando el laboratorio…') }}</p>
    <p v-if="error" ref="errorTitle" tabindex="-1" role="alert">{{ t(error) }}</p>
    <button v-if="!recipients && !busy" type="button" class="button outline small" @click="loadRecipients">
      {{ t('Consultar destinatarios autorizados') }}
    </button>
    <p v-if="recipients && !recipients.length">{{ t('No hay destinatarios de laboratorio autorizados.') }}</p>

    <form v-if="recipients?.length && !review && !operation" @submit.prevent="prepare">
      <label class="field"><span>{{ t('Destinatario de laboratorio') }}</span>
        <select v-model="draft.to" :disabled="busy" required>
          <option disabled value="">{{ t('Elige un destinatario') }}</option>
          <option v-for="recipient in recipients" :key="recipient.address" :value="recipient.address">
            {{ recipient.address }}
          </option>
        </select>
      </label>
      <label class="field"><span>{{ t('Asunto del borrador') }}</span>
        <input ref="subjectInput" v-model="draft.subject" :disabled="busy" maxlength="120" required/>
      </label>
      <label class="field"><span>{{ t('Cuerpo en texto simple') }}</span>
        <textarea v-model="draft.body" :disabled="busy" maxlength="1200" rows="4" required/>
      </label>
      <label v-if="attachments.length" class="field"><span>{{ t('Archivo ficticio autorizado') }}</span>
        <select v-model="attachmentId" :disabled="busy">
          <option value="">{{ t('Sin adjunto') }}</option>
          <option v-for="file in attachments" :key="file.id" :value="file.id">{{ file.name }}</option>
        </select>
      </label>
      <button class="button outline small" :disabled="busy || !draft.to || !draft.subject.trim() || !draft.body.trim()">
        {{ t('Revisar borrador local') }}
      </button>
    </form>

    <section v-if="review" class="gmail-review" aria-labelledby="gmail-review-title">
      <h4 ref="reviewTitle" id="gmail-review-title" tabindex="-1">{{ t('Revisión del borrador local') }}</h4>
      <dl>
        <dt>{{ t('Destinatario de laboratorio') }}</dt><dd>{{ review.draft.to }}</dd>
        <dt>{{ t('Asunto del borrador') }}</dt><dd>{{ review.draft.subject }}</dd>
        <dt>{{ t('Cuerpo en texto simple') }}</dt><dd>{{ review.draft.body }}</dd>
        <template v-if="review.draft.attachment">
          <dt>{{ t('Archivo ficticio autorizado') }}</dt>
          <dd>{{ review.draft.attachment.name }} · {{ review.draft.attachment.mime }} · {{ review.draft.attachment.size }} B</dd>
          <dt>SHA-256</dt><dd>{{ review.draft.attachment.sha256 }}</dd>
        </template>
      </dl>
      <p v-if="!review.canSave">{{ t('Permiso limitado a vista previa') }}</p>
      <div class="gmail-actions">
        <button v-if="review.canSave" type="button" class="button primary small" :disabled="busy" @click="complete('confirm')">
          {{ t('Confirmar guardado local') }}
        </button>
        <button type="button" class="button outline small" :disabled="busy" @click="complete('cancel')">
          {{ t('Cancelar revisión y editar') }}
        </button>
      </div>
    </section>

    <div v-if="state" aria-live="polite">
      <h4 ref="resultTitle" tabindex="-1">{{ t(messages[state]) }}</h4>
      <p v-if="receiptId">{{ t('Recibo de prueba') }} · {{ receiptId }}</p>
      <StudioDeliveryRehearsal v-if="rehearsal && receiptId" :key="receiptId" provider="gmail" :draft-id="receiptId"/>
      <button v-if="operation" type="button" class="button outline small" :disabled="busy"
        @click="run(reconcile, () => resultTitle?.focus())">{{ t('Consultar recibo del borrador') }}</button>
    </div>
  </section>
</template>

<style scoped>
.gmail-fixture{border-top:1px solid var(--studio-line);padding-block:.65rem;overflow-wrap:anywhere}
.gmail-review{background:var(--studio-soft);padding:.8rem;border-radius:.75rem}
.gmail-review dd{margin:0 0 .5rem;white-space:pre-wrap;overflow-wrap:anywhere}
.gmail-actions{display:flex;flex-wrap:wrap;gap:.5rem}
</style>
