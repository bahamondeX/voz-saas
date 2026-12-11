<script setup lang="ts">
import { Play, Square, AudioLines, Mic } from 'lucide-vue-next';

defineProps<{ compact?: boolean }>();
const { locale } = useStudioPreferences();
const en = computed(() => locale.value === 'en');
const status = ref<'idle' | 'loading' | 'speaking' | 'ended' | 'error'>('idle');
const visual = ref<HTMLElement>();
const mic = ref<'idle' | 'requesting_mic' | 'listening' | 'mic_denied' | 'network_error' | 'ended'>('idle');
let micStream: MediaStream | undefined;
let micContext: AudioContext | undefined;
let micFrame = 0;
let micGeneration = 0;
const transcript = 'Hola, soy la asistente del taller. ¿Para qué servicio quieres agendar? Si no encuentro un horario, te comunico con recepción.';
let audio: HTMLAudioElement | undefined;
let context: AudioContext | undefined;
let frame = 0;

function stop(final: typeof status.value = 'ended') {
  cancelAnimationFrame(frame);
  if (audio) {
    audio.onended = audio.onerror = null;
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    audio = undefined;
  }
  if (context) void context.close().catch(() => {});
  context = undefined;
  visual.value?.style.setProperty('--test-signal', '0');
  status.value = final;
}
async function play() {
  if (audio) return;
  if (mic.value==='listening' || mic.value==='requesting_mic') endMic(true);
  status.value = 'loading';
  const current = new Audio('/studio-demo/taller.m4a');
  audio = current;
  current.onended = () => stop();
  current.onerror = () => stop('error');
  try {
    if (typeof AudioContext !== 'undefined') {
      context = new AudioContext();
      const source = context.createMediaElementSource(current);
      const analyser = context.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      analyser.connect(context.destination);
      void context.resume().catch(() => {});
      const values = new Float32Array(analyser.fftSize);
      let smoothed = 0;
      const reduced = matchMedia('(prefers-reduced-motion: reduce)');
      function animate() {
        if (audio !== current) return;
        if (!document.hidden && !reduced.matches && !current.paused) {
          analyser.getFloatTimeDomainData(values);
          const rms = Math.sqrt(values.reduce((sum, value) => sum + value * value, 0) / values.length);
          smoothed = smoothed * .74 + Math.min(1, rms * 6) * .26;
          visual.value?.style.setProperty('--test-signal', String(smoothed));
        } else {
          smoothed = 0;
          visual.value?.style.setProperty('--test-signal', '0');
        }
        frame = requestAnimationFrame(animate);
      }
      animate();
    }
    await current.play();
    if (audio === current) status.value = 'speaking';
  } catch {
    if (audio === current) stop('error');
  }
}
function endMic(reset = false) {
  micGeneration += 1;
  cancelAnimationFrame(micFrame);
  micStream?.getTracks().forEach(track => track.stop());
  micStream = undefined;
  if (micContext) void micContext.close().catch(() => {});
  micContext = undefined;
  visual.value?.style.setProperty('--test-signal', '0');
  mic.value = reset ? 'idle' : 'ended';
}
async function checkMic() {
  if (!navigator.mediaDevices?.getUserMedia || typeof AudioContext === 'undefined') {
    mic.value = 'network_error';
    return;
  }
  if (audio) stop('idle');
  const generation = ++micGeneration;
  mic.value = 'requesting_mic';
  try {
    const stream = await navigator.mediaDevices.getUserMedia({audio:true});
    if (generation !== micGeneration) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    micStream = stream;
    const local = new AudioContext();
    micContext = local;
    const analyser = local.createAnalyser();
    analyser.fftSize = 256;
    local.createMediaStreamSource(stream).connect(analyser);
    await local.resume();
    if (generation !== micGeneration) return;
    mic.value = 'listening';
    const buffer = new Float32Array(analyser.fftSize);
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    let level = 0;
    function sample() {
      if (generation !== micGeneration) return;
      if (!document.hidden && !reduced.matches) {
        analyser.getFloatTimeDomainData(buffer);
        const rms = Math.sqrt(buffer.reduce((sum,value)=>sum+value*value,0)/buffer.length);
        level = level * .74 + Math.min(1,rms*6) * .26;
        visual.value?.style.setProperty('--test-signal', String(level));
      } else visual.value?.style.setProperty('--test-signal', '0');
      micFrame = requestAnimationFrame(sample);
    }
    sample();
  } catch (error) {
    if (generation !== micGeneration) return;
    endMic(true);
    mic.value = error instanceof DOMException && ['NotAllowedError','PermissionDeniedError'].includes(error.name)
      ? 'mic_denied' : 'network_error';
  }
}
const micCopy = computed(() => ({
  idle:'', requesting_mic:en.value?'Waiting for microphone permission…':'Esperando permiso del micrófono…',
  listening:en.value?'Microphone active on this device only.':'Micrófono activo solo en este dispositivo.',
  mic_denied:en.value?'Microphone permission denied. The transcript and recording are still available.':'Permiso del micrófono denegado. Puedes leer la transcripción o reproducir la grabación.',
  network_error:en.value?'Microphone unavailable on this device.':'Micrófono no disponible en este dispositivo.',
  ended:en.value?'Microphone stopped.':'Micrófono detenido.',
})[mic.value]);
onBeforeUnmount(() => { endMic(true); stop('idle'); });
</script>
<template>
  <div class="cs-test" :class="{ compact }">
    <div v-if="!compact" ref="visual" class="test-orb"><ConversationOrb/></div>
    <div class="test-copy">
      <div class="test-tag cs-mono"><AudioLines :size="15" aria-hidden="true"/>{{ en ? 'Recorded demo' : 'Demo grabada' }}</div>
      <h3>{{ en ? 'A workshop receptionist' : 'Recepción de un taller' }}</h3>
      <p lang="es">{{ transcript }}</p>
      <p v-if="!compact">{{ en ? 'This recording illustrates the flow. It does not use your draft, a microphone or credits.' : 'Esta grabación ilustra el recorrido. No usa tu borrador, el micrófono ni créditos.' }}</p>
      <div class="test-actions">
        <button type="button" class="cs-btn primary" :disabled="status==='speaking'||status==='loading'" @click="play"><Play :size="16" aria-hidden="true"/>{{ en ? 'Play demo' : 'Escuchar demo' }}</button>
        <button v-if="!compact || status==='speaking' || status==='loading'" type="button" class="cs-btn" :disabled="status!=='speaking'&&status!=='loading'" @click="stop()"><Square :size="14" aria-hidden="true"/>{{ en ? 'Stop' : 'Terminar' }}</button>
      </div>
      <div v-if="!compact" class="mic-check">
        <button v-if="mic==='listening'||mic==='requesting_mic'" type="button" class="cs-btn" @click="endMic()"><Square :size="14" aria-hidden="true"/>{{ en ? 'Stop microphone' : 'Terminar micrófono' }}</button>
        <button v-else type="button" class="cs-btn" @click="checkMic"><Mic :size="16" aria-hidden="true"/>{{ en ? 'Check microphone locally' : 'Comprobar micrófono localmente' }}</button>
        <p v-if="micCopy" role="status">{{ micCopy }}</p>
      </div>
      <span class="test-status" role="status">{{ status==='error' ? (en ? 'Audio unavailable. Read the transcript above.' : 'Audio no disponible. Puedes leer la transcripción.') : status==='loading' ? (en ? 'Loading recording…' : 'Cargando audio…') : status==='speaking' ? (en ? 'Playing recording' : 'Reproduciendo grabación') : status==='ended' ? (en ? 'Playback ended' : 'Reproducción finalizada') : '' }}</span>
    </div>
  </div>
</template>
<style scoped>
.cs-test{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);align-items:center;gap:24px;background:var(--surface-1);border:1px solid var(--edge);border-radius:22px;padding:24px}
.cs-test.compact{grid-template-columns:1fr}
.test-orb{--test-signal:0;max-width:360px;width:100%;margin:auto}
.test-orb :deep(.orb-core){--signal:var(--test-signal)}
.test-copy h3{font-size:clamp(1.25rem,3vw,1.75rem);margin:8px 0}
.test-copy p,.test-status{color:var(--muted)}
.test-tag,.test-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.test-tag{color:var(--accent);font-size:.8rem}
.mic-check{margin-top:10px}.mic-check p{margin:6px 0;font-size:.85rem}.test-status{display:block;min-height:1.5em;margin-top:8px;font-size:.85rem}
@media(max-width:640px){.cs-test{grid-template-columns:1fr;padding:16px}.test-orb{max-width:180px}}
</style>
