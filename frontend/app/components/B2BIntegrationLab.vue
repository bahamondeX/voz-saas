<script setup lang="ts">
type Provider = "HubSpot" | "Zendesk" | "Slack";
type Mode = "simulation" | "sandbox";
type Receipt = {
  provider: Provider;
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
  provider: Provider;
  preview: string;
  sent: false;
  executed: false;
};
type Lab = { sandbox: boolean; history: (ReadRun | Draft)[] };
const base = "studio/b2b-lab";
const lab = ref<Lab>();
const readRun = ref<ReadRun>();
const providers: Provider[] = ["HubSpot", "Zendesk", "Slack"];
const labels = {
  HubSpot: "Preparar seguimiento de HubSpot",
  Zendesk: "Preparar nota de Zendesk",
  Slack: "Preparar escalación de Slack",
};
const drafts = ref<Partial<Record<Provider, Draft>>>({});
const visibleDrafts = computed(() => Object.values(drafts.value).filter((item): item is Draft => !!item));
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
    for (const item of lab.value.history) {
      if (item.kind === "side_effect" && item.id === readRun.value.id + ":" + item.provider.toLowerCase()) {
        drafts.value[item.provider] = item;
      }
    }
  }
}));
const consult = () => act(async () => {
  readRun.value = undefined;
  drafts.value = {};
  readRun.value = await api<ReadRun>(base + "/read", { method: "POST", body: { mode: mode.value } });
});
function canPrepare(provider: Provider) {
  const run = readRun.value;
  if (!run || run.mode !== mode.value || drafts.value[provider]) return false;
  if (provider === "Slack") return run.status === "done";
  return run.receipts.some(receipt =>
    receipt.provider === provider && receipt.status === "Completada" && receipt.outcome === "Encontrado");
}
const prepare = (provider: Provider) => act(async () => {
  if (!readRun.value || !canPrepare(provider)) return;
  drafts.value[provider] = await api<Draft>(base + "/" + readRun.value.id + "/prepare" + (provider === "Slack" ? "" : "?provider=" + provider), {
    method: "POST",
  });
});
const approve = (draft: Draft) => act(async () => {
  if (draft.provider !== "Slack" || draft.status !== "pending_approval" || draft.mode !== mode.value) return;
  drafts.value.Slack = await api<Draft>(base + "/" + draft.id + "/approve", {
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
    <div v-if="readRun && readRun.mode === mode" class="flow">
      <template v-for="provider in providers" :key="provider">
        <button v-if="canPrepare(provider)" class="button outline" type="button" :disabled="busy"
          @click="prepare(provider)">{{ labels[provider] }}</button>
      </template>
      <div v-for="draft in visibleDrafts" :key="draft.id" aria-live="polite">
        <h3>Borrador de {{ draft.provider }} · {{ draft.status === "pending_approval" ? "Pendiente de aprobación" : "Aprobado sin enviar" }}</h3>
        <p>{{ draft.preview }}</p>
        <small>Sin ejecutar · sin enviar</small>
        <button v-if="draft.provider === 'Slack' && draft.status === 'pending_approval'" class="button outline"
          type="button" :disabled="busy" @click="approve(draft)">Aprobar ensayo sin enviar</button>
      </div>
    </div>
  </section>
</template>
