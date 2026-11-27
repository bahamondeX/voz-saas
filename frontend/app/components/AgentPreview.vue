<script setup lang="ts">
type Draft = {business:string;assistant:string;segment:string;greeting:string;services:string;instructions:string;voiceId:string;timezone:string;language:string;hours:string;fallback:string};
const props=defineProps<{profile:Draft;calendarAvailable?:boolean;budgetAvailable?:boolean;maxSeconds?:number}>();
const includeCalendar=ref(false);
const audio=useRuntimeConfig().public.audioWorklets;
const emit=defineEmits<{completed:[]}>();
const status=ref<'idle'|'connecting'|'connected'>('idle'), message=ref(''), seconds=ref(0), speaking=ref(false), connected=ref(false);
const transcript=ref<{role:string;text:string}[]>([]);
let session: {endSession:()=>Promise<void>} | null=null;
let timer: ReturnType<typeof setInterval>|undefined;
let generation=0;
function clearTimer(){if(timer)clearInterval(timer);timer=undefined;}
async function stop(complete = false){
  generation++;
  clearTimer();
  status.value='idle';
  speaking.value=false;
  const wasConnected=connected.value;
  connected.value=false;
  const current=session;
  session=null;
  try { await current?.endSession(); } finally {
    if (complete && wasConnected) emit('completed');
  }
}
async function start(){
  if(status.value!=='idle')return;
  const current=++generation;
  message.value='';transcript.value=[];status.value='connecting';
  try{
    // Ask for the microphone before consuming a free preview attempt.
    const mic=await navigator.mediaDevices.getUserMedia({audio:true});
    mic.getTracks().forEach(track=>track.stop());
    if(current!==generation)return;
    const {Conversation}=await import('@elevenlabs/client');
    const data=await api<{sessionId:string;ticket:string;maxSeconds:number}>('agent/preview',{body:{...props.profile,previewCalendar:props.calendarAvailable && includeCalendar.value}});
    if(current!==generation)return;
    seconds.value=data.maxSeconds;
    const created=await Conversation.startSession({
      workletPaths:{rawAudioProcessor:audio.rawAudioProcessor,audioConcatProcessor:audio.audioConcatProcessor},
      libsampleratePath:audio.libsampleratePath,
      signedUrl: (window.location.protocol==='https:'?'wss:':'ws:')+'//'+window.location.host+'/api/v1/agent/preview/stream/'+data.sessionId,
      authorization:data.ticket,
      connectionType:'websocket',
      onModeChange:({mode})=>{if(current===generation)speaking.value=mode==='speaking';},
      onMessage:({message: text,source})=>{if(current===generation)transcript.value.push({role:source==='user'?'Tú':'Asistente',text});},
      onDisconnect:()=>{if(current===generation){message.value='Prueba finalizada.';void stop(true).catch(()=>{});}},
      onError:()=>{if(current===generation){message.value='La conversación se interrumpió. Revisa el micrófono y vuelve a intentarlo.';void stop().catch(()=>{});}},
    });
    if(current!==generation){await created.endSession();return;}
    session=created;status.value='connected';connected.value=true;
    timer=setInterval(()=>{seconds.value--;if(seconds.value<=0){message.value='Se alcanzó el límite de tiempo de la prueba.';void stop(true).catch(()=>{});}},1000);
  }catch(e){
    if(current!==generation)return;
    await stop().catch(()=>{});
    message.value=e instanceof DOMException&&e.name==='NotAllowedError'?'Permite el micrófono para conversar con tu asistente. No se inició la prueba.':e instanceof Error?e.message:'No se pudo iniciar la vista previa.';
  }
}
function stopByChoice(){message.value=connected.value?'Prueba finalizada.':'Prueba cancelada.';void stop(true).catch(()=>{});}
onBeforeUnmount(()=>{void stop().catch(()=>{});});
</script>

<template>
  <section class="card tip-card agent-preview" aria-labelledby="preview-title">
    <span class="status">Gratis · sin número ni saldo</span>
    <h3 id="preview-title" tabindex="-1">Habla con tu borrador.</h3>
    <p>Prueba la voz, el saludo, las instrucciones y la información de tu negocio aquí mismo, antes de publicar.</p>
    <div class="preview-indicator" aria-live="polite">{{status==='connecting'?'Preparando la prueba…':status==='connected'?(speaking?'Tu asistente está hablando':'Te está escuchando')+' · '+seconds+' s':'Vista previa privada'}}</div>
    <label v-if="calendarAvailable" class="consent"><input v-model="includeCalendar" type="checkbox" :disabled="status!=='idle'"/> Consultar disponibilidad real de mi calendario principal durante esta prueba</label>
    <button v-if="status==='idle'" class="button primary full" :disabled="!profile.voiceId || budgetAvailable===false" @click="start">Iniciar prueba web</button>
    <button v-else class="button outline full" @click="stopByChoice">{{status==='connecting'?'Cancelar':'Terminar prueba'}}</button>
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
