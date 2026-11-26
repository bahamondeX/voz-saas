<script setup lang="ts">
type Draft = {business:string;assistant:string;segment:string;greeting:string;services:string;instructions:string;voiceId:string;timezone:string};
const props=defineProps<{profile:Draft}>();
const status=ref<'idle'|'connecting'|'connected'>('idle'), message=ref(''), seconds=ref(90), speaking=ref(false);
const transcript=ref<{role:string;text:string}[]>([]);
let session: {endSession:()=>Promise<void>} | null=null;
let timer: ReturnType<typeof setInterval>|undefined;
let generation=0;
function clearTimer(){if(timer)clearInterval(timer);timer=undefined;}
async function stop(){generation++;clearTimer();status.value='idle';speaking.value=false;const current=session;session=null;await current?.endSession();}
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
    const data=await api<{conversationToken:string;maxSeconds:number;documentsTruncated:boolean}>('agent/preview',{body:{...props.profile}});
    if(current!==generation)return;
    seconds.value=data.maxSeconds;
    if(data.documentsTruncated)message.value='La prueba incluye los primeros 24.000 caracteres de tus documentos.';
    const created=await Conversation.startSession({
      conversationToken:data.conversationToken,
      connectionType:'webrtc',
      onModeChange:({mode})=>{speaking.value=mode==='speaking';},
      onMessage:({message: text,source})=>{transcript.value.push({role:source==='user'?'Tú':'Asistente',text});},
      onDisconnect:()=>{if(current===generation){clearTimer();status.value='idle';speaking.value=false;message.value='Prueba finalizada. Ajusta el borrador y vuelve a probar.';}},
      onError:()=>{message.value='No se pudo completar la conversación. Revisa el micrófono y vuelve a intentarlo.';void stop();},
    });
    if(current!==generation){await created.endSession();return;}
    session=created;status.value='connected';
    timer=setInterval(()=>{seconds.value--;if(seconds.value<=0){message.value='Terminó tu prueba de 90 segundos.';void stop();}},1000);
  }catch(e){
    if(current!==generation)return;
    await stop();
    message.value=e instanceof DOMException&&e.name==='NotAllowedError'?'Permite el micrófono para conversar con tu asistente. No se inició la prueba.':e instanceof Error?e.message:'No se pudo iniciar la vista previa.';
  }
}
onBeforeUnmount(()=>{void stop();});
</script>

<template>
  <section class="card tip-card agent-preview" aria-labelledby="preview-title">
    <span class="status">Gratis · sin número ni saldo</span>
    <h3 id="preview-title">Habla con tu borrador.</h3>
    <p>Prueba la voz, el saludo, las instrucciones y la información de tu negocio aquí mismo, antes de publicar.</p>
    <p class="micro">Usa la configuración que ves en pantalla y los documentos subidos. Si haces cambios, inicia una nueva prueba para escucharlos.</p>
    <div class="preview-indicator" aria-live="polite">{{status==='connecting'?'Preparando la prueba…':status==='connected'?(speaking?'Tu asistente está hablando':'Te está escuchando')+' · '+seconds+' s':'Vista previa privada'}}</div>
    <button v-if="status==='idle'" class="button primary full" :disabled="!profile.voiceId" @click="start">Probar mi asistente gratis</button>
    <button v-else class="button outline full" @click="stop">{{status==='connecting'?'Cancelar':'Terminar prueba'}}</button>
    <p v-if="!profile.voiceId" class="micro">Elige una voz del catálogo para empezar.</p>
    <p v-if="message" role="status" class="subtle-note">{{message}}</p>
    <div v-if="transcript.length" class="preview-transcript" role="log" aria-label="Conversación de prueba"><p v-for="(line,i) in transcript" :key="i"><b>{{line.role}}:</b> {{line.text}}</p></div>
    <p class="micro">Hasta 3 intentos cada 24 horas por cuenta, de 90 segundos como máximo. No descuenta saldo ni modifica tu asistente publicado. Las herramientas no ejecutan acciones en esta prueba.</p>
    <p class="micro">Al iniciar, tu voz se procesa para conversar con el asistente. Usa datos ficticios durante la prueba.</p>
  </section>
</template>

<style scoped>
.agent-preview{border:1px solid #afc78b;position:sticky;top:24px}.agent-preview h3{margin-top:18px}.preview-indicator{background:#edf3e6;border-radius:12px;padding:14px;margin:18px 0;font-weight:600;color:#31594b}.preview-transcript{max-height:260px;overflow:auto;background:#f8f9f4;padding:14px;border-radius:12px;margin-top:16px;font-size:14px}.preview-transcript p{margin:0 0 12px;white-space:pre-wrap}.agent-preview .micro{margin-top:14px}
</style>
