<script setup lang="ts">
type Provider = 'gmail' | 'slack';
type Draft = {target:string; subject?:string | null; text:string; revision:number};
type Receipt = {operationId:string; status:'pending'|'cancelled'|'expired'|'accepted'|'rejected'|'uncertain'};
type Review = Receipt & {digest:string; preview:Draft & {identity:string}};
const props = defineProps<{revision:number; flush:()=>Promise<void>}>();
const {t} = useStudioPreferences();
const base = 'studio/delivery';
const heading = useId();
const receiptHeading = ref<HTMLElement>();
const allowed = ref<Partial<Record<Provider,string>>>({});
const provider = ref<Provider>('gmail');
const subject = ref('');
const body = ref('');
const busy = ref(false);
const error = ref('');
const review = ref<Review>();
const receipt = ref<Receipt>();
const previous = ref<Receipt>();
const target = computed(() => allowed.value[provider.value]);
const labels = {
  pending: 'Entrega pendiente de revisión',
  cancelled: 'Entrega cancelada',
  expired: 'La revisión de entrega venció.',
  accepted: 'El proveedor aceptó la solicitud de entrega.',
  rejected: 'El proveedor rechazó la solicitud de entrega.',
  uncertain: 'Resultado de entrega incierto. Consulta el recibo antes de decidir.',
} as const;

onMounted(async () => {
  try {
    allowed.value = await api<Partial<Record<Provider,string>>>(base + '/capabilities');
    if (!allowed.value.gmail && allowed.value.slack) provider.value = 'slack';
    await loadLatest();
  } catch { /* Keep delivery closed if the API is unavailable. */ }
});

async function loadLatest() {
  const selected = provider.value;
  previous.value = undefined;
  if (!allowed.value[selected]) return;
  try {
    const stored = await api<Receipt|null>(`${base}/${selected}/receipts/latest`);
    if (selected === provider.value) previous.value = stored ?? undefined;
  } catch { /* Existing receipt links can still be checked directly. */ }
}

async function run(task:()=>Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { await task(); }
  catch { error.value = 'No se pudo verificar la entrega. Consulta el recibo si ya confirmaste.'; }
  finally { busy.value = false; }
  await nextTick();
  receiptHeading.value?.focus();
}

function prepare() {
  return run(async () => {
    await props.flush();
    review.value = await api<Review>(`${base}/${provider.value}/reviews`, {
      body: {target:target.value, text:body.value, revision:props.revision,
             ...(provider.value === 'gmail' ? {subject:subject.value} : {})},
    });
  });
}

function path(operationId:string) {
  return `${base}/${provider.value}/reviews/${encodeURIComponent(operationId)}`;
}

function decide(action:'confirm'|'cancel') {
  const plan = review.value;
  if (!plan) return;
  return run(async () => {
    review.value = undefined;
    previous.value = undefined;
    receipt.value = {operationId:plan.operationId, status:'uncertain'};
    try {
      receipt.value = await api<Receipt>(path(plan.operationId) + '/' + action, {
        body:action === 'confirm' ? {confirm:true,digest:plan.digest} : {},
      });
    } catch {
      const stored = await api<Receipt>(path(plan.operationId));
      receipt.value = stored.status === 'pending' ? {...stored,status:'uncertain'} : stored;
    }
  });
}

function read() {
  const operation = receipt.value;
  if (!operation) return;
  return run(async () => {
    const stored = await api<Receipt>(path(operation.operationId));
    receipt.value = stored.status === 'pending' ? {...stored,status:'uncertain'} : stored;
  });
}
</script>

<template>
  <section v-if="target" :aria-labelledby="heading">
    <h3 :id="heading">{{ t('Entrega por conector') }}</h3>
    <p>{{ t('Confirmar solicita un envío o una publicación real al destino indicado.') }}</p>
    <form v-if="!review && !receipt" @submit.prevent="prepare">
      <label class="field"><span>{{ t('Conector') }}</span>
        <select v-model="provider" :disabled="busy" @change="loadLatest">
          <option v-if="allowed.gmail" value="gmail">Gmail</option>
          <option v-if="allowed.slack" value="slack">Slack</option>
        </select>
      </label>
      <p>{{ t('Destino exacto') }} · {{ target }}</p>
      <button v-if="previous" type="button" class="button outline small" :disabled="busy"
        @click="receipt=previous">{{ t('Consultar último recibo') }}</button>
      <label v-if="provider === 'gmail'" class="field"><span>{{ t('Asunto') }}</span>
        <input v-model="subject" required maxlength="120" :disabled="busy"/>
      </label>
      <label class="field"><span>{{ t('Contenido del mensaje') }}</span>
        <textarea v-model="body" required maxlength="1200" :disabled="busy"/>
      </label>
      <button class="button outline small" :disabled="busy">{{ t('Revisar entrega') }}</button>
    </form>
    <div v-if="review">
      <h4 ref="receiptHeading" tabindex="-1">{{ t('Revisar entrega') }}</h4>
      <dl>
        <dt>{{ t(provider === 'gmail' ? 'Remitente' : 'Equipo de Slack') }}</dt><dd>{{ review.preview.identity }}</dd>
        <dt>{{ t('Destino exacto') }}</dt><dd>{{ review.preview.target }}</dd>
        <template v-if="review.preview.subject"><dt>{{ t('Asunto') }}</dt><dd>{{ review.preview.subject }}</dd></template>
        <dt>{{ t('Contenido del mensaje') }}</dt><dd class="delivery-body">{{ review.preview.text }}</dd>
      </dl>
      <button type="button" class="button primary small" :disabled="busy || review.preview.revision !== revision" @click="decide('confirm')">
        {{ t(provider === 'gmail' ? 'Confirmar envío real' : 'Confirmar publicación real') }}
      </button>
      <button type="button" class="button outline small" :disabled="busy" @click="decide('cancel')">{{ t('Cancelar') }}</button>
    </div>
    <div v-if="receipt">
      <h4 ref="receiptHeading" tabindex="-1" role="status">{{ t(labels[receipt.status]) }}</h4>
      <p>{{ t('Recibo') }} · {{ receipt.operationId }}</p>
      <button type="button" class="button outline small" :disabled="busy" @click="read">{{ t('Consultar recibo') }}</button>
      <button type="button" class="button outline small" :disabled="busy" @click="receipt=undefined; loadLatest()">{{ t('Preparar otro mensaje') }}</button>
    </div>
    <p v-if="error" role="alert">{{ t(error) }}</p>
  </section>
</template>

<style scoped>
.delivery-body{white-space:pre-wrap;overflow-wrap:anywhere}
</style>
