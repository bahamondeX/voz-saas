<script setup lang="ts">
type Simulation = {
  version: number;
  simulated: true;
  chargeCents: 0;
  turns: { speaker: 'agent' | 'caller'; text: string }[];
};
const props = defineProps<{version: number; flush: () => Promise<void>; disabled?: boolean}>();
const { t } = useStudioPreferences();
const titleId = useId();
const rehearsal = ref<Simulation>();
const rehearsing = ref(false);
const rehearsalTitle = ref<HTMLElement>();
const rehearsalError = ref('');
const savedRehearsal = computed(() => rehearsal.value?.version === props.version ? rehearsal.value : undefined);

async function rehearse() {
  if (rehearsing.value) return;
  rehearsing.value = true;
  rehearsalError.value = '';
  rehearsal.value = undefined;
  try {
    await props.flush();
    rehearsal.value = await api<Simulation>('studio/onboarding/simulate', {body: {baseVersion: props.version}});
    await nextTick();
    rehearsalTitle.value?.focus();
  } catch (error) {
    rehearsalError.value = (error as Error).message;
  } finally {
    rehearsing.value = false;
  }
}
</script>

<template>
  <section class="rehearsal" :aria-label="t('Simular llamada')">
    <button type="button" class="button outline small" :disabled="rehearsing || disabled" @click="rehearse">
      {{ t(rehearsing ? 'Preparando…' : 'Simular llamada') }}
    </button>
    <p class="micro">{{ t('Ensayo de texto del saludo guardado con respuestas de ejemplo. Sin micrófono, número ni cargos.') }}</p>
    <p v-if="rehearsalError" role="alert">{{ t(rehearsalError) }}</p>
    <div v-if="savedRehearsal" class="greeting-preview" role="region" :aria-labelledby="titleId">
      <h3 :id="titleId" ref="rehearsalTitle" tabindex="-1">{{ t('Llamada simulada · Borrador v{version}', {version: savedRehearsal.version}) }}</h3>
      <ol class="rehearsal-turns">
        <li v-for="(turn, index) in savedRehearsal.turns" :key="index">
          <b>{{ t(turn.speaker === 'agent' ? 'Agente' : 'Persona que llama') }}</b>
          <p>{{ turn.text }}</p>
        </li>
      </ol>
      <p class="micro">{{ t('Cargo: S/ 0.00') }}</p>
    </div>
  </section>
</template>

<style scoped>
.rehearsal{margin-top:1rem;display:grid;gap:.5rem;justify-items:start}
.rehearsal p{margin:0}
.greeting-preview{width:100%;box-sizing:border-box;padding:.85rem 1rem;background:#2c272b;color:#f1ede5;border-radius:.8rem;overflow-wrap:anywhere}
.greeting-preview h3,.greeting-preview p{margin:.35rem 0;color:inherit}
.rehearsal-turns{margin:.75rem 0;padding:0;list-style:none;display:grid;gap:.5rem}
.rehearsal-turns li{background:#3a3036;padding:.5rem .75rem;border-radius:.55rem}
</style>
