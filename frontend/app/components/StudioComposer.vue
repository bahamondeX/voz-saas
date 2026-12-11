<script setup lang="ts">
import { ApiError } from '~/composables/useApi';
import type { CatalogVoice } from '~/utils/voiceText';
type Intake = Record<'goal' | 'tasks' | 'rules' | 'escalation', string> & {
  language: 'es' | 'en' | 'pt'; reviewCalendar: boolean;
};
type Snapshot = {revision: string; expires: number; progress: Omit<Intake, 'language' | 'reviewCalendar'> & {step: number}};
type Source = 'blank' | 'reception' | 'idea' | 'guided';
type Field = 'business' | 'assistant' | 'greeting' | 'instructions' | 'language';
type Tool = 'calendarRead' | 'allowMeeting' | 'allowMail';
type Changes = Partial<Record<Field | 'voiceId' | 'model' | 'turnPace' | 'reviewNumber',string>
  & Record<Tool | 'ignoreAcknowledgements',boolean>>;
type Capability = { key:Tool; label:string; available:boolean };

type Proposal = {id:string;baseVersion:number;status:string;changes:Changes};
type Frame = {type:'text.delta';text:string} | {type:'draft.proposed';proposal:Proposal}
  | {type:'error';message:string} | {type:'done'} | {type:'tool.status';text:string};
