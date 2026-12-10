<script setup lang="ts">
import { ApiError } from '~/composables/useApi';
import { CalendarDays } from 'lucide-vue-next';

type Language = 'es' | 'en' | 'pt';
type Intake = Record<'goal' | 'tasks' | 'rules' | 'escalation', string> & { language: Language; reviewCalendar: boolean };
type Card = {
  name: string;
  scope: string;
  state: 'connected' | 'review' | 'unavailable' | 'available';
  startUrl: string | null;
};

type Snapshot = {revision: string; expires: number; progress: Omit<Intake, 'language' | 'reviewCalendar'> & {step: number}};
const props = defineProps<{workspace: string; language?: string; busy: boolean; initial: Snapshot | null}>();
const emit = defineEmits<{review: [intake: Intake, revision: string | null]; connections: []; saved: [snapshot: Snapshot | null]}>();
const { t, locale } = useStudioPreferences();
const route = useRoute();
const router = useRouter();
const questions = [
  { key: 'goal', prompt: '¿Qué quieres que resuelva tu agente?', example: 'Coordinar citas de mantenimiento para el taller.' },
  { key: 'tasks', prompt: '¿Qué debe hacer durante la llamada?', example: 'Preguntar por el servicio y el horario preferido.' },
  { key: 'rules', prompt: '¿Qué reglas debe respetar?', example: 'Atender de lunes a viernes. No confirmar una cita sin validarla.' },
  { key: 'escalation', prompt: '¿Cuándo debe pasar el caso a una persona?', example: 'Derivar averías urgentes a recepción.' },
] as const;
const answers = reactive({goal: '', tasks: '', rules: '', escalation: ''});
const index = ref(0);
const input = ref('');
const field = ref<HTMLTextAreaElement>();
const card = ref<Card>();
const oauth = ref('');
const choice = ref<'skip' | 'use'>();
const fetching = ref(false);
const failed = ref(false);
const dialog = ref<HTMLDialogElement>();
const details = ref<HTMLButtonElement>();
const review = ref<HTMLButtonElement>();
const storageKey = 'voz.studio.intake.' + props.workspace;
let restored = false;
const revision = ref<string | null>(props.initial?.revision ?? null);
const syncing = ref(false);
const conflict = ref(false);
const saveError = ref(false);
const question = computed(() => questions[index.value]);
const calendarSuggested = computed(() => /\b(?:agend\w*|citas?|turnos?|reserv\w*|horarios?|schedul\w*|appointments?|book(?:ing|ings|ed)?|marcaç\w*)\b/i.test(answers.goal + ' ' + answers.tasks));
const complete = computed(() => index.value === questions.length);

function saveProgress() {
  try {
    sessionStorage.setItem(storageKey, JSON.stringify({ revision: revision.value, input: input.value, choice: choice.value, oauth: oauth.value }));
  } catch { /* Continue with in-memory progress. */ }
}

watch(input, () => { if (restored && (input.value || index.value)) saveProgress(); });

async function loadCard() {
  if (!calendarSuggested.value || fetching.value) return;
  fetching.value = true;
  failed.value = false;
  try {
    card.value = await api<Card>('studio/onboarding/availability');
    if (card.value.state !== 'connected' && choice.value === 'use') choice.value = undefined;
  } catch { failed.value = true; }
  finally { fetching.value = false; }
}

async function persist(progress: Snapshot['progress'] | null) {
  if (syncing.value || conflict.value) return false;
  syncing.value = true;
  saveError.value = false;
  try {
    const data = await api<{intake: Snapshot | null}>('studio/onboarding/intake', {
      method: 'PUT', body: {revision: revision.value, progress},
    });
    revision.value = data.intake?.revision ?? null;
    emit('saved', data.intake);
    return true;
  } catch (error) {
    conflict.value = error instanceof ApiError && error.status === 409;
    saveError.value = !conflict.value;
    return false;
  } finally {
    syncing.value = false;
  }
}

