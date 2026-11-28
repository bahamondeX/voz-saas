<script setup lang="ts">
type Draft = {business:string;assistant:string;segment:string;greeting:string;services:string;instructions:string;voiceId:string;timezone:string;language:string;hours:string;fallback:string};
const props=defineProps<{profile:Draft;version:number;flush:()=>Promise<void>;calendarAvailable?:boolean;budgetAvailable?:boolean;maxSeconds?:number}>();
const keepTranscript=ref(false), muted=ref(false), processing=ref(false), partial=ref(''), interruption=ref('');
const micId=ref(''),devices=ref<MediaDeviceInfo[]>([]), inputLevel=ref(0),outputLevel=ref(0);
const lastTool=ref(''),finished=ref(false);
async function inputs(){
  try{devices.value=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='audioinput' && d.deviceId);}
  catch{devices.value=[];}
}
onMounted(inputs);
const audio=useRuntimeConfig().public.audioWorklets;
const emit=defineEmits<{completed:[];history:[]}>();
const status=ref<'idle'|'connecting'|'connected'>('idle'), message=ref(''), seconds=ref(0), speaking=ref(false), connected=ref(false);
const transcript=ref<{role:string;text:string}[]>([]);
let session: import('@elevenlabs/client').Conversation | null=null;
let timer: ReturnType<typeof setInterval>|undefined;
let generation=0;
function clearTimer(){if(timer)clearInterval(timer);timer=undefined;}
async function stop(complete = false){
  generation++;
  clearTimer();
  status.value='idle';
  speaking.value=false;processing.value=false;partial.value='';muted.value=false;inputLevel.value=0;outputLevel.value=0;
  const wasConnected=connected.value;
  connected.value=false;finished.value=wasConnected;
  const current=session;
  session=null;
  try { await current?.endSession(); } finally {
    if (complete && wasConnected) emit('completed');
  }
}
async function start(){
  if(status.value!=='idle')return;
  const current=++generation;
  let connectingProvider=false;
  message.value='';transcript.value=[];interruption.value='';lastTool.value='';finished.value=false;status.value='connecting';
  try{
    // Ask for the microphone before consuming a free preview attempt.
    await props.flush();
    if(current!==generation)return;
    const snapshot={...props.profile,baseVersion:props.version,previewCalendar:!!props.calendarAvailable,keepTranscript:keepTranscript.value};
    const mic=await navigator.mediaDevices.getUserMedia({audio:micId.value?{deviceId:{exact:micId.value}}:true});
    mic.getTracks().forEach(track=>track.stop());
    void inputs();
    if(current!==generation)return;
    const {Conversation}=await import('@elevenlabs/client');
    const data=await api<{sessionId:string;ticket:string;maxSeconds:number}>('agent/preview',{body:snapshot});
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
      onMessage:({message: text,source})=>{if(current===generation){partial.value='';processing.value=false;transcript.value.push({role:source==='user'?'Tú':'Asistente',text});}},
      onDisconnect:details=>{
        if(current!==generation)return;
        const code='closeCode' in details?details.closeCode:undefined;
        const failed=details.reason==='error' || (code!==undefined && code>1001);
        message.value=code===1008?'La sesión venció. Inicia una prueba nueva.':failed?'Se perdió la conexión. Puedes iniciar otra prueba.':'Prueba finalizada.';
        void stop(!failed).catch(()=>{});
      },
      onError:()=>{if(current===generation){message.value='La conversación se interrumpió. Revisa el micrófono y vuelve a intentarlo.';void stop().catch(()=>{});}},
    });
    if(current!==generation){await created.endSession();return;}
    session=created;status.value='connected';connected.value=true;
    const sessionId=data.sessionId;
    let polling=false;
    timer=setInterval(()=>{inputLevel.value=created.getInputVolume();outputLevel.value=created.getOutputVolume();
      if(snapshot.previewCalendar && !polling && seconds.value%2===0){
        polling=true;
        void api<{sessions:{id:string;events:{kind:string;summary:string;ms:number|null}[]}[]}>('studio/history').then(data=>{
          const event=data.sessions.find(s=>s.id===sessionId)?.events.filter(e=>e.kind.startsWith('tool.')).at(-1);
          if(event && current===generation)lastTool.value=event.summary+(event.ms===null?'':' · '+event.ms+' ms');
        }).catch(()=>{}).finally(()=>{polling=false;});
      }
      seconds.value--;if(seconds.value<=0){message.value='Se alcanzó el límite de tiempo de la prueba.';void stop(true).catch(()=>{});}},1000);
  }catch(e){
    if(current!==generation)return;
    await stop().catch(()=>{});
    message.value=e instanceof DOMException&&e.name==='NotAllowedError'?'Permite el micrófono para conversar con tu asistente. No se inició la prueba.':connectingProvider?'No se pudo conectar la sesión. Revisa la red e inicia una prueba nueva.':e instanceof Error?e.message:'No se pudo iniciar la vista previa.';
  }
}
function toggleMute(){if(session){muted.value=!muted.value;session.setMicMuted(muted.value);}}
function stopByChoice(){message.value=connected.value?'Prueba finalizada.':'Prueba cancelada.';void stop(true).catch(()=>{});}
onBeforeUnmount(()=>{void stop().catch(()=>{});});
</script>

