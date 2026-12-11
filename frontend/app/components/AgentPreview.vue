<script setup lang="ts">
import { receiptView, type PreviewReceipt } from '~/utils/previewReceipt';
type Draft = {business:string;assistant:string;segment:string;greeting:string;services:string;instructions:string;voiceId:string;timezone:string;language:string;hours:string;fallback:string};
const props=defineProps<{simulation?:boolean;zendeskFixture?:boolean;calendarMoveFixture?:boolean;notionFixture?:boolean;profile:Draft;version:number;flush:()=>Promise<void>;calendarAvailable?:boolean;budgetReason?:string;budgetAvailable?:boolean;maxSeconds?:number;confirmedBalance?:string}>();
const keepTranscript=ref(false), muted=ref(false), processing=ref(false), partial=ref(''), interruption=ref('');
const micId=ref(''),devices=ref<MediaDeviceInfo[]>([]), inputLevel=ref(0),outputLevel=ref(0);
type ToolEvent = {kind:string;summary:string;ms:number|null};
const toolEvents=ref<ToolEvent[]>([]);
const connectingPhase=ref('');
const calendarMoveSelection=ref<{eventId:string;revision:string}>();
const calendarMoveSession=ref<string>();
const notionSelection=ref<{ticket:string;revision:string}>();
const notionSession=ref<string>();
const zendeskSelection=ref<{ticket:string;revision:string}>();
const zendeskSession=ref<string>();
const toolRunning=computed(()=>toolEvents.value.at(-1)?.kind==='tool.started');
const finished=ref(false);
async function inputs(){
  try{devices.value=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='audioinput' && d.deviceId);}
  catch{devices.value=[];}
}
const agents = ref<{id:string; name:string}[]>([]);
const studioAgent = ref('');
onMounted(async () => {
  void inputs();
  try { agents.value = await api('studio/integrations/servicedesk/agents'); }
  catch { agents.value = []; }
});
const audio=useRuntimeConfig().public.audioWorklets;
const emit=defineEmits<{completed:[];history:[];balanceCheck:[]}>();
const status=ref<'idle'|'connecting'|'connected'>('idle'), message=ref(''), seconds=ref(0), speaking=ref(false), connected=ref(false);
const transcript=ref<{role:string;text:string}[]>([]);
let session: import('@elevenlabs/client').Conversation | null=null;
let timer: ReturnType<typeof setInterval>|undefined;
let generation=0;
type Admission={sessionId:string;ticket:string;maxSeconds:number;hasDeskTools?:boolean};
let pendingAdmission:Promise<Admission>|undefined;
let releasing=Promise.resolve();
let activeReceiptId:string|undefined;
let receiptRequest:AbortController|undefined;
let receiptTimer:ReturnType<typeof setTimeout>|undefined;
let disposed=false;
const receiptId=ref<string>();
const receipt=ref<ReturnType<typeof receiptView> | {status:'unavailable'}>();

function stopReceiptPoll() {
  receiptRequest?.abort();
  receiptRequest=undefined;
  clearTimeout(receiptTimer);
}
async function readReceipt(id:string, attempt=0) {
  stopReceiptPoll();
  const request=new AbortController();
  receiptRequest=request;
  try {
    const result=await api<{sessions:PreviewReceipt[]}>('studio/history',{signal:request.signal});
    if(request.signal.aborted || disposed || receiptId.value!==id) return;
    receipt.value=receiptView(result.sessions,id);
    if(receipt.value.status!=='pending') {
      emit('balanceCheck');
      return;
    }
    if(attempt<5) receiptTimer=setTimeout(()=>void readReceipt(id,attempt+1),Math.min(16000,1000*2**attempt));
  } catch {
    if(!request.signal.aborted && !disposed && receiptId.value===id) receipt.value={status:'unavailable'};
  }
}


