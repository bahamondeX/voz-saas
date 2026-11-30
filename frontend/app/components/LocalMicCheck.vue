<script setup lang="ts">
const props = defineProps<{ deviceId: string }>();
const { t } = useStudioPreferences();
const phase = ref<"idle" | "permission" | "listening">("idle");
const message = ref("");
const level = ref(0);
let version = 0;
let stream: MediaStream | undefined;
let context: AudioContext | undefined;
let frame = 0;
let timeout: ReturnType<typeof setTimeout> | undefined;

function finish(text: string) {
  version++;
  cancelAnimationFrame(frame);
  clearTimeout(timeout);
  stream?.getTracks().forEach((track) => track.stop());
  stream = undefined;
  void context?.close().catch(() => {});
  context = undefined;
  phase.value = "idle";
  level.value = 0;
  message.value = text;
}

async function check() {
  const attempt = ++version;
  phase.value = "permission";
  message.value = "Esperando permiso del navegador.";
  try {
    const acquired = await navigator.mediaDevices.getUserMedia({
      audio: props.deviceId ? { deviceId: { exact: props.deviceId } } : true,
    });
    if (attempt !== version) {
      acquired.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = acquired;
    const track = acquired.getAudioTracks()[0];
    if (!track || track.readyState !== "live") throw new Error();
    track.onended = () => {
      if (attempt === version)
        finish("El micrófono se desconectó. Puedes volver a probarlo.");
    };
    context = new AudioContext();
    const analyser = context.createAnalyser();
    const source = context.createMediaStreamSource(acquired);
    source.connect(analyser);
    await context.resume();
    if (attempt !== version) return;
    const samples = new Float32Array(analyser.fftSize);
    function sample() {
      if (attempt !== version) return;
      analyser.getFloatTimeDomainData(samples);
      let power = 0;
      for (const amplitude of samples) power += amplitude * amplitude;
      level.value = Math.sqrt(power / samples.length);
      frame = requestAnimationFrame(sample);
    }
    phase.value = "listening";
    const label = track.label || t("Micrófono");
    message.value = t("{device} · entrada local abierta.", { device: label });
    sample();
    timeout = setTimeout(() => finish(t("{device} · pista cerrada.", { device: label })), 6000);
  } catch (e) {
    if (attempt !== version) return;
    finish(
      e instanceof DOMException && e.name === "NotAllowedError"
        ? "Permite el micrófono en los ajustes de este sitio y vuelve a probarlo."
        : "Revisa el dispositivo seleccionado y vuelve a probarlo.",
    );
  }
}

onBeforeUnmount(() => finish(""));
</script>

<template>
  <div class="local-mic">
    <h4>{{ t('Micrófono del navegador') }}</h4>
    <p>
      {{ t('Comprueba la entrada durante seis segundos. El audio permanece en este dispositivo.') }}
    </p>
    <button v-if="phase === 'idle'" class="button outline small" @click="check">
      {{ t('Probar solo mi micrófono') }}
    </button>
    <button
      v-else
      class="button outline small"
      @click="finish('Prueba local finalizada. Micrófono liberado.')"
    >
      {{
        t(phase === "permission" ? "Cancelar permiso" : "Terminar prueba local")
      }}
    </button>
    <p v-if="message" role="status">{{ t(message) }}</p>
    <label v-if="phase === 'listening' && level > 0"
      >{{ t('Señal de entrada') }} <meter min="0" max="1" :value="level"
    /></label>
  </div>
</template>