async function accept() {
  if (!question.value || !input.value.trim()) return;
  const key = question.value.key;
  const answer = input.value.trim();
  const step = index.value + 1;
  if (!await persist({...answers, [key]: answer, step})) return;
  answers[key] = answer;
  index.value = step;
  input.value = question.value ? answers[question.value.key] : '';
  choice.value = undefined;
  saveProgress();
  await nextTick();
  if (question.value) field.value?.focus();
  else {
    await loadCard();
    if (calendarSuggested.value) details.value?.focus();
    else review.value?.focus();
  }
}

async function back() {
  const step = index.value - 1;
  if (!await persist({...answers, step})) return;
  index.value = step;
  input.value = question.value ? answers[question.value.key] : '';
  choice.value = undefined;
  saveProgress();
  await nextTick();
  field.value?.focus();
}

async function discard() {
  if (!await persist(null)) return;
  Object.assign(answers, {goal: '', tasks: '', rules: '', escalation: ''});
  index.value = 0;
  input.value = '';
  choice.value = undefined;
  oauth.value = '';
  card.value = undefined;
  saveProgress();
  await nextTick();
  field.value?.focus();
}

function reloadProgress() {
  window.location.reload();
}

function choose(value: 'skip' | 'use') {
  choice.value = value;
  saveProgress();
  nextTick(() => review.value?.focus());
}

async function connect() {
  if (!card.value?.startUrl || oauth.value === 'pending') return;
  oauth.value = 'pending';
  saveProgress();
  try {
    const { url } = await api<{url: string}>(card.value.startUrl, {body: {}});
    const authorization = new URL(url);
    if (authorization.origin !== 'https://accounts.google.com') throw new Error();
    window.location.assign(authorization);
  } catch {
    oauth.value = 'retry';
    saveProgress();
  }
}

function submitReview() {
  const language = props.language === 'pt' ? 'pt' : locale.value;
  emit('review', {...answers, language, reviewCalendar: choice.value === 'use'}, revision.value);
}

function resumeFromProvider(event: PageTransitionEvent) {
  if (event.persisted && oauth.value === 'pending') {
    oauth.value = 'cancelled';
    saveProgress();
    void loadCard();
  }
}
onBeforeUnmount(() => window.removeEventListener('pageshow', resumeFromProvider));
onMounted(async () => {
  window.addEventListener('pageshow', resumeFromProvider);
  const progress = props.initial?.progress;
  if (progress) {
    for (const {key} of questions) answers[key] = progress[key];
    index.value = progress.step;
  }
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
    if (!progress && saved?.answers && Number.isInteger(saved.index) && saved.index >= 0 && saved.index <= questions.length) {
      // Upgrade the tab's checkpoint from the previous local-only wizard once.
      const legacy = {...answers, step: saved.index};
      for (const {key} of questions) {
        if (typeof saved.answers[key] === 'string') legacy[key] = saved.answers[key].trim().slice(0, 400);
      }
      if (questions.slice(0, legacy.step).every(({key}) => legacy[key]) &&
          (!legacy.step || await persist(legacy))) {
        for (const {key} of questions) answers[key] = legacy[key];
        index.value = legacy.step;
        if (typeof saved.input === 'string') input.value = saved.input.slice(0, 400);
        saveProgress();
      }
    } else if (saved?.revision === revision.value) {
      if (typeof saved.input === 'string') input.value = saved.input.slice(0, 400);
      choice.value = ['skip', 'use'].includes(saved.choice) ? saved.choice : undefined;
      oauth.value = saved.oauth === 'pending' ? 'cancelled' : saved.oauth || '';
    }
  } catch { /* Server progress remains available. */ }
  if (question.value && !input.value) input.value = answers[question.value.key];
  restored = true;
  const result = route.query.studioOauth;
  if (complete.value && typeof result === 'string' && ['connected', 'denied', 'cancelled', 'retry'].includes(result)) {
    oauth.value = result;
    saveProgress();
    const query = {...route.query};
    delete query.studioOauth;
    void router.replace({query});
  }
  if (complete.value) void loadCard();
});
</script>

