<script setup lang="ts">
const providers = ["Salesforce", "Pipedrive", "Intercom", "Freshdesk", "Telegram", "Calendly", "Zoom", "WooCommerce", "QuickBooks Online", "Notion", "Airtable", "Asana", "Linear", "DocuSign"] as const;
const provider = ref<typeof providers[number]>("Salesforce");
const mode = ref<"fixture" | "sandbox">("fixture");
type Read = { id:string; case:string; status:string; origin:string; outcome:string };
type Draft = { case:string; changes:{target:string; proposal:string}[]; sent:false; executed:false };
const receipt = ref<Read>();
const draft = ref<Draft>();
const error = ref("");
const busy = ref(false);
function clear() {
  receipt.value = undefined;
  draft.value = undefined;
  error.value = "";
}
watch([provider,mode], clear);
async function run(prepare:boolean) {
  if (busy.value || (prepare && receipt.value?.status!=="done")) return;
  busy.value = true;
  error.value = "";
  try {
    if (prepare && receipt.value) {
      draft.value = await api<Draft>("studio/crm-lab/"+receipt.value.id+"/prepare", {method:"POST"});
    } else {
      clear();
      receipt.value = await api<Read>("studio/crm-lab/read", {method:"POST",body:{provider:provider.value,mode:mode.value}});
    }
  } catch {
    error.value = "Revisa la sesión y el workspace del laboratorio antes de reintentar.";
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="card form-card" aria-labelledby="crm-heading">
    <h2 id="crm-heading">Consultas y seguimiento</h2>
    <div class="field-grid">
      <label class="field"><span>Proveedor del caso</span><select v-model="provider" :disabled="busy">
        <option v-for="p in providers" :key="p">{{ p }}</option></select></label>
      <label class="field"><span>Origen del caso</span><select v-model="mode" :disabled="busy">
        <option value="fixture">Fixture sintético</option><option value="sandbox">Sandbox del proveedor</option></select></label>
    </div>
    <button class="button outline" :disabled="busy" @click="run(false)">Consultar {{ provider }}</button>
    <p v-if="error" role="alert">{{ error }}</p>
    <div v-if="receipt" aria-live="polite"><strong>{{ receipt.origin }} · {{ receipt.status==='done' ? 'Completada' : 'Bloqueada' }}</strong>
      <p>{{ receipt.case }} · {{ receipt.outcome }}</p>
      <button v-if="receipt.status==='done' && !draft" class="button outline" :disabled="busy" @click="run(true)">Preparar cambios de {{ provider }}</button>
    </div>
    <div v-if="draft" aria-live="polite"><strong>Borrador local · Pendiente de aprobación</strong>
      <ul><li v-for="change in draft.changes" :key="change.target"><b>{{ change.target }}</b> · {{ change.proposal }}</li></ul>
      <small>Sin ejecutar · sin enviar</small>
    </div>
  </section>
</template>
