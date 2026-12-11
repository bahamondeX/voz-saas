<script setup lang="ts">
type Receipt = {operationId: string; status: 'pending' | 'uncertain' | 'simulated' | 'cancelled' | 'expired'; simulation: true; sent: false};
type Preview = {
  to?: string; subject?: string; body?: string; text?: string;
  channel?: {id: string; team: string; name: string; visibility: string; revision: string};
  attachment?: {name: string; mime: string; size: number; sha256: string};
};
type Review = Receipt & {digest: string; expiresAt: number; preview: Preview};

const props = defineProps<{provider: 'gmail' | 'slack'; draftId: string}>();
const {t} = useStudioPreferences();
const path = computed(() => 'studio/fixtures/delivery-rehearsal/' + props.provider + '/reviews');
const plan = ref<Review>();
const receipt = ref<Receipt>();
const busy = ref(false);
const error = ref('');
const uncertain = ref(false);
const heading = ref<HTMLElement>();
const messages = {
  pending: '',
  uncertain: 'Resultado de simulación pendiente. Consulta el recibo sin reenviar.',
  simulated: 'Simulación registrada. No se envió nada.',
  cancelled: 'Revisión de borrador cancelada',
  expired: 'La revisión ficticia venció.',
} as const;

async function run(task: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { await task(); }
  catch (cause) { error.value = (cause as Error).message; }
  finally { busy.value = false; }
  await nextTick();
  heading.value?.focus();
}

function prepare() {
  return run(async () => {
    plan.value = await api<Review>(path.value, {body: {draftId: props.draftId}, signal: AbortSignal.timeout(8000)});
    receipt.value = undefined;
  });
}

function complete(action: 'confirm' | 'cancel') {
  const current = plan.value;
  if (!current) return;
  return run(async () => {
    uncertain.value = true;
    receipt.value = await api<Receipt>(path.value + '/' + current.operationId + '/' + action, {
      body: action === 'confirm' ? {confirm: true, digest: current.digest} : {},
      signal: AbortSignal.timeout(8000),
    });
    uncertain.value = receipt.value.status === 'uncertain';
    if (!uncertain.value) plan.value = undefined;
  });
}

function reconcile() {
  const current = plan.value;
  if (!current) return;
  return run(async () => {
    receipt.value = await api<Receipt>(path.value + '/' + current.operationId, {signal: AbortSignal.timeout(8000)});
    uncertain.value = receipt.value.status === 'uncertain';
    if (!['pending','uncertain'].includes(receipt.value.status)) plan.value = undefined;
  });
}
</script>

<template>
  <section class="delivery-rehearsal">
    <h5 ref="heading" tabindex="-1">{{ t('Simulación: no enviado') }}</h5>
    <p v-if="error" role="alert">{{ t(error) }}</p>
    <button v-if="!plan && receipt?.status !== 'simulated'" type="button" class="button outline small" :disabled="busy"
      @click="prepare">{{ t('Revisar simulación de entrega') }}</button>
    <template v-if="plan">
      <dl>
        <template v-if="plan.preview.channel">
          <dt>{{ t('Canal de laboratorio') }}</dt>
          <dd>{{ plan.preview.channel.team }} / {{ plan.preview.channel.name }} · {{ plan.preview.channel.id }}
            · {{ plan.preview.channel.visibility }} · {{ plan.preview.channel.revision }}</dd>
        </template>
        <template v-else>
          <dt>{{ t('Destinatario de laboratorio') }}</dt><dd>{{ plan.preview.to }}</dd>
          <dt>{{ t('Asunto del borrador') }}</dt><dd>{{ plan.preview.subject }}</dd>
        </template>
        <dt>{{ t('Cuerpo en texto simple') }}</dt><dd>{{ plan.preview.body ?? plan.preview.text }}</dd>
        <template v-if="plan.preview.attachment">
          <dt>{{ t('Archivo ficticio autorizado') }}</dt>
          <dd>{{ plan.preview.attachment.name }} · {{ plan.preview.attachment.mime }} · {{ plan.preview.attachment.size }} B</dd>
          <dt>SHA-256</dt><dd>{{ plan.preview.attachment.sha256 }}</dd>
        </template>
      </dl>
      <div v-if="!uncertain" class="inline-actions">
        <button type="button" class="button primary small" :disabled="busy" @click="complete('confirm')">{{ t('Confirmar solo la simulación') }}</button>
        <button type="button" class="button outline small" :disabled="busy" @click="complete('cancel')">{{ t('Cancelar') }}</button>
      </div>
      <button v-else type="button" class="button outline small" :disabled="busy" @click="reconcile">{{ t('Consultar recibo del borrador') }}</button>
    </template>
    <p v-if="receipt && receipt.status !== 'pending'" role="status">
      {{ t(messages[receipt.status]) }}
      · {{ receipt.operationId }}
    </p>
  </section>
</template>

<style scoped>
.delivery-rehearsal { border-top: 1px solid var(--studio-line); margin-top: .75rem; padding-top: .75rem; overflow-wrap: anywhere; }
.delivery-rehearsal dd { margin: 0 0 .5rem; white-space: pre-wrap; }
</style>