const props = defineProps<{workspace:string;composerDelivery?:boolean;driveFixture?:boolean;notionFixture?:boolean;zendeskFixture?:boolean;woocommerceFixture?:boolean;shopifyFixture?:boolean;hubspotFixture?:boolean;gmailDraftFixture?:boolean;slackDraftFixture?:boolean;deliveryRehearsalFixtures?:('gmail'|'slack')[];version:number;current:Changes;models:string[];tools:Capability[];numbers:string[];voice?:CatalogVoice;simulation?:boolean;flush:()=>Promise<void>}>();
const emit = defineEmits<{applied:[version:number,changes:Changes]; locking:[locked:boolean]; catalog:[];reception:[];connections:[]}>();
const labels:Record<Field,string> = {business:'Negocio',assistant:'Nombre',greeting:'Saludo',instructions:'Instrucciones',language:'Idioma'};
const title=ref<HTMLElement>();
async function begin(){creating.value=!proposal.value;manual.value=false;await nextTick();title.value?.focus();}
const reviewVoice=ref<CatalogVoice>();
function selectVoice(voice:CatalogVoice){
  if(!proposal.value)return;
  reviewVoice.value=voice;
  edits.value.voiceId=voice.id;
}
defineExpose({begin,selectVoice});
const route = useRoute();
const idea = ref(''), message = ref(''), busy = ref(false), creating = ref(false), manual = ref(false);
const savedIntake = ref<Snapshot | null>(null);
const intakeReady = ref(false);
const guided = computed(() => !manual.value && (creating.value || !!savedIntake.value || props.version === 0 || !!route.query.studioOauth));
const proposal = ref<Proposal>(), edits = ref<Changes>({});
const responseConflict = ref(false);
const obsolete = computed(() => !!proposal.value && (props.version !== proposal.value.baseVersion || responseConflict.value));
const reviewKey = 'voz.studio.review.' + props.workspace;
watch(edits, value => {
  if (!proposal.value) return;
  try {
    sessionStorage.setItem(reviewKey, JSON.stringify({id: proposal.value.id, changes: value}));
  } catch { /* Continue with the current form. */ }
}, {deep: true});
let attempt: {key:string;id:string} | undefined;
const abort=shallowRef<AbortController>();
function show(value?:Proposal) {
  responseConflict.value = false;
  if(value?.status==='pending'){
    const fields = value.changes;
    const booleans = ['calendarRead','allowMeeting','allowMail','ignoreAcknowledgements'];
    const strings = [...Object.keys(labels),'voiceId','model','turnPace','reviewNumber'];
    if(typeof value.id!=='string' || !Number.isInteger(value.baseVersion) || !fields ||
       !Object.entries(fields).every(([k,v])=>booleans.includes(k)?typeof v==='boolean':strings.includes(k) && typeof v==='string')){
      throw new Error('La propuesta recibida es inválida. Puedes usar el editor manual.');
    }
  }
  proposal.value = value?.status === 'pending' ? value : undefined;
  reviewVoice.value=props.voice?.id===value?.changes.voiceId ? props.voice : undefined;
  edits.value = {...proposal.value?.changes};
  if (proposal.value) {
    try {
      const saved = JSON.parse(sessionStorage.getItem(reviewKey) || 'null');
      if (saved?.id === proposal.value.id && saved.changes) {
        for (const key of Object.keys(edits.value) as (keyof Changes)[]) {
          const candidate = saved.changes[key];
          if (typeof candidate === typeof edits.value[key]) Object.assign(edits.value, {[key]: candidate});
        }
      }
    } catch { /* Keep the fields from the server proposal. */ }
  } else {
    try { sessionStorage.removeItem(reviewKey); } catch { /* Storage may be disabled. */ }
  }
}
async function recover() {
  const data = await api<{proposal?:Proposal}>('studio/proposals');
  show(data.proposal);
}
async function propose(source:Source, intake?:Intake, intakeRevision?:string | null) {
  if (busy.value) return;
  busy.value = true;
  message.value = '';
  try {
    await props.flush();
    const key = JSON.stringify([source, props.version, intake ?? idea.value, intakeRevision]);
    if (attempt?.key !== key) attempt = {key,id:crypto.randomUUID()};
    abort.value = new AbortController();
    const res = await apiResponse('studio/proposals',{signal:abort.value.signal,body:{source,baseVersion:props.version,requestId:attempt.id,idea:idea.value,intake,intakeRevision}});
    const reader = res.body?.pipeThrough(new TextDecoderStream()).getReader();
    if (!reader) throw new Error('Vuelve a abrir la propuesta guardada.');
    let buffer = '', done = false;
    while (!done) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += chunk.value;
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() || '';
      for (const block of blocks) {
        if (!block.startsWith('data: ')) continue;
        const frame:Frame = JSON.parse(block.slice(6));
        if (frame.type === 'draft.proposed') {
          show(frame.proposal);
          if (source === 'reception') emit('reception');
        }
        if (frame.type === 'text.delta' || frame.type === 'tool.status') message.value = frame.text;
        if (frame.type === 'error') throw new Error(frame.message);
        if (frame.type === 'done') done = true;
      }
    }
    if (!done) await recover();
    creating.value = source === 'guided';
  } catch(e) {
    if ((e as Error).name === 'AbortError') {
      message.value = 'Generación cancelada. Puedes seguir editando.';
      await recover().catch(()=>{});
    } else message.value=(e as Error).message;
  } finally { busy.value=false;abort.value=undefined; }
}
async function decide(action:'apply'|'cancel') {
  if (!proposal.value || busy.value) return;
  busy.value = true;
  emit('locking',true);
  try {
    if(action==='apply') await props.flush();
    // Legacy manual text may contain links. Only submit fields being changed for validation.
    const differences=Object.fromEntries(Object.entries(edits.value).filter(([k,v])=>props.current[k as keyof Changes]!==v));
    if(action==='apply' && !Object.keys(differences).length){
      const key=Object.keys(edits.value)[0] as keyof Changes;
      if(key) differences[key]=edits.value[key]!;
    }
    const res = await api<{version:number;profile:Changes}>('studio/proposals/'+encodeURIComponent(proposal.value.id),
      {body:{action,changes:action==='apply'?differences:undefined}});
    if(action==='apply') {
      emit('applied',res.version,res.profile);
      try { sessionStorage.removeItem('voz.studio.intake.' + props.workspace); } catch { /* Storage may be disabled. */ }
      manual.value = false;
      creating.value = false;
      if (savedIntake.value) await recoverIntake().catch(() => { savedIntake.value = null; });
    }
    show(); attempt=undefined;
    message.value = action==='apply'?'Cambios guardados en el borrador.':'Propuesta descartada.';
  } catch(e) {
    responseConflict.value = action === 'apply' && e instanceof ApiError && e.status === 409;
    message.value = (e as Error).message;
  }
  finally { busy.value = false; emit('locking',false); }
}
async function recoverIntake() {
  const data = await api<{intake: Snapshot | null}>('studio/onboarding/intake');
  savedIntake.value = data.intake;
}
onMounted(async () => {
  if (route.query.studioOauth) creating.value = true;
  try {
    await Promise.all([recover(), recoverIntake()]);
  } catch (e) {
    message.value = (e as Error).message;
  } finally {
    intakeReady.value = true;
  }
});
onBeforeUnmount(()=>abort.value?.abort());
const { t } = useStudioPreferences();
</script><template>
<section class="card form-card composer">
  <div class="card-heading"><h2 ref="title" tabindex="-1">{{ t('Diseña la conversación') }}</h2><span class="micro">{{ t('Borrador v{version}', { version }) }}</span></div>
  <StudioIntake v-if="!proposal && guided && intakeReady" :workspace="workspace" :language="current.language" :busy="busy"
    :initial="savedIntake" @saved="savedIntake=$event" @review="(intake, revision) => propose('guided', intake, revision)"
    @connections="emit('connections')"/>
  <div v-if="!proposal" class="studio-start">
    <button type="button" class="button outline small" :disabled="busy" @click="manual=guided;creating=true">
      {{ t(guided ? 'Usar editor manual o plantilla' : 'Empezar con el recorrido guiado') }}
    </button>
  </div>
  <div v-if="creating && !guided && !proposal" class="studio-start">
    <p>{{ t('Elige cómo empezar el borrador de este espacio. Podrás revisar los cambios.') }}</p>
    <button class="button outline small" :disabled="busy" @click="propose('blank')">{{ t('En blanco') }}</button>
    <button class="button outline small" :disabled="busy" @click="propose('reception')">{{ t('Recepción y agenda') }}</button>
  </div>
  <form v-if="!proposal && !guided" @submit.prevent="propose('idea')">
    <label class="field"><span>{{ t('¿Qué quieres que haga tu agente?') }}</span><textarea v-model.trim="idea" rows="2" maxlength="1600" :placeholder="t('Quiero recibir consultas y ayudar a encontrar un horario.')"/></label>
    <button class="button primary small" :disabled="busy || !idea">{{ t('Proponer cambios') }}</button>
    <button v-if="busy && abort" type="button" class="button outline small" @click="abort.abort()">{{ t('Cancelar generación') }}</button>
  </form>
  <div v-if="proposal" class="studio-review">
    <h3>{{ t('Revisar propuesta · versión {version}', { version: proposal.baseVersion }) }}</h3>
    <fieldset :disabled="busy" class="review-card"><legend>{{ t('Identidad y conversación') }}</legend>
    <template v-for="(label,key) in labels" :key="key">
      <label v-if="key in edits" class="field"><span>{{ t(label) }}</span><small>{{ t('Actual · {value}', { value: current[key] ?? '' }) }}</small>
        <select v-if="key==='language'" v-model="edits[key]"><option value="es">{{ t('Español') }}</option><option value="en">{{ t('Inglés') }}</option><option value="pt">{{ t('Portugués') }}</option></select>
        <textarea v-else v-model="edits[key]" :rows="key==='instructions'?5:key==='assistant'?1:2" :maxlength="key==='business'?120:key==='assistant'?80:key==='greeting'?600:8000" :disabled="busy"/>
      </label>
    </template>
    </fieldset>
    <div v-if="edits.greeting" class="greeting-preview">
      <h4>{{ t('Así empieza la conversación') }}</h4>
      <blockquote>{{ edits.greeting }}</blockquote>
    </div>
    <fieldset v-if="'voiceId' in edits" :disabled="busy" class="review-card"><legend>{{ t('Voz y turnos') }}</legend>
      <p>{{ t('Voz propuesta · {voice}', { voice: reviewVoice?.name || edits.voiceId || t('Sin elegir') }) }}</p>
      <button class="button outline small" @click="emit('catalog')">{{ t('Revisar voces y muestras') }}</button>
      <label class="field"><span>{{ t('Modelo propuesto') }}</span><select v-model="edits.model"><option value="default">{{ t('Predeterminado de VOZ') }}</option><option v-for="model in models" :key="model">{{model}}</option></select></label>
      <label class="field"><span>{{ t('Tiempo de respuesta') }}</span><select v-model="edits.turnPace"><option value="default">{{ t('Predeterminado de VOZ') }}</option><option value="patient">{{ t('Esperar una pausa clara') }}</option><option value="normal">{{ t('Ritmo normal') }}</option><option value="eager">{{ t('Responder antes') }}</option></select></label>
      <label class="consent"><input v-model="edits.ignoreAcknowledgements" type="checkbox"/>{{ t('Continuar hablando ante expresiones breves de asentimiento') }}</label>
    </fieldset>
    <fieldset v-if="'calendarRead' in edits" :disabled="busy" class="review-card"><legend>{{ t('Herramientas') }}</legend>
      <label v-for="tool in tools.filter(item => item.key in edits)" :key="tool.key" class="consent"><input type="checkbox" v-model="edits[tool.key]" :disabled="!tool.available && !edits[tool.key]"/><span>{{ t(tool.label) }}<small>{{ t(tool.available ? (simulation ? 'Permiso simulado' : 'Permiso disponible') : 'Requiere autorización') }}</small></span></label>
    </fieldset>
    <fieldset v-if="'reviewNumber' in edits" :disabled="busy" class="review-card"><legend>{{ t('Telefonía') }}</legend>
      <label class="field"><span>{{ t('Número de referencia para revisar la activación') }}</span><select v-model="edits.reviewNumber"><option value="">{{ t(numbers.length ? 'Sin seleccionar' : 'Sin números activos en este espacio') }}</option><option v-for="number in numbers" :key="number">{{number}}</option></select></label>
      <small>{{ t('Esta selección se guarda en el borrador. Las llamadas conservan su ruta actual.') }}</small>
    </fieldset>
    <p v-if="obsolete" role="status">{{ t('El borrador cambió. Descarta esta propuesta y prepara otra.') }}</p>
    <button class="button primary small" :disabled="busy || obsolete" @click="decide('apply')">{{ t('Aplicar al borrador') }}</button>
    <button class="button outline small" :disabled="busy" @click="decide('cancel')">{{ t('Descartar') }}</button>
  </div>
  <StudioDriveFixture v-if="driveFixture && !proposal"/>
  <StudioNotionFixture v-if="notionFixture && !proposal"/>
  <StudioCrmNoteFixture v-if="woocommerceFixture && !proposal" provider="woocommerce"/>
  <StudioCrmNoteFixture v-if="shopifyFixture && !proposal" provider="shopify"/>
  <StudioCrmNoteFixture v-if="zendeskFixture && !proposal" provider="zendesk"/>
  <StudioCrmNoteFixture v-if="hubspotFixture && !proposal" provider="hubspot"/>
  <StudioConnectorDelivery v-if="composerDelivery && !proposal" :revision="version" :flush="flush"/>
  <StudioGmailDraftFixture v-if="gmailDraftFixture && !proposal" :rehearsal="deliveryRehearsalFixtures?.includes('gmail')"/>
  <StudioSlackDraftFixture v-if="slackDraftFixture && !proposal" :rehearsal="deliveryRehearsalFixtures?.includes('slack')"/>
  <StudioRehearsal v-if="!proposal && version > 0" :version="version" :flush="flush" :disabled="busy"/>
  <p v-if="busy || message" class="micro" role="status">{{ t(busy ? 'Preparando…' : message) }}</p>
</section>
</template>
<style scoped>
.greeting-preview{padding:.85rem 1rem;background:#2c272b;color:#f1ede5;border-radius:.8rem;overflow-wrap:anywhere}
.greeting-preview h3,.greeting-preview h4,.greeting-preview blockquote,.greeting-preview p{margin:.35rem 0;color:inherit}
.composer form,.studio-review{display:grid;gap:.85rem}.composer form button{justify-self:start}.studio-start{margin-block:1rem}.studio-start button+button{margin-left:.35rem}
.studio-review,.review-card{grid-template-columns:minmax(0,1fr)}.review-card select{width:100%;min-width:0}.review-card{margin:0;min-width:0;border:1px solid #cdd8ca;border-radius:.8rem;padding:1rem;display:grid;gap:.7rem}.review-card legend{font-weight:700;padding:0 .4rem}.review-card small{display:block;color:var(--studio-muted)}.review-card button{justify-self:start}
</style>
