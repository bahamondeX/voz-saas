<script setup lang="ts">
type Selection = {eventId:string; revision:string};
type CalendarEvent = Selection & {summary:string; resource:string; start:string; end:string; timezone:string};
type Review = {
  status:string; operationId:string; eventId?:string; digest?:string; before?:CalendarEvent; after?:CalendarEvent;
};
const props = defineProps<{session?:string; locked:boolean}>();
const emit = defineEmits<{selection:[value:Selection|undefined]}>();
const {t} = useStudioPreferences();
const events = ref<CalendarEvent[]>();
const slots = ref<string[]>([]);
const selected = ref('');
const review = ref<Review>();
const busy = ref(false);
const message = ref('');
const heading = useId();
const reviewHeading = ref<HTMLElement>();
const attempted = ref(false);

watch(() => props.session, () => {
  review.value = undefined;
  attempted.value = false;
  message.value = '';
});

async function run(task:()=>Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  message.value = '';
  try { await task(); }
  catch { message.value = 'No se pudo verificar la reprogramación ficticia.'; }
  finally { busy.value = false; }
}

function load() {
  return run(async () => {
    selected.value = '';
    emit('selection', undefined);
    const result = await api<{events:CalendarEvent[];slots:string[]}>('agent/preview/calendar-events');
    events.value = result.events;
    slots.value = result.slots;
  });
}

function choose() {
  const event = events.value?.find(candidate => candidate.eventId === selected.value);
  emit('selection', event ? {eventId:event.eventId, revision:event.revision} : undefined);
}

function endpoint(session:string) {
  return `agent/preview/${encodeURIComponent(session)}/calendar-move`;
}

function read() {
  const session = props.session;
  if (!session) return;
  return run(async () => {
    const result = await api<Review>(endpoint(session));
    if (session === props.session) {
      review.value = result;
      await nextTick();
      reviewHeading.value?.focus();
    }
  });
}

function decide(action:'confirm'|'cancel') {
  const session = props.session;
  const pending = review.value;
  if (!session || pending?.status !== 'pending' || attempted.value) return;
  return run(async () => {
    attempted.value = true;
    const url = endpoint(session);
    try {
      const result = await api<Review>(url + '/' + action, {body:action === 'confirm' ? {digest:pending.digest, confirm:true} : {}});
      if (session === props.session) review.value = result;
    } catch {
      if (session !== props.session) return;
      review.value = undefined;
      const receipt = await api<Review>(url);
      if (session === props.session) review.value = receipt;
    }
    await nextTick();
    reviewHeading.value?.focus();
  });
}
</script>

<template>
  <section :aria-labelledby="heading">
    <h3 :id="heading">{{ t('Reprogramar cita de laboratorio') }}</h3>
    <button type="button" class="button outline small" :disabled="busy || locked" @click="load">{{ t('Buscar citas autorizadas') }}</button>
    <label v-if="events?.length" class="field">
      <span>{{ t('Cita exacta') }}</span>
      <select v-model="selected" :disabled="busy || locked" @change="choose">
        <option value="">{{ t('Elige una cita') }}</option>
        <option v-for="event in events" :key="event.eventId" :value="event.eventId">
          {{ event.summary }} · {{ event.resource }} · {{ event.start }} · {{ event.timezone }}
        </option>
      </select>
    </label>
    <p v-else-if="events" role="status">{{ t('No hay citas autorizadas para reprogramar.') }}</p>
    <p v-if="selected && slots.length" class="micro">{{ t('Horarios de laboratorio (UTC)') }} · {{ slots.join(' · ') }}</p>
    <button v-if="session" type="button" class="button outline small" :disabled="busy" @click="read">{{ t('Consultar revisión o recibo') }}</button>
    <div v-if="review" class="micro">
      <h4 ref="reviewHeading" tabindex="-1">{{ t('Revisión de reprogramación ficticia') }}</h4>
      <p role="status">{{ t('Estado de la operación') }} · {{ review.status }}</p>
      <dl v-if="review.before && review.after">
        <dt>{{ t('Destino exacto') }}</dt><dd>{{ review.before.summary }} · {{ review.before.resource }} · {{ review.eventId }}</dd>
        <dt>{{ t('Antes') }}</dt><dd>{{ review.before.start }} → {{ review.before.end }} · {{ review.before.timezone }}</dd>
        <dt>{{ t('Después') }}</dt><dd>{{ review.after.start }} → {{ review.after.end }} · {{ review.after.timezone }}</dd>
      </dl>
      <p>{{ t('Sin cambios de asistentes ni notificaciones.') }}</p>
      <template v-if="review.status === 'pending' && !attempted">
        <button type="button" class="button primary small" :disabled="busy" @click="decide('confirm')">{{ t('Confirmar reprogramación ficticia') }}</button>
        <button type="button" class="button outline small" :disabled="busy" @click="decide('cancel')">{{ t('Cancelar revisión ficticia') }}</button>
      </template>
    </div>
    <p v-if="message" role="alert">{{ t(message) }}</p>
  </section>
</template>
