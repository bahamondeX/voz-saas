<script setup lang="ts">
type Provider = "Shopify" | "Stripe" | "WhatsApp";
type Mode = "fixture" | "sandbox";
type Receipt = { id: string; status: string; provider: Provider; mode: Mode; origin: string; outcome: string; sent?: false };
const providers: Provider[] = ["Shopify", "Stripe", "WhatsApp"];
const actions = {Shopify:"Preparar solicitud de devolución", Stripe:"Preparar propuesta de enlace", WhatsApp:"Preparar plantilla de seguimiento"};
const provider = ref<Provider>("Shopify");
const mode = ref<Mode>("fixture");
const proof = ref("");
const receipt = ref<Receipt>();
const draft = ref<Receipt>();
const busy = ref(false);
const error = ref("");
watch([mode, provider], () => {
  proof.value = "";
  receipt.value = draft.value = undefined;
  error.value = "";
});
async function run(prepare: boolean) {
  if (busy.value || (prepare && !receipt.value)) return;
  busy.value = true;
  error.value = "";
  try {
    if (prepare) {
      draft.value = await api<Receipt>("studio/retail-lab/" + receipt.value!.id + "/prepare", {method:"POST"});
    } else {
      receipt.value = draft.value = undefined;
      receipt.value = await api<Receipt>("studio/retail-lab/read", {method:"POST",body:{
        provider:provider.value, mode:mode.value, ...(provider.value==="Shopify" ? {proof:proof.value} : {})
      }});
    }
  } catch {
    error.value = "Consulta el acceso de este workspace al laboratorio y vuelve a intentarlo.";
  } finally {
    busy.value = false;
    proof.value = "";
  }
}
</script>
<template>
  <section class="card form-card" aria-labelledby="retail-title">
    <h2 id="retail-title">Pedidos, pagos y seguimiento</h2>
    <div class="field-grid">
      <label class="field"><span>Servicio de comercio</span><select v-model="provider" :disabled="busy">
        <option v-for="p in providers" :key="p">{{ p }}</option></select></label>
      <label class="field"><span>Datos del caso</span><select v-model="mode" :disabled="busy">
        <option value="fixture">Fixture sintético</option><option value="sandbox">Sandbox del proveedor</option></select></label>
      <label v-if="provider==='Shopify'" class="field"><span>Prueba de identidad del cliente</span>
        <input v-model="proof" type="password" autocomplete="off" :disabled="busy">
        <small>{{ mode==='fixture' ? 'Para ensayar usa CLIENTE-DEMO.' : 'Introduce el código privado del cliente de prueba.' }}</small>
      </label>
    </div>
    <button type="button" class="button outline" :disabled="busy" @click="run(false)">Consultar {{ provider }}</button>
    <p v-if="error" role="alert">{{ error }}</p>
    <div v-if="receipt" aria-live="polite">
      <p><strong>{{ receipt.origin }} · {{ receipt.status==='done' ? 'Completada' : 'Bloqueada' }}</strong></p>
      <p>{{ receipt.outcome }}</p>
      <button v-if="!draft && (receipt.status==='done' || provider==='WhatsApp')" type="button" class="button outline" :disabled="busy" @click="run(true)">{{ actions[provider] }}</button>
    </div>
    <div v-if="draft" aria-live="polite"><strong>Borrador local · Pendiente de aprobación</strong><p>{{ draft.outcome }}</p><small>Sin ejecutar · sin enviar</small></div>
  </section>
</template>