function clearTimer(){if(timer)clearInterval(timer);timer=undefined;}
async function stop(complete = false){
  generation++;
  if(pendingAdmission){
    const admission=pendingAdmission;
    pendingAdmission=undefined;
    releasing=admission.then(data=>api('agent/preview/'+encodeURIComponent(data.sessionId)+'/cancel',{body:{}}))
      .then(()=>{}).catch(()=>{});
  }
  clearTimer();
  status.value='idle';
  speaking.value=false;processing.value=false;partial.value='';muted.value=false;inputLevel.value=0;outputLevel.value=0;
  const wasConnected=connected.value;
  connected.value=false;finished.value=wasConnected;
  const current=session;
  const endedId=activeReceiptId;
  activeReceiptId=undefined;
  session=null;
  try { await current?.endSession(); } finally {
    if (!disposed && endedId) {
      receiptId.value=endedId;
      receipt.value={status:'pending'};
      emit('balanceCheck');
      void readReceipt(endedId);
    }
    if (complete && wasConnected) emit('completed');
  }
}
async function start(){
  if(status.value!=='idle')return;
  stopReceiptPoll();
  zendeskSession.value=undefined;
  calendarMoveSession.value=undefined;
  notionSession.value=undefined;
  receiptId.value=undefined;
  receipt.value=undefined;
  const current=++generation;
  let connectingProvider=false;
  message.value='';transcript.value=[];interruption.value='';toolEvents.value=[];connectingPhase.value='Esperando permiso de micrófono';finished.value=false;status.value='connecting';
  try{
    // Ask for the microphone before consuming a free preview attempt.
    await releasing;
    await props.flush();
    if(current!==generation)return;
    const snapshot={...props.profile,studioAgent:studioAgent.value || undefined,baseVersion:props.version,previewCalendar:!!props.calendarAvailable,keepTranscript:keepTranscript.value,previewNotion:props.simulation && props.notionFixture ? notionSelection.value : undefined,previewCalendarMove:props.simulation && props.calendarMoveFixture ? calendarMoveSelection.value : undefined,previewZendesk:props.simulation && props.zendeskFixture ? zendeskSelection.value : undefined};
    const mic=await navigator.mediaDevices.getUserMedia({audio:micId.value?{deviceId:{exact:micId.value}}:true});
    mic.getTracks().forEach(track=>track.stop());
    if(current!==generation)return;
    void inputs();
    connectingPhase.value='Conectando con el agente';
    const {Conversation}=await import('@elevenlabs/client');
    if(current!==generation)return;
    pendingAdmission=api<Admission>('agent/preview',{body:snapshot});
    const data=await pendingAdmission;
    if(current!==generation)return;
    seconds.value=data.maxSeconds;
    connectingProvider=true;
    const created=await Conversation.startSession({
      workletPaths:{rawAudioProcessor:audio.rawAudioProcessor,audioConcatProcessor:audio.audioConcatProcessor},
      libsampleratePath:audio.libsampleratePath,
      signedUrl: (window.location.protocol==='https:'?'wss:':'ws:')+'//'+window.location.host+'/api/v1/agent/preview/stream/'+data.sessionId,
      authorization:data.ticket,
      connectionType:'websocket',inputDeviceId:micId.value || undefined,
      onAgentTyping:({is_typing})=>{if(current===generation)processing.value=is_typing;},
      onAgentResponseCorrection:({original_agent_response,corrected_agent_response})=>{
        if(current!==generation)return;
        const line=[...transcript.value].reverse().find(row=>row.role==='Asistente' && row.text===original_agent_response);
        if(line)line.text=corrected_agent_response;
      },
      onInterruption:()=>{if(current===generation){interruption.value='El agente cedió el turno.';partial.value='';}},
      onAgentChatResponsePart:part=>{if(current===generation)partial.value=part.type==='start'?'':part.type==='delta'?partial.value+part.text:partial.value;},

      onModeChange:({mode})=>{if(current===generation)speaking.value=mode==='speaking';},
      onMessage:({message: text,source})=>{if(current===generation){partial.value='';processing.value=source==='user';transcript.value.push({role:source==='user'?'Tú':'Asistente',text});}},
      onDisconnect:details=>{
        if(current!==generation)return;
        const code='closeCode' in details?details.closeCode:undefined;
        const failed=details.reason==='error' || (code!==undefined && code>1001);
        message.value=code===1008?'La sesión venció. Inicia una prueba nueva.':failed?'Se perdió la conexión. Tu borrador está guardado. Revisa la red y reintenta desde aquí.':'Prueba finalizada.';
        void stop(!failed).catch(()=>{});
      },
      onError:()=>{if(current===generation){message.value='La conversación se interrumpió. Revisa el micrófono y vuelve a intentarlo.';void stop().catch(()=>{});}},
    });
    if(current!==generation){await created.endSession();return;}
    pendingAdmission=undefined;session=created;status.value='connected';connected.value=true;
    const sessionId=data.sessionId;
    activeReceiptId=sessionId;
    if(snapshot.previewNotion)notionSession.value=sessionId;
    if(snapshot.previewCalendarMove)calendarMoveSession.value=sessionId;
    if(snapshot.previewZendesk)zendeskSession.value=sessionId;
    let polling=false;
    timer=setInterval(()=>{inputLevel.value=created.getInputVolume();outputLevel.value=created.getOutputVolume();
      if((snapshot.previewCalendar || snapshot.previewCalendarMove || snapshot.previewNotion
          || snapshot.previewZendesk || data.hasDeskTools) && !polling && seconds.value%2===0){
        polling=true;
        void api<{sessions:{id:string;events:{kind:string;summary:string;ms:number|null}[]}[]}>('studio/history').then(data=>{
          if(current===generation)toolEvents.value=data.sessions.find(s=>s.id===sessionId)?.events.filter(e=>e.kind.startsWith('tool.')) || [];
        }).catch(()=>{}).finally(()=>{polling=false;});
      }
      seconds.value--;if(seconds.value<=0){message.value='Se alcanzó el límite de tiempo de la prueba.';void stop(true).catch(()=>{});}},1000);
  }catch(e){
    if(current!==generation)return;
    void stop().catch(()=>{});
    message.value=e instanceof DOMException&&e.name==='NotAllowedError'?'Permite el micrófono en los permisos de este sitio y pulsa Iniciar prueba web. Tu borrador está guardado.':connectingProvider?'No se pudo conectar la sesión. Revisa la red y reintenta desde aquí con el mismo borrador.':e instanceof Error?e.message:'No se pudo iniciar la vista previa.';
  }
}
function toggleMute(){if(session){muted.value=!muted.value;session.setMicMuted(muted.value);}}
function stopByChoice(){message.value=connected.value?'Prueba finalizada.':'Prueba cancelada.';void stop(true).catch(()=>{});}
onBeforeUnmount(()=>{disposed=true;stopReceiptPoll();void stop().catch(()=>{});});
const { t } = useStudioPreferences();
</script><template>
  <section class="card tip-card agent-preview" aria-labelledby="preview-title">
    <span class="status">{{ t(simulation ? 'Prueba simulada de laboratorio' : 'Prueba web del borrador') }}</span>
    <h3 id="preview-title" tabindex="-1">{{ t('Habla con tu borrador.') }}</h3>
    <p>{{ t('Prueba la voz, el saludo, las instrucciones y la información de tu negocio aquí mismo, antes de publicar.') }}</p>
    <label v-if="agents.length > 1" class="field"><span>{{ t('Agente de Voz Studio') }}</span>
      <select v-model="studioAgent" :disabled="status !== 'idle'">
        <option v-for="(agent, i) in agents" :key="agent.id" :value="i === 0 ? '' : agent.id">{{ t(agent.name) }}</option>
      </select>
    </label>
    <StudioVoiceCalendarMove v-if="simulation && calendarMoveFixture" :session="calendarMoveSession"
      :locked="status!=='idle'" @selection="calendarMoveSelection=$event"/>
    <StudioNotionFixture v-if="simulation && notionFixture" voice :voice-session="notionSession"
      :selection-locked="status!=='idle'" @selection="notionSelection=$event"/>
    <StudioCrmNoteFixture v-if="simulation && zendeskFixture" provider="zendesk" voice
      :voice-session="zendeskSession" :selection-locked="status!=='idle'"
      @selection="zendeskSelection=$event"/>
    <div class="preview-indicator" aria-live="polite">{{ t(status==='connecting'?connectingPhase:status==='connected'?(speaking?'Respondiendo':toolRunning?'Ejecutando herramienta':processing?'Procesando':muted?'Micrófono silenciado':'Escuchando'):finished?'Finalizada':!profile.voiceId?'Falta elegir una voz':budgetAvailable===false?(budgetReason?'Conversación de proveedor bloqueada':'Sin cuota disponible'):'Listo') }}</div>
    <p v-if="connected" class="micro">{{ t('Tiempo restante · {seconds} s', { seconds }) }}</p>
    <p v-if="calendarAvailable" class="micro">{{ t(simulation ? 'Consulta simulada de disponibilidad.' : 'Permiso de lectura disponible para el calendario autorizado.') }}</p>
    <label v-if="devices.length" class="field"><span>{{ t('Micrófono') }}</span><select v-model="micId" :disabled="status!=='idle'"><option value="">{{ t('Predeterminado del dispositivo') }}</option><option v-for="(d,i) in devices" :key="d.deviceId" :value="d.deviceId">{{ d.label || t('Micrófono {number}', { number: i + 1 }) }}</option></select></label>
    <LocalMicCheck v-if="budgetReason" :device-id="micId"/>
    <label v-else class="consent"><input v-model="keepTranscript" type="checkbox" :disabled="status!=='idle'"/> {{ t('Guardar fragmentos de esta prueba durante siete días. Usa datos ficticios.') }}</label>
    <template v-if="connected"><div v-if="(!muted && inputLevel>0) || outputLevel>0" class="levels"><label v-if="!muted && inputLevel>0">{{ t('Entrada') }} <meter min="0" max="1" :value="inputLevel"/></label><label v-if="outputLevel>0">{{ t('Salida') }} <meter min="0" max="1" :value="outputLevel"/></label></div>
      <button class="button outline small" :aria-pressed="muted" @click="toggleMute">{{ t(muted ? 'Activar micrófono' : 'Silenciar micrófono') }}</button></template>
    <p v-if="interruption" role="status">{{ t(interruption) }}</p><ul v-if="toolEvents.length" :aria-label="t('Eventos de herramientas')" role="log"><li v-for="(event,i) in toolEvents" :key="i"><template v-if="simulation">{{ t('Simulación') }} · </template>{{ event.kind==='tool.started' ? t('Consultando herramienta…') : event.summary }} <small v-if="event.ms!==null">{{event.ms}} ms</small></li></ul>
    <section v-if="receipt" aria-label="Recibo de la prueba" class="micro">
    <p role="status" v-if="receipt.status==='settled'">{{ t('Recibo confirmado') }} · {{ receipt.seconds }} s</p>
    <p role="status" v-else-if="receipt.status==='pending'">{{ t('Uso definitivo pendiente de conciliación') }}</p>
    <p role="status" v-else-if="receipt.status==='closed'">{{ t('Prueba cerrada sin un recibo de conversación') }}</p>
    <p role="status" v-else>{{ t('Recibo no disponible') }}</p>
    <p>{{ t('Último saldo confirmado') }} · {{ confirmedBalance ?? t('No disponible') }}</p>
    <button v-if="receiptId && (receipt.status==='pending'||receipt.status==='unavailable')" type="button" class="button outline small" @click="readReceipt(receiptId)">{{ t('Actualizar recibo') }}</button>
  </section>
  <button v-if="status==='idle'" class="button primary full" :disabled="!profile.voiceId || budgetAvailable===false" @click="start">{{ t(simulation ? 'Iniciar prueba web' : 'Hablar con el agente') }}</button>
    <button v-else class="button outline full" @click="stopByChoice">{{ t(status==='connecting' ? 'Cancelar' : 'Terminar prueba') }}</button>
    <button v-if="finished" class="button outline small" @click="emit('history')">{{ t('Revisar historial') }}</button>
    <p v-if="partial" class="micro">{{ t('Transcripción parcial') }} · {{ partial }}</p>
    <p v-if="budgetAvailable===false" class="micro">{{ t(budgetReason || 'La prueba web no tiene presupuesto disponible.') }}</p>
    <p v-if="!profile.voiceId" class="micro">{{ t('Elige una voz del catálogo para empezar.') }}</p>
    <p v-if="message" role="status" class="subtle-note">{{ t(message) }}</p>
    <div v-if="transcript.length" class="preview-transcript" role="log" :aria-label="t('Conversación de prueba')"><p v-for="(line,i) in transcript" :key="i"><b>{{ t(line.role) }}:</b> {{line.text}}</p></div>
    <p v-if="!budgetReason" class="micro">{{ t('La prueba usa una cuota web independiente y dura hasta {seconds} segundos. La prueba permite consultar disponibilidad con permiso. Reservas y correos se simulan. Tu número sigue atendiendo con la versión publicada.', { seconds: maxSeconds || 90 }) }}</p>
    <p v-if="!budgetReason" class="micro">{{ t('Al iniciar, tu voz se procesa para conversar con el asistente. Usa datos ficticios durante la prueba.') }}</p>
  </section>
</template>

<style scoped>
.agent-preview{border:1px solid var(--studio-line);position:sticky;top:24px}.agent-preview h3{margin-top:18px}.preview-indicator{background:var(--studio-soft);border-radius:12px;padding:14px;margin:18px 0;font-weight:600;color:var(--studio-accent)}.preview-transcript{max-height:260px;overflow:auto;background:var(--studio-raised);padding:14px;border-radius:12px;margin-top:16px;font-size:14px}.preview-transcript p{margin:0 0 12px;white-space:pre-wrap}.agent-preview .micro{margin-top:14px}
</style>
