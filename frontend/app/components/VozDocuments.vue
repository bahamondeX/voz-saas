<script setup lang="ts">
import { apiResponse } from '../composables/useApi';

type Kind = 'docx' | 'pptx';
type TaxMode = '' | 'no_tax' | 'included' | 'added';

const kind = ref<Kind>('docx');
const client = ref('');
const business = ref('');
const services = ref('');
const proposal = ref('');
const nextSteps = ref('');
const lines = ref([{ concept: '', quantity: 1, price: '' }]);
const taxMode = ref<TaxMode>('');
const taxRate = ref('');
const templateMode = ref<'initial' | 'custom'>('initial');
const template = ref<File | null>(null);
const busy = ref(false);
const error = ref('');
const example = ref(false);
const download = ref('');
const totals = ref<{ subtotal: string; tax: string; total: string }>();
const review = ref<HTMLElement | null>(null);
let pending: AbortController | undefined;
const fileName = computed(() => kind.value === 'docx' ? 'borrador-cotizacion.docx' : 'borrador-presentacion.pptx');
const money = (value: string) => new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN' }).format(Number(value));
const list = (value: string) => value.split('\n').map(row => row.trim()).filter(Boolean);

function clearResult() {
  if (download.value) URL.revokeObjectURL(download.value);
  download.value = '';
  totals.value = undefined;
}
function choose(type: Kind) {
  if (kind.value === type) return;
  kind.value = type;
  template.value = null;
  templateMode.value = 'initial';
  error.value = '';
  clearResult();
}
function fillExample() {
  clearResult();
  error.value = '';
  example.value = true;
  client.value = 'Cliente de demostración';
  templateMode.value = 'initial';
  template.value = null;
  if (kind.value === 'docx') {
    lines.value = [
      { concept: 'Asesoría de ejemplo', quantity: 2, price: '100.50' },
      { concept: 'Preparación de propuesta de ejemplo', quantity: 1, price: '50.00' },
    ];
    taxMode.value = 'added';
    taxRate.value = '18';
  } else {
    business.value = 'Estudio Norte · Ejemplo';
    services.value = 'Atención de consultas\nRegistro de oportunidades\nPreparación de propuestas';
    proposal.value = 'Probar un asistente para recoger solicitudes y preparar propuestas revisables. El equipo confirma los datos y aprueba cada envío antes de compartirlo con el cliente.';
    nextSteps.value = 'Elegir un caso de uso\nRevisar la propuesta\nAcordar una prueba con el equipo';
  }
}
function chooseFile(event: Event) {
  const input = event.target as HTMLInputElement;
  template.value = input.files?.[0] ?? null;
  if (template.value && template.value.size > 220_000) {
    input.value = '';
    template.value = null;
    error.value = 'La plantilla supera el límite de 220 KB.';
  } else {
    error.value = '';
  }
}
async function generate() {
  clearResult();
  error.value = '';
  if (templateMode.value === 'custom' && !template.value) {
    error.value = 'Selecciona el archivo de tu plantilla.';
    return;
  }
  const fields = kind.value === 'docx' ? {
    client: client.value,
    lines: lines.value.map(row => ({ ...row, price: row.price.replace(',', '.') })),
    tax_mode: taxMode.value,
    tax_rate: taxMode.value === 'no_tax' ? null : taxRate.value.replace(',', '.'),
  } : {
    business: business.value, client: client.value, services: list(services.value),
    proposal: proposal.value, next_steps: list(nextSteps.value),
  };
  const body = new FormData();
  body.set('payload', JSON.stringify(fields));
  if (templateMode.value === 'custom' && template.value) body.set('template', template.value);
  busy.value = true;
  const request = new AbortController();
  pending = request;
  try {
    const response = await apiResponse('document-lab/' + kind.value, { body, signal: request.signal });
    if (kind.value === 'docx') {
      totals.value = {
        subtotal: response.headers.get('X-VOZ-Subtotal') ?? '',
        tax: response.headers.get('X-VOZ-Tax') ?? '',
        total: response.headers.get('X-VOZ-Total') ?? '',
      };
    }
    const blob = await response.blob();
    if (request.signal.aborted) return;
    download.value = URL.createObjectURL(blob);
    await nextTick();
    review.value?.focus();
  } catch (e) {
    if (!request.signal.aborted) error.value = (e as Error).message;
  } finally {
    pending = undefined;
    busy.value = false;
  }
}
watch([client, business, services, proposal, nextSteps, lines, taxMode, taxRate, templateMode, template], clearResult, { deep: true });
onBeforeUnmount(() => {
  pending?.abort();
  clearResult();
});
</script>

