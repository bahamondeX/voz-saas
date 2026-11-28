<script setup lang="ts">
type Field = 'assistant' | 'greeting' | 'instructions' | 'language';
type Changes = Partial<Record<Field,string>>;
type Proposal = {id:string;baseVersion:number;status:string;changes:Changes};
type Frame = {type:'text.delta';text:string} | {type:'draft.proposed';proposal:Proposal}
  | {type:'error';message:string} | {type:'done'} | {type:'tool.status';text:string};
const props = defineProps<{version:number;current:Changes;flush:()=>Promise<void>}>();
const emit = defineEmits<{applied:[version:number,changes:Changes]; locking:[locked:boolean]}>();
const labels:Record<Field,string> = {assistant:'Nombre',greeting:'Saludo',instructions:'Instrucciones',language:'Idioma'};
const title=ref<HTMLElement>();
async function begin(){creating.value=!proposal.value;await nextTick();title.value?.focus();}
defineExpose({begin});
const idea = ref(''), message = ref(''), busy = ref(false), creating = ref(false);
const proposal = ref<Proposal>(), edits = ref<Changes>({});
let attempt: {key:string;id:string} | undefined;
const abort=shallowRef<AbortController>();
function show(value?:Proposal) {
  proposal.value = value?.status === 'pending' ? value : undefined;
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
        if (frame.type === 'draft.proposed') show(frame.proposal);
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
    const res = await api<{version:number;profile:Changes}>('studio/proposals/'+encodeURIComponent(proposal.value.id),
      {body:{action,changes:action==='apply'?edits.value:undefined}});
    if(action==='apply') emit('applied',res.version,res.profile);
    show(); attempt=undefined;
    message.value = action==='apply'?'Cambios guardados en el borrador.':'Propuesta descartada.';
  } catch(e) { message.value = (e as Error).message; }
  finally { busy.value = false; emit('locking',false); }
}
onMounted(()=>recover().catch(e=>{message.value=e.message;}));
onBeforeUnmount(()=>abort.value?.abort());
</script>

<template>
<section class="card form-card composer">
  <div class="card-heading"><h2 ref="title" tabindex="-1">Diseña la conversación</h2><span class="micro">Borrador v{{version}}</span></div>
  <div v-if="creating" class="studio-start">
    <p>Elige cómo empezar el borrador de este espacio. Podrás revisar los cambios.</p>
    <button class="button outline small" :disabled="busy" @click="propose('blank')">En blanco</button>
    <button class="button outline small" :disabled="busy" @click="propose('reception')">Recepción y agenda</button>
  </div>
  <form v-if="!proposal" @submit.prevent="propose('idea')">
    <label class="field"><span>¿Qué quieres que haga tu agente?</span><textarea v-model.trim="idea" rows="2" maxlength="1600" placeholder="Quiero recibir consultas y ayudar a encontrar un horario."/></label>
    <button class="button primary small" :disabled="busy || !idea">Proponer cambios</button>
    <button v-if="busy && abort" type="button" class="button outline small" @click="abort.abort()">Cancelar generación</button>
  </form>
  <div v-else class="studio-review">
    <h3>Revisar propuesta · versión {{proposal.baseVersion}}</h3>
    <template v-for="(label,key) in labels" :key="key">
      <label v-if="key in edits" class="field"><span>{{label}} propuesto</span><small>Actual · {{current[key]}}</small>
        <select v-if="key==='language'" v-model="edits[key]"><option value="es">Español</option><option value="en">Inglés</option><option value="pt">Portugués</option></select>
        <textarea v-else v-model="edits[key]" :rows="key==='assistant'?1:2" :maxlength="key==='assistant'?80:key==='greeting'?600:8000" :disabled="busy"/>
      </label>
    </template>
    <p v-if="version!==proposal.baseVersion" role="status">El borrador cambió. Descarta esta propuesta y prepara otra.</p>
    <button class="button primary small" :disabled="busy || version!==proposal.baseVersion" @click="decide('apply')">Aplicar al borrador</button>
    <button class="button outline small" :disabled="busy" @click="decide('cancel')">Descartar</button>
  </div>
  <p v-if="busy || message" class="micro" role="status">{{busy?'Preparando…':message}}</p>
</section>
</template>
<style scoped>
.composer form,.studio-review{display:grid;gap:.85rem}.composer form button{justify-self:start}.studio-start{margin-block:1rem}.studio-start button+button{margin-left:.35rem}
</style>