<template>
  <div class="intake">
    <ol v-if="index" class="transcript" :aria-label="t('Respuestas del recorrido')">
      <li v-for="item in questions.slice(0, index)" :key="item.key">
        <p>{{ t(item.prompt) }}</p><p class="answer">{{ answers[item.key] }}</p>
      </li>
    </ol>

    <form v-if="question" :key="question.key" @submit.prevent="accept">
      <label class="field">
        <span>{{ t(question.prompt) }}</span>
        <textarea ref="field" v-model="input" rows="2" required maxlength="400" :placeholder="t(question.example)" aria-describedby="intake-privacy"/>
      </label>
      <p id="intake-privacy" class="micro">{{ t('Describe el proceso sin datos de clientes, claves ni credenciales.') }}</p>
      <div class="intake-actions">
        <button class="button primary small" :disabled="!input.trim() || busy || syncing || conflict">{{ t('Continuar') }}</button>
        <button v-if="index" type="button" class="button outline small" :disabled="syncing || conflict" @click="back">{{ t('Volver') }}</button>
      </div>
    </form>

    <div v-if="complete" class="intake-result">
      <template v-if="calendarSuggested">
        <p>{{ t('Como tu agente coordinará horarios, Google Calendar puede indicarle qué intervalos están libres.') }}</p>
        <p v-if="fetching" role="status">{{ t('Consultando disponibilidad del conector…') }}</p>
        <div v-if="card" class="calendar-card">
          <CalendarDays :size="22" aria-hidden="true"/>
          <div>
            <h3>{{ card.name }}</h3>
            <p>{{ t('Leer disponibilidad del calendario principal') }}</p>
            <p role="status">
              {{ t(oauth === 'pending' ? 'Autorización pendiente' :
                card.state === 'connected' ? 'Conexión disponible' :
                oauth === 'denied' ? 'Permiso denegado' :
                oauth === 'cancelled' ? 'Autorización cancelada' :
                oauth === 'retry' ? 'No se completó la conexión' :
                card.state === 'review' ? 'La conexión requiere revisión' :
                card.state === 'unavailable' ? 'Conector no disponible' : 'Conexión opcional') }}
            </p>
            <div class="intake-actions">
              <button ref="details" type="button" class="button outline small" @click="dialog?.showModal()">{{ t('Ver permiso y límites') }}</button>
              <button v-if="card.state==='connected'" type="button" class="button primary small" :aria-pressed="choice==='use'" @click="choose('use')">{{ t('Continuar con la conexión') }}</button>
              <button v-else-if="card.state==='review'" type="button" class="button outline small" @click="emit('connections')">{{ t('Revisar en Conexiones') }}</button>
            </div>
          </div>
        </div>
        <p v-if="failed" role="alert">{{ t('No se pudo cargar la tarjeta de Calendar.') }} <button type="button" class="button outline small" @click="loadCard">{{ t('Reintentar') }}</button></p>
        <button type="button" class="button outline small" :aria-pressed="choice==='skip'" @click="choose('skip')">{{ t('Omitir Calendar') }}</button>
        <p v-if="choice==='use'" class="micro">{{ t('Puedes habilitar esta lectura para el agente al revisar el borrador.') }}</p>
      </template>
      <div class="intake-actions">
        <button ref="review" type="button" class="button primary small" :disabled="busy || syncing || conflict || (calendarSuggested && !choice)" @click="submitReview">{{ t('Preparar borrador') }}</button>
        <button type="button" class="button outline small" :disabled="busy || syncing || conflict" @click="back">{{ t('Volver a las respuestas') }}</button>
      </div>
    </div>

    <p v-if="saveError" role="alert">{{ t('No se pudo guardar el recorrido. Inténtalo de nuevo.') }}</p>
    <div v-if="conflict" class="intake-actions" role="alert">
      <p>{{ t('Otra sesión cambió el recorrido. Carga el avance guardado.') }}</p>
      <button type="button" class="button outline small" @click="reloadProgress">{{ t('Cargar avance guardado') }}</button>
    </div>
    <button v-if="revision" type="button" class="button outline small discard-intake" :disabled="busy || syncing || conflict" @click="discard">{{ t('Descartar recorrido guardado') }}</button>

    <dialog v-if="card" ref="dialog" class="permission" aria-labelledby="intake-permission-title" @close="details?.focus()">
      <h3 id="intake-permission-title">{{ card.name }}</h3>
      <p>{{ t('Google autoriza la consulta de intervalos libres y ocupados. Voz Studio usa el calendario principal.') }}</p>
      <p>{{ t('Crear citas, editar eventos y enviar invitaciones requieren permisos y acciones separados.') }}</p>
      <p class="micro permission-scope">{{ card.scope }}</p>
      <div class="intake-actions">
        <button type="button" autofocus class="button outline small" @click="dialog?.close()">{{ t('Cerrar') }}</button>
        <button v-if="card.startUrl" type="button" class="button primary small" :disabled="oauth==='pending'" @click="connect">
          {{ t(oauth === 'pending' ? 'Autorización pendiente' : oauth ? 'Reintentar conexión' : 'Conectar con Google') }}
        </button>
      </div>
      <p v-if="oauth==='retry'" role="alert">{{ t('No se completó la conexión') }}</p>
    </dialog>
  </div>
