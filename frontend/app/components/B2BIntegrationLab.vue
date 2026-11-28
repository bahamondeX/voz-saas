<script setup lang="ts">
type Mode = "simulation" | "sandbox";
type Receipt = {
  provider: string;
  kind: "read";
  transport: "fixture" | "mcp" | "api";
  provenance: string;
  status: string;
  outcome: string;
};
type ReadRun = { id: string; status: string; kind: "read"; mode: Mode; receipts: Receipt[] };
type Draft = {
  id: string;
  status: string;
  kind: "side_effect";
  mode: Mode;
  provider: "Slack";
  preview: string;
  sent: false;
};
type Lab = { sandbox: boolean; history: (ReadRun | Draft)[] };
const base = "studio/b2b-lab";
const lab = ref<Lab>();
const readRun = ref<ReadRun>();
const draft = ref<Draft>();
const mode = ref<Mode>("simulation");
const busy = ref(false);
const error = ref("");
async function act(task: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await task();
  } catch {
    error.value = "No se pudo completar la operación. Intenta de nuevo.";
  } finally {
    busy.value = false;
  }
}
onMounted(() => act(async () => {
  lab.value = await api<Lab>(base);
  readRun.value = lab.value.history.find((item): item is ReadRun => item.kind === "read");
  if (readRun.value) {
    mode.value = readRun.value.mode;
    draft.value = lab.value.history.find((item): item is Draft =>
      item.kind === "side_effect" && item.id === readRun.value?.id + ":slack");
  }
}));
const consult = () => act(async () => {
  readRun.value = undefined;
  draft.value = undefined;
  readRun.value = await api<ReadRun>(base + "/read", { method: "POST", body: { mode: mode.value } });
});
const prepare = () => act(async () => {
  if (!readRun.value || readRun.value.mode !== mode.value || readRun.value.status !== "done") return;
  draft.value = await api<Draft>(base + "/" + readRun.value.id + "/prepare", { method: "POST" });
});
const approve = () => act(async () => {
  if (!draft.value || draft.value.status !== "pending_approval" || draft.value.mode !== mode.value) return;
  draft.value = await api<Draft>(base + "/" + draft.value.id + "/approve", {
    method: "POST", body: { confirm: true },
  });
});
</script>

<template>
  <section class="card form-card" aria-labelledby="b2b-lab-title">
    <h2 id="b2b-lab-title">Atención y escalación B2B</h2>
    <p>Consulta el contacto de prueba en HubSpot, su caso en Zendesk y el canal de laboratorio en Slack.</p>
    <div v-if="lab" class="field-grid">
      <label class="field">
        <span>Origen de la prueba</span>
        <select v-model="mode" :disabled="busy">
          <option value="simulation">Simulación</option>
          <option value="sandbox" :disabled="!lab.sandbox">Sandboxes de proveedores</option>
        </select>
      </label>
      <span v-if="!lab.sandbox">Sin credenciales externas vinculadas a este workspace.</span>
    </div>
    <button class="button outline" type="button" :disabled="busy || !lab" @click="consult">Consultar caso B2B</button>
    <p v-if="error" role="alert">{{ error }}</p>
    <ul v-if="readRun" aria-label="Recibos B2B" aria-live="polite">
      <li v-for="receipt in readRun.receipts" :key="receipt.provider">
        <b>{{ receipt.provider }}</b> · {{ receipt.provenance }} · {{ receipt.status }}: {{ receipt.outcome }}
      </li>
    </ul>
    <button v-if="readRun?.status === 'done' && readRun.mode === mode && !draft" class="button outline"
      type="button" :disabled="busy" @click="prepare">Preparar escalación de Slack</button>
    <div v-if="draft" aria-live="polite">
      <h3>Borrador de Slack · {{ draft.status === "pending_approval" ? "Pendiente de aprobación" : "Aprobado sin enviar" }}</h3>
      <p>{{ draft.preview }}</p>
      <p>Este laboratorio no envía mensajes externos.</p>
      <button v-if="draft.status === 'pending_approval' && draft.mode === mode" class="button outline"
        type="button" :disabled="busy" @click="approve">Aprobar ensayo sin enviar</button>
    </div>
  </section>
</template>