<template>
  <section class="card tip-card agent-preview" aria-labelledby="preview-title">
    <span class="status">Gratis · sin número ni saldo</span>
    <h3 id="preview-title" tabindex="-1">Habla con tu borrador.</h3>
    <p>Prueba la voz, el saludo, las instrucciones y la información de tu negocio aquí mismo, antes de publicar.</p>
    <div class="preview-indicator" aria-live="polite">{{status==='connecting'?'Conectando…':status==='connected'?(speaking?'Hablando':processing?'Procesando':muted?'Micrófono silenciado':'Escuchando')+' · '+seconds+' s':finished?'Finalizada':!profile.voiceId?'Falta elegir una voz':budgetAvailable===false?'Sin cuota disponible':'Listo'}}</div>
    <p v-if="calendarAvailable" class="micro">Disponibilidad real habilitada para tu calendario principal.</p>
    <label v-if="devices.length" class="field"><span>Micrófono</span><select v-model="micId" :disabled="status!=='idle'"><option value="">Predeterminado del dispositivo</option><option v-for="(d,i) in devices" :key="d.deviceId" :value="d.deviceId">{{d.label || 'Micrófono '+(i+1)}}</option></select></label>
    <label class="consent"><input v-model="keepTranscript" type="checkbox" :disabled="status!=='idle'"/> Guardar fragmentos de esta prueba durante siete días. Usa datos ficticios.</label>
    <template v-if="connected"><div class="levels"><label>Entrada <meter min="0" max="1" :value="inputLevel"/></label><label>Salida <meter min="0" max="1" :value="outputLevel"/></label></div>
      <button class="button outline small" :aria-pressed="muted" @click="toggleMute">{{muted?'Activar micrófono':'Silenciar micrófono'}}</button></template>
    <p v-if="interruption" role="status">{{interruption}}</p><p v-if="lastTool" role="status">Herramienta · {{lastTool}}</p>
    <button v-if="status==='idle'" class="button primary full" :disabled="!profile.voiceId || budgetAvailable===false" @click="start">Iniciar prueba web</button>
    <button v-else class="button outline full" @click="stopByChoice">{{status==='connecting'?'Cancelar':'Terminar prueba'}}</button>
    <button v-if="finished" class="button outline small" @click="emit('history')">Revisar historial</button>
    <p v-if="partial" class="micro">Transcripción parcial · {{partial}}</p>
    <p v-if="budgetAvailable===false" class="micro">La prueba web no tiene presupuesto disponible.</p>
    <p v-if="!profile.voiceId" class="micro">Elige una voz del catálogo para empezar.</p>
    <p v-if="message" role="status" class="subtle-note">{{message}}</p>
    <div v-if="transcript.length" class="preview-transcript" role="log" aria-label="Conversación de prueba"><p v-for="(line,i) in transcript" :key="i"><b>{{line.role}}:</b> {{line.text}}</p></div>
    <p class="micro">La prueba usa una cuota web independiente y dura hasta {{maxSeconds || 90}} segundos. Solo la consulta de disponibilidad autorizada es real. Las escrituras son simuladas. Tu número sigue atendiendo con la versión publicada.</p>
    <p class="micro">Al iniciar, tu voz se procesa para conversar con el asistente. Usa datos ficticios durante la prueba.</p>
  </section>
</template>

<style scoped>
.agent-preview{border:1px solid #afc78b;position:sticky;top:24px}.agent-preview h3{margin-top:18px}.preview-indicator{background:#edf3e6;border-radius:12px;padding:14px;margin:18px 0;font-weight:600;color:#31594b}.preview-transcript{max-height:260px;overflow:auto;background:#f8f9f4;padding:14px;border-radius:12px;margin-top:16px;font-size:14px}.preview-transcript p{margin:0 0 12px;white-space:pre-wrap}.agent-preview .micro{margin-top:14px}
</style>