<template>
  <section class="card form-card">
    <div class="card-heading"><h3>Laboratorio de documentos</h3></div>
    <p>Prepara un borrador editable con tus datos y revísalo antes de descargarlo. Puedes usar el laboratorio con tu cuenta VOZ sin Microsoft ni un número telefónico.</p>
    <div class="document-start">
      <div><strong>Empieza con una prueba rápida</strong><p>Carga datos ficticios o completa el formulario con tus datos. Esta preparación no consume créditos.</p></div>
      <button type="button" class="button outline" :disabled="busy" @click="fillExample">Cargar datos de ejemplo</button>
    </div>
    <div class="inline-actions" role="group" aria-label="Tipo de documento">
      <button type="button" :class="['button', kind === 'docx' ? 'primary' : 'outline']" :aria-pressed="kind === 'docx'" :disabled="busy" @click="choose('docx')">Cotización Word</button>
      <button type="button" :class="['button', kind === 'pptx' ? 'primary' : 'outline']" :aria-pressed="kind === 'pptx'" :disabled="busy" @click="choose('pptx')">Presentación PowerPoint</button>
    </div>
    <form @submit.prevent="generate">
      <p v-if="example" class="example-note" role="status">Partiste de un ejemplo editable. Confirma los precios y la política de impuestos que correspondan a tu negocio.</p>
      <fieldset :disabled="busy">
        <legend>Datos del documento</legend>
        <label v-if="kind === 'pptx'" class="field"><span>Negocio</span><input v-model="business" required maxlength="100"></label>
        <label class="field"><span>Cliente</span><input v-model="client" required maxlength="100"></label>
        <template v-if="kind === 'docx'">
          <div v-for="(row, i) in lines" :key="i" class="quote-line">
            <label class="field"><span>Concepto {{ i + 1 }}</span><input v-model="row.concept" required maxlength="100"></label>
            <label class="field"><span>Cantidad {{ i + 1 }}</span><input v-model.number="row.quantity" type="number" min="1" max="1000" step="1" required></label>
            <label class="field"><span>Precio unitario en S/ {{ i + 1 }}</span><input v-model="row.price" inputmode="decimal" pattern="[0-9]{1,8}([.,][0-9]{1,2})?" required></label>
            <button v-if="lines.length > 1" type="button" class="button outline small" :aria-label="'Quitar concepto ' + (i + 1)" @click="lines.splice(i, 1)">Quitar</button>
          </div>
          <button type="button" class="button outline small" :disabled="lines.length >= 20" @click="lines.push({ concept: '', quantity: 1, price: '' })">Añadir concepto</button>
          <label class="field"><span>Política de impuestos</span>
            <select v-model="taxMode" required>
              <option value="" disabled>Selecciona la política aplicable</option>
              <option value="no_tax">Sin impuesto</option>
              <option value="included">Impuesto incluido en el precio</option>
              <option value="added">Impuesto añadido al precio</option>
            </select>
          </label>
          <label v-if="taxMode && taxMode !== 'no_tax'" class="field"><span>Tasa de impuesto (%)</span><input v-model="taxRate" inputmode="decimal" pattern="[0-9]{1,3}([.,][0-9]{1,2})?" required></label>
        </template>
        <template v-else>
          <label class="field"><span>Servicios, uno por línea</span><textarea v-model="services" required rows="3" maxlength="504" aria-describedby="presentation-limits"></textarea></label>
          <label class="field"><span>Propuesta</span><textarea v-model="proposal" required rows="3" maxlength="420"></textarea></label>
          <label class="field"><span>Próximos pasos, uno por línea</span><textarea v-model="nextSteps" required rows="3" maxlength="504" aria-describedby="presentation-limits"></textarea></label>
          <p id="presentation-limits" class="micro">Hasta cinco servicios y cinco pasos, de hasta 100 caracteres cada uno.</p>
        </template>
      </fieldset>
      <fieldset :disabled="busy">
        <legend>Plantilla</legend>
        <label class="field"><span>Origen de la plantilla</span>
          <select v-model="templateMode"><option value="initial">Plantilla inicial de VOZ</option><option value="custom">Mi propia plantilla</option></select>
        </label>
        <a :href="'/api/v1/document-lab/' + kind + '/template'" class="text-link" download>Descargar la plantilla inicial</a>
        <label v-if="templateMode === 'custom'" class="field">
          <span>Archivo .{{ kind }} (hasta 220 KB)</span>
          <input type="file" :accept="'.' + kind" required @change="chooseFile">
        </label>
        <details v-if="templateMode === 'custom'" class="template-help">
          <summary>Marcadores de la plantilla</summary>
          <code v-if="kind === 'docx'" v-text="'{{cliente}}, {{fecha}}, {{referencia}}, {{detalle}}, {{subtotal}}, {{impuesto}}, {{total}}'" />
          <code v-else v-text="'{{negocio}}, {{cliente}}, {{servicios}}, {{propuesta}}, {{proximos_pasos}}'" />
          <p>Incluye todos los marcadores en párrafos o celdas de texto. Usa un marcador completo por párrafo o celda si el editor separó el texto. Retira macros, objetos y enlaces externos.</p>
        </details>
      </fieldset>
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <button class="button primary" :disabled="busy">{{ busy ? 'Generando…' : 'Generar borrador' }}</button>
    </form>
    <section v-if="download" ref="review" class="document-review" tabindex="-1" aria-labelledby="document-review-title">
      <h4 id="document-review-title">Tu borrador está listo</h4>
      <p>Revísalo y descarga el archivo editable. El documento aún no se ha enviado ni guardado en Microsoft.</p>
      <p v-if="totals">Cotización para <strong>{{ client }}</strong> · {{ lines.length }} {{ lines.length === 1 ? 'concepto' : 'conceptos' }}</p>
      <dl v-if="totals" class="document-totals">
        <div><dt>Subtotal</dt><dd>{{ money(totals.subtotal) }}</dd></div>
        <div><dt>Impuesto</dt><dd>{{ money(totals.tax) }}</dd></div>
        <div><dt>Total PEN</dt><dd>{{ money(totals.total) }}</dd></div>
      </dl>
      <template v-else>
        <p><strong>{{ business }}</strong> · {{ client }}</p>
        <p><b>Servicios.</b> {{ list(services).join(' · ') }}</p>
        <p><b>Propuesta.</b> {{ proposal }}</p>
        <p><b>Próximos pasos.</b> {{ list(nextSteps).join(' · ') }}</p>
      </template>
      <a :href="download" :download="fileName" class="button outline">Descargar {{ kind === 'docx' ? 'DOCX' : 'PPTX' }}</a>
    </section>
  </section>
</template>

<style scoped>
fieldset { border: 0; padding: 0; margin: 1.25rem 0; min-width: 0; }
legend { font-weight: 700; margin-bottom: .4rem; }
.quote-line { display: grid; grid-template-columns: 2fr .8fr 1.1fr auto; align-items: center; gap: .65rem; }
.quote-line .field { min-width: 0; }
.template-help { margin-top: .75rem; }
.template-help code { overflow-wrap: anywhere; }
.document-review { margin-top: 1.25rem; border-top: 1px solid var(--line); padding-top: 1rem; }
.document-start { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 20px; background: #f0f6ef; border-radius: 10px; margin: 20px 0; }
.document-start p, .example-note { font-size: 16px; line-height: 1.6; }
.example-note { padding: 12px 16px; border-left: 3px solid var(--green); background: #f0f6ef; margin-top: 16px; }
.document-totals { display: flex; flex-wrap: wrap; gap: 1.25rem; }
.document-totals dd { margin: .2rem 0 0; font-weight: 700; }
@media (max-width: 640px) { .quote-line { grid-template-columns: 1fr; gap: 0; } .document-start { align-items: stretch; flex-direction: column; } }
</style>
