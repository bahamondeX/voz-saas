<script setup lang="ts">
import type { CatalogVoice } from '~/utils/voiceText';
type Field = 'business' | 'assistant' | 'greeting' | 'instructions' | 'language';
type Tool = 'calendarRead' | 'allowMeeting' | 'allowMail';
type Changes = Partial<Record<Field | 'voiceId' | 'model' | 'turnPace' | 'reviewNumber',string>
  & Record<Tool | 'ignoreAcknowledgements',boolean>>;
type Capability = { key:Tool; label:string; available:boolean };

type Proposal = {id:string;baseVersion:number;status:string;changes:Changes};
type Frame = {type:'text.delta';text:string} | {type:'draft.proposed';proposal:Proposal}
  | {type:'error';message:string} | {type:'done'} | {type:'tool.status';text:string};
const props = defineProps<{version:number;current:Changes;models:string[];tools:Capability[];numbers:string[];voice?:CatalogVoice;simulation?:boolean;flush:()=>Promise<void>}>();
const emit = defineEmits<{applied:[version:number,changes:Changes]; locking:[locked:boolean]; catalog:[];reception:[]}>();
const labels:Record<Field,string> = {business:'Negocio',assistant:'Nombre',greeting:'Saludo',instructions:'Instrucciones',language:'Idioma'};
const title=ref<HTMLElement>();
async function begin(){creating.value=!proposal.value;await nextTick();title.value?.focus();}
const reviewVoice=ref<CatalogVoice>();
function selectVoice(voice:CatalogVoice){
  if(!proposal.value)return;
  reviewVoice.value=voice;
  edits.value.voiceId=voice.id;
}
defineExpose({begin,selectVoice});
const idea = ref(''), message = ref(''), busy = ref(false), creating = ref(false);
const proposal = ref<Proposal>(), edits = ref<Changes>({});
let attempt: {key:string;id:string} | undefined;
const abort=shallowRef<AbortController>();
function show(value?:Proposal) {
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
}
async function recover() {
  const data = await api<{proposal?:Proposal}>('studio/proposals');
  show(data.proposal);
}
async function propose(source:'blank'|'reception'|'idea') {
  if (busy.value) return;
  busy.value = true;
  message.value = '';
  try {
    await props.flush();
    const key = JSON.stringify([source, props.version, idea.value]);
    if (attempt?.key !== key) attempt = {key,id:crypto.randomUUID()};
    abort.value = new AbortController();
    const res = await apiResponse('studio/proposals',{signal:abort.value.signal,body:{source,baseVersion:props.version,requestId:attempt.id,idea:idea.value}});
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
    creating.value = false;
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
    if(action==='apply') emit('applied',res.version,res.profile);
    show(); attempt=undefined;
    message.value = action==='apply'?'Cambios guardados en el borrador.':'Propuesta descartada.';
  } catch(e) { message.value = (e as Error).message; }
  finally { busy.value = false; emit('locking',false); }
}
onMounted(()=>recover().catch(e=>{message.value=e.message;}));
onBeforeUnmount(()=>abort.value?.abort());
const { t } = useStudioPreferences();
</script><template>
<section class="card form-card composer">
  <div class="card-heading"><h2 ref="title" tabindex="-1">{{ t('Diseña la conversación') }}</h2><span class="micro">{{ t('Borrador v{version}', { version }) }}</span></div>
  <div v-if="creating" class="studio-start">
    <p>{{ t('Elige cómo empezar el borrador de este espacio. Podrás revisar los cambios.') }}</p>
    <button class="button outline small" :disabled="busy" @click="propose('blank')">{{ t('En blanco') }}</button>
    <button class="button outline small" :disabled="busy" @click="propose('reception')">{{ t('Recepción y agenda') }}</button>
  </div>
  <form v-if="!proposal" @submit.prevent="propose('idea')">
    <label class="field"><span>{{ t('¿Qué quieres que haga tu agente?') }}</span><textarea v-model.trim="idea" rows="2" maxlength="1600" :placeholder="t('Quiero recibir consultas y ayudar a encontrar un horario.')"/></label>
    <button class="button primary small" :disabled="busy || !idea">{{ t('Proponer cambios') }}</button>
    <button v-if="busy && abort" type="button" class="button outline small" @click="abort.abort()">{{ t('Cancelar generación') }}</button>
  </form>
  <div v-else class="studio-review">
    <h3>{{ t('Revisar propuesta · versión {version}', { version: proposal.baseVersion }) }}</h3>
    <fieldset :disabled="busy" class="review-card"><legend>{{ t('Identidad y conversación') }}</legend>
    <template v-for="(label,key) in labels" :key="key">
      <label v-if="key in edits" class="field"><span>{{ t(label) }}</span><small>{{ t('Actual · {value}', { value: current[key] ?? '' }) }}</small>
        <select v-if="key==='language'" v-model="edits[key]"><option value="es">{{ t('Español') }}</option><option value="en">{{ t('Inglés') }}</option><option value="pt">{{ t('Portugués') }}</option></select>
        <textarea v-else v-model="edits[key]" :rows="key==='assistant'?1:2" :maxlength="key==='business'?120:key==='assistant'?80:key==='greeting'?600:8000" :disabled="busy"/>
      </label>
    </template>
    </fieldset>
    <fieldset v-if="'voiceId' in edits" :disabled="busy" class="review-card"><legend>{{ t('Voz y turnos') }}</legend>
      <p>{{ t('Voz propuesta · {voice}', { voice: reviewVoice?.name || edits.voiceId || t('Sin elegir') }) }}</p>
      <button class="button outline small" @click="emit('catalog')">{{ t('Revisar voces y muestras') }}</button>
      <label class="field"><span>{{ t('Modelo propuesto') }}</span><select v-model="edits.model"><option value="default">{{ t('Predeterminado de VOZ') }}</option><option v-for="model in models" :key="model">{{model}}</option></select></label>
      <label class="field"><span>{{ t('Tiempo de respuesta') }}</span><select v-model="edits.turnPace"><option value="default">{{ t('Predeterminado de VOZ') }}</option><option value="patient">{{ t('Esperar una pausa clara') }}</option><option value="normal">{{ t('Ritmo normal') }}</option><option value="eager">{{ t('Responder antes') }}</option></select></label>
      <label class="consent"><input v-model="edits.ignoreAcknowledgements" type="checkbox"/>{{ t('Continuar hablando ante expresiones breves de asentimiento') }}</label>
    </fieldset>
    <fieldset v-if="'calendarRead' in edits" :disabled="busy" class="review-card"><legend>{{ t('Herramientas') }}</legend>
      <label v-for="tool in tools" :key="tool.key" class="consent"><input type="checkbox" v-model="edits[tool.key]" :disabled="!tool.available && !edits[tool.key]"/><span>{{ t(tool.label) }}<small>{{ t(tool.available ? (simulation ? 'Permiso simulado' : 'Permiso disponible') : 'Requiere autorización') }}</small></span></label>
    </fieldset>
    <fieldset v-if="'reviewNumber' in edits" :disabled="busy" class="review-card"><legend>{{ t('Telefonía') }}</legend>
      <label class="field"><span>{{ t('Número de referencia para revisar la activación') }}</span><select v-model="edits.reviewNumber"><option value="">{{ t(numbers.length ? 'Sin seleccionar' : 'Sin números activos en este espacio') }}</option><option v-for="number in numbers" :key="number">{{number}}</option></select></label>
      <small>{{ t('Esta selección se guarda en el borrador. Las llamadas conservan su ruta actual.') }}</small>
    </fieldset>
    <p v-if="version!==proposal.baseVersion" role="status">{{ t('El borrador cambió. Descarta esta propuesta y prepara otra.') }}</p>
    <button class="button primary small" :disabled="busy || version!==proposal.baseVersion" @click="decide('apply')">{{ t('Aplicar al borrador') }}</button>
    <button class="button outline small" :disabled="busy" @click="decide('cancel')">{{ t('Descartar') }}</button>
  </div>
  <p v-if="busy || message" class="micro" role="status">{{ t(busy ? 'Preparando…' : message) }}</p>
</section>
</template>
<style scoped>
.composer form,.studio-review{display:grid;gap:.85rem}.composer form button{justify-self:start}.studio-start{margin-block:1rem}.studio-start button+button{margin-left:.35rem}
.studio-review,.review-card{grid-template-columns:minmax(0,1fr)}.review-card select{width:100%;min-width:0}.review-card{margin:0;min-width:0;border:1px solid #cdd8ca;border-radius:.8rem;padding:1rem;display:grid;gap:.7rem}.review-card legend{font-weight:700;padding:0 .4rem}.review-card small{display:block;color:var(--studio-muted)}.review-card button{justify-self:start}
</style>