</template>

<style scoped>
.intake{--ink:#efebe3;--quiet:#c4bdb1;--edge:#565054;--surface:#252226;--accent:#eaddb2;background:#211e21;color:var(--ink);border:1px solid var(--edge);border-radius:1rem;padding:clamp(.9rem,3vw,1.35rem);min-width:0}
.intake form,.intake-result{display:grid;gap:.85rem}
.intake p{margin:0;color:var(--quiet)}.intake .field span,.intake h3{color:var(--ink)}
.intake textarea{width:100%;box-sizing:border-box;background:var(--surface);color:var(--ink);border-color:var(--edge)}
.intake textarea::placeholder{color:var(--quiet)}
.discard-intake{margin-top:.85rem}
.intake-actions{display:flex;gap:.55rem;flex-wrap:wrap;align-items:center}
.intake .button.outline{color:var(--ink);background:transparent;border-color:var(--edge)}
.intake .button.outline[aria-pressed="true"],.intake .button.primary{color:#211e21;background:var(--accent);border-color:var(--accent)}
.intake .button:focus-visible,.intake textarea:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.transcript{display:grid;gap:.85rem;margin:0 0 1.2rem;padding:0;list-style:none}.transcript li{display:grid;gap:.35rem}
.transcript .answer{justify-self:end;background:#393137;color:var(--ink);padding:.5rem .75rem;border-radius:.65rem;max-width:90%;overflow-wrap:anywhere}
.calendar-card{display:grid;grid-template-columns:auto minmax(0,1fr);gap:.75rem;border:1px solid var(--edge);padding:.85rem;border-radius:.8rem;color:var(--accent);animation:reveal .2s ease-out}
.calendar-card h3,.permission h3{margin:0 0 .35rem}.calendar-card .intake-actions{margin-top:.65rem}.calendar-card p+p{margin-top:.22rem;font-size:.85rem}
.permission{box-sizing:border-box;max-width:min(32rem,calc(100vw - 2rem));background:#211e21;color:var(--ink);border:1px solid var(--edge);border-radius:1rem;padding:1.2rem}
.permission p{margin:.65rem 0}.permission-scope{overflow-wrap:anywhere}.permission::backdrop{background:#100d12b8}
@keyframes reveal{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:translateY(0)}}
@media(prefers-reduced-motion:reduce){.calendar-card{animation:none}}
</style>
